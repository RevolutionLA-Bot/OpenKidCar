# OpenKidCar Sensor Protection Board v0.1

> 独立传感器保护板，放在电控托盘内，用排线连接 Mega 2560。  
> 设计说明与引脚映射见 [`hardware/circuit/README.md`](../../circuit/README.md)。

## 板子参数

| 项目 | 值 |
|---|---|
| 尺寸 | 100 × 70 mm |
| 层数 | 2 层，FR4 1.6 mm |
| 工艺 | 通孔为主，最小线宽 0.4 mm，过孔 0.8/0.4 mm |
| 元件 | 23 个电气件 + 4 个 M3 安装孔（H1–H4） |
| 铜层 | 顶层：+5V 总线 + 信号；底层：GND 铺铜（安装孔周围禁铺） |
| 接插件 | J1 1×10 传感器、J2 1×2 24V 采样、J3 1×12 到 Mega |
| 检查 | **DRC 0 违例**；ERC 0 错误（23 条引脚栅格警告） |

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
| `manufacturing/gerbers/` | Gerber（F.Cu/B.Cu、阻焊、丝印、板框、job） |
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
kicad-cli pcb export gerbers -o manufacturing/gerbers -l F.Cu,B.Cu,F.Mask,B.Mask,F.Silkscreen,B.Silkscreen,Edge.Cuts OpenKidCar_SensorProtection.kicad_pcb
kicad-cli pcb export drill -o manufacturing/drill --excellon-units mm OpenKidCar_SensorProtection.kicad_pcb
```

## 下单前检查

- [ ] 用 KiCad 打开工程，重跑 DRC/ERC
- [ ] 核对 J1/J2/J3 引脚丝印与线束定义
- [ ] 确认 5.1V 稳压管方向（K 接信号、A 接 GND）
- [ ] 24V 只接 J2，不接 J1/J3
- [ ] 先打样 3–5 片，装到托盘里试装排线再做整机
