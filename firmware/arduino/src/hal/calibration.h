// ============================================================
// ADC 标定常量（24V 系统默认值，纯函数可单测）
//
// 上真车后用实测值替换这里的常量，并同步更新 docs/hardware_io_map.md。
// ============================================================
#pragma once

namespace cal {

constexpr int ADC_MAX = 1023;
constexpr float ADC_REF_V = 5.0f;

// A3 分压：30K 上臂 + 4.7K 下臂；24V → 3.25V
constexpr float VOLT_DIV_TOP_K = 30.0f;
constexpr float VOLT_DIV_BOTTOM_K = 4.7f;

// 0-100% 百分比（油门/刹车）
inline int adc_pct(int adc) {
  return (int)((long)adc * 100 / ADC_MAX);
}

// 电池电压，单位 0.1V。665 → 24.0V；1023 → 36.9V。
inline int voltage_x10(int adc) {
  float v = (float)adc / ADC_MAX * ADC_REF_V
            * (VOLT_DIV_TOP_K + VOLT_DIV_BOTTOM_K) / VOLT_DIV_BOTTOM_K;
  return (int)(v * 10.0f + 0.5f);
}

// 0-30A 霍尔电流传感器，单位 0.1A（线性预留，实测后标定）
inline int current_x10(int adc) {
  return (int)((long)adc * 300L / ADC_MAX);
}

// NTC 温度，单位 ℃（粗略，实测后标定）
inline int temp_c(int adc) {
  return (int)((long)adc * 100L / ADC_MAX);
}

}  // namespace cal
