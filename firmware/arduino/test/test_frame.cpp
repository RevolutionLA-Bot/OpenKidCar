// ============================================================
// 协议模块单元测试（native 环境运行：pio test -e native）
// 使用 PlatformIO 自带的 Unity 框架
// ============================================================

#include <stdio.h>
#include <string.h>

#include <unity.h>

#include "crc8.h"
#include "frame.h"
#include "hal/calibration.h"
#include "hal/hal.h"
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
uint8_t test_protection_eval(unsigned long now_ms, int v, int i, int t, bool sensor_ok);
uint8_t test_compute_faults(uint8_t prot, bool wheel_fault, bool tx_drop);
void test_add_tx_drop(void);
unsigned long test_tx_drops(void);
bool test_parse_strip(const char* p, int* mode, unsigned long* color, int* bright);
int test_drive_pwm(uint8_t faults, int throttle, int brake, int gear, int wheel,
                   bool brake_cmd, bool ebrk, bool failsafe, bool await_zero);
bool test_update_await_zero(bool latch, bool ebrk, bool failsafe, int throttle);
bool test_wheel_fault_step(int throttle_pct, int wheel_kph, bool drive_requested,
                           unsigned long now_ms);
void test_feed_serial(const char* s);
void test_feed_serial_at(const char* s, unsigned long now_ms);
void test_feed_byte(char c, unsigned long now_ms);
int test_last_frame_len(void);
const char* test_last_ack(void);
void test_set_ebrk_btn_held(bool v);
void test_protection_reset(void);
bool test_link_ok(void);
bool test_failsafe_active(bool link_ok, unsigned long now_ms,
                          unsigned long last_cmd_ms);
bool test_failsafe_now(void);
void test_boot(void);
void test_loop_once(void);
void test_seq_reset(void);
void test_age_link(unsigned long ms);
int test_read_voltage_x10(void);
int test_read_current_x10(void);
int test_read_temp(void);
uint8_t test_protection_from_hal(unsigned long now_ms);
void test_reset(void);
}

// 链路类命令（PING/STATUS/GEAR/EBRK）现在必须带滚动序号（#19.5）
static int g_test_seq = 0;
static const char* with_seq(const char* value) {
  static char buf[40];
  snprintf(buf, sizeof(buf), "%s:%d", value, ++g_test_seq);
  return buf;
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
  TEST_ASSERT_EQUAL_INT(1, test_get_gear());  // 状态不变
}

// ============================================================
// 固件命令逻辑测试（src/main.cpp 的测试钩子，UNIT_TEST 时暴露）
// 验证 handle_command 对 GEAR/LIGHT/STRIP/TURN/MUTE/EBRK 等命令的处理
// ============================================================
void test_gear_set(void) {
  test_handle_command("GEAR", with_seq("3"));
  TEST_ASSERT_EQUAL_INT(3, test_get_gear());
}

void test_gear_reverse(void) {
  test_handle_command("GEAR", with_seq("-1"));   // R 倒车
  TEST_ASSERT_EQUAL_INT(-1, test_get_gear());
  test_handle_command("GEAR", with_seq("0"));    // 0 仍非法
  TEST_ASSERT_EQUAL_INT(-1, test_get_gear());
}

void test_gear_invalid(void) {
  test_handle_command("GEAR", with_seq("5"));  // 超出 1-4
  TEST_ASSERT_EQUAL_INT(1, test_get_gear());  // 保持默认
  test_handle_command("GEAR", with_seq("0"));
  TEST_ASSERT_EQUAL_INT(1, test_get_gear());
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
  test_handle_command("EBRK", with_seq("ON"));
  TEST_ASSERT_TRUE(test_get_ebrk());
  TEST_ASSERT_TRUE(test_get_brake());  // 急刹同时强制刹车
}

void test_ebrk_release(void) {
  // 先急刹再解除
  test_handle_command("EBRK", with_seq("ON"));
  TEST_ASSERT_TRUE(test_get_ebrk());
  TEST_ASSERT_TRUE(test_get_brake());
  test_handle_command("EBRK", with_seq("OFF"));
  TEST_ASSERT_FALSE(test_get_ebrk());
  // #19.3：解除急刹**不再**误撤在先的刹车状态（BRAKE:ON 不会被 EBRK:OFF 撤掉）
  TEST_ASSERT_TRUE(test_get_brake());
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
  TEST_ASSERT_EQUAL_INT(1, test_get_gear());  // 不崩溃、状态不变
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
// 保护确认是**时间窗**（CONFIRM_MS=30ms），不是次数：单次尖峰不能切断动力
static uint8_t eval_n(int v, int i, int t, bool ok, int n) {
  uint8_t f = 0;
  for (int k = 0; k < n; k++) f = test_protection_eval(1000 + (unsigned long)k * 10, v, i, t, ok);
  return f;
}

void test_protection(void) {
  TEST_ASSERT_EQUAL_INT(0, eval_n(240, 100, 30, true, 5));          // 正常值不置位
  // 连续超限不足 30ms 不锁存
  TEST_ASSERT_EQUAL_INT(0, test_protection_eval(2000, 200, 100, 30, true));
  TEST_ASSERT_EQUAL_INT(0, test_protection_eval(2010, 200, 100, 30, true));
  TEST_ASSERT_EQUAL_INT(0, test_protection_eval(2020, 200, 100, 30, true));
  TEST_ASSERT_BITS_HIGH(protection::LOW_VOLTAGE, test_protection_eval(2030, 200, 100, 30, true));
  // 锁存后恢复正常也不自动解除
  TEST_ASSERT_BITS_HIGH(protection::LOW_VOLTAGE, test_protection_eval(3000, 240, 100, 30, true));

  // 单次 EMI 尖峰：不锁存（这是"按次数确认"会漏掉的场景）
  test_protection_reset();
  TEST_ASSERT_EQUAL_INT(0, test_protection_eval(4000, 200, 100, 30, true));   // 尖峰
  TEST_ASSERT_EQUAL_INT(0, test_protection_eval(4010, 240, 100, 30, true));   // 恢复正常
  TEST_ASSERT_EQUAL_INT(0, test_protection_eval(4020, 200, 100, 30, true));   // 再来一次尖峰
  TEST_ASSERT_EQUAL_INT(0, test_protection_eval(4030, 240, 100, 30, true));

  test_protection_reset();
  TEST_ASSERT_BITS_HIGH(protection::OVERCURRENT, eval_n(240, 300, 30, true, 4));
  test_protection_reset();
  TEST_ASSERT_BITS_HIGH(protection::OVERTEMP, eval_n(240, 100, 80, true, 4));
  test_protection_reset();
  uint8_t all = eval_n(200, 300, 80, true, 4);
  TEST_ASSERT_BITS_HIGH(protection::LOW_VOLTAGE | protection::OVERCURRENT | protection::OVERTEMP, all);
  // 传感器越界单独置位，不与三个阈值位混淆
  test_protection_reset();
  TEST_ASSERT_BITS_HIGH(protection::SENSOR_FAULT, eval_n(240, 100, 30, false, 4));
}

// ---- 24V ADC 标定 ----
void test_calibration(void) {
  TEST_ASSERT_EQUAL_INT(240, cal::voltage_x10(665));   // 24.0V
  TEST_ASSERT_EQUAL_INT(369, cal::voltage_x10(1023));  // 36.9V
  TEST_ASSERT_EQUAL_INT(0, cal::current_x10(512));     // 2.5V 零点 → 0.0A（ACS712）
  TEST_ASSERT_EQUAL_INT(100, cal::adc_pct(1023));
  TEST_ASSERT_EQUAL_INT(0, cal::adc_pct(0));
}

// ============================================================
// #12 NTC 温度换算（10K 上拉 + 10K NTC B=3950）
// 该接法下 ADC 随温度升高而下降：25℃→adc≈512，50℃→adc≈270，75℃→adc≈133
// ============================================================
void test_ntc_temperature_conversion(void) {
  TEST_ASSERT_INT_WITHIN(3, 25, cal::temp_c(512));
  TEST_ASSERT_INT_WITHIN(3, 50, cal::temp_c(270));
  TEST_ASSERT_INT_WITHIN(3, 75, cal::temp_c(133));
}

void test_overtemp_trips_at_75c(void) {
  // 75℃ 对应的 ADC 读数必须触发过温保护（连续 3 次确认）
  TEST_ASSERT_BITS_HIGH(protection::OVERTEMP,
                        eval_n(240, 100, cal::temp_c(133), true, 4));
}

// ============================================================
// #13 电流换算（ACS712-30A：零点 2.5V，灵敏度 66mV/A）
// 0A → adc≈512；28A → V=2.5+28×0.066=4.348V → adc≈890
// ============================================================
void test_current_zero_point(void) {
  TEST_ASSERT_EQUAL_INT(0, cal::current_x10(512));   // 2.5V 零点必须报 0.0A
}

void test_overcurrent_trips_at_28a(void) {
  TEST_ASSERT_BITS_HIGH(protection::OVERCURRENT,
                        eval_n(240, cal::current_x10(890), 30, true, 4));
}

// ============================================================
// #12/#13 ADC 越界 = 传感器故障：置故障位并断动力，
// 不能按公式算出一个"极端温度/电流"继续用
// ============================================================
void test_sensor_out_of_range_flags(void) {
  TEST_ASSERT_TRUE(cal::ntc_fault(0));        // NTC 短路
  TEST_ASSERT_TRUE(cal::ntc_fault(1023));     // NTC 断线
  TEST_ASSERT_FALSE(cal::ntc_fault(512));     // 正常读数
  TEST_ASSERT_TRUE(cal::current_fault(0));    // 电流传感器掉线/短路
  TEST_ASSERT_TRUE(cal::current_fault(1023)); // 超量程
  TEST_ASSERT_FALSE(cal::current_fault(512)); // 零点正常
  TEST_ASSERT_TRUE(cal::volt_fault(0));       // 分压下臂短路/采样线断
  TEST_ASSERT_TRUE(cal::volt_fault(1023));    // 分压上臂短路
  TEST_ASSERT_FALSE(cal::volt_fault(665));    // 24.0V 正常
}

void test_sensor_fault_cuts_power(void) {
  // 故障位非 0 → 动力必须为 0（油门 100%、2 档、无其他安全条件）
  uint8_t f = eval_n(240, 100, 30, false, 4);
  TEST_ASSERT_BITS_HIGH(protection::SENSOR_FAULT, f);
  TEST_ASSERT_EQUAL_INT(0, test_drive_pwm(f, 100, 0, 2, 0, false, false, false, false));
  // 对照：无故障时同样的输入必须能出动力（证明不是把正常链路也判死）
  test_protection_reset();
  uint8_t ok = eval_n(240, 100, 30, true, 4);
  TEST_ASSERT_EQUAL_INT(0, ok);
  TEST_ASSERT_GREATER_THAN(0, test_drive_pwm(ok, 100, 0, 2, 0, false, false, false, false));
}

// ============================================================
// #10 解除急刹后必须"等油门回零"，防家长一解除、孩子脚还踩着就窜出去
// ============================================================
void test_ebrk_release_waits_for_zero_throttle(void) {
  test_handle_command("EBRK", with_seq("ON"));
  TEST_ASSERT_TRUE(test_get_ebrk());
  bool latch = test_update_await_zero(false, test_get_ebrk(), false, 50);
  TEST_ASSERT_TRUE(latch);                    // 急刹期间锁存

  test_handle_command("EBRK", with_seq("OFF"));
  TEST_ASSERT_FALSE(test_get_ebrk());
  latch = test_update_await_zero(latch, test_get_ebrk(), false, 50);
  TEST_ASSERT_TRUE(latch);                    // 已解除但油门还在 50% → 仍锁存
  TEST_ASSERT_EQUAL_INT(0, test_drive_pwm(0, 50, 0, 2, 0, false, false, false, latch));

  latch = test_update_await_zero(latch, false, false, 0);   // 油门回零 → 放行
  TEST_ASSERT_FALSE(latch);
  TEST_ASSERT_GREATER_THAN(0, test_drive_pwm(0, 50, 0, 2, 0, false, false, false, latch));
}

void test_failsafe_recovery_waits_for_zero_throttle(void) {
  bool latch = test_update_await_zero(false, false, true, 50);   // 失效安全期间
  TEST_ASSERT_TRUE(latch);
  latch = test_update_await_zero(latch, false, false, 50);       // 链路恢复，油门仍 50%
  TEST_ASSERT_TRUE(latch);
  TEST_ASSERT_EQUAL_INT(0, test_drive_pwm(0, 50, 0, 2, 0, false, false, false, latch));

  latch = test_update_await_zero(latch, false, false, 0);        // 油门回零 → 放行
  TEST_ASSERT_FALSE(latch);
  TEST_ASSERT_GREATER_THAN(0, test_drive_pwm(0, 50, 0, 2, 0, false, false, false, latch));
}

// ============================================================
// #15 硬件看门狗：init 启用、loop 每拍喂狗
// ============================================================
void test_watchdog_enabled_by_init(void) {
  hal_init();
  TEST_ASSERT_TRUE(hal_watchdog_enabled());
}

void test_loop_kicks_watchdog(void) {
  hal_init();
  unsigned long before = hal_watchdog_resets();
  test_loop_once();
  TEST_ASSERT_GREATER_THAN(before, hal_watchdog_resets());   // loop() 里少一次喂狗就红
}

// ============================================================
// #9 档位控制权：上电默认最低档、掉电保持、换档必须车辆静止
// ============================================================
void test_gear_default_is_lowest(void) {
  TEST_ASSERT_EQUAL_INT(1, test_get_gear());   // 改前默认 2 档（15km/h）
}

void test_gear_change_requires_standstill(void) {
  hal_set_speed_override(10);                  // 行进中 10 km/h
  test_handle_command("GEAR", with_seq("-1"));
  TEST_ASSERT_EQUAL_INT(1, test_get_gear());   // R 档被拒
  test_handle_command("GEAR", with_seq("3"));
  TEST_ASSERT_EQUAL_INT(1, test_get_gear());   // 3 档同样被拒

  hal_set_speed_override(0);                   // 静止
  test_handle_command("GEAR", with_seq("-1"));
  TEST_ASSERT_EQUAL_INT(-1, test_get_gear());
  test_handle_command("GEAR", with_seq("3"));
  TEST_ASSERT_EQUAL_INT(3, test_get_gear());

  hal_set_speed_override(-1);                  // 取消覆盖
}

void test_gear_survives_power_cycle(void) {
  hal_gear_save(0);                            // 模拟全新固件：无有效档位
  test_boot();
  TEST_ASSERT_EQUAL_INT(1, test_get_gear());   // 首次上电 = 最低档

  hal_set_speed_override(0);
  test_handle_command("GEAR", with_seq("3"));            // 家长设 3 档
  TEST_ASSERT_EQUAL_INT(3, test_get_gear());
  hal_set_speed_override(-1);

  test_reset();                                // 模拟断电（清运行态）
  test_boot();                                 // 重新上电
  TEST_ASSERT_EQUAL_INT(3, test_get_gear());   // 掉电保持

  hal_gear_save(0);                            // 收尾：恢复"全新"状态
}

// ============================================================
// #14 上电后前 3 秒失效安全：链路从未建立时必须恒为失效安全
// ============================================================
void test_failsafe_requires_link(void) {
  // 未收到任何帧：上电 0ms / 100ms / 2999ms 都必须是失效安全
  TEST_ASSERT_TRUE(test_failsafe_active(false, 0, 0));
  TEST_ASSERT_TRUE(test_failsafe_active(false, 100, 0));
  TEST_ASSERT_TRUE(test_failsafe_active(false, 2999, 0));
  // 链路建立后：3 秒内正常，超过 3 秒失效
  TEST_ASSERT_FALSE(test_failsafe_active(true, 1000, 900));
  TEST_ASSERT_TRUE(test_failsafe_active(true, 4000, 900));
}

void test_motor_zero_before_first_frame(void) {
  // 从未收到帧（failsafe=true）：油门 100%、任意档位 → 输出必须为 0
  for (int gear = -1; gear <= 4; ++gear) {
    TEST_ASSERT_EQUAL_INT(0, test_compute_motor_pwm(100, 0, gear, 0, false, false, true));
  }
  // 对照：链路正常时同样输入能出动力
  TEST_ASSERT_GREATER_THAN(0, test_compute_motor_pwm(100, 0, 2, 0, false, false, false));
}

void test_link_established_by_first_valid_frame(void) {
  TEST_ASSERT_FALSE(test_link_ok());
  TEST_ASSERT_TRUE(test_failsafe_now());        // 上电即失效安全

  char frame[FRAME_MAX_LEN];
  size_t n = frame_encode("PING", "1", frame, sizeof(frame));
  TEST_ASSERT_GREATER_THAN(0, n);
  test_feed_serial(frame);
  TEST_ASSERT_TRUE(test_link_ok());             // 第一帧有效帧建立链路
  TEST_ASSERT_FALSE(test_failsafe_now());       // 恢复正常驾驶逻辑

  // CRC 错误的噪声帧不得建立链路
  test_reset();
  test_feed_serial("#PING;CK:00\n");
  TEST_ASSERT_FALSE(test_link_ok());
  TEST_ASSERT_TRUE(test_failsafe_now());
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
  // 档位表 4/6/9/12 km/h（GB 6675.2-2025 的 3–6 岁档上限 12），100% 油门按比例给 PWM
  TEST_ASSERT_EQUAL_INT(33, test_compute_motor_pwm(100, 0, 1, 0, false, false, false));
  TEST_ASSERT_EQUAL_INT(50, test_compute_motor_pwm(100, 0, 2, 0, false, false, false));
  TEST_ASSERT_EQUAL_INT(75, test_compute_motor_pwm(100, 0, 3, 0, false, false, false));
  TEST_ASSERT_EQUAL_INT(100, test_compute_motor_pwm(100, 0, 4, 0, false, false, false));
  TEST_ASSERT_EQUAL_INT(-25, test_compute_motor_pwm(100, 0, -1, 0, false, false, false));
  TEST_ASSERT_EQUAL_INT(0, test_compute_motor_pwm(100, 0, 5, 0, false, false, false));
}

// ---- 接近档位上限时按轮速裕量收油 ----
void test_motor_wheel_derating(void) {
  // 1 档上限 4km/h：3km/h 只剩 25% 裕量 → 33 * 0.5 = 16
  TEST_ASSERT_EQUAL_INT(16, test_compute_motor_pwm(100, 0, 1, 3, false, false, false));
  TEST_ASSERT_EQUAL_INT(0, test_compute_motor_pwm(100, 0, 1, 4, false, false, false));
  TEST_ASSERT_EQUAL_INT(0, test_compute_motor_pwm(100, 0, 1, 6, false, false, false));
}


// ============================================================
// #19.1 保护：迟滞 + 确认 + 锁存（电压在阈值附近抖动不能反复切动力）
// ============================================================
void test_voltage_flicker_latches_once(void) {
  test_protection_reset();
  // 20.9V / 21.1V 反复跳变：进入故障区后按恢复阈值 22.0V 判定，不会被抖回；
  // 连续 30ms 后锁存
  uint8_t f = 0;
  for (int k = 0; k < 12; k++) {
    f = test_protection_eval(1000 + (unsigned long)k * 10,
                             k % 2 == 0 ? 209 : 211, 100, 30, true);
  }
  TEST_ASSERT_BITS_HIGH(protection::LOW_VOLTAGE, f);
  // 之后即使电压完全正常也不自动恢复（锁存）
  TEST_ASSERT_BITS_HIGH(protection::LOW_VOLTAGE,
                        test_protection_eval(5000, 246, 100, 30, true));
  // 只能显式清除
  test_protection_reset();
  TEST_ASSERT_EQUAL_INT(0, eval_n(246, 100, 30, true, 4));
}

// ============================================================
// #19.2 轮速失效：油门踩着却连续 1 秒零脉冲 → 故障位 + 降到最低档
// ============================================================
void test_wheel_sensor_fault_drops_gear(void) {
  test_handle_command("GEAR", with_seq("3"));
  TEST_ASSERT_EQUAL_INT(3, test_get_gear());
  TEST_ASSERT_FALSE(test_wheel_fault_step(50, 0, true, 0));      // 开始计时
  TEST_ASSERT_FALSE(test_wheel_fault_step(50, 0, true, 500));    // 未满 1 秒
  TEST_ASSERT_TRUE(test_wheel_fault_step(50, 0, true, 1000));    // 满 1 秒 → 故障
  TEST_ASSERT_EQUAL_INT(1, test_get_gear());                     // 降到最低档
  // 故障期间拒绝换档（不再"ACK:OK 后被静默改回"）
  test_handle_command("GEAR", with_seq("3"));
  TEST_ASSERT_EQUAL_STRING("ERR:WHEEL_FAULT", test_last_ack());
  TEST_ASSERT_EQUAL_INT(1, test_get_gear());
  // 传感器恢复有脉冲 → 自动清故障，之后可以正常换档
  TEST_ASSERT_FALSE(test_wheel_fault_step(50, 5, true, 2000));
  test_handle_command("GEAR", with_seq("3"));
  TEST_ASSERT_EQUAL_INT(3, test_get_gear());

  // 有脉冲就重新计时，不会误报
  test_protection_reset();
  TEST_ASSERT_FALSE(test_wheel_fault_step(50, 5, true, 0));
  TEST_ASSERT_FALSE(test_wheel_fault_step(50, 5, true, 2000));
  // 油门没踩（<=20%）时零脉冲不算故障
  test_protection_reset();
  TEST_ASSERT_FALSE(test_wheel_fault_step(10, 0, true, 0));
  TEST_ASSERT_FALSE(test_wheel_fault_step(10, 0, true, 5000));
}

// #19 高危误报：动力**没有**被请求时（失效安全/急刹/刹车/等油门回零），
// 车本来就不动，孩子踩着油门 5 秒也不得判轮速失效、档位不得被改
void test_wheel_fault_requires_drive_requested(void) {
  test_handle_command("GEAR", with_seq("3"));
  for (unsigned long t = 0; t <= 5000; t += 100) {
    TEST_ASSERT_FALSE(test_wheel_fault_step(80, 0, false, t));
  }
  TEST_ASSERT_EQUAL_INT(3, test_get_gear());   // 档位没被动过
  // 对照：动力被请求时同样的输入 1 秒后必须报故障
  TEST_ASSERT_FALSE(test_wheel_fault_step(80, 0, true, 6000));
  TEST_ASSERT_TRUE(test_wheel_fault_step(80, 0, true, 7000));
}

// #27.2 轮速故障位必须真的进 STAT（而不是只测一份副本）
void test_wheel_fault_bit_reaches_stat(void) {
  uint8_t f = test_compute_faults(0, true, false);
  TEST_ASSERT_BITS_HIGH(protection::WHEEL_FAULT, f);
  char out[64];
  test_format_stat(out, sizeof(out), 0, 50, 1, 240, 30, 0, 0, f);
  // STAT 第 8 字段是故障位
  const char* last = strrchr(out, ',');
  TEST_ASSERT_NOT_NULL(last);
  TEST_ASSERT_EQUAL_INT(protection::WHEEL_FAULT, atoi(last + 1));

  // 上行丢帧位同样进 STAT
  uint8_t g = test_compute_faults(0, false, true);
  TEST_ASSERT_BITS_HIGH(protection::UPLINK_DROP, g);
  test_format_stat(out, sizeof(out), 0, 50, 1, 240, 30, 0, 0, g);
  TEST_ASSERT_EQUAL_INT(protection::UPLINK_DROP, atoi(strrchr(out, ',') + 1));
}

// #27.1 丢帧必须可见（计数 + 故障位），不能静默
void test_tx_drop_is_counted_and_reported(void) {
  TEST_ASSERT_EQUAL_UINT32(0, test_tx_drops());
  test_add_tx_drop();
  TEST_ASSERT_EQUAL_UINT32(1, test_tx_drops());
  uint8_t f = test_compute_faults(0, false, test_tx_drops() > 0);
  TEST_ASSERT_BITS_HIGH(protection::UPLINK_DROP, f);
}

// ============================================================
// #19.3 急刹三方活锁：按钮按着时远程解除无效；EBRK:OFF 不撤 BRAKE
// ============================================================
void test_ebrk_remote_release_blocked_by_button(void) {
  test_handle_command("EBRK", with_seq("ON"));
  TEST_ASSERT_TRUE(test_get_ebrk());
  test_set_ebrk_btn_held(true);                 // 本地自锁按钮还按着
  test_handle_command("EBRK", with_seq("OFF"));
  TEST_ASSERT_TRUE(test_get_ebrk());            // 拒绝解除
  TEST_ASSERT_EQUAL_STRING("ERR:EBRK_BTN_HELD", test_last_ack());
  test_set_ebrk_btn_held(false);                // 按钮松开
  test_handle_command("EBRK", with_seq("OFF"));
  TEST_ASSERT_FALSE(test_get_ebrk());           // 这时才允许解除
}

void test_ebrk_off_does_not_clear_brake(void) {
  test_handle_command("BRAKE", "ON");
  TEST_ASSERT_TRUE(test_get_brake());
  test_handle_command("EBRK", with_seq("ON"));
  test_handle_command("EBRK", with_seq("OFF"));
  TEST_ASSERT_FALSE(test_get_ebrk());
  TEST_ASSERT_TRUE(test_get_brake());           // BRAKE:ON 仍为真
}

// ============================================================
// #19.4 参数解析：整串严格比对，非法一律 INVALID_ARG 且状态不变
// ============================================================
void test_strict_argument_parsing(void) {
  test_handle_command("GEAR", with_seq("2"));
  TEST_ASSERT_EQUAL_INT(2, test_get_gear());
  test_handle_command("GEAR", with_seq("2abc"));
  TEST_ASSERT_EQUAL_STRING("ERR:INVALID_ARG", test_last_ack());
  TEST_ASSERT_EQUAL_INT(2, test_get_gear());
  test_handle_command("GEAR", with_seq(" 3"));
  TEST_ASSERT_EQUAL_STRING("ERR:INVALID_ARG", test_last_ack());
  TEST_ASSERT_EQUAL_INT(2, test_get_gear());
  test_handle_command("GEAR", with_seq("3.9"));
  TEST_ASSERT_EQUAL_STRING("ERR:INVALID_ARG", test_last_ack());
  TEST_ASSERT_EQUAL_INT(2, test_get_gear());

  // 安全类命令的非法参数绝不导向危险侧：BRAKE:OFFX 不能松开刹车
  test_handle_command("BRAKE", "ON");
  test_handle_command("BRAKE", "OFFX");
  TEST_ASSERT_EQUAL_STRING("ERR:INVALID_ARG", test_last_ack());
  TEST_ASSERT_TRUE(test_get_brake());           // 仍踩着

  test_handle_command("MUTE", "xyz");
  TEST_ASSERT_EQUAL_STRING("ERR:INVALID_ARG", test_last_ack());
  TEST_ASSERT_EQUAL_INT(0, test_get_mute());

  test_handle_command("HORN", "maybe");
  TEST_ASSERT_EQUAL_STRING("ERR:INVALID_ARG", test_last_ack());

  test_handle_command("STEER", "90x");
  TEST_ASSERT_EQUAL_STRING("ERR:INVALID_ARG", test_last_ack());
  TEST_ASSERT_EQUAL_INT(90, test_get_steer());

  // EBRK 非法参数：导向安全侧（仍然急刹），但必须回 INVALID_ARG（#19.4）
  test_handle_command("EBRK", with_seq("MAYBE"));
  TEST_ASSERT_EQUAL_STRING("ERR:INVALID_ARG", test_last_ack());
  TEST_ASSERT_TRUE(test_get_ebrk());
  test_handle_command("EBRK", with_seq("OFF"));

  // STRIP 严格解析："1abc" 必须被拒
  int mode = -1, bright = 0;
  unsigned long color = 0;
  TEST_ASSERT_FALSE(test_parse_strip("1abc", &mode, &color, &bright));
  TEST_ASSERT_FALSE(test_parse_strip("1,FF0000,10x", &mode, &color, &bright));
  TEST_ASSERT_FALSE(test_parse_strip("1,ZZ,10", &mode, &color, &bright));
  TEST_ASSERT_TRUE(test_parse_strip("1,FF0000,100", &mode, &color, &bright));
  TEST_ASSERT_EQUAL_INT(1, mode);
  TEST_ASSERT_EQUAL_HEX32(0xFF0000, color);
  TEST_ASSERT_EQUAL_INT(100, bright);
  test_handle_command("STRIP", "1abc");
  TEST_ASSERT_EQUAL_STRING("ERR:INVALID_ARG", test_last_ack());
}

// ============================================================
// #19.5 噪声帧不能刷新心跳（只有 PING/EBRK/GEAR/STATUS 算心跳）
// ============================================================
void test_noise_stream_does_not_refresh_heartbeat(void) {
  unsigned int seed = 12345u;
  for (unsigned long t = 0; t < 60000; t += 10) {      // 60 秒、6000 字节
    seed = seed * 1103515245u + 12345u;
    test_feed_byte((char)((seed >> 16) & 0xFF), t);
  }
  TEST_ASSERT_FALSE(test_link_ok());                   // 噪声从未建立链路
  TEST_ASSERT_TRUE(test_failsafe_now());               // 失效安全照常生效

  // 对照：一条合法 PING 立刻建立链路
  char frame[FRAME_MAX_LEN + 1];
  frame_encode("PING", "1", frame, sizeof(frame));
  test_feed_serial_at(frame, 61000);
  TEST_ASSERT_TRUE(test_link_ok());
}

// 非心跳类命令（即使 CRC 正确）不刷新心跳
void test_non_link_command_does_not_refresh_heartbeat(void) {
  char frame[FRAME_MAX_LEN + 1];
  frame_encode("LIGHT", "ON", frame, sizeof(frame));
  test_feed_serial_at(frame, 1000);
  TEST_ASSERT_FALSE(test_link_ok());
  TEST_ASSERT_TRUE(test_get_light());                  // 命令本身仍然执行
}

// ============================================================
// #19.6 帧同步：粘连重同步、半帧超时、128 字节边界
// ============================================================
void test_glued_frames_resync(void) {
  // 丢一个换行：两帧粘在一起
  char ping[FRAME_MAX_LEN + 1];
  size_t n = frame_encode("PING", "1", ping, sizeof(ping));
  TEST_ASSERT_GREATER_THAN(0, n);
  char glued[FRAME_MAX_LEN * 2];
  snprintf(glued, sizeof(glued), "#LIGHT:ON;CK:B7%s", ping);
  test_feed_serial_at(glued, 1000);
  TEST_ASSERT_TRUE(test_link_ok());                   // 第二帧被正确解析
  TEST_ASSERT_EQUAL_INT((int)n, test_last_frame_len());  // 只处理了 PING 那一帧
}

void test_partial_frame_times_out(void) {
  test_feed_serial_at("#LIGHT:ON;CK:", 0);            // 半帧
  TEST_ASSERT_EQUAL_INT(0, test_last_frame_len());
  test_feed_serial_at("B7", 500);                     // 500ms 后才补完 → 已超时丢弃
  TEST_ASSERT_EQUAL_INT(0, test_last_frame_len());    // 没有任何完整帧被处理
  test_feed_serial_at("\n", 600);
  TEST_ASSERT_EQUAL_INT(0, test_last_frame_len());
}

void test_128_byte_frame_accepted(void) {
  // 恰好 128 字节的合法帧：body = 128 - 1('#') - 7(';CK:XX\n') = 120
  // 命令名 24 + 参数 95 = 119（受 cmd_cap=32 / params_cap=96 约束，不能再长）
  char cmdname[25];
  memset(cmdname, 'A', sizeof(cmdname) - 1);
  cmdname[sizeof(cmdname) - 1] = '\0';
  char params[96];
  memset(params, 'B', sizeof(params) - 1);
  params[sizeof(params) - 1] = '\0';
  char frame[FRAME_MAX_LEN + 1];
  size_t n = frame_encode(cmdname, params, frame, sizeof(frame));
  TEST_ASSERT_EQUAL_INT(128, n);                      // 编码器不再拒绝 128 字节
  test_feed_serial_at(frame, 1000);
  TEST_ASSERT_EQUAL_INT(128, test_last_frame_len());  // 接收端也没有把它当超长丢掉
  TEST_ASSERT_EQUAL_STRING("ERR:UNKNOWN", test_last_ack());
}


// ============================================================
// #19.5 防重放：链路命令的序号必须严格递增，重放/倒退一律拒绝
// ============================================================
void test_replay_is_rejected(void) {
  // 递增序号被接受
  test_handle_command("GEAR", "2:10");
  TEST_ASSERT_EQUAL_STRING("OK", test_last_ack());
  TEST_ASSERT_EQUAL_INT(2, test_get_gear());
  // 重放同一序号 → REPLAY，状态不变
  test_handle_command("GEAR", "3:10");
  TEST_ASSERT_EQUAL_STRING("ERR:REPLAY", test_last_ack());
  TEST_ASSERT_EQUAL_INT(2, test_get_gear());
  // 序号倒退 → REPLAY
  test_handle_command("GEAR", "3:9");
  TEST_ASSERT_EQUAL_STRING("ERR:REPLAY", test_last_ack());
  TEST_ASSERT_EQUAL_INT(2, test_get_gear());
  // 递增 → 接受
  test_handle_command("GEAR", "3:11");
  TEST_ASSERT_EQUAL_STRING("OK", test_last_ack());
  TEST_ASSERT_EQUAL_INT(3, test_get_gear());
  // EBRK 重放同样被拒
  test_handle_command("EBRK", "ON:11");
  TEST_ASSERT_EQUAL_STRING("ERR:REPLAY", test_last_ack());
}

// PING 重放不得重新建立链路（否则录一条 PING 就能永久喂狗）
void test_replayed_ping_does_not_feed_watchdog(void) {
  char frame[FRAME_MAX_LEN + 1];
  frame_encode("PING", "5", frame, sizeof(frame));
  test_feed_serial(frame);
  TEST_ASSERT_TRUE(test_link_ok());
  // 同一个序号再来一次
  test_feed_serial(frame);
  TEST_ASSERT_EQUAL_STRING("ERR:REPLAY", test_last_ack());
  // 递增序号才被接受
  frame_encode("PING", "6", frame, sizeof(frame));
  test_feed_serial(frame);
  TEST_ASSERT_TRUE(test_link_ok());
}


// ============================================================
// #23.1 物理量 → 传感器 ADC → 固件标定 → 保护判定，整条链跑一遍
// （直接写故障位测不到 #12/#13 那类"公式写错"）
// ============================================================
void test_physical_to_reading_end_to_end(void) {
  hal_set_physical(24.0f, 0.0f, 25.0f);
  TEST_ASSERT_INT_WITHIN(2, 240, test_read_voltage_x10());   // 24.0V
  TEST_ASSERT_INT_WITHIN(2, 0, test_read_current_x10());     // 0.0A（零点已扣）
  TEST_ASSERT_INT_WITHIN(3, 25, test_read_temp());           // 25℃

  hal_set_physical(24.0f, 28.0f, 75.0f);
  TEST_ASSERT_INT_WITHIN(5, 280, test_read_current_x10());   // 28.0A
  TEST_ASSERT_INT_WITHIN(3, 75, test_read_temp());           // 75℃
}

void test_protection_from_hal_trips_on_physical_values(void) {
  // 75℃ 的物理量必须真的触发过温（用旧的错误公式会算成 13℃）
  test_protection_reset();
  hal_set_physical(24.0f, 0.0f, 75.0f);
  TEST_ASSERT_EQUAL_INT(0, test_protection_from_hal(1000));
  TEST_ASSERT_EQUAL_INT(0, test_protection_from_hal(1010));
  TEST_ASSERT_BITS_HIGH(protection::OVERTEMP, test_protection_from_hal(1030));

  // 28A 的物理量必须真的触发过流（旧公式会算成 26.1A）
  test_protection_reset();
  hal_set_physical(24.0f, 28.0f, 25.0f);
  TEST_ASSERT_EQUAL_INT(0, test_protection_from_hal(2000));   // 30ms 确认窗内不锁存
  TEST_ASSERT_BITS_HIGH(protection::OVERCURRENT, test_protection_from_hal(2030));

  // 20V 的物理量必须真的触发低压
  test_protection_reset();
  hal_set_physical(20.0f, 0.0f, 25.0f);
  TEST_ASSERT_EQUAL_INT(0, test_protection_from_hal(3000));
  TEST_ASSERT_BITS_HIGH(protection::LOW_VOLTAGE, test_protection_from_hal(3030));

  hal_set_physical(24.0f, 0.0f, 25.0f);   // 复位
  test_protection_reset();
}


// ============================================================
// #19 第三轮：序号 >1000 必须被接受（旧实现被 ±1000 卡死 → 17 分钟后必停）
// ============================================================
void test_seq_above_1000_is_accepted(void) {
  char frame[FRAME_MAX_LEN + 1];

  // 500 → 1001：跨过旧的 ±1000 上限，必须接受
  test_reset();
  frame_encode("PING", "500", frame, sizeof(frame));
  test_feed_serial(frame);
  frame_encode("PING", "1001", frame, sizeof(frame));
  test_feed_serial(frame);
  TEST_ASSERT_TRUE(test_link_ok());
  TEST_ASSERT_EQUAL_STRING("", test_last_ack());      // 没有 ERR:REPLAY

  // 65535 单独起一轮（相对 1001 是半个量程的跳变，按防重放规则本来就该拒）
  test_reset();
  frame_encode("PING", "65535", frame, sizeof(frame));
  test_feed_serial(frame);
  TEST_ASSERT_TRUE(test_link_ok());
  TEST_ASSERT_EQUAL_STRING("", test_last_ack());

  // 16 位回绕：65534 → 65535 → 1 → 2 全部接受
  test_reset();
  frame_encode("PING", "65534", frame, sizeof(frame));
  test_feed_serial(frame);
  frame_encode("PING", "65535", frame, sizeof(frame));
  test_feed_serial(frame);
  frame_encode("PING", "1", frame, sizeof(frame));
  test_feed_serial(frame);
  TEST_ASSERT_EQUAL_STRING("", test_last_ack());
  frame_encode("PING", "2", frame, sizeof(frame));
  test_feed_serial(frame);
  TEST_ASSERT_EQUAL_STRING("", test_last_ack());

  // GEAR 的序号同样不受 ±1000 限制
  test_reset();
  test_handle_command("GEAR", "3:50000");
  TEST_ASSERT_EQUAL_STRING("OK", test_last_ack());
  TEST_ASSERT_EQUAL_INT(3, test_get_gear());
}

// EBRK 缺序号/序号格式错/重放：一律急刹（安全方向）+ 回错误码
void test_ebrk_without_seq_still_brakes(void) {
  test_reset();
  test_handle_command("EBRK", "ON");                  // 无序号
  TEST_ASSERT_TRUE(test_get_ebrk());
  TEST_ASSERT_EQUAL_STRING("ERR:INVALID_ARG", test_last_ack());

  test_reset();
  test_handle_command("EBRK", "OFF");                 // 缺序号也不能解除
  TEST_ASSERT_TRUE(test_get_ebrk());
  TEST_ASSERT_EQUAL_STRING("ERR:INVALID_ARG", test_last_ack());

  test_reset();
  test_handle_command("GEAR", "2:10");                // 把序号推到 10
  test_handle_command("EBRK", "OFF:10");              // 重放序号 10
  TEST_ASSERT_EQUAL_STRING("ERR:REPLAY", test_last_ack());
  TEST_ASSERT_TRUE(test_get_ebrk());
}

// 通过校验的 EBRK 必须喂狗（link_refresh）
void test_ebrk_refreshes_heartbeat(void) {
  test_reset();
  test_age_link(100000);                              // 先让链路看起来断了
  TEST_ASSERT_TRUE(test_failsafe_now());
  test_handle_command("EBRK", "ON:50");
  TEST_ASSERT_EQUAL_STRING("OK", test_last_ack());
  TEST_ASSERT_FALSE(test_failsafe_now());
}

// 断链超过心跳超时后允许重新同步（大脑重启，序号从 1 重来）
void test_link_resync_after_timeout(void) {
  char frame[FRAME_MAX_LEN + 1];
  test_reset();
  frame_encode("PING", "500", frame, sizeof(frame));
  test_feed_serial(frame);
  TEST_ASSERT_TRUE(test_link_ok());

  // 链路没断：低序号被拒
  frame_encode("PING", "1", frame, sizeof(frame));
  test_feed_serial(frame);
  TEST_ASSERT_EQUAL_STRING("ERR:REPLAY", test_last_ack());

  // 模拟断了 5 秒（大脑重启）
  test_age_link(5000);
  TEST_ASSERT_TRUE(test_failsafe_now());
  test_feed_serial(frame);                            // PING:1
  TEST_ASSERT_FALSE(test_failsafe_now());             // 重新同步 → 链路恢复

  // 恢复之后严格递增重新生效
  test_feed_serial(frame);                            // 再重放 PING:1
  TEST_ASSERT_EQUAL_STRING("ERR:REPLAY", test_last_ack());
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
  RUN_TEST(test_ntc_temperature_conversion);
  RUN_TEST(test_overtemp_trips_at_75c);
  RUN_TEST(test_current_zero_point);
  RUN_TEST(test_overcurrent_trips_at_28a);
  RUN_TEST(test_sensor_out_of_range_flags);
  RUN_TEST(test_sensor_fault_cuts_power);
  RUN_TEST(test_failsafe_requires_link);
  RUN_TEST(test_motor_zero_before_first_frame);
  RUN_TEST(test_link_established_by_first_valid_frame);
  RUN_TEST(test_ebrk_release_waits_for_zero_throttle);
  RUN_TEST(test_failsafe_recovery_waits_for_zero_throttle);
  RUN_TEST(test_voltage_flicker_latches_once);
  RUN_TEST(test_wheel_fault_requires_drive_requested);
  RUN_TEST(test_wheel_fault_bit_reaches_stat);
  RUN_TEST(test_tx_drop_is_counted_and_reported);
  RUN_TEST(test_wheel_sensor_fault_drops_gear);
  RUN_TEST(test_ebrk_remote_release_blocked_by_button);
  RUN_TEST(test_ebrk_off_does_not_clear_brake);
  RUN_TEST(test_strict_argument_parsing);
  RUN_TEST(test_noise_stream_does_not_refresh_heartbeat);
  RUN_TEST(test_non_link_command_does_not_refresh_heartbeat);
  RUN_TEST(test_glued_frames_resync);
  RUN_TEST(test_partial_frame_times_out);
  RUN_TEST(test_128_byte_frame_accepted);
  RUN_TEST(test_physical_to_reading_end_to_end);
  RUN_TEST(test_protection_from_hal_trips_on_physical_values);
  RUN_TEST(test_seq_above_1000_is_accepted);
  RUN_TEST(test_ebrk_without_seq_still_brakes);
  RUN_TEST(test_ebrk_refreshes_heartbeat);
  RUN_TEST(test_link_resync_after_timeout);
  RUN_TEST(test_replay_is_rejected);
  RUN_TEST(test_replayed_ping_does_not_feed_watchdog);
  RUN_TEST(test_watchdog_enabled_by_init);
  RUN_TEST(test_loop_kicks_watchdog);
  RUN_TEST(test_gear_default_is_lowest);
  RUN_TEST(test_gear_change_requires_standstill);
  RUN_TEST(test_gear_survives_power_cycle);
  RUN_TEST(test_stat_format);
  RUN_TEST(test_seat_threshold);
  return UNITY_END();
}
