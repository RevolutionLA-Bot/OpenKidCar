"""整车结构布局的唯一数据源（纯 Python，不依赖 FreeCAD）。

坐标系（见 docs/chassis_design.md §6）：
  原点 = 后轴中心的地面投影；X 向前，Y 向左，Z 向上；单位 mm。

`build_vehicle_structure.py`（出 FCStd/STEP/STL）与 `check_vehicle_structure.py`
（核对尺寸/干涉/重心/SSF）都从这里取数，避免两处各写一套互相漂移。
所有数值与 docs/chassis_design.md 的基线对应：
  轴距 1000 · 轮距 900 · 轮宽 80（整车宽 980 ≤1000）· 离地 100（电池仓最低）·
  座垫安装面 350 / 座面 390 · 整车长 1400（含前后防撞）· 整车高 994 ≤1100 ·
  结构静态载荷 ≥80kg · 设计乘员 15kg（上限 30kg，>15kg 需先过 SSF 校核）
"""

# ---------------- 车轮与轴 ----------------
WHEELBASE = 1000.0          # 后轴 x=0，前轴 x=WHEELBASE
TRACK = 900.0               # 前后同轮距
WHEEL_R = 178.0             # 14 寸轮半径
WHEEL_W = 80.0              # 轮宽 → 整车宽 900+80 = 980 ≤1000
AXLE_R = 10.0               # 半轴半径（Ø20，45# 钢；弯曲应力约 27MPa）
REAR_AXLE_X = 0.0
FRONT_AXLE_X = WHEELBASE

# ---------------- 车架（6061-T6 铝合金方管 30×30×2.0）----------------
# 选材依据：docs/chassis_design.md §2 允许"钢管或铝合金型材"。
#  - 25×25×1.5 钢管：80kg 静载简支梁 σ=94MPa > 许用 78MPa（235/3）→ 不过；
#  - 30×30×1.5 钢管：σ=63MPa 过，但车架 6.7kg，整车估算 41kg 超 35kg 基线；
#  - 6061-T6 30×30×2.0 铝方管：I=29419mm⁴ → σ=50MPa ≤ 80MPa（240/3），车架 3.0kg ✓
RAIL = 30.0
RAIL_WALL = 2.0
RAIL_YIELD = 240.0          # 6061-T6 屈服 MPa
RAIL_Y = 230.0              # 纵梁中心距 460
RAIL_Z = 120.0              # 纵梁底面 = 车架离地
FRAME_X0, FRAME_X1 = -110.0, 1090.0
# 横梁位置：-85 后斜撑/后备箱立柱落点 · 380 电池仓后沿让位（电池 x 40..340）·
# 750 转向柱/仪表台支座 · 1000 前轴
# 后轴位不设整宽横梁：Ø140 制动碟（下缘 z=108）会与整宽横梁相碰，后轴由两侧加强板
# （Gusset_0_L/R，兼作轴承座板）承载。
CROSS_X = (-85.0, 380.0, 750.0, 1000.0)
GUSSET_T = 4.0              # 轴位加强板厚（贴纵梁外侧面）

# ---------------- 座椅（座垫安装面 = 350；座面 = 350+40 = 390）----------------
SEAT_Z = 350.0
SEAT_T = 40.0
SEAT_X0, SEAT_X1 = 270.0, 580.0     # 座垫前后沿（深 310）
SEAT_HALF_Y = 165.0                 # 座椅半宽（宽 330）
BACK_X0, BACK_X1 = 245.0, 285.0     # 靠背厚 40，位于座垫后沿之后
BACK_TOP_Z = 760.0
SEAT_SLIDE = (270.0, 300.0, 330.0)  # 座垫可调三档（前后 60mm 行程，覆盖 3–8 岁）
SEAT_POST_X = 520.0                 # 座椅立柱 x（落在纵梁上，x 520..550）

# ---------------- 踏板（左油门 / 右刹车）----------------
PEDAL_PIVOT_X = 690.0
PEDAL_PIVOT_Z = 180.0
PEDAL_Y = 75.0              # 左 +75 油门，右 -75 刹车
PEDAL_LEN = 150.0           # 踏板臂长（pivot → 脚垫）
PEDAL_W = 70.0
PEDAL_THROW_DEG = 20.0      # 踏板行程角
PEDAL_PLATE_X0, PEDAL_PLATE_X1 = 680.0, 700.0
PEDAL_PLATE_T = 6.0         # 踏板安装板（横跨两纵梁，落在纵梁顶面 z=150）

# ---------------- 转向（机械转向）----------------
STEER_COL_BOTTOM = (790.0, 0.0, 330.0)
STEER_COL_TOP = (640.0, 0.0, 590.0)
STEER_WHEEL_R = 120.0
STEER_WHEEL_TUBE = 16.0
KINGPIN_Y = 380.0           # 主销 y（轮内侧 30mm）
KINGPIN_R = 10.0
FRONT_STUB_LEN = TRACK / 2 + WHEEL_W / 2 - KINGPIN_Y    # 前羊角轴：主销 → 轮外缘（110）
KINGPIN_Z0, KINGPIN_Z1 = WHEEL_R - 60.0, WHEEL_R + 90.0   # 118..268（≥100）
STEER_MAX_DEG = 25.0        # 最大转向角（验收极限）
TIE_ROD_R = 6.0
STEER_SUPPORT_X = 750.0     # 转向柱下支座所在横梁
PITMAN_Z = STEER_COL_BOTTOM[2] - 120.0    # 210
PITMAN_BOX = (70.0, 110.0, 20.0)          # 摇臂包络 x×y×z

# ---------------- 防滚架 ----------------
# 防滚架：Ø25×1.5 无缝钢管立柱+顶横梁，Ø22×1.5 后斜撑，钢板底座（安全件，不用铝）
ROLL_X = 205.0
ROLL_Y = 175.0
ROLL_R = 12.5               # Ø25
ROLL_BRACE_R = 11.0         # Ø22
ROLL_TOP_Z = 980.0
ROLL_BASE_Z = RAIL_Z + RAIL           # 150：底座落在纵梁顶面
ROLL_BASE_T = 10.0                    # 底座厚 → 立柱起点 160
ROLL_BRACE_X = -75.0                  # 后斜撑落点（后横梁 x=-85，两端在 -100..-70 内）
ROLL_BRACE_END_Z = RAIL_Z + RAIL + 4.0   # 斜撑下端点 z=154（斜切端面最低点≈150.3，不入横梁）

# ---------------- 电池仓 / 后备箱（阶梯布置，电池最低）----------------
BATT_SIZE = (300.0, 220.0, 140.0)   # 长(x) 宽(y) 高(z)
BATT_X0 = 40.0
BATT_BOTTOM_Z = 100.0               # 电池仓底面 = 全车非轮件最低点（离地 100）
BATT_HANGER_X = (280.0, 320.0)      # 电池吊耳 x 范围（让开右前下方电机 x 88..172 与防滚架底座）
TRUNK_X0, TRUNK_X1 = -95.0, 185.0
TRUNK_HALF_Y = 150.0
TRUNK_Z0, TRUNK_Z1 = 400.0, 640.0   # 280×300×240 = 20.2 L
TRUNK_POST_X = -75.0                # 后备箱立柱落点（后横梁 x=-85，落在横梁上）
TRUNK_POST_Y = 45.0                 # 立柱 y=±45（让开 y 128..132 处的制动碟）

# ---------------- 电控仓（IP65 箱 + 电子托盘）----------------
# 放在转向摇臂/拉杆前方、前轴上方：后沿 x=842 距拉杆（y=112 处 x≈827）15mm，
# 底面 210 距前轴顶 190 20mm；由 x=880/1070 两根托架支撑（落在纵梁顶面）。
ELECTRONICS_CENTER = (980.0, 0.0, 265.0)
ENCLOSURE_SIZE = (276.0, 224.0, 110.0)   # 外廓：托盘 272×220 加壁厚余量
SHELF_X = (880.0, 1070.0)
SHELF_RISER_Y = 95.0                # 支撑柱 y=±95（y 80..110，在箱底 224 宽内）

# ---------------- 动力 / 制动 ----------------
MOTOR_CENTER = (130.0, -162.0, 190.0)
MOTOR_R = 42.0
MOTOR_LEN = 100.0                   # y -212..-112：距纵梁内侧 3mm、电池侧 2mm
MOTOR_PLATE_T = 5.0
BRAKE_DISC_Y = 130.0
BRAKE_DISC_R = 70.0                 # 140mm 碟片：下缘离地 178-70=108 ≥100
BRAKE_DISC_T = 4.0
CALIPER_BOX = (60.0, 26.0, 34.0)    # 卡钳包络 x×y×z，装在碟片正上方
CALIPER_Z = 240.0
BRAKE_CABLE_GUIDE = (420.0, -20.0, 262.0)   # 拉线走向：卡钳顶 → (过电池仓上方) → 踏板枢轴
AXLE_SPROCKET_BOX = 50.0            # 后轴链轮包络（方形），下缘 153 让开 x=0 横梁顶 150

# ---------------- 防撞梁 ----------------
FRONT_BUMPER_X = (1160.0, 1200.0)
REAR_BUMPER_X = (-200.0, -160.0)
BUMPER_HALF_Y = 310.0
BUMPER_Z = (170.0, 210.0)
BUMPER_PLATE_X = (8.0, FRAME_X1, -118.0)   # (厚, 前板 x0, 后板 x0)：贴纵梁端面 (x=1090 / x=-110)

# ---------------- 仪表台 ----------------
DASH_X = 768.0              # 面板后表面 x（前面另 5mm）
DASH_Z = 470.0              # 面板下沿（梁顶 470）
DASH_POST_X = 745.0         # 立柱 x 745..765，落在 x=750 横梁上
DASH_POST_Y = 88.0
DASH_BEAM = (20.0, 216.0, 20.0, 755.0, -108.0, 450.0)  # 横梁包络

# ---------------- 外观概念层（非承重，参考 media/宣传物料/ 红金效果图）----------------
# 只做造型/灯效/覆盖件，不参与承重；check 脚本仍按非承重件核对它的间隙与离地。
# 设计语言：棱面战机/超跑（硬折线 + 金边 + 灯带），全部为平面多边形直纹放样/挤出。
NOSE_X0, NOSE_X1 = 800.0, 1252.0        # 前鼻锥罩 x 范围（前尖到 1252）
SPLITTER = (1128.0, 1262.0, 246.0)      # 前铲 x0, x1, 半宽；金色外沿 z 148..161 + 黑色内板
FENDER_FRONT = (218.0, 230.0)           # 前挡泥板内外半径（要让开 ±25° 转向扫掠 208.3）
FENDER_REAR = (200.0, 212.0)            # 后挡泥板内外半径（折线拱弦中点 187.9，距胎面 10mm）
POD_SECTIONS = [                        # 侧箱 5 点棱面截面 (x, 下外y, 中折y, 中折z, 上外y, 顶z, 底z)，左侧；右侧镜像
    (300.0, 292.0, 316.0, 198.0, 282.0, 238.0, 162.0),   # 内侧面 y=250 让开纵梁外侧 245 / 座椅立柱
    (430.0, 318.0, 348.0, 234.0, 314.0, 296.0, 160.0),
    (560.0, 326.0, 362.0, 258.0, 332.0, 330.0, 160.0),
    (680.0, 322.0, 360.0, 268.0, 338.0, 338.0, 160.0),
    (770.0, 306.0, 344.0, 256.0, 318.0, 322.0, 160.0),
    (830.0, 282.0, 314.0, 226.0, 276.0, 280.0, 162.0),
    (845.0, 266.0, 296.0, 214.0, 260.0, 262.0, 164.0),
]
TRUNK_WALL = 12.0                       # 头盔仓壁厚（原实心后备箱改开口箱体）
HELMET_CENTER = (45.0, 0.0, 530.0)      # 头盔（球 r=88）放在头盔仓内
HELMET_R = 88.0
PAD_CENTER = (45.0, 0.0)                # 无人机停机坪：圆盘 r=140 坐在仓口 z=640 上
PAD_R = 140.0
FIN = dict(x_rear=-150.0, x_front=55.0, tip=(-105.0, 940.0), trail=(-160.0, 840.0),
           z0=640.0, y0=156.0, y1=178.0, lean_deg=12.0)   # 双垂尾：后掠刀形，外倾 12°
THRUSTER = dict(y=135.0, z=300.0, r=58.0, x0=-165.0, x1=-85.0,
                nozzle=(-186.0, -152.0, 48.0), glow_r=40.0, glow_tube=9.0)

# ---------------- 安全带锚点 ----------------
BELT_SHOULDER_Z = 680.0
BELT_LAP_X = SEAT_X0 + 20.0
BELT_LAP_Z = SEAT_Z + 10.0

# ---------------- 约束（与 chassis_design.md 一致）----------------
LIMITS = {
    "wheelbase": (900.0, 1100.0),
    "track": (900.0, 900.0),               # SSF≥1.1 要求 ≥900
    "min_ground_clearance": (100.0, 150.0),
    "seat_height": (350.0, 450.0),
    "overall_length": (1400.0, 1600.0),
    "overall_width_max": 1000.0,
    "overall_height_max": 1100.0,
    "vehicle_mass_no_battery_max": 35.0,
    "static_load_kg": 80.0,
    "design_rider_kg": 15.0,
    "max_rider_kg": 30.0,
    "ssf_min": 1.1,
}

# 乘员质心（座面 390 + 坐姿躯干质心；3 岁坐高≈52–55cm，8 岁≈68cm）
RIDER_POSITIONS = {
    15.0: {"seat_slide": 270.0, "cog": (345.0, 640.0)},
    30.0: {"seat_slide": 330.0, "cog": (360.0, 700.0)},
}

# ---------------- 质量表（估算，用于重心 / SSF 校核）----------------
# (名称, 质量 kg, 质心 x, 质心 z)   — 左右对称件取 y=0
# 几何件（车架/车轴/防滚架/转向杆件等）由 check_vehicle_structure.py 按
# FreeCAD 实体体积×密度回算并与本表对账（±10%）。
MASS_TABLE = [
    ("车架(6061-T6 方管30×30×2.0+角板)", 2.7, 500.0, 135.0),
    ("四轮(14寸充气轮+轮毂)", 6.4, 500.0, WHEEL_R),
    ("车轴(Ø20)+轴承座",   3.1, 229.0, WHEEL_R),   # 实心轴体积×7.85=2.76kg + 轴承座估算 0.34
    ("转向总成",          4.35, 877.0, 272.0),
    ("座椅+靠背+滑轨",     2.2, 370.0, 520.0),
    ("防滚架(Ø25×1.5钢)",  3.25, 150.0, 567.0),
    ("前后防撞梁+支架(铝)", 1.5, 490.0, 190.0),
    ("电池组(24V 10Ah)",  5.0, 190.0, 170.0),
    ("电池仓+压条+吊耳",   1.2, 190.0, 170.0),
    ("电机+电调+链传动",   2.2, 130.0, 190.0),
    ("制动(碟+卡钳+线)",   0.8,  30.0, 200.0),
    ("电控仓+托盘+板卡",   1.7, 980.0, 265.0),
    ("仪表台面板+支架",    0.7, 760.0, 430.0),
    ("踏板+安装板",       1.0, 650.0, 175.0),
    ("后备箱(空)",        0.8,  45.0, 520.0),
    ("四点安全带+锚点",    0.7, 300.0, 500.0),
    ("线束/杂项",         0.6, 500.0, 250.0),
    ("外观概念壳(1.2mm吸塑+停机坪/尾翼/喷口)", 2.1, 560.0, 330.0),
]
BATTERY_MASS = 5.0   # 单独拎出来用于"不含电池"口径
SHELL_MASS_ROW = "外观概念壳(1.2mm吸塑+停机坪/尾翼/喷口)"   # 可拆外观壳单独列账
HELMET_MASS = 1.2    # 头盔属乘员护具/货物，不计整车整备质量


def mass_excluding_shell(mass_table=MASS_TABLE):
    return sum(r[1] for r in mass_table if r[0] != SHELL_MASS_ROW)


def mass_excluding_battery(mass_table=MASS_TABLE):
    """不含电池、不含可拆外观壳的整备质量（对 ≤35kg 基线口径）。"""
    return sum(r[1] for r in mass_table if r[0] != SHELL_MASS_ROW) - BATTERY_MASS


def vehicle_cog(mass_table=MASS_TABLE):
    """整车（含外观壳、不含乘员）质心：返回 (总质量 kg, cx mm, cz mm)。"""
    m = sum(r[1] for r in mass_table)
    cx = sum(r[1] * r[2] for r in mass_table) / m
    cz = sum(r[1] * r[3] for r in mass_table) / m
    return m, cx, cz


def cog_with_rider(rider_kg):
    """带乘员的质心高度（mm）。乘员位置取 RIDER_POSITIONS。"""
    m, cx, cz = vehicle_cog()
    rx, rz = RIDER_POSITIONS[rider_kg]["cog"]
    total = m + rider_kg
    return (m * cz + rider_kg * rz) / total, total


def ssf(rider_kg):
    """静态侧翻系数 SSF = B / (2h)。"""
    h, _ = cog_with_rider(rider_kg)
    return TRACK / (2.0 * h), h


def rail_bending_check(load_kg=LIMITS["static_load_kg"]):
    """车架纵梁简支梁（跨距=轴距，80kg 载荷两根纵梁均摊、跨中集中）弯曲应力粗核。"""
    F = load_kg * 9.81 / 2.0            # 两根纵梁均摊
    L = WHEELBASE
    M = F * L / 4.0                     # N·mm（集中载荷跨中）
    b, h, t = RAIL, RAIL, RAIL_WALL
    I = (b * h ** 3 - (b - 2 * t) * (h - 2 * t) ** 3) / 12.0
    W = I / (h / 2.0)
    sigma = M / W
    # 6061-T6 屈服 240 MPa / 安全系数 3 → 许用 80 MPa
    return sigma, RAIL_YIELD / 3.0


if __name__ == "__main__":
    m, cx, cz = vehicle_cog()
    print(f"整车质量 {m:.1f} kg（含电池+外观壳；不含电池 {m - BATTERY_MASS:.1f} kg；"
          f"不含电池不含外观壳 {mass_excluding_battery():.1f} kg）质心 x={cx:.0f} z={cz:.0f}")
    for rg in (15.0, 30.0):
        s, h = ssf(rg)
        print(f"乘员 {rg:.0f} kg：重心高 {h:.0f} mm → SSF={s:.2f}（目标 ≥{LIMITS['ssf_min']}）")
    sig, allow = rail_bending_check()
    print(f"纵梁弯曲应力 {sig:.1f} MPa ≤ 许用 {allow:.0f} MPa")
