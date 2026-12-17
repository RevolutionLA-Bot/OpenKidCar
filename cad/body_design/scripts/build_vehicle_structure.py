"""干杯一号 整车结构总装（参数化，FreeCAD 无界面）。

所有尺寸/坐标取自 `vehicle_layout.py`（唯一数据源）。
坐标系：原点 = 后轴中心的地面投影；X 向前，Y 向左，Z 向上，单位 mm。
坐标系与 docs/chassis_design.md §6 一致。

包含（15 个分组）：
  frame 车架（6061-T6 铝方管 30×30×2.0 纵梁+5 根横梁+轴位加强板）
  axle 后轴（整轴）+ 前羊角轴（左右短轴）  wheel 四轮
  steer 主销/转向节/转向臂/拉杆/摇臂/转向柱/方向盘
  seat 座垫+靠背+滑轨+立柱 · roll 防滚架（底座横梁+立柱+顶横梁+后斜撑）
  bumper 前后防撞梁 · battery 电池仓（最低，离地 100）· trunk 后备箱
  electronics 电控仓（IP65 箱，前轴上方，托架支撑）
  motor 电机+安装板+链轮 · brake 制动碟（140mm）+卡钳+拉线
  pedal 油门/刹车踏板+安装板 · dash 仪表台面板+横梁+立柱 · belt 四点安全带锚点

用法：freecadcmd cad/body_design/scripts/build_vehicle_structure.py
"""

import os
import sys

import FreeCAD as App
import Part
from FreeCAD import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cad_utils import add_solid, export_model
import vehicle_layout as L

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
OUT = os.path.join(BASE, "vehicle_structure")

doc = App.newDocument("vehicle_structure")
shapes = []
GROUPS = {}          # 分组 → [对象名]，核对脚本按组取包围盒/计算质量


def add(name, shape, group=None):
    shapes.append(shape)
    add_solid(doc, name, shape)
    if group:
        GROUPS.setdefault(group, []).append(name)


def box(name, w, d, h, x, y, z, group=None):
    """w=x 向，d=y 向，h=z 向；(x,y,z) 为最小角。"""
    add(name, Part.makeBox(w, d, h, Vector(x, y, z)), group)


def cyl_z(name, r, x, y, z0, z1, group=None):
    add(name, Part.makeCylinder(r, z1 - z0, Vector(x, y, z0), Vector(0, 0, 1)), group)


def cyl_y(name, r, x, y0, z, length, group=None):
    add(name, Part.makeCylinder(r, length, Vector(x, y0, z), Vector(0, 1, 0)), group)


def rod(name, r, p0, p1, group=None):
    """两点之间的圆柱（杆件/斜撑/拉杆/辐条）。"""
    a, b = Vector(*p0), Vector(*p1)
    d = b - a
    add(name, Part.makeCylinder(r, d.Length, a, d.normalize()), group)


def side_y0(side, y_min_abs, y_max_abs):
    """左右对称件在 y 轴的起始角（左：y_min_abs，右：-y_max_abs）。"""
    return y_min_abs if side > 0 else -y_max_abs


# ================= 1. 车架 =================
for side, tag in ((1, "L"), (-1, "R")):
    y0 = side * L.RAIL_Y - L.RAIL / 2
    box(f"FrameRail_{tag}", L.FRAME_X1 - L.FRAME_X0, L.RAIL, L.RAIL,
        L.FRAME_X0, y0, L.RAIL_Z, "frame")
for x in L.CROSS_X:
    tag = ("n%d" % abs(int(x))) if x < 0 else str(int(x))
    box(f"FrameCross_{tag}", L.RAIL, 2 * L.RAIL_Y - L.RAIL, L.RAIL,
        x - L.RAIL / 2, -(L.RAIL_Y - L.RAIL / 2), L.RAIL_Z, "frame")
# 前后轴位加强板（6mm，贴纵梁外侧面）
for x in (L.FRONT_AXLE_X, L.REAR_AXLE_X):
    for side, tag in ((1, "L"), (-1, "R")):
        y0 = side * (L.RAIL_Y + L.RAIL / 2) if side > 0 else -(L.RAIL_Y + L.RAIL / 2 + L.GUSSET_T)
        box(f"Gusset_{int(x)}_{tag}", 70, L.GUSSET_T, 70,
            x - 35, y0, L.RAIL_Z, "frame")

# ================= 2. 前后桥 + 四轮 =================
cyl_y("Axle_Rear", L.AXLE_R, L.REAR_AXLE_X, -L.TRACK / 2, L.WHEEL_R, L.TRACK, "axle")
for side, st in ((1, "L"), (-1, "R")):
    y0 = side * L.KINGPIN_Y if side > 0 else -(L.TRACK / 2 + L.WHEEL_W / 2)
    cyl_y(f"Axle_Front_{st}", L.AXLE_R, L.FRONT_AXLE_X, y0, L.WHEEL_R,
          L.FRONT_STUB_LEN, "axle")
def build_wheel(tag, st, side, x):
    """14 寸轮：空心胎圈（外径 R、内径 124）+ 金唇/辐条/轮毂 + 红桶 + 中心盖。"""
    R, W = L.WHEEL_R, L.WHEEL_W
    yc = side * L.TRACK / 2
    y_in = side * (L.TRACK / 2 - W / 2)
    y_out = side * (L.TRACK / 2 + W / 2)
    y0 = yc - W / 2
    tire = Part.makeCylinder(R, W, Vector(x, y0, R), Vector(0, 1, 0)).cut(
        Part.makeCylinder(124.0, W, Vector(x, y0, R), Vector(0, 1, 0)))
    add(f"Wheel_{tag}_{st}", tire, "wheel")

    def cyb(r, ya, yb):
        return Part.makeCylinder(r, abs(yb - ya), Vector(x, min(ya, yb), R), Vector(0, 1, 0))

    add(f"RimBarrel_{tag}_{st}", cyb(112.0, y_in + side * 6, y_out - side * 16).cut(
        cyb(96.0, y_in + side * 6, y_out - side * 16)), "wheel")
    add(f"RimBacking_{tag}_{st}", cyb(98.0, y_in + side * 8, y_in + side * 14), "wheel")
    add(f"RimLip_{tag}_{st}", cyb(124.0, y_out - side * 16, y_out - side * 2).cut(
        cyb(100.0, y_out - side * 16, y_out - side * 2)), "wheel")
    y_sp = y_out - side * 16
    for i in range(5):
        sp = Part.makeBox(14, 12, 90, Vector(x - 7, min(y_sp, y_sp - side * 12), R + 24))
        sp.rotate(Vector(x, y_sp, R), Vector(0, 1, 0), 72.0 * i + 18.0)
        add(f"RimSpoke_{tag}_{st}_{i}", sp, "wheel")
    add(f"RimHub_{tag}_{st}", cyb(30.0, y_out - side * 30, y_out - side * 4), "wheel")
    add(f"RimCap_{tag}_{st}", cyb(15.0, y_out - side * 4, y_out), "wheel")


for tag, x in (("Front", L.FRONT_AXLE_X), ("Rear", L.REAR_AXLE_X)):
    for side, st in ((1, "L"), (-1, "R")):
        build_wheel(tag, st, side, x)

# ================= 3. 转向：主销 / 转向节 / 拉杆 / 摇臂 / 转向柱 / 方向盘 =================
for side, st in ((1, "L"), (-1, "R")):
    kx, ky = L.FRONT_AXLE_X, side * L.KINGPIN_Y
    cyl_z(f"Kingpin_{st}", L.KINGPIN_R, kx, ky, L.KINGPIN_Z0, L.KINGPIN_Z1, "steer")
    # 转向节：主销 → 轮内侧（止于轮内侧面，与实心轮模型不重叠）
    y0 = side_y0(side, L.KINGPIN_Y, L.TRACK / 2 - L.WHEEL_W / 2)
    box(f"Knuckle_{st}", 60, L.TRACK / 2 - L.WHEEL_W / 2 - L.KINGPIN_Y, 40,
        kx - 30, y0, L.WHEEL_R - 20, "steer")
    # 转向臂（主销 → 后内）
    box(f"SteerArm_{st}", 70, 14, 20, kx - 70, ky - 7, L.WHEEL_R - 30, "steer")
    # 转向拉杆：转向臂端 → 中央摇臂
    rod(f"TieRod_{st}", L.TIE_ROD_R, (kx - 65, ky, L.WHEEL_R - 20),
        (L.STEER_COL_BOTTOM[0] + 10, side * 45, L.STEER_COL_BOTTOM[2] - 110), "steer")
# 转向摇臂（转向柱底部）+ 下段转向轴（摇臂 ↔ 转向柱底）
pw, pd, ph = L.PITMAN_BOX
box("PitmanArm", pw, pd, ph, L.STEER_COL_BOTTOM[0] - 25, -pd / 2, L.PITMAN_Z, "steer")
rod("SteerShaft", 10, L.STEER_COL_BOTTOM, (L.STEER_COL_BOTTOM[0], 0, L.PITMAN_Z + 10), "steer")
# 转向柱 + 方向盘（轮圈 + 轮毂 + 3 根辐条）
rod("SteeringColumn", 12, L.STEER_COL_BOTTOM, L.STEER_COL_TOP, "steer")
add("SteeringWheel", Part.makeTorus(L.STEER_WHEEL_R, L.STEER_WHEEL_TUBE,
                                    Vector(*L.STEER_COL_TOP),
                                    Vector(*L.STEER_COL_TOP) - Vector(*L.STEER_COL_BOTTOM)),
    "steer")
col_dir = Vector(*L.STEER_COL_BOTTOM) - Vector(*L.STEER_COL_TOP)
col_dir.normalize()
top = Vector(*L.STEER_COL_TOP)
add("SteeringHub", Part.makeCylinder(28, 26, top, col_dir), "steer")
in_plane = Vector(0.865, 0, 0.499)            # 与转向柱轴垂直（在 x-z 平面内）
for i, u in enumerate((in_plane, Vector(0, 1, 0), in_plane * -1.0)):
    rod(f"SteerSpoke_{i}", 7, tuple(top), tuple(top + u * (L.STEER_WHEEL_R - 8)), "steer")
# 转向柱下支座（落在 x=750 横梁上，托住转向柱下部）
xz = L.STEER_SUPPORT_X
z_col = L.STEER_COL_BOTTOM[2] + (L.STEER_COL_BOTTOM[0] - xz) / (
    L.STEER_COL_BOTTOM[0] - L.STEER_COL_TOP[0]) * (L.STEER_COL_TOP[2] - L.STEER_COL_BOTTOM[2])
box("SteerColumnSupport", 30, 40, z_col - (L.RAIL_Z + L.RAIL), xz - 15, -20,
    L.RAIL_Z + L.RAIL, "steer")

# ================= 4. 座椅（座垫 + 靠背 + 滑轨 + 立柱）=================
box("SeatBase", L.SEAT_X1 - L.SEAT_X0, 2 * L.SEAT_HALF_Y, L.SEAT_T,
    L.SEAT_X0, -L.SEAT_HALF_Y, L.SEAT_Z, "seat")
box("SeatBack", L.BACK_X1 - L.BACK_X0, 2 * L.SEAT_HALF_Y, L.BACK_TOP_Z - L.SEAT_Z,
    L.BACK_X0, -L.SEAT_HALF_Y, L.SEAT_Z, "seat")
for side, st in ((1, "L"), (-1, "R")):
    box(f"SeatSlide_{st}", L.SEAT_X1 - L.SEAT_X0, 30, 12,
        L.SEAT_X0, side * 120 - 15, L.SEAT_Z - 12, "seat")
    box(f"SeatPost_{st}", L.RAIL, L.RAIL, L.SEAT_Z - 12 - (L.RAIL_Z + L.RAIL),
        L.SEAT_POST_X, side * L.RAIL_Y - L.RAIL / 2, L.RAIL_Z + L.RAIL, "seat")
# 桶椅造型：座垫侧翼、靠背侧翼、头枕、四点式安全带织带
box("SeatHeadrest", 50, 140, 60, 240, -70, L.BACK_TOP_Z, "seat")
for side, st in ((1, "L"), (-1, "R")):
    box(f"SeatBolsterBase_{st}", 250, 28, 62, 295, side_y0(side, 122, 150), L.SEAT_Z + L.SEAT_T, "seat")
    box(f"SeatBolsterBack_{st}", 30, 30, 250, L.BACK_X1, side_y0(side, 118, 148), 430, "seat")
    rod(f"SeatHarness_{st}", 9, (L.BACK_X1 + 3, side * 55, 690), (470, side * 45, L.SEAT_Z + L.SEAT_T + 8), "seat")
# 安全带下锚点（座椅两侧，2 个，贴座垫侧面）
for side, st in ((1, "L"), (-1, "R")):
    box(f"SeatBeltLap_{st}", 20, 20, 12, L.BELT_LAP_X,
        side_y0(side, L.SEAT_HALF_Y, L.SEAT_HALF_Y + 20), L.BELT_LAP_Z, "belt")

# ================= 5. 防滚架（底座横梁 + 立柱 + 顶横梁 + 后斜撑 + 上锚点）=================
for side, st in ((1, "L"), (-1, "R")):
    # 底座横梁分段（让开中间电池仓）：电池侧面 y=±110 → 纵梁
    y0 = side_y0(side, 110.0, L.RAIL_Y + L.RAIL / 2)
    box(f"RollBaseBar_{st}", L.RAIL, L.RAIL_Y + L.RAIL / 2 - 110.0, L.ROLL_BASE_T,
        L.ROLL_X - L.RAIL / 2, y0, L.ROLL_BASE_Z, "roll")
    z0 = L.ROLL_BASE_Z + L.ROLL_BASE_T
    cyl_z(f"RollPost_{st}", L.ROLL_R, L.ROLL_X, side * L.ROLL_Y, z0, L.ROLL_TOP_Z, "roll")
    rod(f"RollBrace_{st}", L.ROLL_BRACE_R, (L.ROLL_X, side * L.ROLL_Y, L.ROLL_TOP_Z - 40),
        (L.ROLL_BRACE_X, side * L.ROLL_Y, L.ROLL_BRACE_END_Z), "roll")
    box(f"SeatBeltShoulder_{st}", 20, 24, 20, L.ROLL_X - 10,
        side * L.ROLL_Y - 12, L.BELT_SHOULDER_Z, "belt")
cyl_y("RollTop", L.ROLL_R, L.ROLL_X, -L.ROLL_Y, L.ROLL_TOP_Z, 2 * L.ROLL_Y, "roll")

# ================= 6. 前后防撞梁（梁 + 端面连接板 + 支臂，均为面接触）=================
plate_t, front_plate_x, rear_plate_x = L.BUMPER_PLATE_X
for tag, (x0, x1) in (("Front", L.FRONT_BUMPER_X), ("Rear", L.REAR_BUMPER_X)):
    box(f"Bumper_{tag}", x1 - x0, 2 * L.BUMPER_HALF_Y, L.BUMPER_Z[1] - L.BUMPER_Z[0],
        x0, -L.BUMPER_HALF_Y, L.BUMPER_Z[0], "bumper")
    for side, st in ((1, "L"), (-1, "R")):
        if tag == "Front":
            # 端板贴纵梁前端面 x=1090；支臂 1090..1160 抵防撞梁背面
            box(f"BumperPlate_Front_{st}", plate_t, 50, 90, front_plate_x,
                side * L.RAIL_Y - 25, L.RAIL_Z, "bumper")
            box(f"BumperArm_Front_{st}", x0 - (front_plate_x + plate_t), 30, 40,
                front_plate_x + plate_t, side * L.RAIL_Y - 15, L.BUMPER_Z[0], "bumper")
        else:
            # 端板贴纵梁后端面 x=-110；支臂 -160..-118 抵防撞梁背面
            box(f"BumperPlate_Rear_{st}", plate_t, 50, 90, rear_plate_x,
                side * L.RAIL_Y - 25, L.RAIL_Z, "bumper")
            box(f"BumperArm_Rear_{st}", rear_plate_x - x1, 30, 40, x1,
                side * L.RAIL_Y - 15, L.BUMPER_Z[0], "bumper")

# ================= 7. 电池仓（最低，离地 100）+ 吊耳 + 后备箱 =================
bw, bd, bh = L.BATT_SIZE
box("BatteryBox", bw, bd, bh, L.BATT_X0, -bd / 2, L.BATT_BOTTOM_Z, "battery")
box("BatteryStrap", 40, bd + 20, 8, L.BATT_X0 + bw / 2 - 20, -(bd + 20) / 2,
    L.BATT_BOTTOM_Z + bh, "battery")
# 吊耳：贴电池侧面 y=±110，横跨到纵梁顶面 z=150
for side, st in ((1, "L"), (-1, "R")):
    y0 = side_y0(side, bd / 2, L.RAIL_Y)
    box(f"BatteryHanger_{st}", 40, L.RAIL_Y - bd / 2, 8, L.BATT_HANGER_X[0],
        y0, L.RAIL_Z + L.RAIL, "battery")
# 头盔仓：开口箱体（底板 + 前后左右四壁，壁厚 12），仓内放头盔（球 + 面罩）
_tw = L.TRUNK_WALL
box("TrunkFloor", L.TRUNK_X1 - L.TRUNK_X0, 2 * L.TRUNK_HALF_Y, _tw,
    L.TRUNK_X0, -L.TRUNK_HALF_Y, L.TRUNK_Z0, "trunk")
box("TrunkWallRear", _tw, 2 * L.TRUNK_HALF_Y, L.TRUNK_Z1 - L.TRUNK_Z0,
    L.TRUNK_X0, -L.TRUNK_HALF_Y, L.TRUNK_Z0, "trunk")
box("TrunkWallFront", _tw, 2 * L.TRUNK_HALF_Y, L.TRUNK_Z1 - L.TRUNK_Z0,
    L.TRUNK_X1 - _tw, -L.TRUNK_HALF_Y, L.TRUNK_Z0, "trunk")
for side, st in ((1, "L"), (-1, "R")):
    box(f"TrunkWall_{st}", L.TRUNK_X1 - L.TRUNK_X0 - 2 * _tw, _tw,
        L.TRUNK_Z1 - L.TRUNK_Z0, L.TRUNK_X0 + _tw,
        side_y0(side, L.TRUNK_HALF_Y - _tw, L.TRUNK_HALF_Y), L.TRUNK_Z0, "trunk")
# 后备箱立柱：落在 x=-75 后横梁上（y=±125，在箱底 ±150 内）
for side, st in ((1, "L"), (-1, "R")):
    box(f"TrunkPost_{st}", L.RAIL, L.RAIL, L.TRUNK_Z0 - (L.RAIL_Z + L.RAIL),
        L.TRUNK_POST_X - L.RAIL / 2, side * L.TRUNK_POST_Y - L.RAIL / 2,
        L.RAIL_Z + L.RAIL, "trunk")

# ================= 8. 电控仓（IP65 箱，前轴上方，两根托架+支撑柱）=================
ex, ey, ez = L.ENCLOSURE_SIZE
ecx, ecy, ecz = L.ELECTRONICS_CENTER
box("ElectronicsEnclosure", ex, ey, ez, ecx - ex / 2, ecy - ey / 2, ecz - ez / 2,
    "electronics")
ez0 = ecz - ez / 2
for sx in L.SHELF_X:
    for side, st in ((1, "L"), (-1, "R")):
        # 托板：从 y=±80 伸到纵梁中心 y=±230（搭在纵梁顶面 z=150 上，面接触）
        y0 = 80.0 if side > 0 else -L.RAIL_Y
        box(f"EnclosureShelf_{int(sx)}_{st}", 30, L.RAIL_Y - 80.0, 6,
            sx - 15, y0, L.RAIL_Z + L.RAIL, "electronics")
        # 支撑柱：托板顶 z=156 → 箱底 ez0
        box(f"EnclosureRiser_{int(sx)}_{st}", 30, 30, ez0 - (L.RAIL_Z + L.RAIL + 6),
            sx - 15, side * L.SHELF_RISER_Y - 15, L.RAIL_Z + L.RAIL + 6, "electronics")

# ================= 9. 动力（电机）与制动（140mm 碟 + 卡钳 + 拉线）=================
mx, my, mz = L.MOTOR_CENTER
cyl_y("Motor", L.MOTOR_R, mx, my - L.MOTOR_LEN / 2, mz, L.MOTOR_LEN, "motor")
# 电机安装板：贴右纵梁内侧面 y=-215，向内侧伸 5mm 搭在电机壳体上（y -215..-210）
box("MotorMountPlate", 8, L.MOTOR_PLATE_T, 80, mx - 4, -(L.RAIL_Y - L.RAIL / 2),
    150, "motor")
# 链传动：电机轴 → 后轴链轮（示意盒体）
box("MotorSprocket", 40, 12, 40, mx - 20, my + 20, mz - 20, "motor")
sp = L.AXLE_SPROCKET_BOX
box("AxleSprocket", sp, 10, sp, -sp / 2, -137.0, L.WHEEL_R - sp / 2, "motor")
# 制动碟（后轴 y=+130）+ 卡钳
cyl_y("BrakeDisc", L.BRAKE_DISC_R, L.REAR_AXLE_X, L.BRAKE_DISC_Y - L.BRAKE_DISC_T / 2,
      L.WHEEL_R, L.BRAKE_DISC_T, "brake")
cx_, cy_, cz_ = L.CALIPER_BOX
box("BrakeCaliper", cx_, cy_, cz_, L.REAR_AXLE_X - cx_ / 2, L.BRAKE_DISC_Y - cy_ / 2,
    L.CALIPER_Z, "brake")
# 刹车拉线两段：卡钳顶 → 过电池仓上方的导向点 → 刹车踏板枢轴（右侧）
_c0 = (L.REAR_AXLE_X, L.BRAKE_DISC_Y, L.CALIPER_Z + cz_ / 2)
_c1 = (L.PEDAL_PIVOT_X, -L.PEDAL_Y, L.PEDAL_PIVOT_Z + 25)
rod("BrakeCable_A", 3, _c0, L.BRAKE_CABLE_GUIDE, "brake")
rod("BrakeCable_B", 3, L.BRAKE_CABLE_GUIDE, _c1, "brake")

# ================= 10. 踏板（左油门 / 右刹车）+ 安装板 =================
box("PedalMountPlate", L.PEDAL_PLATE_X1 - L.PEDAL_PLATE_X0, 2 * L.RAIL_Y, L.PEDAL_PLATE_T,
    L.PEDAL_PLATE_X0, -L.RAIL_Y, L.RAIL_Z + L.RAIL, "pedal")
zb = L.RAIL_Z + L.RAIL + L.PEDAL_PLATE_T
for side, st in ((1, "Throttle"), (-1, "Brake")):
    py = side * L.PEDAL_Y
    rod(f"PedalArm_{st}", 8, (L.PEDAL_PIVOT_X, py, L.PEDAL_PIVOT_Z),
        (L.PEDAL_PIVOT_X - L.PEDAL_LEN, py, L.PEDAL_PIVOT_Z - 30), "pedal")
    box(f"PedalPad_{st}", 12, L.PEDAL_W, 90, L.PEDAL_PIVOT_X - L.PEDAL_LEN - 6,
        py - L.PEDAL_W / 2, L.PEDAL_PIVOT_Z - 75, "pedal")
    box(f"PedalPivot_{st}", 20, 20, L.PEDAL_PIVOT_Z + 30 - zb,
        L.PEDAL_PIVOT_X - 10, py - 10, zb, "pedal")

# ================= 11. 仪表台（面板 + 横梁 + 立柱，立柱落在 x=750 横梁上）=================
box("DashboardPanel", 5, 200, 70, L.DASH_X, -100, L.DASH_Z, "dash")
bw_, bd_, bh_, bx_, by_, bz_ = L.DASH_BEAM
box("DashboardBeam", bw_, bd_, bh_, bx_, by_, bz_, "dash")
for side, st in ((1, "L"), (-1, "R")):
    box(f"DashboardPost_{st}", 20, 20, L.DASH_Z - (L.RAIL_Z + L.RAIL), L.DASH_POST_X,
        side * L.DASH_POST_Y - 10, L.RAIL_Z + L.RAIL, "dash")
box("DashScreenBezel", 10, 78, 50, 760, -39, L.DASH_Z + 70, "dash")
box("DashScreen", 4, 64, 36, 756, -32, L.DASH_Z + 77, "dash")

# ================= 12. 外观概念层（非承重，参考 media/宣传物料/ 红金效果图）=================
import math


def loft_x(stations):
    """沿 X 放样的闭合截面：[(x, y_half_bottom, z_bottom, y_half_top, z_top), ...]。"""
    wires = []
    for x, wb, zb, wt, zt in stations:
        pts = [(-wb, zb), (wb, zb), (wt, zt), (-wt, zt)]
        wires.append(Part.makePolygon([Vector(x, y, z) for y, z in pts] +
                                      [Vector(x, pts[0][0], pts[0][1])]))
    return Part.makeLoft(wires, True, False)   # 过截面的光滑 B 样条曲面


# 前鼻锥罩（11 段截面逼近曲面，盖住电控仓上方底 ≥330 留 10mm；前伸到 x=1240）
_NOSE_SECS = [
    (L.NOSE_X0, 172, 318, 152, 452),
    (870.0, 160, 332, 146, 462),
    (980.0, 146, 336, 122, 432),
    (1118.0, 118, 330, 92, 388),
    (1150.0, 102, 288, 76, 346),
    (1200.0, 62, 236, 48, 286),
    (L.NOSE_X1, 26, 186, 16, 226),
]
add("ShellNose", loft_x(_NOSE_SECS), "shell")
# 鼻锥金色中脊条（贴着鼻锥顶面曲线）
add("ShellNoseStripe", loft_x([(x, 16, zt - 3, 16, zt + 5) for x, _wb, _zb, _wt, zt in _NOSE_SECS]), "shell")
# 前铲（金色/黑底，x 1150..1245，z 148..160）
_sx0, _sx1, _sy = L.SPLITTER
box("ShellSplitter", _sx1 - _sx0, 2 * _sy, 12, _sx0, -_sy, 148, "shell")
# 前大灯（自发光灯条，贴在鼻锥前侧两翼）
for side, st in ((1, "L"), (-1, "R")):
    box(f"ShellHeadLight_{st}", 64, 30, 12, 1162, side_y0(side, 58, 88), 236, "shell")
# 前鼻锥支座：落在电控仓托板（x 865..895）顶面 z=156 → 鼻锥底面 330
for side, st in ((1, "L"), (-1, "R")):
    box(f"ShellNoseMount_{st}", 16, 16, 335 - 156, 879,
        side_y0(side, 200, 216), 156, "shell")

# 侧箱（放样，左侧 + 镜像右侧）+ 侧蓝色灯带 + 支座
_pod_l = None
_wires = []
for x, y0, y1, z0, z1 in L.POD_SECTIONS:
    pts = [(y0, z0), (y1, z0), (y1, z1), (y0, z1)]
    _wires.append(Part.makePolygon([Vector(x, y, z) for y, z in pts] +
                                   [Vector(x, pts[0][0], pts[0][1])]))
_pod_l = Part.makeLoft(_wires, True, False)   # 光滑样条放样
add("ShellSidePod_L", _pod_l, "shell")
add("ShellSidePod_R", _pod_l.mirror(Vector(0, 0, 0), Vector(0, 1, 0)), "shell")
for side, st in ((1, "L"), (-1, "R")):
    box(f"ShellSideLed_{st}", 160, 8, 12, 540, side_y0(side, 359, 367), 296, "shell")
    box(f"ShellPodMount_{st}", 30, 46, 10, 470, side_y0(side, 240, 286), L.RAIL_Z + L.RAIL, "shell")

# 挡泥板（半环：外柱 − 内柱，再切掉 z<190）
for tag, wx, r_in, r_out in (("Front", L.FRONT_AXLE_X, *L.FENDER_FRONT),
                             ("Rear", L.REAR_AXLE_X, *L.FENDER_REAR)):
    for side, st in ((1, "L"), (-1, "R")):
        y0 = side * L.TRACK / 2 - 44
        outer = Part.makeCylinder(r_out, 88, Vector(wx, y0, L.WHEEL_R), Vector(0, 1, 0))
        inner = Part.makeCylinder(r_in, 88, Vector(wx, y0, L.WHEEL_R), Vector(0, 1, 0))
        keep = Part.makeBox(2 * r_out + 20, 88, r_out + 20,
                            Vector(wx - r_out - 10, y0, L.FENDER_CUT_Z))
        add(f"ShellFender_{tag}_{st}", outer.cut(inner).common(keep), "shell")

# 无人机停机坪（坐在头盔仓口 z=640 上）：红圆盘 + 白环 + 白色 "H"（干杯一号徽标）
_px, _py = L.PAD_CENTER
add("PadBase", Part.makeCylinder(L.PAD_R, 14, Vector(_px, _py, L.TRUNK_Z1), Vector(0, 0, 1)), "shell")
add("PadRing", Part.makeCylinder(132, 6, Vector(_px, _py, 654), Vector(0, 0, 1)).cut(
    Part.makeCylinder(110, 6, Vector(_px, _py, 654), Vector(0, 0, 1))), "shell")
box("PadH_L", 14, 76, 6, _px - 35, -38, 654, "shell")
box("PadH_R", 14, 76, 6, _px + 21, -38, 654, "shell")
box("PadH_C", 42, 14, 6, _px - 21, -7, 654, "shell")

# 头盔 + 深色面罩（放在头盔仓内）
add("Helmet", Part.makeSphere(L.HELMET_R, Vector(*L.HELMET_CENTER)), "shell")
add("HelmetVisor", Part.makeSphere(L.HELMET_R + 2.0, Vector(*L.HELMET_CENTER)).common(
    Part.makeBox(100, 128, 68, Vector(L.HELMET_CENTER[0] + 10, -64, L.HELMET_CENTER[2] - 30))), "shell")

# 双垂尾（放样楔形板，坐在头盔仓顶面 y 143..167）
_fin_pts = [(-86.0, 640.0), (45.0, 640.0), (-55.0, 905.0), (-150.0, 872.0)]
for side, st in ((1, "L"), (-1, "R")):
    y0 = side_y0(side, 143.0, 167.0)
    wire = Part.makePolygon([Vector(x, y0, z) for x, z in _fin_pts] +
                            [Vector(_fin_pts[0][0], y0, _fin_pts[0][1])])
    add(f"ShellFin_{st}", Part.Face(wire).extrude(Vector(0, 24, 0)), "shell")

# 尾部双 LED 喷口：筒体 + 黑喷管 + 自发光蓝环
_t = L.THRUSTER
for side, st in ((1, "L"), (-1, "R")):
    cy = side * _t["y"]
    add(f"ShellThruster_{st}", Part.makeCylinder(_t["r"], _t["x1"] - _t["x0"],
        Vector(_t["x0"], cy, _t["z"]), Vector(1, 0, 0)), "shell")
    add(f"ShellThrusterNozzle_{st}", Part.makeCylinder(_t["nozzle"][2], _t["nozzle"][1] - _t["nozzle"][0],
        Vector(_t["nozzle"][0], cy, _t["z"]), Vector(1, 0, 0)), "shell")
    add(f"ShellThrusterGlow_{st}", Part.makeTorus(_t["glow_r"], _t["glow_tube"],
        Vector(_t["nozzle"][0] + 2, cy, _t["z"]), Vector(1, 0, 0)), "shell")

# 尾灯（头盔仓后壁外侧，红色自发光）
for side, st in ((1, "L"), (-1, "R")):
    box(f"ShellTailLight_{st}", 6, 64, 14, L.TRUNK_X0 - 6, side_y0(side, 60, 124), 560, "shell")

# ================= 13. 前悬架（绞牙减震：纵梁顶 → 主销上段，仅前轮）=================
for side, st in ((1, "L"), (-1, "R")):
    p_up = Vector(L.FRONT_AXLE_X, side * 248.0, 152.0)
    p_low = Vector(L.FRONT_AXLE_X, side * 380.0, 240.0)
    rod(f"SuspensionShock_{st}", 10, tuple(p_up), tuple(p_low), "suspension")
    axis = p_low - p_up
    n = Vector(axis); n.normalize()
    for i in range(6):
        c = p_up + axis * (0.28 + 0.10 * i)
        add(f"SuspensionSpring_{st}_{i}", Part.makeTorus(21.0, 5.5, c, n), "suspension")

# ================= 导出 =================
export_model(doc, OUT, "vehicle_structure", shapes, stl_deflection=0.8)

bb = Part.makeCompound(shapes).BoundBox
print("VALID", all(s.isValid() for s in shapes),
      "OBJECTS", len(shapes),
      "BBOX x[%.0f,%.0f] y[%.0f,%.0f] z[%.0f,%.0f]" % (bb.XMin, bb.XMax, bb.YMin, bb.YMax, bb.ZMin, bb.ZMax),
      "GROUPS", len(GROUPS))
with open(os.path.join(OUT, "groups.txt"), "w", encoding="utf-8") as fh:
    for g, names in GROUPS.items():
        fh.write("%s: %s\n" % (g, ",".join(names)))
