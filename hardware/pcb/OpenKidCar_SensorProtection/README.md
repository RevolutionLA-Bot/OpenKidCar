# OpenKidCar Sensor Protection Board v0.1

> 独立传感器保护板，放在电控托盘内，用排线连接 Mega 2560。  
> 设计说明与引脚映射见 [`hardware/circuit/README.md`](../../circuit/README.md)。

## 板子参数

| 项目 | 值 |
|---|---|
| 尺寸 | 100 × 70 mm |
| 层数 | 2 层，FR4 1.6 mm |
| 工艺 | 通孔为主，最小线宽 0.4 mm；板级规则按常规厂商能力：过孔直径 ≥0.56 mm、钻孔 ≥0.3 mm、环宽 ≥0.13 mm（issue #21 15.3） |
| 元件 | 23 个电气件 + 4 个 M3 安装孔（H1–H4） |
| 铜层 | **F.Cu + B.Cu 双面连续 GND**（安装孔周围禁铺）；信号线在顶层也有参考平面 |
| 接插件 | J1 1×10 传感器、J2 1×2 24V 采样、J3 1×12 到 Mega |
| 检查 | DRC **0 错误 / 0 未连接 / 0 原理图不一致**；ERC 0 错误（引脚栅格警告）。本机 kicad-cli 10.0.7 另有 `lib_footprint_mismatch` 警告（板内封装与库副本不一致，main 上同样存在），详见 `manufacturing/drc.rpt` |

## 布局

```
J1(左)  ── 五路 RC + 5.1V 钳位 ──  ── J3(右)
             R1/R2/R3/R7/R8 (1k)
             C1/C2/C3/C5/C6 (100nF)
             D1/D2/D3/D5/D6 (5.1V)
底部：J2(24V) ── R4(30k)/R5(4.7k) ── R6(1k) ── C4/D4 ── J3.8
```

- 五路单端通道横向排列，输入在左、输出在右，方便排线走向。
- A3 分压放在板子底部，24V 走最短路径到 R4；输出通过底层绕到 J3.8。
- 四角 M3 安装孔（4,3 / 96,3 / 4,67 / 96,67）。

## 文件

| 文件 | 说明 |
|---|---|
| `OpenKidCar_SensorProtection.kicad_pro/sch/pcb` | KiCad 10 工程 |
| `build_pcb.py` | 从零生成 PCB 的脚本（KiCad 自带 Python 运行） |
| `manufacturing/gerbers/` | Gerber（F.Cu/B.Cu、阻焊、丝印、板框、**F.Paste/B.Paste 助焊层**、job） |
| `manufacturing/drill/` | Excellon 钻孔文件 |
| `preview_top.png` | 3D 预览图 |
| `../../circuit/*.pdf/.svg/.csv` | 原理图、分组 BOM |

## 重新生成

```bash
"C:/Program Files/KiCad/10.0/bin/python.exe" hardware/pcb/OpenKidCar_SensorProtection/build_pcb.py
```

脚本会从零重建板框、27 个封装、走线、GND 铺铜和安装孔禁铺区，然后保存 `.kicad_pcb`。

重新导出制造文件：

```bash
kicad-cli pcb export gerbers -o manufacturing/gerbers -l F.Cu,B.Cu,F.Mask,B.Mask,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,Edge.Cuts OpenKidCar_SensorProtection.kicad_pcb
kicad-cli pcb export drill -o manufacturing/drill --excellon-units mm OpenKidCar_SensorProtection.kicad_pcb
```

## 下单前检查

- [ ] 用 KiCad 打开工程，重跑 DRC/ERC
- [ ] 核对 J1/J2/J3 引脚丝印与线束定义
- [ ] 确认 5.1V 稳压管方向（K 接信号、A 接 GND）
- [ ] 24V 只接 J2，不接 J1/J3
- [ ] 先打样 3–5 片，装到托盘里试装排线再做整机

## 厂商 DFM 规则（issue #21 15.3）

本目录的 `<板名>.kicad_dru` 是**按嘉立创（JLCPCB）公开的常规 1–2 层板工艺能力整理**的自定义规则：
最小线宽/间距 0.127mm、最小过孔外径 0.6mm、最小钻孔 0.3mm、最小环宽 0.15mm。

- ⚠️ **不是厂商官方规则文件**，下单前请以目标厂商最新规则为准（换厂商时同步改这个文件）。
- 用法：`kicad-cli pcb drc --severity-error --schematic-parity --exit-code-violations <板名>.kicad_pcb`
- 当前结果：三块在产板 **0 error 级违例 / 0 未连接 / 0 原理图不一致**（含本规则）。
