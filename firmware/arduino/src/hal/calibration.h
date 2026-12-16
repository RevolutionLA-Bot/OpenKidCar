// ============================================================
// ADC 标定常量（24V 系统默认值，纯函数可单测）
//
// 上真车后用实测值替换这里的常量，并同步更新 docs/hardware_io_map.md。
// ============================================================
#pragma once

#include <math.h>

namespace cal {

constexpr int ADC_MAX = 1023;
constexpr float ADC_REF_V = 5.0f;

// ---- A3 电池电压：30K 上臂 + 4.7K 下臂；24V → 3.25V ----
constexpr float VOLT_DIV_TOP_K = 30.0f;
constexpr float VOLT_DIV_BOTTOM_K = 4.7f;

// ---- A4 电池仓温度：10K 上拉到 5V + 10K NTC（B=3950K）----
// 接法：V_adc = 5V × R_ntc / (R_pullup + R_ntc)  →  ADC 随温度升高而**下降**
//   R_ntc = R_pullup × adc / (ADC_MAX - adc)
//   T(K)  = 1 / (1/298.15 + ln(R_ntc / R25) / β)
// 旧实现按"ADC 越大越热"线性换算，方向是反的：75℃ 会被算成 13℃，过温保护不可达。
constexpr float NTC_PULLUP_KOHM = 10.0f;
constexpr float NTC_R25_KOHM = 10.0f;
constexpr float NTC_BETA_K = 3950.0f;
// ADC 越界 = 传感器故障（短路/断线）：不能按公式算出一个"极端温度"继续用
constexpr int NTC_ADC_FAULT_LOW = 20;     // <0.1V：NTC 短路（对应 >150℃）
constexpr int NTC_ADC_FAULT_HIGH = 1000;  // >4.89V：NTC 断线（对应 <-41℃）

// ---- A5 电机电流：ACS712-30A（5V 供电，零点 2.5V，灵敏度 66mV/A）----
// 旧实现按"0–30A 线性映射整个 ADC 量程"，没扣零点：静止就报 15.0A，
// 28A 阈值实际对应约 33A。
constexpr float CURRENT_ZERO_V = 2.5f;
constexpr float CURRENT_SENS_V_PER_A = 0.066f;
constexpr int CURRENT_ADC_FAULT_LOW = 20;     // <0.1V：传感器掉线/短路
constexpr int CURRENT_ADC_FAULT_HIGH = 1000;  // >4.89V：≥37A，超出 30A 量程

// ---- A3 采样越界（分压电阻短路/断线）：读数不可信，不能当成"电压正常" ----
constexpr int VOLT_ADC_FAULT_LOW = 20;     // <0.1V：下臂短路或采样线断
constexpr int VOLT_ADC_FAULT_HIGH = 1020;  // ≈满量程（36.8V）：上臂短路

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

inline bool volt_fault(int adc) {
  return adc <= VOLT_ADC_FAULT_LOW || adc >= VOLT_ADC_FAULT_HIGH;
}

inline bool ntc_fault(int adc) {
  return adc <= NTC_ADC_FAULT_LOW || adc >= NTC_ADC_FAULT_HIGH;
}

inline bool current_fault(int adc) {
  return adc <= CURRENT_ADC_FAULT_LOW || adc >= CURRENT_ADC_FAULT_HIGH;
}

// NTC 温度，单位 ℃。ADC 越界时返回 0，调用方必须先判 ntc_fault()。
// 参考点：25℃→adc≈512、50℃→adc≈270、75℃→adc≈133。
inline int temp_c(int adc) {
  if (ntc_fault(adc)) return 0;
  float r_kohm = NTC_PULLUP_KOHM * (float)adc / (float)(ADC_MAX - adc);
  float t_k = 1.0f / (1.0f / 298.15f + logf(r_kohm / NTC_R25_KOHM) / NTC_BETA_K);
  return (int)(t_k - 273.15f + 0.5f);
}

// 电机电流，单位 0.1A。I = (V_adc - 2.5V) / 0.066V/A，负值截零。
// 参考点：0A→adc≈512 报 0.0A；28A→adc≈890 报 28.0A。
inline int current_x10(int adc) {
  if (current_fault(adc)) return 0;
  float v = (float)adc / ADC_MAX * ADC_REF_V;
  float a = (v - CURRENT_ZERO_V) / CURRENT_SENS_V_PER_A;
  if (a < 0.0f) a = 0.0f;
  return (int)(a * 10.0f + 0.5f);
}

}  // namespace cal
