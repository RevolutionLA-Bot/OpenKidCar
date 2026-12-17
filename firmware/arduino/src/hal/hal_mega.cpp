// ============================================================
// HAL 真实引脚实现（Arduino Mega 2560）
//
// 引脚分配严格对应 docs/hardware_io_map.md
// 只有此文件依赖 Arduino API；逻辑层（main.cpp / protocol）不依赖
//
// 动力/转向用 Servo 库输出标准脉宽：
//   - D9  电调（ESC）：50Hz，1000-2000us，1500=停
//   - D10 转向舵机：50Hz，0-180° 标准舵机角度
// 轮速用硬件外中断统计脉冲（Hall / 编码器），见 hal_read_speed_kph
// ============================================================

#include "hal.h"
#include "wheel_speed.h"

#include <Adafruit_NeoPixel.h>
#include <Arduino.h>
#include <EEPROM.h>
#include <Servo.h>
#include <avr/wdt.h>
#include <string.h>

// ---- 引脚定义（与 docs/hardware_io_map.md 保持一致）----
static const int PIN_BTN_LIGHT = 24;
static const int PIN_BTN_MUTE  = 23;
static const int PIN_BTN_STRIP = 25;
static const int PIN_BTN_HORN  = 26;
static const int PIN_BTN_EBRK  = 22;
static const int PIN_BTN_TALK  = 27;

static const int PIN_ANA_THROTTLE = A0;
static const int PIN_ANA_BRAKE    = A1;
static const int PIN_ANA_SEAT     = A2;
static const int PIN_ANA_VOLTAGE  = A3;
static const int PIN_ANA_TEMP     = A4;
static const int PIN_ANA_CURRENT  = A5;

static const int PIN_MOTOR    = 9;
static const int PIN_STEER    = 10;
static const int PIN_HEADLIGHT = 2;
static const int PIN_BRAKE_LIGHT = 3;
static const int PIN_TURN_L   = 4;
static const int PIN_TURN_R   = 5;
static const int PIN_STRIP = 11;      // RGB 灯带（WS2812B）
static const int STRIP_LEDS = 60;     // 1 米 60 灯/米
static const int PIN_WHEELSPEED = 21;   // 轮速传感器（Hall/编码器），外部中断 INT2

// ---- 电机电调 + 转向舵机 ----
static Servo g_esc;      // D9 电调（双向，标准 1000-2000us 脉宽）
static Servo g_steer;    // D10 转向舵机（标准 0-180°）
static Adafruit_NeoPixel g_strip(STRIP_LEDS, PIN_STRIP, NEO_GRB + NEO_KHZ800);

// ESC 脉宽范围（双向电调）：1000=全倒 1500=停 2000=全进
static const int ESC_NEUTRAL_US = 1500;
static const int ESC_RANGE_US   = 500;   // 每方向 ±500us

// ---- 轮速脉冲统计（外部中断）----
static volatile unsigned long g_wheeltick = 0;   // 霍尔脉冲计数

void wheel_pulse_isr(void) { g_wheeltick++; }

void hal_init(void) {
  pinMode(PIN_BTN_LIGHT, INPUT_PULLUP);
  pinMode(PIN_BTN_MUTE,  INPUT_PULLUP);
  pinMode(PIN_BTN_STRIP, INPUT_PULLUP);
  pinMode(PIN_BTN_HORN,  INPUT_PULLUP);
  pinMode(PIN_BTN_EBRK,  INPUT_PULLUP);
  pinMode(PIN_BTN_TALK,  INPUT_PULLUP);

  pinMode(PIN_MOTOR, OUTPUT);
  pinMode(PIN_STEER, OUTPUT);
  pinMode(PIN_HEADLIGHT, OUTPUT);
  pinMode(PIN_BRAKE_LIGHT, OUTPUT);
  pinMode(PIN_TURN_L, OUTPUT);
  pinMode(PIN_TURN_R, OUTPUT);

  pinMode(PIN_WHEELSPEED, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_WHEELSPEED), wheel_pulse_isr, FALLING);

  // 上电先进入安全状态：灯全灭、刹车灯灭、电机中位、舵机回正
  digitalWrite(PIN_HEADLIGHT, LOW);
  digitalWrite(PIN_BRAKE_LIGHT, LOW);
  digitalWrite(PIN_TURN_L, LOW);
  digitalWrite(PIN_TURN_R, LOW);

  // 舵机 + 电调引脚共用 Timer（Mega 可用，多定时器）
  g_steer.attach(PIN_STEER, 1000, 2000);
  g_esc.attach(PIN_MOTOR, 1000, 2000);
  g_steer.write(90);
  g_esc.writeMicroseconds(ESC_NEUTRAL_US);

  // 灯带上电先清零，避免复位后残留旧颜色
  g_strip.begin();
  g_strip.clear();
  g_strip.show();

  // 硬件看门狗：主循环卡死/跑飞超过 250ms 就复位 MCU（软件心跳超时管不到这一层）
  hal_watchdog_enable();
}

// ---- 硬件看门狗 ----
static bool g_wdt_enabled = false;
static unsigned long g_wdt_resets = 0;

void hal_watchdog_enable(void) {
  wdt_enable(WDTO_250MS);
  g_wdt_enabled = true;
}

void hal_watchdog_reset(void) {
  wdt_reset();
  g_wdt_resets++;
}

bool hal_watchdog_enabled(void) { return g_wdt_enabled; }
unsigned long hal_watchdog_resets(void) { return g_wdt_resets; }

unsigned long hal_millis(void) { return millis(); }
void hal_delay(unsigned long ms) { delay(ms); }

void hal_serial_begin(unsigned long baud) { Serial1.begin(baud); }
bool hal_serial_available(void) { return Serial1.available() > 0; }
char hal_serial_read(void) { return (char)Serial1.read(); }
// ---- 串口：写入走 UART 环形缓冲，由中断异步发送，绝不阻塞动力环 ----
// EBRK 重发期间如果每帧都 flush() 等 TX 完成，会把 3 秒心跳窗口和动力环拖住。
bool hal_serial_write(const char* s) {
  int n = (int)strlen(s);
  // 缓冲放不下就丢这一帧（不等待，否则会拖住动力环并触发 250ms 看门狗）。
  // **返回 false**，由调用方计入丢帧并上报，绝不静默丢弃（#27.1）
  if (Serial1.availableForWrite() < n) return false;
  Serial1.print(s);
  return true;
}

void hal_serial_flush(void) {
  // 故意留空：Mega 上等待 TX 完成会阻塞主循环（看门狗 250ms 内可能复位）
}

// 按钮接 GND，INPUT_PULLUP，按下为 LOW，取反为逻辑 true
static bool btn_active(int pin) { return digitalRead(pin) == LOW; }

bool hal_btn_light(void) { return btn_active(PIN_BTN_LIGHT); }
bool hal_btn_mute(void)  { return btn_active(PIN_BTN_MUTE); }
bool hal_btn_strip(void) { return btn_active(PIN_BTN_STRIP); }
bool hal_btn_horn(void)  { return btn_active(PIN_BTN_HORN); }
bool hal_btn_ebrk(void)  { return btn_active(PIN_BTN_EBRK); }
bool hal_btn_talk(void)  { return btn_active(PIN_BTN_TALK); }

int hal_analog_throttle(void) { return analogRead(PIN_ANA_THROTTLE); }
int hal_analog_brake(void)    { return analogRead(PIN_ANA_BRAKE); }
int hal_analog_seat(void)     { return analogRead(PIN_ANA_SEAT); }
int hal_analog_voltage(void)  { return analogRead(PIN_ANA_VOLTAGE); }
int hal_analog_temp(void)     { return analogRead(PIN_ANA_TEMP); }
int hal_analog_current(void)  { return analogRead(PIN_ANA_CURRENT); }

// 电机：-100..100 → 1000-2000us（1500 停）。负=倒车。
void hal_set_motor(int pwm) {
  int clamped = pwm < -100 ? -100 : (pwm > 100 ? 100 : pwm);
  if (clamped == 0) {
    g_esc.writeMicroseconds(ESC_NEUTRAL_US);   // 静态：停
  } else {
    int us = ESC_NEUTRAL_US + clamped * ESC_RANGE_US / 100;
    g_esc.writeMicroseconds(us);
  }
}

// 转向：0-180°（90 = 直行）。舵机正装，角度直接写。
void hal_set_steer(int angle) {
  int a = angle < 0 ? 0 : (angle > 180 ? 180 : angle);
  g_steer.write(a);
}

void hal_set_headlight(bool on) { digitalWrite(PIN_HEADLIGHT, on ? HIGH : LOW); }
void hal_set_brake_light(uint8_t b) { analogWrite(PIN_BRAKE_LIGHT, b); }
void hal_set_turn(char dir) {
  digitalWrite(PIN_TURN_L, dir == 'L' ? HIGH : LOW);
  digitalWrite(PIN_TURN_R, dir == 'R' ? HIGH : LOW);
}

void hal_set_strip(int mode, uint32_t color, uint8_t brightness) {
  // 当前实现：0=关，>0=常亮。呼吸/流水等模式留待后续（需要按时间刷新）。
  if (mode <= 0) {
    g_strip.clear();
    g_strip.show();
    return;
  }
  uint8_t r = (color >> 16) & 0xFF;
  uint8_t g = (color >> 8) & 0xFF;
  uint8_t b = color & 0xFF;
  g_strip.setBrightness(brightness);
  uint32_t c = g_strip.Color(r, g, b);
  for (int i = 0; i < STRIP_LEDS; i++) g_strip.setPixelColor(i, c);
  g_strip.show();
}

// 轮速：每 500ms 统计一次霍尔脉冲 → 换算 km/h。
// 采样窗必须足够长：25km/h 时 500ms 约 12.4 个脉冲，换算误差约 ±2km/h；
// 原来的 50ms 窗口只能测到 0-2 个脉冲，速度会在 0/20/40 之间跳变。
int hal_read_speed_kph(void) {
  static unsigned long last_ms = 0;
  static int last_speed = 0;
  unsigned long now_ms = hal_millis();
  if (now_ms - last_ms < wheelspeed::SAMPLE_MS) return last_speed;

  noInterrupts();
  unsigned long ticks = g_wheeltick;
  g_wheeltick = 0;
  interrupts();

  unsigned long dt_ms = now_ms - last_ms;
  last_ms = now_ms;
  last_speed = (int)(wheelspeed::kph(ticks, dt_ms) + 0.5f);
  return last_speed;
}

// 真实硬件不支持轮速覆盖（测试/调试用接口，保留以对齐 HAL 声明）
void hal_set_speed_override(int kph) { (void)kph; }

// 真实硬件的三路模拟量来自实际传感器，不支持注入
void hal_set_physical(float v, float i, float t) { (void)v; (void)i; (void)t; }

// ---- 档位掉电保持（EEPROM：1 字节魔数 + 1 字节档位编码）----
static const int EEPROM_GEAR_ADDR = 0;
static const uint8_t EEPROM_GEAR_MAGIC = 0xA5;

int hal_gear_load(void) {
  if (EEPROM.read(EEPROM_GEAR_ADDR) != EEPROM_GEAR_MAGIC) return 0;
  int v = (int)EEPROM.read(EEPROM_GEAR_ADDR + 1) - 2;   // -1 → 1，1..4 → 3..6
  return (v == -1 || (v >= 1 && v <= 4)) ? v : 0;
}

void hal_gear_save(int gear) {
  EEPROM.update(EEPROM_GEAR_ADDR, EEPROM_GEAR_MAGIC);
  EEPROM.update(EEPROM_GEAR_ADDR + 1, (uint8_t)(gear + 2));   // update：值没变不写，省寿命
}
