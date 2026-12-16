// ============================================================
// 协议模块单元测试（native 环境运行：pio test -e native）
// 使用 PlatformIO 自带的 Unity 框架
// ============================================================

#include <string.h>

#include <unity.h>

#include "crc8.h"
#include "frame.h"
#include "hal/calibration.h"
#include "hal/protection.h"
#include "hal/wheel_speed.h"

// ---- 固件测试钩子前向声明（src/main.cpp，UNIT_TEST 时暴露）----
extern "C" {
void test_handle_command(const char* c, const char* p);
int test_get_gear(void);
bool test_get_light(void);
int test_get_mute(void);
int test_get_strip_mode(void);
uint32_t test_get_strip_color(void);
int test_get_strip_brightness(void);
int test_get_steer(void);
bool test_get_brake(void);
bool test_get_ebrk(void);
int test_compute_motor_pwm(int throttle, int brake, int gear, int wheel,
                           bool brake_cmd, bool ebrk, bool failsafe);
bool test_seat_from_adc(int adc);
int test_format_stat(char* out, size_t n, int speed, int throttle, int gear,
                     int volt_x10, int temp, int current_x10, int brake,
                     uint8_t faults);
uint8_t test_protection_eval(int v, int i, int t);
void test_reset(void);
}

void setUp(void) { test_reset(); }
void tearDown(void) {}

// ---- CRC8 已知值：LIGHT:ON = 0xB7（见协议文档示例）----
void test_crc8_known_value(void) {
  const char* body = "LIGHT:ON";
  uint8_t crc = crc8((const uint8_t*)body, strlen(body));
  TEST_ASSERT_EQUAL_HEX8(0xB7, crc);
}

// ---- CRC8 与 Python 端一致：GEAR:3 ----
void test_crc8_gear3(void) {
  const char* body = "GEAR:3";
  uint8_t crc = crc8((const uint8_t*)body, strlen(body));
  // 与 Python car_brain/protocol/crc8.py 对照（已在 test_protocol.py 验证）
  TEST_ASSERT_EQUAL_HEX8(0x11, crc);
}

// ---- 编码：LIGHT:ON 应生成 #LIGHT:ON;CK:B7\n ----
void test_encode_light_on(void) {
  char out[FRAME_MAX_LEN];
  size_t n = frame_encode("LIGHT", "ON", out, sizeof(out));
  TEST_ASSERT_EQUAL(16, n);  // '#' + "LIGHT:ON" + ";CK:B7\n"
  TEST_ASSERT_EQUAL_STRING("#LIGHT:ON;CK:B7\n", out);
}

// ---- 编码：无参数命令 PING ----
void test_encode_ping(void) {
  char out[FRAME_MAX_LEN];
  size_t n = frame_encode("PING", "", out, sizeof(out));
  TEST_ASSERT_EQUAL(12, n);  // '#' + "PING" + ";CK:1F\n"
  TEST_ASSERT_EQUAL_STRING("#PING;CK:1F\n", out);
}

// ---- 解码：合法帧 ----
void test_decode_valid(void) {
  const char* line = "#LIGHT:ON;CK:B7\n";
  char cmd[32], params[64];
  bool ok = frame_decode(line, cmd, sizeof(cmd), params, sizeof(params));
  TEST_ASSERT_TRUE(ok);
  TEST_ASSERT_EQUAL_STRING("LIGHT", cmd);
  TEST_ASSERT_EQUAL_STRING("ON", params);
}

// ---- 解码：无参数命令 ----
void test_decode_no_params(void) {
  const char* line = "#PING;CK:1F\n";
  char cmd[32], params[64];
  bool ok = frame_decode(line, cmd, sizeof(cmd), params, sizeof(params));
  TEST_ASSERT_TRUE(ok);
  TEST_ASSERT_EQUAL_STRING("PING", cmd);
  TEST_ASSERT_EQUAL_STRING("", params);
}

// ---- 解码：校验错误必须拒绝 ----
void test_decode_bad_checksum(void) {
  const char* line = "#LIGHT:ON;CK:00\n";  // 故意写错校验
  char cmd[32], params[64];
  bool ok = frame_decode(line, cmd, sizeof(cmd), params, sizeof(params));
  TEST_ASSERT_FALSE(ok);
}

// ---- 解码：缺帧头必须拒绝 ----
void test_decode_missing_frame_header(void) {
  const char* line = "LIGHT:ON;CK:B7\n";
  char cmd[32], params[64];
  bool ok = frame_decode(line, cmd, sizeof(cmd), params, sizeof(params));
  TEST_ASSERT_FALSE(ok);
}

// ---- 编码 + 解码往返一致 ----
void test_roundtrip(void) {
  char frame[FRAME_MAX_LEN];
  size_t n = frame_encode("STRIP", "1,FF0000,100", frame, sizeof(frame));
  TEST_ASSERT_TRUE(n > 0);

  char cmd[32], params[64];
  bool ok = frame_decode(frame, cmd, sizeof(cmd), params, sizeof(params));
  TEST_ASSERT_TRUE(ok);
  TEST_ASSERT_EQUAL_STRING("STRIP", cmd);
  TEST_ASSERT_EQUAL_STRING("1,FF0000,100", params);
}

// ---- 帧被截断 / 缺校验位：拒绝 ----
void test_decode_truncated(void) {
  const char* line = "#LIGHT:ON;CK:B7";  // 无换行（但以\0结尾，应能解）
  char cmd[32], params[64];
  bool ok = frame_decode(line, cmd, sizeof(cmd), params, sizeof(params));
  TEST_ASSERT_TRUE(ok);

  const char* bad = "#LIGHT:ON;B7\n";  // 缺 ;CK: 前缀
  ok = frame_decode(bad, cmd, sizeof(cmd), params, sizeof(params));
  TEST_ASSERT_FALSE(ok);
}

// ---- 串口鲁棒性（P2-2）：噪声/垃圾输入不崩溃、能恢复 ----
void test_decode_noise_robust(void) {
  char cmd[32], params[64];
  // 纯噪声字节
  const char* noise = "\x01\x02\x03\xff\x00@@@";
  bool ok = frame_decode(noise, cmd, sizeof(cmd), params, sizeof(params));
  TEST_ASSERT_FALSE(ok);  // 不崩溃，拒绝
  // 单独一帧正常解出（loop 层用缓冲按 \n 切行，粘连由上层处理）
  const char* one = "#PING;CK:1F\n";
  ok = frame_decode(one, cmd, sizeof(cmd), params, sizeof(params));
  TEST_ASSERT_TRUE(ok);
  // 帧前夹噪声（脏数据在前，应拒绝整行）
  const char* noisy = "garbage#LIGHT:ON;CK:B7\n";
  ok = frame_decode(noisy, cmd, sizeof(cmd), params, sizeof(params));
  TEST_ASSERT_FALSE(ok);
  // 半帧（帧不完整，缺校验位）：循环层应缓冲等待，frame_decode 不应执行
  const char* half = "#LIGHT:ON;CK:";   // 帧未接收完整（缺校验值）
  ok = frame_decode(half, cmd, sizeof(cmd), params, sizeof(params));
  TEST_ASSERT_FALSE(ok);   // 不完整帧不执行
  // 未知命令（handle_command 不应崩溃）
  test_handle_command("FOO", "BAR");
  TEST_ASSERT_EQUAL_INT(2, test_get_gear());  // 状态不变
}

// ============================================================
// 固件命令逻辑测试（src/main.cpp 的测试钩子，UNIT_TEST 时暴露）
// 验证 handle_command 对 GEAR/LIGHT/STRIP/TURN/MUTE/EBRK 等命令的处理
// ============================================================
void test_gear_set(void) {
  test_handle_command("GEAR", "3");
  TEST_ASSERT_EQUAL_INT(3, test_get_gear());
}

void test_gear_reverse(void) {
  test_handle_command("GEAR", "-1");   // R 倒车
  TEST_ASSERT_EQUAL_INT(-1, test_get_gear());
  test_handle_command("GEAR", "0");    // 0 仍非法
  TEST_ASSERT_EQUAL_INT(-1, test_get_gear());
}

void test_gear_invalid(void) {
  test_handle_command("GEAR", "5");  // 超出 1-4
  TEST_ASSERT_EQUAL_INT(2, test_get_gear());  // 保持默认
  test_handle_command("GEAR", "0");
  TEST_ASSERT_EQUAL_INT(2, test_get_gear());
}

void test_light_on_off(void) {
  test_handle_command("LIGHT", "ON");
  TEST_ASSERT_TRUE(test_get_light());
  test_handle_command("LIGHT", "OFF");
  TEST_ASSERT_FALSE(test_get_light());
}

void test_light_invalid(void) {
  test_handle_command("LIGHT", "XXX");
  TEST_ASSERT_FALSE(test_get_light());  // 无效不改变
}

void test_mute(void) {
  test_handle_command("MUTE", "ON");
  TEST_ASSERT_EQUAL_INT(1, test_get_mute());
  test_handle_command("MUTE", "OFF");
  TEST_ASSERT_EQUAL_INT(0, test_get_mute());
}

void test_strip_on(void) {
  test_handle_command("STRIP", "1,FF0000,100");
  TEST_ASSERT_EQUAL_INT(1, test_get_strip_mode());
}

void test_strip_off(void) {
  test_handle_command("STRIP", "0,FFFFFF,0");
  TEST_ASSERT_EQUAL_INT(0, test_get_strip_mode());
}

void test_strip_color_brightness(void) {
  test_handle_command("STRIP", "2,FF8800,128");
  TEST_ASSERT_EQUAL_INT(2, test_get_strip_mode());
  TEST_ASSERT_EQUAL_HEX32(0xFF8800, test_get_strip_color());
  TEST_ASSERT_EQUAL_INT(128, test_get_strip_brightness());

  test_handle_command("STRIP", "1,00FF00,300");  // 亮度越界必须拒绝
  TEST_ASSERT_EQUAL_INT(2, test_get_strip_mode());
  TEST_ASSERT_EQUAL_HEX32(0xFF8800, test_get_strip_color());
}

void test_brake(void) {
  test_handle_command("BRAKE", "ON");
  TEST_ASSERT_TRUE(test_get_brake());
  test_handle_command("BRAKE", "OFF");
  TEST_ASSERT_FALSE(test_get_brake());
}

void test_ebrk(void) {
  test_handle_command("EBRK", "ON");
  TEST_ASSERT_TRUE(test_get_ebrk());
  TEST_ASSERT_TRUE(test_get_brake());  // 急刹同时强制刹车
}

void test_ebrk_release(void) {
  // 先急刹再解除
  test_handle_command("EBRK", "ON");
  TEST_ASSERT_TRUE(test_get_ebrk());
  test_handle_command("EBRK", "OFF");
  TEST_ASSERT_FALSE(test_get_ebrk());
  TEST_ASSERT_FALSE(test_get_brake());  // 解除后刹车也松开
}

void test_steer_set(void) {
  test_handle_command("STEER", "90");
  TEST_ASSERT_EQUAL_INT(90, test_get_steer());
  test_handle_command("STEER", "0");    // 左满
  TEST_ASSERT_EQUAL_INT(0, test_get_steer());
  test_handle_command("STEER", "180");  // 右满
  TEST_ASSERT_EQUAL_INT(180, test_get_steer());
}

void test_steer_invalid(void) {
  test_handle_command("STEER", "-10");  // 越界
  TEST_ASSERT_EQUAL_INT(90, test_get_steer());
  test_handle_command("STEER", "270");
  TEST_ASSERT_EQUAL_INT(90, test_get_steer());
}

void test_unknown(void) {
  test_handle_command("FOO", "BAR");
  TEST_ASSERT_EQUAL_INT(2, test_get_gear());  // 不崩溃、状态不变
}

// ---- 轮速换算（500ms 采样窗）----
void test_wheel_speed_conversion(void) {
  // 500ms 内 5 个脉冲 ≈ 10.06 km/h；12 个脉冲 ≈ 24.14 km/h
  TEST_ASSERT_FLOAT_WITHIN(0.3f, 10.06f, wheelspeed::kph(5, 500));
  TEST_ASSERT_FLOAT_WITHIN(0.5f, 24.14f, wheelspeed::kph(12, 500));
  TEST_ASSERT_EQUAL_FLOAT(0.0f, wheelspeed::kph(0, 500));
  TEST_ASSERT_EQUAL_FLOAT(0.0f, wheelspeed::kph(5, 0));
}

// ---- 物理刹车/急刹/失效安全必须最高优先级 ----
void test_motor_safety_priority(void) {
  TEST_ASSERT_EQUAL_INT(0, test_compute_motor_pwm(100, 0, 4, 0, false, false, true));
  TEST_ASSERT_EQUAL_INT(0, test_compute_motor_pwm(100, 0, 4, 0, false, true, false));
  TEST_ASSERT_EQUAL_INT(0, test_compute_motor_pwm(100, 0, 4, 0, true, false, false));
  TEST_ASSERT_EQUAL_INT(0, test_compute_motor_pwm(100, 6, 4, 0, false, false, false));
}

// ---- 保护阈值 ----
void test_protection(void) {
  TEST_ASSERT_EQUAL_INT(0, test_protection_eval(240, 100, 30));
  TEST_ASSERT_BITS_HIGH(protection::LOW_VOLTAGE, test_protection_eval(200, 100, 30));
  TEST_ASSERT_BITS_HIGH(protection::OVERCURRENT, test_protection_eval(240, 300, 30));
  TEST_ASSERT_BITS_HIGH(protection::OVERTEMP, test_protection_eval(240, 100, 80));
  uint8_t all = test_protection_eval(200, 300, 80);
  TEST_ASSERT_BITS_HIGH(protection::LOW_VOLTAGE | protection::OVERCURRENT | protection::OVERTEMP, all);
}

// ---- 24V ADC 标定 ----
void test_calibration(void) {
  TEST_ASSERT_EQUAL_INT(240, cal::voltage_x10(665));   // 24.0V
  TEST_ASSERT_EQUAL_INT(369, cal::voltage_x10(1023));  // 36.9V
  TEST_ASSERT_EQUAL_INT(150, cal::current_x10(512));   // 15.0A
  TEST_ASSERT_EQUAL_INT(100, cal::adc_pct(1023));
  TEST_ASSERT_EQUAL_INT(0, cal::adc_pct(0));
}

// ---- STAT 帧字段顺序与 24V 格式 ----
void test_stat_format(void) {
  char out[64];
  int n = test_format_stat(out, sizeof(out), 12, 55, 3, 246, 32, 32, 0, 0);
  TEST_ASSERT_GREATER_THAN(0, n);
  TEST_ASSERT_EQUAL_STRING("12,55,3,24.6,32,3.2,0,0", out);

  n = test_format_stat(out, sizeof(out), -3, 0, -1, 222, 30, 0, 8, 3);
  TEST_ASSERT_GREATER_THAN(0, n);
  TEST_ASSERT_EQUAL_STRING("-3,0,-1,22.2,30,0.0,8,3", out);
}

// ---- 坐姿阈值 ----
void test_seat_threshold(void) {
  TEST_ASSERT_FALSE(test_seat_from_adc(0));
  TEST_ASSERT_FALSE(test_seat_from_adc(400));
  TEST_ASSERT_TRUE(test_seat_from_adc(401));
  TEST_ASSERT_TRUE(test_seat_from_adc(1023));
}

// ---- 档位限速与倒车方向 ----
void test_motor_gear_limit(void) {
  TEST_ASSERT_EQUAL_INT(40, test_compute_motor_pwm(100, 0, 1, 0, false, false, false));
  TEST_ASSERT_EQUAL_INT(100, test_compute_motor_pwm(100, 0, 4, 0, false, false, false));
  TEST_ASSERT_EQUAL_INT(-24, test_compute_motor_pwm(100, 0, -1, 0, false, false, false));
  TEST_ASSERT_EQUAL_INT(0, test_compute_motor_pwm(100, 0, 5, 0, false, false, false));
}

// ---- 接近档位上限时按轮速裕量收油 ----
void test_motor_wheel_derating(void) {
  // 1 档上限 10km/h：9km/h 只剩 10% 裕量 → 40 * 0.2 = 8
  TEST_ASSERT_EQUAL_INT(8, test_compute_motor_pwm(100, 0, 1, 9, false, false, false));
  TEST_ASSERT_EQUAL_INT(0, test_compute_motor_pwm(100, 0, 1, 10, false, false, false));
  TEST_ASSERT_EQUAL_INT(0, test_compute_motor_pwm(100, 0, 1, 12, false, false, false));
}

int main(void) {
  UNITY_BEGIN();
  RUN_TEST(test_crc8_known_value);
  RUN_TEST(test_crc8_gear3);
  RUN_TEST(test_encode_light_on);
  RUN_TEST(test_encode_ping);
  RUN_TEST(test_decode_valid);
  RUN_TEST(test_decode_no_params);
  RUN_TEST(test_decode_bad_checksum);
  RUN_TEST(test_decode_missing_frame_header);
  RUN_TEST(test_roundtrip);
  RUN_TEST(test_decode_truncated);
  RUN_TEST(test_decode_noise_robust);
  // ---- 固件命令逻辑测试（来自 src/main.cpp 的测试钩子）----
  RUN_TEST(test_gear_set);
  RUN_TEST(test_gear_reverse);
  RUN_TEST(test_gear_invalid);
  RUN_TEST(test_light_on_off);
  RUN_TEST(test_light_invalid);
  RUN_TEST(test_mute);
  RUN_TEST(test_strip_on);
  RUN_TEST(test_strip_off);
  RUN_TEST(test_strip_color_brightness);
  RUN_TEST(test_brake);
  RUN_TEST(test_ebrk);
  RUN_TEST(test_ebrk_release);
  RUN_TEST(test_steer_set);
  RUN_TEST(test_steer_invalid);
  RUN_TEST(test_unknown);
  RUN_TEST(test_wheel_speed_conversion);
  RUN_TEST(test_motor_safety_priority);
  RUN_TEST(test_motor_gear_limit);
  RUN_TEST(test_motor_wheel_derating);
  RUN_TEST(test_protection);
  RUN_TEST(test_calibration);
  RUN_TEST(test_stat_format);
  RUN_TEST(test_seat_threshold);
  return UNITY_END();
}
