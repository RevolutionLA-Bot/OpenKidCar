// ============================================================
// HAL 桌面模拟实现（native 环境）
//
// 行为：
//   - 串口：stdin 读 / stdout 写（可被 Python 大脑端用管道驱动）
//   - 按钮：按时间表自动模拟按下（演示用，无需人工输入）
//   - 油门/刹车：周期变化模拟踩踏
//   - 执行器：打印到 stderr（避免污染 stdout 的协议串口）
// ============================================================

#include "hal.h"

#include <chrono>
#include <mutex>
#include <string>
#include <thread>

#include <stdio.h>

static std::mutex g_rx_mtx;
static std::string g_rx;
static std::thread g_rx_thread;

static void rx_loop() {
  int c;
  while ((c = fgetc(stdin)) != EOF) {
    std::lock_guard<std::mutex> lock(g_rx_mtx);
    g_rx.push_back((char)c);
  }
}

void hal_init(void) {
  setvbuf(stdout, NULL, _IONBF, 0);
  setvbuf(stderr, NULL, _IONBF, 0);
  hal_watchdog_enable();
}

// ---- 硬件看门狗（sim：只计数，不真的复位）----
static bool g_wdt_enabled = false;
static unsigned long g_wdt_resets = 0;

void hal_watchdog_enable(void) { g_wdt_enabled = true; }
void hal_watchdog_reset(void) { g_wdt_resets++; }
bool hal_watchdog_enabled(void) { return g_wdt_enabled; }
unsigned long hal_watchdog_resets(void) { return g_wdt_resets; }

unsigned long hal_millis(void) {
  // 1:1 真实时间（issue #23.1：100 倍速会让"3 秒心跳超时"变成 30ms，验证结论失真）
  static unsigned long fake_ms = 0;
  static std::chrono::steady_clock::time_point last =
      std::chrono::steady_clock::now();
  auto now = std::chrono::steady_clock::now();
  unsigned long real = (unsigned long)std::chrono::duration_cast<
      std::chrono::milliseconds>(now - last).count();
  fake_ms += real;
  last = now;
  return fake_ms;
}

void hal_delay(unsigned long ms) {
  std::this_thread::sleep_for(std::chrono::milliseconds(ms));
}

void hal_serial_begin(unsigned long baud) {
  (void)baud;
  g_rx_thread = std::thread(rx_loop);
}

bool hal_serial_available(void) {
  std::lock_guard<std::mutex> lock(g_rx_mtx);
  return !g_rx.empty();
}

char hal_serial_read(void) {
  std::lock_guard<std::mutex> lock(g_rx_mtx);
  if (g_rx.empty()) return '\0';
  char c = g_rx.front();
  g_rx.erase(g_rx.begin());
  return c;
}

bool hal_serial_write(const char* s) {
  fputs(s, stdout);
  return true;      // 仿真端不会丢帧（可用测试钩子人为置丢帧）
}

void hal_serial_flush(void) {
  fflush(stdout);
}

// ---- 按钮：按时间表自动模拟（演示序列）----
// 演示序列：3s 按大灯 → 6s 静音 → 9s 灯带 → 12s 喇叭 → 15s 急刹 → 18s 对讲
static bool sim_window(unsigned long start_ms, unsigned long dur_ms) {
  unsigned long t = hal_millis();
  return t >= start_ms && t < start_ms + dur_ms;
}

bool hal_btn_light(void) { return sim_window(3000, 500); }
bool hal_btn_mute(void)  { return sim_window(6000, 500); }
bool hal_btn_strip(void) { return sim_window(9000, 500); }
bool hal_btn_horn(void)  { return sim_window(12000, 300); }
bool hal_btn_ebrk(void)  { return sim_window(15000, 800); }
bool hal_btn_talk(void)  { return sim_window(18000, 1500); }

// ---- 模拟量：周期变化模拟踩踏/采集 ----
static int ramp(int period_ms, int max) {
  return (int)(hal_millis() / 10 % (unsigned long)(period_ms)) * max / (period_ms);
}

int hal_analog_throttle(void) { return ramp(3000, 1023); }   // 3 秒一个油门循环
int hal_analog_brake(void)    { return 0; }                  // native 演示默认不踩刹车；刹车逻辑由纯函数单测覆盖
int hal_analog_seat(void)     { return hal_millis() > 1500 ? 800 : 0; }  // 1.5s 后"坐下"
int hal_analog_voltage(void)  { return 665; }   // 24V 系统，30K:4.7K 分压 → 24.0V
int hal_analog_temp(void)     { return 456; }   // 10K 上拉 + 10K NTC(B=3950)：adc 456 ≈ 30℃
int hal_analog_current(void)  { return 512; }   // ACS712 零点 2.5V ≈ adc 512 → 0.0A

// ---- 输出：打印到 stderr（不污染 stdout 协议流）----
void hal_set_motor(int pwm) { fprintf(stderr, "[SIM] motor PWM=%d\n", pwm); }
void hal_set_steer(int angle) { fprintf(stderr, "[SIM] steer angle=%d\n", angle); }
void hal_set_headlight(bool on) { fprintf(stderr, "[SIM] headlight=%s\n", on ? "ON" : "OFF"); }
void hal_set_brake_light(uint8_t b) { fprintf(stderr, "[SIM] brake_light=%u\n", b); }
void hal_set_turn(char dir) { fprintf(stderr, "[SIM] turn=%c\n", dir); }
void hal_set_strip(int mode, uint32_t color, uint8_t brightness) {
  fprintf(stderr, "[SIM] strip mode=%d color=%06X brightness=%u\n",
          mode, color, brightness);
}

// ---- 输入：轮速（sim 端无硬件，用油门估算，供速度闭环演示）----
static int g_speed_override = -1;   // 测试/调试用：>=0 时覆盖读数

int hal_read_speed_kph(void) {
  if (g_speed_override >= 0) return g_speed_override;
  int thr = hal_analog_throttle();
  // 模拟：满油门约 12km/h（4 档上限），linear 估算
  return thr * 12 / 1023;
}

void hal_set_speed_override(int kph) { g_speed_override = kph; }

// ---- 档位掉电保持（sim：进程内变量，语义与 EEPROM 一致）----
static int g_sim_gear_store = 0;   // 0 = 无有效值

int hal_gear_load(void) {
  int v = g_sim_gear_store;
  return (v == -1 || (v >= 1 && v <= 4)) ? v : 0;
}

void hal_gear_save(int gear) { g_sim_gear_store = gear; }
