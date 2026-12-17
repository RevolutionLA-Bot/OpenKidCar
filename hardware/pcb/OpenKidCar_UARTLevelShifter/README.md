# OpenKidCar UART Level Shifter v0.1

> Pi（3.3V）↔ Arduino Mega（5V）双向 UART 电平转换模块，用于协议 V0.5 串口链路。

## 参数

| 项目 | 值 |
|---|---|
| 尺寸 | 60 × 45 mm，2 层，FR4 1.6 mm |
| 芯片 | U1 TXS0102DCT（双通道自动方向电平转换，SSOP-8 0.65mm） |
| 电源 | VCCA = +3V3（Pi 侧），VCCB = +5V（Mega 侧）；两路各 100nF 去耦 |
| 接口 | J1 1×4 Mega UART；J2 1×4 Pi UART；4×M3 安装孔 |
| 过孔 | 0.6/0.3 mm（环宽 0.15 mm）；板级规则最小 0.56/0.3 mm、环宽 ≥0.13 mm（常规厂商能力） |
| 铺铜 | F.Cu + B.Cu 双面连续 GND（安装孔周围禁铺） |
| 检查 | **PCB DRC 0 error 级违例 / 0 未连接 / 0 原理图不一致**（另有 `lib_footprint_mismatch` warning）；ERC 0 错误（8 条引脚栅格警告） |

## 引脚定义

| 连接器 | 引脚 | 网络 | 连接到 |
|---|---|---|---|
| J1 MegaUART | 1 | +5V | Mega 5V |
| | 2 | GND | 共地 |
| | 3 | MEGA_TX1 | Mega D18（TX1） |
| | 4 | MEGA_RX1 | Mega D19（RX1） |
| J2 PiUART | 1 | +3V3 | Pi 3.3V（pin 1 或 17） |
| | 2 | GND | 共地 |
| | 3 | PI_TX | Pi **GPIO14（TXD）** |
| | 4 | PI_RX | Pi **GPIO15（RXD）** |

> 网络名以"信号来源"命名：`PI_TX` = 树莓派发出的那一路，`PI_RX` = 树莓派接收的那一路。
> 与 `docs/hardware_io_map.md` 一致：**GPIO14 = TXD、GPIO15 = RXD**。
> 注意 TX/RX 交叉：Pi 的 TX 接 Mega 的 RX，Mega 的 TX 接 Pi 的 RX；本板已在内部完成映射
> （U1 A 侧 = 3.3V/Pi，B 侧 = 5V/Mega：A2↔B2 = PI_TX↔MEGA_RX1，A1↔B1 = PI_RX↔MEGA_TX1）。
> **115200 双向通帧尚未实测**（无硬件），本表仅按 io_map 的 GPIO 编号与芯片引脚表核对。

## 布线说明

- U1 外侧引脚（1/4/5/8）在顶层直接出线，避开 0.65mm 间距内部扇出。
- 电源/地（2/3/6/7）在焊盘列外侧用 0.2 mm 短线扇出到 0.6/0.3 mm 过孔再转底层走线
  （0.65 mm 间距里放不下 0.6 mm 过孔：相邻过孔只剩 0.05 mm，会短路）。
- 顶、底层都铺 GND（顶层给 TX/RX 提供参考平面），安装孔周围禁铺。
- TXS0102 的 OE（pin 6）直接接 +3V3，上电即使能。

## 文件

| 文件 | 说明 |
|---|---|
| `*.kicad_pro/sch/pcb` | KiCad 10 工程 |
| `build_pcb.py` | 从零生成 PCB 的脚本 |
| `manufacturing/gerbers/`、`manufacturing/drill/` | Gerber（10 个文件，含 F.Paste/B.Paste 助焊层）与钻孔 |
| `manufacturing/drc.rpt`、`manufacturing/erc.rpt` | kicad-cli 导出的 DRC / ERC 报告 |
| `preview_top.png` | 3D 预览 |
| `../../circuit/OpenKidCar_UARTLevelShifter_*` | 原理图 PDF/SVG、分组 BOM |

## 重新生成与导出

```bash
# KiCad 装在别处时用 KICAD_FOOTPRINT_DIR 指向官方封装库目录
"C:/Program Files/KiCad/10.0/bin/python.exe" hardware/pcb/OpenKidCar_UARTLevelShifter/build_pcb.py
kicad-cli pcb export gerbers -o manufacturing/gerbers -l F.Cu,B.Cu,F.Mask,B.Mask,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,Edge.Cuts OpenKidCar_UARTLevelShifter.kicad_pcb
kicad-cli pcb export drill -o manufacturing/drill --excellon-units mm OpenKidCar_UARTLevelShifter.kicad_pcb
kicad-cli pcb drc --exit-code-violations --schematic-parity -o manufacturing/drc.rpt OpenKidCar_UARTLevelShifter.kicad_pcb
kicad-cli sch erc -o manufacturing/erc.rpt OpenKidCar_UARTLevelShifter.kicad_sch
```

## 边界

- 仅用于 3.3V/5V 逻辑 UART；不传输电机/灯带大电流。
- 3.3V 只作为电平参考，不要用 Mega 给 Pi 供电；两边必须共地。
- 建议 115200 波特率；长线仍用双绞并远离电机动力线。

## 厂商 DFM 规则（issue #21 15.3）

本目录的 `<板名>.kicad_dru` 是**按嘉立创（JLCPCB）公开的常规 1–2 层板工艺能力整理**的自定义规则：
最小线宽/间距 0.127mm、最小过孔外径 0.6mm、最小钻孔 0.3mm、最小环宽 0.15mm。

- ⚠️ **不是厂商官方规则文件**，下单前请以目标厂商最新规则为准（换厂商时同步改这个文件）。
- 用法：`kicad-cli pcb drc --severity-error --schematic-parity --exit-code-violations <板名>.kicad_pcb`
- 当前结果：三块在产板 **0 error 级违例 / 0 未连接 / 0 原理图不一致**（含本规则）。
