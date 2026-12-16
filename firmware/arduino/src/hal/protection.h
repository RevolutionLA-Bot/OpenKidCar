// ============================================================
// 固件保护阈值（BMS/硬件保护之外的第二道防线）
//
// 默认值按 24V 系统、250W 电机估算；上真车后按电池化学体系、
// 电调峰值和实测温度重新标定，并同步更新文档。
// ============================================================
#pragma once

#include <stdint.h>

namespace protection {

constexpr uint8_t LOW_VOLTAGE = 1 << 0;
constexpr uint8_t OVERCURRENT = 1 << 1;
constexpr uint8_t OVERTEMP = 1 << 2;
// ADC 越界（传感器短路/断线）：读数不可信，必须断动力而不是按公式算一个值继续用
constexpr uint8_t SENSOR_FAULT = 1 << 3;

// 24V 系统：低于 21.0V 断动力（BMS 仍是主低压保护）
constexpr int VOLTAGE_CUTOFF_X10 = 210;
// 250W 电机额定约 10.4A，电调峰值 25A；达到 28A 即视为异常（含阈值本身）
constexpr int CURRENT_CUTOFF_X10 = 280;
// 电池仓/电调仓温度上限（℃，NTC 10K B=3950 换算见 calibration.h）
constexpr int TEMP_CUTOFF_C = 75;

// sensor_ok=false 表示至少一路模拟量越界（见 cal::volt_fault / ntc_fault / current_fault）
inline uint8_t evaluate(int voltage_x10, int current_x10, int temp_c, bool sensor_ok) {
  uint8_t f = 0;
  if (voltage_x10 > 0 && voltage_x10 < VOLTAGE_CUTOFF_X10) f |= LOW_VOLTAGE;
  if (current_x10 >= CURRENT_CUTOFF_X10) f |= OVERCURRENT;
  if (temp_c >= TEMP_CUTOFF_C) f |= OVERTEMP;
  if (!sensor_ok) f |= SENSOR_FAULT;
  return f;
}

}  // namespace protection
