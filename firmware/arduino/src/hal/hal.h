#pragma once

#include <stdbool.h>
#include <stdint.h>

// ============================================================
// 硬件抽象层（HAL）接口
//
// 逻辑层（main.cpp / 协议模块）只调用这里定义的函数，
// 不关心底层是真实 Arduino 还是 PC 模拟：
//   - hal_sim.cpp   桌面模拟实现（native 环境编译）
//   - hal_mega.cpp  真实引脚实现（mega2560 环境编译）
//
// 引脚分配见 docs/hardware_io_map.md
// ============================================================

// ---- 初始化 ----
void hal_init(void);

// ---- 时间（毫秒）----
unsigned long hal_millis(void);
void hal_delay(unsigned long ms);

// ---- 串口（协议专用，禁止打印日志）----
void hal_serial_begin(unsigned long baud);
bool hal_serial_available(void);   // 是否有字节可读
char hal_serial_read(void);        // 读一个字节
bool hal_serial_write(const char* s);  // 写字符串；返回 false = 缓冲放不下被丢弃（#27.1）
void hal_serial_flush(void);

// ---- 输入：按钮（按下返回 true）----
bool hal_btn_light(void);   // D24 大灯开关
bool hal_btn_mute(void);    // D23 静音开关
bool hal_btn_strip(void);   // D25 灯带开关
bool hal_btn_horn(void);    // D26 喇叭按钮
bool hal_btn_ebrk(void);    // D22 一键刹车（自锁）
bool hal_btn_talk(void);    // D27 对讲按钮

// ---- 输入：模拟量（0-1023）----
int hal_analog_throttle(void);  // A0 油门踏板
int hal_analog_brake(void);     // A1 刹车踏板
int hal_analog_seat(void);      // A2 坐垫压力（就座检测）
int hal_analog_voltage(void);   // A3 电池电压（分压采样）
int hal_analog_temp(void);      // A4 电池仓温度（NTC）
int hal_analog_current(void);   // A5 电机电流

// ---- 输出：执行器 ----
void hal_set_motor(int pwm);                // D9 电机油门 -100..100（负=倒车，双向电调）
void hal_set_steer(int angle);              // D10 转向舵机 0-180（90=直行）
void hal_set_headlight(bool on);            // D2 前大灯
void hal_set_brake_light(uint8_t b);        // D3 刹车灯 0-255
void hal_set_turn(char dir);                // D4/D5 转向灯 'L'/'R'/' '
void hal_set_strip(int mode, uint32_t color, uint8_t brightness);  // D11 灯带

// ---- 输入：轮速（真实速度闭环用）----
int hal_read_speed_kph(void);               // 轮速传感器实测速度 km/h（**无符号**：方向由档位命令决定，hal_mega / hal_sim 都只返回非负值）

// ---- 档位掉电保持（EEPROM）----
// 读出上次保存的档位；没有有效值（全新固件/数据损坏）返回 0，由调用方回落到默认档
int hal_gear_load(void);
// 保存档位（-1 或 1-4）；非法值写入后 hal_gear_load() 会判为无效
void hal_gear_save(int gear);

// ---- 硬件看门狗（防主循环卡死/跑飞）----
// hal_init() 里启用；主循环每拍必须调用 hal_watchdog_reset()，否则 MCU 复位
void hal_watchdog_enable(void);
void hal_watchdog_reset(void);
// 调试/测试用：当前是否已启用、累计喂狗次数（真实硬件上仅供计数，不影响行为）
bool hal_watchdog_enabled(void);
unsigned long hal_watchdog_resets(void);

// ---- 测试/调试用：按物理量设置三路模拟传感器（仿真 HAL 用传感器模型换算成 ADC）----
// 电压(V) / 电流(A) / 温度(℃)。真实硬件（hal_mega）为无效果。
// 目的：让"物理量 → 传感器 ADC → 固件标定 → 保护判定"整条链在仿真里真的跑一遍（#23.1），
// 而不是直接写故障位——直接写故障位测不到 #12/#13 那类"公式写错"。
void hal_set_physical(float voltage_v, float current_a, float temp_c);

// ---- 测试/调试用：轮速覆盖 ----
// kph >= 0 时 hal_read_speed_kph() 返回该值；传负值取消覆盖。
// 真实硬件（hal_mega）不支持覆盖，调用为无效果；单测靠它构造"行进中换档"场景。
void hal_set_speed_override(int kph);
