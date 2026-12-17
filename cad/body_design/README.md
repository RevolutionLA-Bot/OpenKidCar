# 车体与结构件 CAD

> 由 FreeCAD 1.1 无界面脚本生成。源文件为 `*.FCStd`，交换格式为 STEP，打印件为 STL。
> **原则：3D 打印只做非承重件；承重、转向、制动必须使用成熟结构件。**
> 3D 打印可行性与装配接口审计见 [`docs/3d_printing_audit.md`](../../docs/3d_printing_audit.md)。

## 模型清单

| 模型 | 类型 | 关键尺寸 | 输出 | 说明 |
|---|---|---|---|---|
| `electronics_tray` | 可打印托盘 | 272×220×14 mm（含安装耳） | FCStd/STEP/STL | 树莓派 4B + Mega 2560 + 4 块自研 PCB + 降压模块 + 保险分线盒；放在商用 IP65 电控箱内 |
| `dashboard_panel` | 可打印面板 | 200×70×5 mm | FCStd/STEP/STL | 5 个 12mm 按钮 + 1 个 22mm 自锁急停 + 4 个 M4 安装孔 |
| `chassis_reference` | 概念参考模型（旧） | 轴距 1000、轮距 850、14 寸轮、离地 120 mm | FCStd/STEP/STL | 26 个部件，早期布置讨论用；**已被 vehicle_structure 取代，不是制造图** |
| `vehicle_structure` | 整车结构总装 v0.3（含外观概念层） | 长 1481×宽 988×高 1006，轴距 1000、轮距 900、离地 100 mm | FCStd/STEP/STL | 238 个实体 / 17 个分组：结构基线同 v0.1/v0.2；`shell` 外观概念层 75 件改棱面（stealth）风格——7 点棱面鼻锥+金 V 饰条、5 点棱面侧箱+蓝灯带+进气口、折线拱挡泥板+金线、八边形金边停机坪平台+红金白 H 盘、中脊三折面防滚架整流罩（内腔套住防滚架）、外倾 12° 双垂尾+金前缘、箭头前铲+金小翼、前后防撞梁棱面护套、折面头盔仓侧板/人字尾灯、低矮仪表台罩、双喷口金环；桶椅靠背/头枕改下宽上窄；`check_vehicle_structure.py` 逐项核对基线 |

## 参数化重建

在仓库根目录执行（FreeCAD 路径按本机调整）：

```bash
"C:/Program Files/FreeCAD 1.1/bin/freecadcmd.exe" cad/body_design/scripts/build_electronics_tray.py
"C:/Program Files/FreeCAD 1.1/bin/freecadcmd.exe" cad/body_design/scripts/build_dashboard_panel.py
"C:/Program Files/FreeCAD 1.1/bin/freecadcmd.exe" cad/body_design/scripts/build_chassis_reference.py
"C:/Program Files/FreeCAD 1.1/bin/freecadcmd.exe" cad/body_design/scripts/build_vehicle_structure.py
"C:/Program Files/FreeCAD 1.1/bin/freecadcmd.exe" cad/body_design/scripts/check_vehicle_structure.py   # 退出码 0 = 全部通过
"C:/Program Files/FreeCAD 1.1/bin/freecadcmd.exe" cad/body_design/scripts/check_printability.py          # 打印可行性审计（报告，不判 FAIL）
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

## 整车结构 v0.3（`vehicle_structure/`，含外观概念层）

- **布局/尺寸/质量/SSF 的唯一数据源是 `scripts/vehicle_layout.py`**，建模与核对脚本都从它取数；
  坐标系：原点 = 后轴中心地面投影，X 向前，Y 向左，Z 向上（mm）。
- 文件：`vehicle_structure.FCStd` / `.step` / `.stl` + `groups.txt`（分组 → 零件名，核对脚本按组取包围盒/质量）。
- **外观设计依据 `media/宣传物料/` 的红金目标图**（效果图 / 工程结构参考图 / 爆炸图 / 三视图）；
  **外观概念壳（组 `shell`，75 件）与前悬架（组 `suspension`）是非承重造型件**。
  v0.2 的 B 样条放样有样条过冲鼓包，v0.3 全部改为**平面多边形直纹放样/挤出**的棱面风格：
  前鼻锥（7 点截面：脊顶/肩折线/舷折线/底）+ 金中脊条 + 金 V 机盖饰条 + 侧折面斜切大灯；前铲箭头金沿 + 黑内板 + 金小翼；
  侧箱（5 点截面：中折最宽）+ 顶/下金边 + 蓝色斜灯带 + 进气口；5 段折线拱挡泥板 + 外侧 3mm 金线；
  八边形金边停机坪平台 + 红盘/金环/白环/H 徽标 + 侧翼片 + 尾唇；**防滚架整流罩**（宽刀身中脊前凸，内腔按管径 +4mm 切出，套住防滚架立柱/顶杆/斜撑，金脊条+金顶盖）；
  后掠外倾 12° 双垂尾 + 金前缘；棱面头盔仓侧板（斜撑处收腰）/尾板 + 金条 + 人字尾灯；低矮仪表台罩；双喷口金环 + 蓝光环；**前后防撞梁棱面护套**（内腔比梁大 2mm，不碰梁）；桶椅靠背/头枕改下宽上窄棱面。
- **核对结论（`check_vehicle_structure.py` 实测，238 个实体合法）**：
  长 1481 ∈ [1400,1600]（结构件仍在防撞梁 −200…1200 内，前伸的是前铲金沿，后伸的是后挡泥板）、
  宽 988 ≤1000、高 1006 ≤1100（整流罩金顶盖；防滚架顶杆 992 被罩住）；轴距 1000、轮距 900（由四轮圆心读出）；
  最小离地 100 = 电池仓底面（前铲 148 / 侧箱 160 / 鼻锥 172 均 ≥100）；
  座垫安装面 350 / 座面 390（头枕顶 826）；不含电池不含外观壳 33.2 kg ≤35 kg；**含 2.1kg 可拆外观壳为 35.3 kg，超基线 0.3 kg（WARN，待裁决/减重）**；
  纵梁 80kg 静载弯曲 σ=50.0 MPa ≤80 MPa（6061-T6 方管 30×30×2.0）；SSF(15kg)=1.23 ≥1.1；
  **SSF(30kg)=1.00 <1.1 → 禁止搭载 >15kg**（与 `docs/powertrain_sizing.md` §11.1 一致）；
  跨组干涉 0 处（23 对白名单设计接触）；前轮绕主销 ±25° 旋转后与所有非转向零件无碰撞（折线拱前挡泥板/鼻锥/侧箱/护套均实测通过）。
- **3D 打印审计（`check_printability.py`，见 [`docs/3d_printing_audit.md`](../../docs/3d_printing_audit.md)）**：
  推荐打印组 131 件（shell 75 / trunk 7 / electronics 9 / dash 6 / battery 4 / bumper 10 / seat 13 / pedal 7），
  256³ 打印床一次成型 75 件，超床大件需分件（侧箱 545 / 鼻锥 452 / 挡泥板 444 / 整流罩 392 / 护套 636 等）；
  结构/安装类分组**凹圆柱孔（螺栓孔/轴承座）合计 = 0** → 当前不是制造图，装车需先补安装接口；
  车架改打印实心 30×30 PETG σ=21.8 MPa、SF≈2.2<3 → 承重/转向/制动/安全件必须金属或采购。
- 布置要点、外观层坐标、已知限制见 `docs/chassis_design.md` §6.1。
- 渲染图（红金概念配色 + 自发光，`media/images/vehicle_structure/`）：
  [前左 3/4](../../media/images/vehicle_structure/iso_fl.png)、
  [后右 3/4](../../media/images/vehicle_structure/iso_rr.png)、
  [正视](../../media/images/vehicle_structure/front.png)、
  [后视](../../media/images/vehicle_structure/rear.png)、
  [左侧视](../../media/images/vehicle_structure/side_left.png)、
  [右侧视](../../media/images/vehicle_structure/side_right.png)、
  [俯视](../../media/images/vehicle_structure/top.png)、
  [头盔仓开盖](../../media/images/vehicle_structure/rear_bay.png)、
  [底盘骨架](../../media/images/vehicle_structure/frame_iso.png)、
  [前部转向+电控仓](../../media/images/vehicle_structure/steer_iso.png)；
  暗背景影棚（无图例）：[hero_fl](../../media/images/vehicle_structure/hero_fl.png)、
  [hero_rr](../../media/images/vehicle_structure/hero_rr.png)、
  [hero_side](../../media/images/vehicle_structure/hero_side.png)、
  [hero_front](../../media/images/vehicle_structure/hero_front.png)。
- 与旧 `chassis_reference` 的差异：轮距 850→900、车架改铝方管、制动件（140mm 碟+卡钳+拉线）纳入建模、
  电控仓移到前轴上方、电池仓下挂两纵梁之间、防滚架加后斜撑、后备箱改头盔仓、增加外观概念层。
- 仍**不是制造图**：悬挂只有前绞牙示意、主销后倾/内倾、阿克曼、焊缝/紧固件、外壳分件与安装孔未建模；质量未称重。

## 底盘参考模型（旧概念，已被整车结构取代）

- 参数：轴距 1000mm、轮距 850mm、14 寸轮（半径 178mm）、轮宽 100mm、车架宽 460mm、离地 120mm、电池仓 300×220×120mm、防滚架顶高约 820mm。
- 包含：纵梁/横梁、前后桥/四轮、电池仓、座椅支撑/座椅/靠背、防滚架、转向柱/方向盘、前后防撞。
- **不包含**：悬架、转向节/阿克曼几何、具体紧固件、焊接/夹具；实车必须按选定底盘实测回填。
  **制动件（卡钳/碟片/拉线）本模型不建模**：选型与采购见 `docs/hardware_bom.md` 第 42 项，制动力矩复核见 `docs/powertrain_sizing.md` §7.3。
  制动件已在 `vehicle_structure` 中建模（140mm 碟片）。
- 参考模型只用于布置检查和沟通，不能直接下料或打印承重件。

## 待硬件确定后补充

- 轮速霍尔传感器支架（取决于轮毂/轴径）
- 油门/刹车踏板传感器支架（取决于踏板总成）
- 电池仓金属固定件（安全件，不用打印件）
- 车身装饰外壳（取决于最终底盘和外观方案）
