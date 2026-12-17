# 车体与结构件 CAD

> 由 FreeCAD 1.1 无界面脚本生成。源文件为 `*.FCStd`，交换格式为 STEP，打印件为 STL。
> **原则：3D 打印只做非承重件；承重、转向、制动必须使用成熟结构件。**

## 模型清单

| 模型 | 类型 | 关键尺寸 | 输出 | 说明 |
|---|---|---|---|---|
| `electronics_tray` | 可打印托盘 | 272×220×14 mm（含安装耳） | FCStd/STEP/STL | 树莓派 4B + Mega 2560 + 4 块自研 PCB + 降压模块 + 保险分线盒；放在商用 IP65 电控箱内 |
| `dashboard_panel` | 可打印面板 | 200×70×5 mm | FCStd/STEP/STL | 5 个 12mm 按钮 + 1 个 22mm 自锁急停 + 4 个 M4 安装孔 |
| `chassis_reference` | 概念参考模型 | 轴距 1000、轮距 850、14 寸轮、离地 120 mm | FCStd/STEP/STL | 26 个部件，用于布置/干涉/重心讨论；**不是制造图** |

## 参数化重建

在仓库根目录执行（FreeCAD 路径按本机调整）：

```bash
"C:/Program Files/FreeCAD 1.1/bin/freecadcmd.exe" cad/body_design/scripts/build_electronics_tray.py
"C:/Program Files/FreeCAD 1.1/bin/freecadcmd.exe" cad/body_design/scripts/build_dashboard_panel.py
"C:/Program Files/FreeCAD 1.1/bin/freecadcmd.exe" cad/body_design/scripts/build_chassis_reference.py
```

尺寸参数在各脚本顶部；改参数后重新运行即可覆盖输出。公共导出函数在 `scripts/cad_utils.py`。

## 电子设备托盘

- 树莓派安装孔按 58×49 mm（M2.5）建模；Mega 孔位用 ±3.5mm 长槽容错，**打印前仍要用实物核对**。
- 4 块自研 PCB（`OpenKidCar_SensorProtection` / `_UARTLevelShifter` / `_IOBreakout` / `_SafetyBoard`）
  各有 4 个 M3 安装柱，共 16 颗。**孔位不是写死的**：`scripts/tray_layout.py` 运行时从各自的
  `.kicad_pcb` 读 `Edge.Cuts` 板框与 `MountingHole` 坐标，所以托盘孔位永远跟 PCB 一致；
  要改的只有 `BOARD_PLACEMENT` 里的板中心。实测孔距：传感器保护板 92.0×64.0、UART 板 52.0×39.0、
  IO 转接板 92.0×74.0、安全板 62.0×44.0 mm。
- 核对脚本 `scripts/check_tray_holes.py`：检查 12 个孔位（3 块在产板）都在托盘内腔内、都落在各自板框内、
  板框之间不干涉，并在 `freecadcmd` 下额外读回导出的 STEP 确认这 16 个位置确实是通孔。
- 降压模块和保险分线盒安装孔是通用网格（原在 x∈{-95,-45,-5,55}, y∈{-60,-30}），
  因与自研板安装柱冲突已移到右下空区 `MODULE_HOLES`；实际模块孔位不同可改脚本中的坐标。
- 托盘外廓 272×220 mm，需配内腔至少约 274×222×80 mm 的 IP65 电控箱（**深度由 160 加到 220，
  以容纳 4 块自研板，换箱前必须重测**）；**3D 打印托盘本身不防水**。
- 建议材料 PETG/ASA，0.2mm 层高，3 层壁，30% 填充；不要用 PLA 放在高温电池仓旁。

## 驾驶台按键面板

- 按键孔径 12.1mm（适配常见 12mm 自锁/复位按钮），急停孔径 22.4mm（适配 22mm 急停）。
- 安装孔为 4×M4；面板后部有两条加强筋。
- 打印前确认按钮螺纹/卡扣直径、急停尾部深度和线束弯折空间。

## 底盘参考模型

- 参数：轴距 1000mm、轮距 850mm、14 寸轮（半径 178mm）、轮宽 100mm、车架宽 460mm、离地 120mm、电池仓 300×220×120mm、防滚架顶高约 820mm。
- 包含：纵梁/横梁、前后桥/四轮、电池仓、座椅支撑/座椅/靠背、防滚架、转向柱/方向盘、前后防撞。
- **不包含**：悬架、转向节/阿克曼几何、具体紧固件、焊接/夹具；实车必须按选定底盘实测回填。
  **制动件（卡钳/碟片/拉线）本模型不建模**：选型与采购见 `docs/hardware_bom.md` 第 42 项，制动力矩复核见 `docs/powertrain_sizing.md` §7.3。
- 参考模型只用于布置检查和沟通，不能直接下料或打印承重件。

## 待硬件确定后补充

- 轮速霍尔传感器支架（取决于轮毂/轴径）
- 油门/刹车踏板传感器支架（取决于踏板总成）
- 电池仓金属固定件（安全件，不用打印件）
- 车身装饰外壳（取决于最终底盘和外观方案）
