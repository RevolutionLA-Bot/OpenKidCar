// ============================================================
// 干杯一号 —— 小脑（Arduino Mega 2560）主程序
//
// 职责：
//   - 通过协议串口与大脑（树莓派）通信（docs/communication_protocol.md）
//   - 解析并执行大脑下发的命令
//   - 轮询按钮 / 踏板，边缘检测后上报大脑
//   - 定时上报车辆状态（油门 / 档位 / 电压 / 温度 / 电流）
//
// 平台无关：所有硬件访问都走 HAL（hal/hal.h）
//   native 环境 → hal_sim.cpp（桌面模拟）
//   mega2560 环境 → hal_mega.cpp（真实引脚）
// ============================================================

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "commands.h"
#include "frame.h"
#include "hal/calibration.h"
#include "hal/hal.h"
#include "hal/protection.h"

// ================= 全局状态 =================
static const int DEFAULT_GEAR = 1;   // 上电默认档：最低档（家长设的档位靠 EEPROM 掉电保持）
static int   g_gear = DEFAULT_GEAR; // 速度档位（-1=R / 1-4），setup() 里由 hal_gear_load() 覆盖
static bool  g_light = false;     // 前大灯
static int   g_mute = 0;          // 引擎音效静音 0/1
static int   g_steer = 90;        // 转向角度 0-180，90=直行
static int   g_strip_mode = 0;    // 灯带模式
static unsigned long g_strip_color = 0xFFFFFF;
static int   g_strip_brightness = 100;
static bool  g_brake = false;     // 制动状态
static bool  g_ebrk = false;      // 急刹状态
static bool  g_horn = false;      // 鸣笛状态

// 失联失效安全（P1-2）：超过该毫秒数未收到大脑任何命令 → 自动降速停车
static const unsigned long HEARTBEAT_TIMEOUT_MS = 3000;  // 3 秒
static unsigned long g_last_cmd_ms = 0;   // 上次收到命令的时间
// 链路是否建立过：收到第一帧有效帧才置真。
// 只靠"距上次命令超过 3 秒"推断时，上电后前 3 秒该判据恒为假——大脑根本没连上，油门也是活的。
static bool g_link_ok = false;

// 失效安全判定（纯函数）：链路从未建立 → 恒为真；否则按心跳超时判断。
static bool failsafe_active(bool link_ok, unsigned long now_ms,
                            unsigned long last_cmd_ms) {
  return !link_ok || (now_ms - last_cmd_ms > HEARTBEAT_TIMEOUT_MS);
}

// 档位对应的速度上限（km/h）
// 2026-11-01 起实施的 GB 6675.2-2025 按年龄分级限速，3–6 岁档为 12 km/h；
// 本车目标用户是 3–8 岁儿童，因此最高档对齐 12 km/h（见 docs/product_requirements.md）。
static const int GEAR_SPEED_MAX[] = {0, 4, 6, 9, 12};
static const int R_SPEED_MAX = 3;  // R 档倒车速度上限（km/h），慢速安全
// 100% 油门 + 最高档 = 100% PWM（分母取最高档速度，换档位表时必须同步改）
static const int PWM_FULL_SPEED_KPH = 12;
// 换档前置：车辆必须静止（轮速 ≤ 0.5 km/h）。行进中挂 R 会让电调先急刹再反转
static const int GEAR_CHANGE_MAX_SPEED_KPH = 0;   // 轮速读数是整数 km/h，0 即静止

static int gear_from_storage(int saved) {
  return (saved == -1 || (saved >= 1 && saved <= 4)) ? saved : DEFAULT_GEAR;
}
// 物理刹车踏板死区：A1 读数超过该百分比即视为踩下，优先切断动力
static const int BRAKE_PEDAL_DEADZONE_PCT = 5;
// 油门"回零"死区：解除急刹/失效安全恢复后，油门必须回到该百分比以内才重新给动力
static const int THROTTLE_ZERO_DEADZONE_PCT = 5;
// 等油门回零锁存：急刹/失效安全期间置位，油门回零才放行（防"家长一解除，孩子脚还踩着就窜出去"）
static bool g_await_zero_throttle = false;
// 本地自锁急刹按钮当前是否按着（用于拒绝远程解除）
static bool g_ebrk_btn_held = false;

// 坐姿检测：A2 压力传感器，超过阈值并稳定 300ms 才上报，避免颠簸误触发
static const int SEAT_ADC_THRESHOLD = 400;
static const unsigned long SEAT_DEBOUNCE_MS = 300;
static bool g_seat = false;
static unsigned long g_seat_changed_ms = 0;
static uint8_t g_faults = 0;   // 保护故障位图（低压/过流/过温/传感器/轮速）
static protection::ProtectionState g_prot;   // 确认/迟滞/锁存状态

// 轮速失效诊断：油门 >20% 且连续 1 秒零脉冲 → 轮速传感器失效（限速闭环会静默失效）
static const int WHEEL_FAULT_THROTTLE_PCT = 20;
static const unsigned long WHEEL_FAULT_MS = 1000;
static unsigned long g_tx_drops = 0;   // 上行丢帧累计（#27.1）
static unsigned long g_feed_now_ms = 0;   // 当前喂入字节的时间戳（单测可指定）

// 轮速失效看门狗（纯状态，drive_motor 与单测共用同一个判定函数）
struct WheelWatch {
  bool counting = false;
  unsigned long since_ms = 0;
  bool fault = false;
};
static WheelWatch g_wheel;

// 上行状态上报周期
static const unsigned long STAT_INTERVAL_MS = 100;  // 10Hz

// ================= 串口收发缓冲 =================
static char g_line[FRAME_MAX_LEN + 1];
static size_t g_line_len = 0;

// ================= 发送 =================
static void send_frame(const char* cmd, const char* params) {
  char buf[FRAME_MAX_LEN + 1];
  size_t n = frame_encode(cmd, params ? params : "", buf, sizeof(buf));
  if (n == 0) return;
  if (!hal_serial_write(buf)) g_tx_drops++;   // 丢帧必须可见（#27.1）
  hal_serial_flush();
}

static char g_last_ack[32] = "";   // 调试/测试：最近一条 ACK 的参数

static void send_ack_ok(void) {
  snprintf(g_last_ack, sizeof(g_last_ack), "OK");
  send_frame(cmd::ACK, "OK");
}

static void send_ack_err(const char* reason) {
  char buf[32];
  snprintf(buf, sizeof(buf), "ERR:%s", reason);
  snprintf(g_last_ack, sizeof(g_last_ack), "%s", buf);
  send_frame(cmd::ACK, buf);
}

// ================= 状态换算 =================
// 注意：AVR 的 int 只有 16 位，中间乘法一律用 long，防止整数溢出
// 模拟换算，接入真实传感器后需重新标定（见 docs/hardware_io_map.md）
static int adc_to_throttle_pct(void) {
  return cal::adc_pct(hal_analog_throttle());
}

static int adc_to_brake_pct(void) {
  return cal::adc_pct(hal_analog_brake());
}

static bool seat_state_from_adc(int adc) {
  return adc > SEAT_ADC_THRESHOLD;
}

static int estimate_speed(void) {
  // 真实轮速（有符号）：km/h，倒车取负
  int speed = hal_read_speed_kph();
  int dir = (g_gear == -1) ? -1 : 1;   // R 档反向
  return speed * dir;
}

static int adc_to_voltage_x10(void) {
  return cal::voltage_x10(hal_analog_voltage());
}

static int adc_to_temp(void) {
  return cal::temp_c(hal_analog_temp());
}

static int adc_to_current_x10(void) {
  return cal::current_x10(hal_analog_current());
}

// 传感器健康：任一路模拟量越界（短路/断线）都判故障。
// 越界读数不能按公式算成"某个温度/电流"继续用，必须置故障位并断动力。
static bool sensors_ok(void) {
  return !cal::volt_fault(hal_analog_voltage()) &&
         !cal::ntc_fault(hal_analog_temp()) &&
         !cal::current_fault(hal_analog_current());
}

// 严格整数解析：整串必须是十进制整数（"2abc" / " 3" / "3.9" / "" 一律非法）
static bool parse_int_strict(const char* s, int* out) {
  if (!s || !*s) return false;
  char c0 = s[0];
  if (!(c0 == '-' || c0 == '+' || (c0 >= '0' && c0 <= '9'))) return false;
  char* end = NULL;
  long v = strtol(s, &end, 10);
  if (end == s || *end != '\0') return false;
  if (v < -1000 || v > 1000) return false;
  *out = (int)v;
  return true;
}

// STRIP 参数严格解析：整串必须是 "模式" 或 "模式,颜色,亮度"，每段都不许带尾巴
static bool parse_strip_params(const char* p, int* mode, unsigned long* color,
                               int* brightness) {
  if (!p || !*p) return false;
  char buf[96];
  size_t n = strlen(p);
  if (n >= sizeof(buf)) return false;
  memcpy(buf, p, n + 1);
  char* save = NULL;
  char* f1 = strtok_r(buf, ",", &save);
  char* f2 = strtok_r(NULL, ",", &save);
  char* f3 = strtok_r(NULL, ",", &save);
  char* f4 = strtok_r(NULL, ",", &save);
  if (!f1 || f4) return false;                 // 段数只能是 1 或 3
  if (!parse_int_strict(f1, mode)) return false;
  if (f2) {
    if (!f3) return false;                     // 有颜色就必须有亮度
    char* end = NULL;
    unsigned long c = strtoul(f2, &end, 16);
    if (end == f2 || *end != '\0') return false;
    char c0 = f2[0];
    bool hex_ok = (c0 >= '0' && c0 <= '9') || (c0 >= 'a' && c0 <= 'f') ||
                  (c0 >= 'A' && c0 <= 'F');
    if (!hex_ok) return false;
    if (!parse_int_strict(f3, brightness)) return false;
    *color = c;
  }
  return true;
}

// 轮速失效判定（纯函数：drive_motor 与单测共用，避免"测试测的是副本"，#27.2）
//   drive_requested=false（失效安全/急刹/物理刹车/等油门回零/保护故障）时，
//   车本来就不动，零脉冲是正常的，不判故障；
//   传感器恢复有脉冲后自动清故障（不需要断电）。
static void wheel_fault_step(WheelWatch& w, int throttle_pct, int wheel_kph,
                             bool drive_requested, unsigned long now_ms) {
  if (wheel_kph > 0) {           // 有脉冲 = 传感器正常 → 自动恢复
    w.counting = false;
    w.fault = false;
    return;
  }
  if (drive_requested && throttle_pct > WHEEL_FAULT_THROTTLE_PCT && wheel_kph == 0) {
    if (!w.counting) {
      w.counting = true;
      w.since_ms = now_ms;
    } else if (now_ms - w.since_ms >= WHEEL_FAULT_MS) {
      w.fault = true;
    }
  } else {
    w.counting = false;
  }
}

// 故障位合成（纯函数）：保护锁存 + 轮速 + 上行丢帧
static uint8_t compute_faults(uint8_t prot_latched, bool wheel_fault, bool tx_drop) {
  uint8_t f = prot_latched;
  if (wheel_fault) f |= protection::WHEEL_FAULT;
  if (tx_drop) f |= protection::UPLINK_DROP;
  return f;
}

// 链路类命令的滚动序号（防重放，#19.5）：重放一条历史 PING 就能永久喂狗，
// 失效安全等于失效。序号放在命令参数里，帧格式与 CRC 向量不变。
static uint16_t g_last_seq = 0;
static bool g_seq_seen = false;

static void link_refresh(void) {
  g_last_cmd_ms = g_feed_now_ms;
  g_link_ok = true;
}

// 序号专用解析：0..65535 的十进制整数。
// **不能**用 parse_int_strict——它把值限制在 ±1000，会让 >1000 的序号全被判非法：
// 大脑 1Hz 发 PING，约 1000 秒后心跳全被拒 → 3 秒后失效安全触发 → 车必停（#19）。
static bool parse_seq_strict(const char* s, int* out) {
  if (!s || !*s) return false;
  if (!(s[0] >= '0' && s[0] <= '9')) return false;   // 拒绝 " 3" / "+3" / "-1"
  char* end = NULL;
  long v = strtol(s, &end, 10);
  if (end == s || *end != '\0') return false;
  if (v < 0 || v > 65535) return false;
  *out = (int)v;
  return true;
}

// 序号必须严格递增（允许 16 位回绕）；相等（重放）或倒退一律拒绝。
// 例外：链路已经断了超过心跳超时（失效安全状态）→ 允许重新同步——
// 大脑重启后序号从 1 重来，否则要等它追上旧序号才恢复（#19）。
static bool seq_accept(int seq) {
  if (seq < 0 || seq > 65535) return false;
  bool link_was_down =
      g_link_ok && (hal_millis() - g_last_cmd_ms > HEARTBEAT_TIMEOUT_MS);
  if (!g_seq_seen || link_was_down) {
    g_seq_seen = true;
    g_last_seq = (uint16_t)seq;
    return true;
  }
  uint16_t diff = (uint16_t)((uint16_t)seq - g_last_seq);
  if (diff == 0 || diff > 32768) return false;
  g_last_seq = (uint16_t)seq;
  return true;
}

// 取 "值:序号" 里的序号；没有序号段返回 false
static bool split_seq(const char* p, char* value, size_t cap, int* seq) {
  const char* colon = strrchr(p, ':');
  if (!colon) return false;
  size_t n = (size_t)(colon - p);
  if (n >= cap) return false;
  memcpy(value, p, n);
  value[n] = '\0';
  return parse_seq_strict(colon + 1, seq);
}

// ================= 上报状态 =================
// 纯格式化函数，便于单测字段顺序（协议 V0.5）：
// 速度,油门,档位,电压(0.1V),温度,电流(0.1A),刹车,故障位
static int format_stat(char* out, size_t n, int speed, int throttle, int gear,
                       int volt_x10, int temp, int current_x10, int brake,
                       uint8_t faults) {
  return snprintf(out, n, "%d,%d,%d,%d.%d,%d,%d.%d,%d,%d",
                  speed, throttle, gear,
                  volt_x10 / 10, volt_x10 % 10,
                  temp,
                  current_x10 / 10, current_x10 % 10,
                  brake, faults);
}

static void report_status(void) {
  char params[64];
  format_stat(params, sizeof(params), estimate_speed(), adc_to_throttle_pct(),
              g_gear, adc_to_voltage_x10(), adc_to_temp(),
              adc_to_current_x10(), adc_to_brake_pct(), g_faults);
  send_frame(cmd::STAT, params);
}

// 最高优先级急刹动作（EBRK:ON 与所有"EBRK 参数非法"分支共用）
static void engage_ebrake(void) {
  g_ebrk = true;
  g_brake = true;
  hal_set_motor(0);
  hal_set_brake_light(255);
}

// ================= 命令处理（下行）=================
static void handle_command(const char* c, const char* p) {
  if (strcmp(c, cmd::PING) == 0) {
    int seq = 0;
    if (!parse_seq_strict(p, &seq) || !seq_accept(seq)) {
      send_ack_err("REPLAY");         // 重放/倒退：不喂狗、不回 PONG
      return;
    }
    link_refresh();
    send_frame(cmd::PONG, "");
    return;
  }
  if (strcmp(c, cmd::GEAR) == 0) {
    char val[16];
    int seq = 0, v = 0;
    if (!split_seq(p, val, sizeof(val), &seq) || !parse_int_strict(val, &v) ||
        !(v == -1 || (v >= 1 && v <= 4))) {
      send_ack_err("INVALID_ARG");   // -1=R倒车, 1-4前进，格式 "档位:序号"
      return;
    }
    if (!seq_accept(seq)) {
      send_ack_err("REPLAY");
      return;
    }
    // 换档必须车辆静止（家长端与服务端也有同样的前置，这里是最后一道）
    if (hal_read_speed_kph() > GEAR_CHANGE_MAX_SPEED_KPH) {
      send_ack_err("MOVING");
      return;
    }
    if (g_wheel.fault) {
      // 轮速故障期间档位被强制压在最低档：拒绝换档并回错误，
      // 否则家长会拿到 ACK:OK 却在下一拍被静默改回（#19）
      send_ack_err("WHEEL_FAULT");
      return;
    }
    g_gear = v;
    hal_gear_save(v);            // 掉电保持
    link_refresh();
    send_ack_ok();
    return;
  }
  if (strcmp(c, cmd::LIGHT) == 0) {
    if (strcmp(p, "ON") == 0) g_light = true;
    else if (strcmp(p, "OFF") == 0) g_light = false;
    else { send_ack_err("INVALID_ARG"); return; }
    hal_set_headlight(g_light);
    send_ack_ok();
    return;
  }
  if (strcmp(c, cmd::STRIP) == 0) {
    // 参数格式：模式[,颜色RRGGBB,亮度(0-255)]，如 1,FF0000,100
    // 严格解析：整串必须由 1 或 3 段组成，每段都不能带尾巴（"1abc" 必须被拒，#19.4）
    int mode = -1, brightness = 100;
    unsigned long color = 0xFFFFFF;
    if (parse_strip_params(p, &mode, &color, &brightness) && mode >= 0 &&
        brightness >= 0 && brightness <= 255) {
      g_strip_mode = mode;
      g_strip_color = color;
      g_strip_brightness = brightness;
      hal_set_strip(mode, (uint32_t)color, (uint8_t)brightness);
      send_ack_ok();
    } else {
      send_ack_err("INVALID_ARG");
    }
    return;
  }
  if (strcmp(c, cmd::TURN) == 0) {
    if (strcmp(p, "L") == 0) hal_set_turn('L');
    else if (strcmp(p, "R") == 0) hal_set_turn('R');
    else if (strcmp(p, "OFF") == 0) hal_set_turn(' ');
    else { send_ack_err("INVALID_ARG"); return; }
    send_ack_ok();
    return;
  }
  if (strcmp(c, cmd::STEER) == 0) {
    // 转向角度 0-180（90=直行）
    int a = 0;
    if (!parse_int_strict(p, &a) || a < 0 || a > 180) { send_ack_err("INVALID_ARG"); return; }
    g_steer = a;
    hal_set_steer(a);
    send_ack_ok();
    return;
  }
  if (strcmp(c, cmd::MUTE) == 0) {
    // 严格全串比对：任何非 ON/OFF 的串一律非法（旧实现把"非 ON"都当成 OFF 并回 OK）
    if (strcmp(p, "ON") == 0) g_mute = 1;
    else if (strcmp(p, "OFF") == 0) g_mute = 0;
    else { send_ack_err("INVALID_ARG"); return; }
    send_ack_ok();
    return;
  }
  if (strcmp(c, cmd::HORN) == 0) {
    if (strcmp(p, "ON") == 0) g_horn = true;
    else if (strcmp(p, "OFF") == 0) g_horn = false;
    else { send_ack_err("INVALID_ARG"); return; }
    // 鸣笛音效由大脑播放；此处通知大脑当前喇叭状态
    send_ack_ok();
    return;
  }
  if (strcmp(c, cmd::BRAKE) == 0) {
    // 安全类命令：非法参数**绝不能导向"松开刹车"**（旧实现把任何非 ON 当成 OFF 并回 OK）。
    // 非法时保持现状并回 INVALID_ARG：刹车已经踩着就继续踩着。
    if (strcmp(p, "ON") == 0) {
      g_brake = true;
      hal_set_brake_light(255);
      send_ack_ok();
    } else if (strcmp(p, "OFF") == 0) {
      g_brake = false;
      if (!g_ebrk) hal_set_brake_light(0);
      send_ack_ok();
    } else {
      send_ack_err("INVALID_ARG");
    }
    return;
  }
  if (strcmp(c, cmd::EBRK) == 0) {
    char val[16];
    int seq = 0;
    // 安全方向：EBRK 这条命令**无论参数/序号是否合法，都要急刹**（除非是合法的 OFF）。
    // 缺序号、序号格式错、重放 —— 一律急刹 + 回错误码，不能直接 return（#19）。
    if (!split_seq(p, val, sizeof(val), &seq)) {
      engage_ebrake();
      send_ack_err("INVALID_ARG");   // 格式 "ON|OFF:序号"
      return;
    }
    if (!seq_accept(seq)) {
      engage_ebrake();
      send_ack_err("REPLAY");
      return;
    }
    link_refresh();                  // 通过校验的 EBRK 也是链路类命令，要喂狗（与 §6.4 一致）
    if (strcmp(val, "OFF") == 0) {
      // 本地自锁按钮还按着时拒绝远程解除：否则远程解除会被按钮立刻推翻
      if (g_ebrk_btn_held) {
        send_ack_err("EBRK_BTN_HELD");
        return;
      }
      // 解除急刹：动力先归零，等油门回零才重新给动力（防突然窜出）
      // **不清 g_brake**：否则会误撤在先的 BRAKE:ON（#19.3）
      g_ebrk = false;
      hal_set_motor(0);
      if (!g_brake) hal_set_brake_light(0);
      send_ack_ok();
    } else if (strcmp(val, "ON") == 0) {
      engage_ebrake();
      send_ack_ok();
    } else {
      // 非法参数：**导向安全侧**（仍然急刹），但必须回 INVALID_ARG（#19.4）
      engage_ebrake();
      send_ack_err("INVALID_ARG");
    }
    return;
  }
  if (strcmp(c, cmd::STATUS) == 0) {
    int seq = 0;
    if (!parse_seq_strict(p, &seq) || !seq_accept(seq)) {
      send_ack_err("REPLAY");
      return;
    }
    link_refresh();
    report_status();
    return;
  }
  send_ack_err("UNKNOWN");
}

// ================= 坐姿检测 =================
static void poll_seat(void) {
  bool raw = seat_state_from_adc(hal_analog_seat());
  if (raw != g_seat && hal_millis() - g_seat_changed_ms >= SEAT_DEBOUNCE_MS) {
    g_seat = raw;
    g_seat_changed_ms = hal_millis();
    send_frame(cmd::SEAT, g_seat ? "ON" : "OFF");
  }
}

// ================= 按钮边缘检测 =================
struct Button {
  const char* name;      // BTN 命令按钮名
  bool (*read)(void);    // HAL 读取
  bool last;             // 上一次状态
  unsigned long last_change;  // 消抖时间戳
};

#define DEBOUNCE_MS 30

static bool poll_button(Button* b) {
  bool cur = b->read();
  unsigned long now = hal_millis();
  if (cur != b->last && now - b->last_change >= DEBOUNCE_MS) {
    b->last = cur;
    b->last_change = now;
    char params[32];
    snprintf(params, sizeof(params), "%s,%s", b->name, cur ? "PRESS" : "RELEASE");
    send_frame(cmd::BTN, params);
    return true;
  }
  return false;
}

// ================= 油门动力输出（含物理刹车 + 档位限速闭环）=================
// 纯函数：输入踏板/档位/轮速/安全状态，输出 -100..100 的电机 PWM。
// 物理刹车、急刹、缓刹、失效安全优先级最高；其余按档位和轮速限速。
// 纯函数便于在 native 单元测试里覆盖各种边界，不依赖真实 ADC。
static int compute_motor_pwm(int throttle_pct, int brake_pct, int gear,
                             int wheel_kph, bool brake_cmd, bool ebrk,
                             bool failsafe) {
  if (failsafe || ebrk || brake_cmd || brake_pct > BRAKE_PEDAL_DEADZONE_PCT) {
    return 0;
  }
  if (gear < -1 || gear == 0 || gear > 4) return 0;
  int limit = (gear == -1) ? R_SPEED_MAX : GEAR_SPEED_MAX[gear];
  if (limit <= 0) return 0;

  // 档位基础限速（软件上限，油门 % × 档位上限比例）
  int capped = throttle_pct * limit / PWM_FULL_SPEED_KPH;
  if (capped > 100) capped = 100;

  // 轮速闭环：用真实速度做二次限速（安全功能，防下坡/坡顶超速）
  if (wheel_kph > 0) {
    float margin = (float)(limit - wheel_kph) / (float)limit;
    if (margin <= 0.0f) {
      // 超速（如长下坡）：切断动力，由摩擦/机械刹车自然降速
      capped = 0;
    } else if (margin < 0.5f) {
      // 接近上限：按剩余裕量线性收油门
      capped = (int)(capped * (margin * 2.0f));
      if (capped < 0) capped = 0;
    }
  }

  // R 档倒车：负值（双向电调反向）
  if (gear == -1) capped = -capped;
  return capped;
}

// 等油门回零锁存的状态机（纯函数）：
//   急刹/失效安全期间恒为真；恢复后必须等油门回到死区内才放行。
static bool update_await_zero(bool latch, bool ebrk, bool failsafe,
                              int throttle_pct) {
  if (ebrk || failsafe) return true;
  if (latch && throttle_pct <= THROTTLE_ZERO_DEADZONE_PCT) return false;
  return latch;
}

// 保护故障 + 安全状态 → 电机输出（纯函数，便于单测"故障必断动力"）
static int drive_pwm(uint8_t faults, int throttle_pct, int brake_pct, int gear,
                     int wheel_kph, bool brake_cmd, bool ebrk, bool failsafe,
                     bool await_zero) {
  if (faults) return 0;
  if (await_zero && throttle_pct > THROTTLE_ZERO_DEADZONE_PCT) return 0;
  return compute_motor_pwm(throttle_pct, brake_pct, gear, wheel_kph,
                           brake_cmd, ebrk, failsafe);
}

static void drive_motor(void) {
  int throttle = adc_to_throttle_pct();
  int brake = adc_to_brake_pct();
  bool failsafe = failsafe_active(g_link_ok, hal_millis(), g_last_cmd_ms);

  int wheel = hal_read_speed_kph();
  uint8_t prot = protection::evaluate(g_prot, hal_millis(), adc_to_voltage_x10(),
                                      adc_to_current_x10(), adc_to_temp(),
                                      sensors_ok());
  // 轮速失效诊断：只有"动力确实被请求"时才判——失效安全/急刹/物理刹车/等油门回零
  // 这四种状态下轮速本来就该是 0，孩子踩着油门不算传感器坏（#19 的高危误报）
  bool drive_requested = !(failsafe || g_ebrk || g_brake ||
                           brake > BRAKE_PEDAL_DEADZONE_PCT ||
                           g_await_zero_throttle ||
                           (prot & protection::POWER_CUT_MASK));
  wheel_fault_step(g_wheel, throttle, wheel, drive_requested, hal_millis());
  if (g_wheel.fault) g_gear = DEFAULT_GEAR;   // 闭环失效 → 降到最低档（不写 EEPROM）

  g_faults = compute_faults(prot, g_wheel.fault, g_tx_drops > 0);
  g_await_zero_throttle = update_await_zero(g_await_zero_throttle, g_ebrk,
                                            failsafe, throttle);
  // 只有 POWER_CUT_MASK 里的故障直接断动力；轮速故障靠降档缓解
  int pwm = drive_pwm((uint8_t)(g_faults & protection::POWER_CUT_MASK),
                      throttle, brake, g_gear, wheel, g_brake, g_ebrk, failsafe,
                      g_await_zero_throttle);
  hal_set_motor(pwm);

  // 刹车灯：物理踏板深度优先映射亮度；缓刹/急刹保持最亮
  int light = 0;
  if (g_ebrk || g_brake) light = 255;
  else if (brake > BRAKE_PEDAL_DEADZONE_PCT) light = brake * 255 / 100;
  hal_set_brake_light((uint8_t)light);
}

// ================= 串口帧接收（状态机，可被单测直接喂字节）=================
static const unsigned long FRAME_TIMEOUT_MS = 200;   // 半帧超时：丢弃并重同步
static unsigned long g_line_start_ms = 0;
static int g_last_frame_len = 0;                     // 调试/测试：最近一帧完整行的长度

static void on_frame_line(void) {
  char cmd_buf[32], params_buf[96];
  g_last_frame_len = (int)g_line_len;
  if (frame_decode(g_line, cmd_buf, sizeof(cmd_buf), params_buf, sizeof(params_buf))) {
    // 心跳只在链路类命令**通过序号校验**后刷新（handle_command 里调 link_refresh()）：
    // ① 非链路命令不喂狗（CRC8 只有 1/256 碰撞率，噪声线不能让失效安全永不触发）；
    // ② 重放的链路命令也不喂狗（#19.5）。
    handle_command(cmd_buf, params_buf);
  }
  g_line_len = 0;
}

static void feed_serial_byte_at(char c, unsigned long now_ms) {
  g_feed_now_ms = now_ms;
  if (g_line_len == 0) {
    if (c != '#') return;                        // 帧同步：等帧头
    g_line_start_ms = now_ms;
  } else if (c == '#') {
    // 缓冲里又出现帧头：上一帧丢了换行（两帧粘连）→ 立即从这一帧重新开始
    g_line_len = 0;
    g_line_start_ms = now_ms;
  }
  if (g_line_len >= FRAME_MAX_LEN) {             // 超长：丢弃并重同步（128 字节的合法帧要能装下）
    g_line_len = 0;
    return;
  }
  g_line[g_line_len++] = c;
  if (c == '\n') {
    g_line[g_line_len] = '\0';
    on_frame_line();
  } else if (now_ms - g_line_start_ms > FRAME_TIMEOUT_MS) {
    g_line_len = 0;                              // 半帧超时：丢弃
  }
}

static void feed_serial_byte(char c) { feed_serial_byte_at(c, hal_millis()); }

// ================= 入口 =================
// mega2560：Arduino 框架提供 main()，调用 setup/loop（需 C 链接）
// native  ：本文件提供 main()，自己调用 setup/loop
#ifdef ARDUINO
extern "C" {
#endif

void setup() {
  hal_init();
  hal_serial_begin(115200);
  // 档位掉电保持：读 EEPROM；全新固件/数据损坏回落最低档
  g_gear = gear_from_storage(hal_gear_load());
  // 上电就绪通知大脑
  hal_delay(100);  // 等待串口稳定
  send_frame(cmd::READY, "V0.6");
}

void loop() {
  static unsigned long last_stat = 0;

  // ---- 喂硬件看门狗（250ms 内必须走到这里，否则 MCU 复位）----
  hal_watchdog_reset();

  // ---- 接收串口帧 ----
  while (hal_serial_available()) {
    feed_serial_byte(hal_serial_read());
  }

  // ---- 轮询按钮 ----
  static Button buttons[] = {
    {cmd::LIGHT_BTN, hal_btn_light, false, 0},
    {cmd::MUTE_BTN,  hal_btn_mute,  false, 0},
    {cmd::STRIP_BTN, hal_btn_strip, false, 0},
    {cmd::HORN_BTN,  hal_btn_horn,  false, 0},
    {cmd::EBRK_BTN,  hal_btn_ebrk,  false, 0},
    {cmd::TALK_BTN,  hal_btn_talk,  false, 0},
  };
  for (size_t i = 0; i < sizeof(buttons) / sizeof(buttons[0]); i++) {
    poll_button(&buttons[i]);
  }

  // ---- 坐姿检测 ----
  poll_seat();

  // ---- 急刹检测（本地兜底，不依赖大脑）----
  g_ebrk_btn_held = buttons[4].last;   // 远程解除在按钮按着时无效（#19.3）
  if (buttons[4].last && !g_ebrk) {
    g_ebrk = true;
    hal_set_motor(0);
    hal_set_brake_light(255);
    send_frame(cmd::EBRK, "ON");  // 通知大脑
  }

  // ---- 动力输出 ----
  drive_motor();

  // ---- 定时上报状态 ----
  unsigned long now = hal_millis();
  if (now - last_stat >= STAT_INTERVAL_MS) {
    last_stat = now;
    report_status();
  }
}

#ifdef ARDUINO
}  // extern "C"
#elif defined(UNIT_TEST)
// ============ 单元测试钩子：暴露内部状态与命令处理 ============
// pio test 时编译进测试程序，让 Unity 测试能验证固件逻辑
extern "C" {
void test_handle_command(const char* c, const char* p) { handle_command(c, p); }
int test_get_gear(void) { return g_gear; }
bool test_get_light(void) { return g_light; }
int test_get_mute(void) { return g_mute; }
int test_get_strip_mode(void) { return g_strip_mode; }
uint32_t test_get_strip_color(void) { return (uint32_t)g_strip_color; }
int test_get_strip_brightness(void) { return g_strip_brightness; }
int test_get_steer(void) { return g_steer; }
bool test_get_brake(void) { return g_brake; }
bool test_get_ebrk(void) { return g_ebrk; }
void test_set_ebrk(bool v) { g_ebrk = v; }
int test_compute_motor_pwm(int throttle, int brake, int gear, int wheel,
                           bool brake_cmd, bool ebrk, bool failsafe) {
  return compute_motor_pwm(throttle, brake, gear, wheel, brake_cmd, ebrk, failsafe);
}
bool test_seat_from_adc(int adc) { return seat_state_from_adc(adc); }
int test_format_stat(char* out, size_t n, int speed, int throttle, int gear,
                     int volt_x10, int temp, int current_x10, int brake,
                     uint8_t faults) {
  return format_stat(out, n, speed, throttle, gear, volt_x10, temp,
                     current_x10, brake, faults);
}
uint8_t test_protection_eval(unsigned long now_ms, int v, int i, int t, bool sensor_ok) {
  return protection::evaluate(g_prot, now_ms, v, i, t, sensor_ok);
}
void test_protection_reset(void) { g_prot.clear(); g_wheel = WheelWatch();
  g_tx_drops = 0; }
bool test_wheel_fault_step(int throttle_pct, int wheel_kph, bool drive_requested,
                           unsigned long now_ms) {
  wheel_fault_step(g_wheel, throttle_pct, wheel_kph, drive_requested, now_ms);
  if (g_wheel.fault) g_gear = DEFAULT_GEAR;
  return g_wheel.fault;
}
uint8_t test_compute_faults(uint8_t prot, bool wheel_fault, bool tx_drop) {
  return compute_faults(prot, wheel_fault, tx_drop);
}
void test_add_tx_drop(void) { g_tx_drops++; }
unsigned long test_tx_drops(void) { return g_tx_drops; }
bool test_parse_strip(const char* p, int* mode, unsigned long* color, int* bright) {
  return parse_strip_params(p, mode, color, bright);
}
void test_set_ebrk_btn_held(bool v) { g_ebrk_btn_held = v; }
void test_feed_serial_at(const char* s, unsigned long now_ms) {
  for (const char* q = s; *q; ++q) feed_serial_byte_at(*q, now_ms);
}
int test_last_frame_len(void) { return g_last_frame_len; }
const char* test_last_ack(void) { return g_last_ack; }
void test_feed_byte(char c, unsigned long now_ms) { feed_serial_byte_at(c, now_ms); }
int test_drive_pwm(uint8_t faults, int throttle, int brake, int gear, int wheel,
                   bool brake_cmd, bool ebrk, bool failsafe, bool await_zero) {
  return drive_pwm(faults, throttle, brake, gear, wheel, brake_cmd, ebrk,
                   failsafe, await_zero);
}
bool test_update_await_zero(bool latch, bool ebrk, bool failsafe, int throttle) {
  return update_await_zero(latch, ebrk, failsafe, throttle);
}
void test_feed_serial(const char* s) {
  for (const char* p = s; *p; ++p) feed_serial_byte(*p);
}
bool test_link_ok(void) { return g_link_ok; }
bool test_failsafe_active(bool link_ok, unsigned long now_ms,
                          unsigned long last_cmd_ms) {
  return failsafe_active(link_ok, now_ms, last_cmd_ms);
}
bool test_failsafe_now(void) {
  return failsafe_active(g_link_ok, hal_millis(), g_last_cmd_ms);
}
void test_seq_reset(void) { g_seq_seen = false; g_last_seq = 0; }
void test_age_link(unsigned long ms) { g_last_cmd_ms = hal_millis() - ms; }
// 整条链：HAL 模拟量 → 标定 → 保护判定（#23.1）
int test_read_voltage_x10(void) { return adc_to_voltage_x10(); }
int test_read_current_x10(void) { return adc_to_current_x10(); }
int test_read_temp(void) { return adc_to_temp(); }
uint8_t test_protection_from_hal(unsigned long now_ms) {
  return protection::evaluate(g_prot, now_ms, adc_to_voltage_x10(),
                              adc_to_current_x10(), adc_to_temp(), sensors_ok());
}
void test_reset(void) { g_gear = DEFAULT_GEAR; g_light = false; g_mute = 0;
  g_steer = 90; g_strip_mode = 0; g_brake = false; g_ebrk = false; g_horn = false;
  g_link_ok = false; g_last_cmd_ms = 0; g_line_len = 0; g_line_start_ms = 0;
  g_last_frame_len = 0; g_await_zero_throttle = false; g_ebrk_btn_held = false;
  g_feed_now_ms = hal_millis();   // 直接调 handle_command 的测试：喂入时钟对齐当前时间
  g_last_ack[0] = '\0'; test_seq_reset(); test_protection_reset(); }
void test_boot(void) { g_gear = gear_from_storage(hal_gear_load()); }
void test_loop_once(void) { loop(); }
}
#elif !defined(UNIT_TEST)
// native 正常构建：提供 main()（pio run -e native）
// pio test 时定义 UNIT_TEST，不提供 main（由 Unity 测试框架提供）
#include <chrono>
#include <thread>

int main() {
  setup();
  for (;;) {
    loop();
    std::this_thread::sleep_for(std::chrono::milliseconds(1));
  }
  return 0;
}
#endif
