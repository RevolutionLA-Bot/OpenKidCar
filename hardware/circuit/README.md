# 传感器保护板 v0.1（OpenKidCar Sensor Protection Board）

> KiCad 工程在 [`hardware/pcb/OpenKidCar_SensorProtection/`](../pcb/OpenKidCar_SensorProtection/)。
> 本目录放原理图 PDF/SVG 与分组 BOM；PCB 制造文件在工程的 `manufacturing/` 下。

## 1. 作用

把 A0–A5 六路模拟输入做成一个可插拔的保护模块，放在电控托盘里，用排线接 Mega 2560：

- A0 油门、A1 刹车、A2 坐垫、A4 NTC、A5 电流：每路 **1k 串联 + 100nF 对地 + 5.1V 稳压管钳位**
- A3 电池电压：**30k/4.7k 分压 + 1k 串联 + 100nF + 5.1V 钳位**（24V 只进 J2，不进 Mega）
- J1 把 5V/GND 透传给传感器（仅小电流传感器）；A3 的 24V 走独立 2P 接口 J2
- 不承担电机大电流、不替代 BMS、不承担 5V/10A 电源分配

## 2. 原理图与网表

- 原理图 PDF：[`OpenKidCar_SensorProtection_schematic.pdf`](OpenKidCar_SensorProtection_schematic.pdf)
- 原理图 SVG：[`svg/OpenKidCar_SensorProtection.svg`](svg/OpenKidCar_SensorProtection.svg)
- 分组 BOM：[`OpenKidCar_SensorProtection_BOM.csv`](OpenKidCar_SensorProtection_BOM.csv)

连接器定义：

| 连接器 | 引脚 | 网络 | 说明 |
|---|---|---|---|
| J1（1×10，接传感器） | 1,2 | +5V | 传感器电源（低电流） |
| | 3,4,10 | GND | |
| | 5 | A0_IN | 油门传感器 |
| | 6 | A1_IN | 刹车传感器 |
| | 7 | A2_IN | 坐垫压力 |
| | 8 | A4_IN | NTC 温度 |
| | 9 | A5_IN | 电流传感器 |
| J2（1×2，接 24V 采样） | 1 | BAT24_IN | **只接电池电压采样线** |
| | 2 | GND | |
| J3（1×12，接 Mega） | 1,2 | +5V | |
| | 3,4,11,12 | GND | |
| | 5 → A0 | A0_PROT | 接 Mega A0 |
| | 6 → A1 | A1_PROT | 接 Mega A1 |
| | 7 → A2 | A2_PROT | 接 Mega A2 |
| | 8 → A3 | A3_PROT | 接 Mega A3 |
| | 9 → A4 | A4_PROT | 接 Mega A4 |
| | 10 → A5 | A5_PROT | 接 Mega A5 |

## 3. 关键计算

- RC 截止频率：`1/(2π·R_源·100nF)`。**R_源 不是 1k**：A3 分压的源阻抗是 `30k∥4.7k ≈ 4.05k`，再串 1k → `≈5.05k`，所以截止频率 **≈315Hz**（原文档写的 1.59kHz 只算了 1k 串阻，是错的）。对 A0/A1/A4/A5 这些没有分压的通道，源阻抗取决于传感器内阻，需按实际传感器重算。
- A3 分压：24V → `24×4.7/(30+4.7) = 3.25V`；28V → 3.79V；5.1V 稳压管兜底。
- 稳压管：**BZX55C5V1（5.1V / 500mW / DO-35）**，封装 `Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal`。
  - **不要用 1N4733A**：它是 DO-41 封装（5.2×2.7mm）、1W，装不进 DO-35 封装，文档旧写法已作废。
  - 500mW 够用依据：稳压管只做传感器线钳位，最坏工况（24V 经 1k 串阻直接打到钳位点）电流约 `(24−5.1)/1k ≈ 19mA`、功耗约 `5.1×19mA ≈ 97mW`，远低于 500mW。
  - BOM 中 D1-D6 的 MPN 已统一为 `BZX55C5V1`（LCSC C5158979），**PCB 封装未改动**。
- 电阻 1/4W 金属膜，电容 100nF/50V 陶瓷；全部通孔件。

## 4. 验证

- ERC：**0 错误**；23 条 `endpoint_off_grid` 警告来自标签直接锚在元件引脚上，不影响网表。
- 网表：15 个网络、23 个电气元件 + 4 个 M3 安装孔，经 `kicad-cli` 导出核对。
- PCB DRC：**0 error 级违例 / 0 未连接 / 0 原理图不一致**（另有 `lib_footprint_mismatch` warning，板内封装与库副本不一致、main 上同样存在，不影响制造；详见各板 `manufacturing/drc.rpt`）。

## 5. 边界与注意

- J2 的 24V 只能接电池采样线（经 30k 限流，短路电流约 0.8mA），**绝不能接电机/电调大电流**。
- J1 的 +5V 只给低功耗传感器；灯带/4G 等大负载必须从 5V/10A 分路单独供电。
- 该板只做输入保护，不包含 UART 电平转换、输出驱动和电源分配；这些留在主线束/后续扩展板。
- 上电前用万用表确认 J2 极性、5.1V 稳压管方向（K 接信号、A 接 GND）。


---

# UART 电平转换模块 v0.1

> KiCad 工程：[`hardware/pcb/OpenKidCar_UARTLevelShifter/`](../pcb/OpenKidCar_UARTLevelShifter/)。

- 芯片：TXS0102DCT（双通道自动方向电平转换，VCCA=3.3V / VCCB=5V）
- J1（1×4）接 Mega：+5V、GND、MEGA_TX1（D18）、MEGA_RX1（D19）
- J2（1×4）接 Pi：+3.3V、GND、PI_TX（GPIO15/RXD）、PI_RX（GPIO14/TXD）
- C1/C2 各 100nF 去耦；OE 接 3.3V 常使能
- 原理图 PDF：[`OpenKidCar_UARTLevelShifter_schematic.pdf`](OpenKidCar_UARTLevelShifter_schematic.pdf)
- 分组 BOM：[`OpenKidCar_UARTLevelShifter_BOM.csv`](OpenKidCar_UARTLevelShifter_BOM.csv)
- PCB：60×45 mm 两层板，DRC **0 error 级违例**（另有 `lib_footprint_mismatch` warning），ERC 0 错误


---

# IO 转接板 v0.1

> KiCad 工程：[`hardware/pcb/OpenKidCar_IOBreakout/`](../pcb/OpenKidCar_IOBreakout/)。

- 纯无源通孔板：J1 1×16 MegaIO + J2 按键 1×7 + J3 ESC 1×2 + J4 舵机 1×3（台架）+ J5 灯光 1×6 + J6 灯带 1×2。
- 顶层直接扇出；底层 +5V 与 GND 铺铜；无有源器件、无大电流路径。
- 原理图 PDF：[`OpenKidCar_IOBreakout_schematic.pdf`](OpenKidCar_IOBreakout_schematic.pdf)；BOM：[`OpenKidCar_IOBreakout_BOM.csv`](OpenKidCar_IOBreakout_BOM.csv)。
- PCB 100×80 mm，**DRC：0 error 级违例 / 0 未连接 / 0 原理图不一致**（另有 `lib_footprint_mismatch` warning，是板内封装与库副本不一致，main 上未改动的板子同样有，不影响制造），ERC 0 错误。


---

> ## ⚠️ 本板已废弃、不投产（issue #18）
> 安全链路改用现成的安全继电器模块（带复位联锁 + 镜像触点），见 `docs/hardware_bom.md` 第 41 项。
> 本节内容仅作设计留档：**不要打样、不要采购**；它只有"急停常闭→线圈"一条回路，
> 没有复位联锁、没有触点回读、没有第二通道进 MCU。

# 急停/接触器控制板 v0.1

> KiCad 工程：[`hardware/pcb/OpenKidCar_SafetyBoard/`](../pcb/OpenKidCar_SafetyBoard/)。

- 低电流 24V 控制板：J1 24V_IN、J2 ESTOP（常闭自锁急停）、J3 CONTACTOR（24V 线圈）、J4 24V_SENSE（到传感器保护板 J2）。
- D1 1N4007 为接触器线圈续流；急停硬件链路不经过 MCU。
- **30A 主回路不经过本板**；主回路仍用板外 **10AWG**、30A 慢断保险与接触器主触点。
- 原理图 PDF：[`OpenKidCar_SafetyBoard_schematic.pdf`](OpenKidCar_SafetyBoard_schematic.pdf)；BOM：[`OpenKidCar_SafetyBoard_BOM.csv`](OpenKidCar_SafetyBoard_BOM.csv)。
- PCB 70×50 mm，**DRC：0 error 级违例 / 0 未连接 / 0 原理图不一致**（另有 `lib_footprint_mismatch` warning，是板内封装与库副本不一致，main 上未改动的板子同样有，不影响制造），ERC 0 错误。
