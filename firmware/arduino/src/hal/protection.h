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
// 轮速传感器失效：限速闭环会静默失效，降到最低档并上报（不直接断动力）
constexpr uint8_t WHEEL_FAULT = 1 << 4;
// 上行串口丢帧（TX 缓冲满）：让"静默丢弃"变成可观测（#27.1）
constexpr uint8_t UPLINK_DROP = 1 << 5;

// 24V 系统：低于 21.0V 断动力（BMS 仍是主低压保护）
constexpr int VOLTAGE_CUTOFF_X10 = 210;
// 250W 电机额定约 10.4A，电调峰值 25A；达到 28A 即视为异常（含阈值本身）
constexpr int CURRENT_CUTOFF_X10 = 280;
// 电池仓/电调仓温度上限（℃，NTC 10K B=3950 换算见 calibration.h）
constexpr int TEMP_CUTOFF_C = 75;

// 恢复阈值（迟滞）：已进入故障区后，必须回到这些值以下才算"脱离故障区"。
// 没有迟滞时，电压在 21.0V 附近抖动会让动力反复"断→恢复→再断"。
constexpr int VOLTAGE_RECOVER_X10 = 220;   // 22.0V
constexpr int CURRENT_RECOVER_X10 = 250;   // 25.0A
constexpr int TEMP_RECOVER_C = 70;         // 70℃

// 连续确认时间窗（毫秒）：单次采样或 EMI 尖峰不能切断动力。
// 注意：按**时间**而不是按次数——loop 约 1kHz，按次数 3 次≈3ms，尖峰照样会锁存（#19）。
constexpr unsigned long CONFIRM_MS = 30;

// 断动力位：这些故障一旦锁存，动力直接归零
constexpr uint8_t POWER_CUT_MASK =
    LOW_VOLTAGE | OVERCURRENT | OVERTEMP | SENSOR_FAULT;

struct ProtectionState {
  uint8_t latched = 0;                 // 已锁存的故障位（不会自动恢复）
  uint8_t pending = 0;                 // 已进入故障区、正在计时窗的位
  unsigned long first_ms[8] = {0, 0, 0, 0, 0, 0, 0, 0};

  void clear() {
    latched = 0;
    pending = 0;
    for (int i = 0; i < 8; i++) first_ms[i] = 0;
  }
};

// 单拍判定：某一时刻是否越过**跳闸**阈值（无状态，供测试与文档对照）
inline uint8_t trip_now(int voltage_x10, int current_x10, int temp_c,
                        bool sensor_ok) {
  uint8_t f = 0;
  if (voltage_x10 > 0 && voltage_x10 < VOLTAGE_CUTOFF_X10) f |= LOW_VOLTAGE;
  if (current_x10 >= CURRENT_CUTOFF_X10) f |= OVERCURRENT;
  if (temp_c >= TEMP_CUTOFF_C) f |= OVERTEMP;
  if (!sensor_ok) f |= SENSOR_FAULT;
  return f;
}

// 带确认 + 迟滞 + 锁存的评估（固件主循环用它）
//   - 未进入故障区：按跳闸阈值判定；
//   - 已进入故障区（pending）：按**恢复阈值**判定（迟滞），抖动不会把计数清零；
//   - 连续 CONFIRM_MS 毫秒成立才锁存；
//   - 锁存后不自动恢复，只能 ProtectionState::clear()（生产路径只在断电重启时清除）。
inline uint8_t evaluate(ProtectionState& st, unsigned long now_ms, int voltage_x10,
                        int current_x10, int temp_c, bool sensor_ok) {
  uint8_t trip = 0;
  if (st.pending & LOW_VOLTAGE) {
    if (voltage_x10 > 0 && voltage_x10 < VOLTAGE_RECOVER_X10) trip |= LOW_VOLTAGE;
  } else if (voltage_x10 > 0 && voltage_x10 < VOLTAGE_CUTOFF_X10) {
    trip |= LOW_VOLTAGE;
  }
  if (st.pending & OVERCURRENT) {
    if (current_x10 >= CURRENT_RECOVER_X10) trip |= OVERCURRENT;
  } else if (current_x10 >= CURRENT_CUTOFF_X10) {
    trip |= OVERCURRENT;
  }
  if (st.pending & OVERTEMP) {
    if (temp_c >= TEMP_RECOVER_C) trip |= OVERTEMP;
  } else if (temp_c >= TEMP_CUTOFF_C) {
    trip |= OVERTEMP;
  }
  if (!sensor_ok) trip |= SENSOR_FAULT;

  const uint8_t bits[4] = {LOW_VOLTAGE, OVERCURRENT, OVERTEMP, SENSOR_FAULT};
  for (int i = 0; i < 4; i++) {
    uint8_t b = bits[i];
    if (trip & b) {
      if (!(st.pending & b)) {
        st.pending |= b;
        st.first_ms[i] = now_ms;
      } else if (now_ms - st.first_ms[i] >= CONFIRM_MS) {
        st.latched |= b;
      }
    } else {
      st.pending = (uint8_t)(st.pending & ~b);
      st.first_ms[i] = 0;
    }
  }
  return st.latched;
}

}  // namespace protection
