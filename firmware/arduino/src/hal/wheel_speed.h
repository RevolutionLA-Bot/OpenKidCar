// ============================================================
// 轮速换算（纯函数，可被 native 单元测试覆盖）
//
// 默认参数按 14 寸轮、每圈 4 个霍尔脉冲估算。
// 真车标定：实测轮径与每圈脉冲数后，只需修改这里两个常量。
// ============================================================
#pragma once

namespace wheelspeed {

constexpr int TICKS_PER_REV = 4;        // 每圈脉冲数（按实际霍尔磁铁数量标定）
constexpr float CIRCUM_M = 1.118f;      // 14 寸轮周长 ≈ π×0.356m
constexpr unsigned long SAMPLE_MS = 500; // 采样窗口：至少覆盖 500ms，低速也有足够脉冲

// ticks: 采样窗内的脉冲数；dt_ms: 采样窗时长（毫秒）
inline float kph(unsigned long ticks, unsigned long dt_ms) {
  if (dt_ms == 0 || ticks == 0) return 0.0f;
  float rev_per_s = (float)ticks * 1000.0f / (float)dt_ms / (float)TICKS_PER_REV;
  return rev_per_s * CIRCUM_M * 3.6f;
}

}  // namespace wheelspeed
