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
# 靠背：下宽上窄的棱面桶椅背（底部 245..285 × ±165，顶部 252..285 × ±120）
add("SeatBack", Part.makeLoft([
    Part.makePolygon([Vector(L.BACK_X0, -L.SEAT_HALF_Y, L.SEAT_Z), Vector(L.BACK_X1, -L.SEAT_HALF_Y, L.SEAT_Z),
                      Vector(L.BACK_X1, L.SEAT_HALF_Y, L.SEAT_Z), Vector(L.BACK_X0, L.SEAT_HALF_Y, L.SEAT_Z),
                      Vector(L.BACK_X0, -L.SEAT_HALF_Y, L.SEAT_Z)]),
    Part.makePolygon([Vector(L.BACK_X0 + 7, -120.0, L.BACK_TOP_Z), Vector(L.BACK_X1, -120.0, L.BACK_TOP_Z),
                      Vector(L.BACK_X1, 120.0, L.BACK_TOP_Z), Vector(L.BACK_X0 + 7, 120.0, L.BACK_TOP_Z),
                      Vector(L.BACK_X0 + 7, -120.0, L.BACK_TOP_Z)]),
], True, True), "seat")
for side, st in ((1, "L"), (-1, "R")):
    box(f"SeatSlide_{st}", L.SEAT_X1 - L.SEAT_X0, 30, 12,
        L.SEAT_X0, side * 120 - 15, L.SEAT_Z - 12, "seat")
    box(f"SeatPost_{st}", L.RAIL, L.RAIL, L.SEAT_Z - 12 - (L.RAIL_Z + L.RAIL),
        L.SEAT_POST_X, side * L.RAIL_Y - L.RAIL / 2, L.RAIL_Z + L.RAIL, "seat")
# 桶椅造型：座垫侧翼、靠背侧翼、头枕、四点式安全带织带
add("SeatHeadrest", Part.makeLoft([
    Part.makePolygon([Vector(248, -70, L.BACK_TOP_Z), Vector(290, -70, L.BACK_TOP_Z),
                      Vector(290, 70, L.BACK_TOP_Z), Vector(248, 70, L.BACK_TOP_Z),
                      Vector(248, -70, L.BACK_TOP_Z)]),
    Part.makePolygon([Vector(248, -50, L.BACK_TOP_Z + 66), Vector(288, -50, L.BACK_TOP_Z + 66),
                      Vector(288, 50, L.BACK_TOP_Z + 66), Vector(248, 50, L.BACK_TOP_Z + 66),
                      Vector(248, -50, L.BACK_TOP_Z + 66)]),
], True, True), "seat")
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
# 设计语言：棱面战机/超跑——硬折线、金边饰条、自发光灯带；全部由平面多边形直纹放样/挤出构成，
# 不用 B 样条（避免样条过冲造成的鼓包/褶皱高光）。
import math


def prism_xz(pts_xz, y0, y1):
    """XZ 平面多边形沿 Y 挤出（y0 < y1）。"""
    w = Part.makePolygon([Vector(x, y0, z) for x, z in pts_xz] +
                         [Vector(pts_xz[0][0], y0, pts_xz[0][1])])
    return Part.Face(w).extrude(Vector(0, y1 - y0, 0))


def prism_xy(pts_xy, z0, z1):
    w = Part.makePolygon([Vector(x, y, z0) for x, y in pts_xy] +
                         [Vector(pts_xy[0][0], pts_xy[0][1], z0)])
    return Part.Face(w).extrude(Vector(0, 0, z1 - z0))


def prism_yz(pts_yz, x0, x1):
    w = Part.makePolygon([Vector(x0, y, z) for y, z in pts_yz] +
                         [Vector(x0, pts_yz[0][0], pts_yz[0][1])])
    return Part.Face(w).extrude(Vector(x1 - x0, 0, 0))


def loft_x(stations):
    """沿 X 直纹放样：每站 (x, [(y, z), ...]) 闭合多边形截面 → 棱面壳体。"""
    wires = [Part.makePolygon([Vector(x, y, z) for y, z in pts] +
                              [Vector(x, pts[0][0], pts[0][1])]) for x, pts in stations]
    return Part.makeLoft(wires, True, True)


def loft_y(sections):
    wires = [Part.makePolygon([Vector(x, y, z) for x, z in pts] +
                              [Vector(pts[0][0], y, pts[0][1])]) for y, pts in sections]
    return Part.makeLoft(wires, True, True)


def face_strip(sections, f0, f1, ref, out_n=2.2, in_n=1.5):
    """折面 A→B 上的凸起饰条（灯带/金边）：sections = [(x, ay, az, by, bz), ...]，
    ref 为实体内部参考点（定外法线方向）。"""
    st = []
    for x, ay, az, by, bz in sections:
        dy, dz = by - ay, bz - az
        ln = math.hypot(dy, dz)
        ny, nz = dz / ln, -dy / ln
        if ny * ((ay + by) / 2 - ref[0]) + nz * ((az + bz) / 2 - ref[1]) < 0:
            ny, nz = -ny, -nz
        pa = (ay + dy * f0, az + dz * f0)
        pb = (ay + dy * f1, az + dz * f1)
        st.append((x, [(pa[0] - ny * in_n, pa[1] - nz * in_n), (pb[0] - ny * in_n, pb[1] - nz * in_n),
                       (pb[0] + ny * out_n, pb[1] + nz * out_n), (pa[0] + ny * out_n, pa[1] + nz * out_n)]))
    return loft_x(st)


def bar_yz(y0, z0, y1, z1, thick, x0, x1):
    """YZ 平面内 (y0,z0)→(y1,z1) 的斜条，沿 X 挤出。"""
    dy, dz = y1 - y0, z1 - z0
    ln = math.hypot(dy, dz)
    ny, nz = -dz / ln * thick / 2, dy / ln * thick / 2
    return prism_yz([(y0 + ny, z0 + nz), (y1 + ny, z1 + nz), (y1 - ny, z1 - nz), (y0 - ny, z0 - nz)], x0, x1)


def oct_pts(cx, cy, ax, ay, ch):
    return [(cx - ax + ch, cy - ay), (cx + ax - ch, cy - ay), (cx + ax, cy - ay + ch),
            (cx + ax, cy + ay - ch), (cx + ax - ch, cy + ay), (cx - ax + ch, cy + ay),
            (cx - ax, cy + ay - ch), (cx - ax, cy - ay + ch)]


# ---- 12.1 前鼻锥（7 点棱面截面：脊顶 → 肩折线 → 舷折线 → 底；前尖低趴）----
_NOSE = [   # x, 半宽 w, 舷高 zc, 肩半宽 ys, 肩高 zs, 脊高 zt, 底半宽 wb, 底高 zb
    (800.0, 176.0, 404.0, 106.0, 442.0, 472.0, 132.0, 330.0),
    (870.0, 170.0, 384.0, 102.0, 432.0, 460.0, 126.0, 324.0),
    (980.0, 158.0, 352.0, 94.0, 402.0, 426.0, 116.0, 324.0),
    (1080.0, 142.0, 312.0, 84.0, 356.0, 380.0, 104.0, 324.0),
    (1120.0, 132.0, 292.0, 78.0, 332.0, 354.0, 98.0, 322.0),
    (1160.0, 118.0, 262.0, 68.0, 296.0, 314.0, 86.0, 232.0),
    (1200.0, 98.0, 230.0, 56.0, 258.0, 270.0, 68.0, 214.0),
    (1232.0, 70.0, 204.0, 40.0, 226.0, 236.0, 46.0, 188.0),
    (1252.0, 34.0, 188.0, 20.0, 200.0, 206.0, 22.0, 172.0),
]


def _nose_at(x):
    for i in range(len(_NOSE) - 1):
        a, b = _NOSE[i], _NOSE[i + 1]
        if a[0] <= x <= b[0]:
            t = (x - a[0]) / (b[0] - a[0])
            return [a[k] + (b[k] - a[k]) * t for k in range(1, 8)]
    raise ValueError("nose x out of range: %s" % x)


def _nose_poly(w, zc, ys, zs, zt, wb, zb):
    return [(0.0, zt), (ys, zs), (w, zc), (wb, zb), (-wb, zb), (-w, zc), (-ys, zs)]


add("ShellNose", loft_x([(x, _nose_poly(w, zc, ys, zs, zt, wb, zb))
                         for x, w, zc, ys, zs, zt, wb, zb in _NOSE]), "shell")
# 金色中脊条 + 机盖两条金色 V 饰条（沿肩折线）
add("ShellNoseStripe", loft_x([(x, [(-9.0, zt - 2.0), (9.0, zt - 2.0), (9.0, zt + 2.5), (-9.0, zt + 2.5)])
                               for x, _w, _zc, _ys, _zs, zt, _wb, _zb in _NOSE]), "shell")
_hood = []
for x, w, zc, ys, zs, zt, wb, zb in _NOSE:
    _hood.append((x, [(0.40 * ys, zt - 0.60 * (zt - zs) - 1.5), (0.62 * ys, zt - 0.38 * (zt - zs) - 1.5),
                      (0.62 * ys, zt - 0.38 * (zt - zs) + 2.0), (0.40 * ys, zt - 0.60 * (zt - zs) + 2.0)]))
_hood_s = loft_x(_hood)
add("ShellHoodTrim_L", _hood_s, "shell")
add("ShellHoodTrim_R", _hood_s.mirror(Vector(0, 0, 0), Vector(0, 1, 0)), "shell")
# 前大灯：鼻锥前段两侧折面上的斜切发光灯带
_hl_secs = []
for x in (1146.0, 1172.0, 1198.0, 1220.0):
    w, zc, ys, zs, _zt, _wb, _zb = _nose_at(x)
    _hl_secs.append((x, ys, zs, w, zc))
_hl_s = face_strip(_hl_secs, 0.34, 0.74, ref=(0.0, 250.0), out_n=2.6, in_n=1.5)
add("ShellHeadLight_L", _hl_s, "shell")
add("ShellHeadLight_R", _hl_s.mirror(Vector(0, 0, 0), Vector(0, 1, 0)), "shell")
# 前铲：金色外沿 + 黑色内板（箭头形，前尖 = SPLITTER x1）
_sx0, _sx1, _sy = L.SPLITTER
add("ShellSplitterTrim", prism_xy([(_sx0 + 2, _sy), (_sx0 + 77, _sy), (_sx1 - 16, 130.0), (_sx1, 0.0),
                                   (_sx1 - 16, -130.0), (_sx0 + 77, -_sy), (_sx0 + 2, -_sy)], 148, 161), "shell")
add("ShellSplitter", prism_xy([(_sx0 + 14, _sy - 22), (_sx0 + 70, _sy - 20), (_sx1 - 30, 120.0), (_sx1 - 16, 0.0),
                               (_sx1 - 30, -120.0), (_sx0 + 70, -(_sy - 20)), (_sx0 + 14, -(_sy - 22))], 148, 164), "shell")
# 前后防撞梁护套（棱面红壳，内腔比防撞梁大 2mm，开口朝车体，不碰梁）
add("ShellBumperFront", prism_xz([(1161.0, 165.0), (1206.0, 165.0), (1216.0, 190.0), (1204.0, 216.0),
                                  (1161.0, 216.0)], -318, 318).cut(
    Part.makeBox(44, 624, 44, Vector(1159.0, -312.0, 168.0))), "shell")
add("ShellBumperRear", prism_xz([(-160.0, 165.0), (-206.0, 165.0), (-216.0, 190.0), (-204.0, 216.0),
                                 (-160.0, 216.0)], -318, 318).cut(
    Part.makeBox(46, 624, 44, Vector(-205.0, -312.0, 168.0))), "shell")
box("ShellBumperFrontTrim", 7, 520, 8, 1212.0, -260.0, 186.0, "shell")
box("ShellBumperRearTrim", 7, 520, 8, -219.0, -260.0, 186.0, "shell")
# 鼻锥两侧金色小翼（canard）
_can = prism_xy([(1136.0, 112.0), (1184.0, 100.0), (1160.0, 196.0), (1122.0, 192.0)], 250, 262)
add("ShellCanard_L", _can, "shell")
add("ShellCanard_R", _can.mirror(Vector(0, 0, 0), Vector(0, 1, 0)), "shell")
# 前鼻锥支座：落在电控仓托板（x 865..895）顶面 z=156 → 鼻锥底
for side, st in ((1, "L"), (-1, "R")):
    box(f"ShellNoseMount_{st}", 16, 16, 335 - 156, 879, side_y0(side, 200, 216), 156, "shell")

# ---- 12.2 侧箱（5 点棱面截面：内壁 y=250 → 下外折 → 中折(最宽) → 上折 → 顶面）----
def _pod_poly(yob, yow, zm, yot, zt, zb):
    return [(250.0, zb), (yob, zb), (yow, zm), (yot, zt), (250.0, zt)]


def _pod_at(x):
    P = L.POD_SECTIONS
    for i in range(len(P) - 1):
        a, b = P[i], P[i + 1]
        if a[0] <= x <= b[0]:
            t = (x - a[0]) / (b[0] - a[0])
            return [a[k] + (b[k] - a[k]) * t for k in range(1, 7)]
    raise ValueError("pod x out of range: %s" % x)


_pod_l = loft_x([(x, _pod_poly(yob, yow, zm, yot, zt, zb))
                 for x, yob, yow, zm, yot, zt, zb in L.POD_SECTIONS])
add("ShellSidePod_L", _pod_l, "shell")
add("ShellSidePod_R", _pod_l.mirror(Vector(0, 0, 0), Vector(0, 1, 0)), "shell")
# 顶缘金饰条 + 下缘金饰条
_pt_s = loft_x([(x, [(yot - 16.0, zt - 1.5), (yot, zt - 1.5), (yot, zt + 2.2), (yot - 16.0, zt + 2.2)])
                for x, _yob, _yow, _zm, yot, zt, _zb in L.POD_SECTIONS])
_pl_s = face_strip([(x, yob, zb, yow, zm) for x, yob, yow, zm, _yot, _zt, zb in L.POD_SECTIONS],
                   0.02, 0.16, ref=(250.0, 200.0), out_n=2.2, in_n=1.5)
for nm, shp in (("ShellPodTrimTop", _pt_s), ("ShellPodTrimLo", _pl_s)):
    add(nm + "_L", shp, "shell")
    add(nm + "_R", shp.mirror(Vector(0, 0, 0), Vector(0, 1, 0)), "shell")
# 侧蓝色斜灯带（上外折面）
_led_secs = []
for x in (490.0, 540.0, 600.0, 670.0):
    yob, yow, zm, yot, zt, zb = _pod_at(x)
    _led_secs.append((x, yow, zm, yot, zt))
_led_s = face_strip(_led_secs, 0.10, 0.44, ref=(250.0, 300.0), out_n=2.2, in_n=1.2)
add("ShellSideLed_L", _led_s, "shell")
add("ShellSideLed_R", _led_s.mirror(Vector(0, 0, 0), Vector(0, 1, 0)), "shell")
# 侧箱前进气口（深色）+ 支座
for side, st in ((1, "L"), (-1, "R")):
    box(f"ShellPodIntake_{st}", 7, 36, 36, 296, side_y0(side, 262, 298), 180, "shell")
    box(f"ShellPodMount_{st}", 30, 46, 10, 470, side_y0(side, 240, 286), L.RAIL_Z + L.RAIL, "shell")

# ---- 12.3 挡泥板：棱面拱（5 段折线拱）；红壳 + 顶缘金线 + 外侧金线 ----
def fender_arch(wx, r0, r1, y0, y1):
    ang = (15.0, 50.0, 90.0, 130.0, 165.0)
    outer = [(wx + r1 * math.cos(math.radians(a)), L.WHEEL_R + r1 * math.sin(math.radians(a))) for a in ang]
    inner = [(wx + r0 * math.cos(math.radians(a)), L.WHEEL_R + r0 * math.sin(math.radians(a))) for a in ang]
    return prism_xz(outer + inner[::-1], y0, y1)


for tag, wx, r_in, r_out in (("Front", L.FRONT_AXLE_X, *L.FENDER_FRONT),
                             ("Rear", L.REAR_AXLE_X, *L.FENDER_REAR)):
    for side, st in ((1, "L"), (-1, "R")):
        y_in = side * L.TRACK / 2 - 44.0
        y_out = y_in + 88.0
        y_face0, y_face1 = (y_out - 3.0, y_out) if side > 0 else (y_in, y_in + 3.0)   # 外侧 3mm 金线
        add(f"ShellFender_{tag}_{st}", fender_arch(wx, r_in, r_out, y_in, y_out), "shell")
        add(f"ShellFenderEdge_{tag}_{st}", fender_arch(wx, r_out - 8.0, r_out, y_face0, y_face1), "shell")

# ---- 12.4 后甲板：八边形停机坪平台（金边）+ 圆盘停机坪 + H 徽标 + 侧翼片 + 尾唇 ----
add("ShellDeckFrame", prism_xy(oct_pts(45.0, 0.0, 158.0, 158.0, 52.0), 640, 666).cut(
    Part.makeCylinder(142, 30, Vector(45.0, 0.0, 638), Vector(0, 0, 1))), "shell")
add("ShellDeckTrim", prism_xy(oct_pts(45.0, 0.0, 158.0, 158.0, 52.0), 666, 670).cut(
    prism_xy(oct_pts(45.0, 0.0, 142.0, 142.0, 46.0), 660, 680)), "shell")
_wl = prism_xy([(-98.0, 158.0), (80.0, 158.0), (52.0, 222.0), (-72.0, 222.0)], 640, 656)
add("ShellWinglet_L", _wl, "shell")
add("ShellWinglet_R", _wl.mirror(Vector(0, 0, 0), Vector(0, 1, 0)), "shell")
add("ShellRearLip", prism_xz([(-134.0, 640.0), (-112.0, 640.0), (-126.0, 694.0), (-140.0, 694.0)], -140, 140), "shell")
add("ShellRearLipTrim", prism_xz([(-126.0, 694.0), (-140.0, 694.0), (-141.0, 699.0), (-127.0, 699.0)], -142, 142), "shell")
# 无人机停机坪（坐在头盔仓口 z=640 上）：红盘 + 金环 + 白环 + 白色 "H"
_px, _py = L.PAD_CENTER
add("PadBase", Part.makeCylinder(L.PAD_R, 16, Vector(_px, _py, L.TRUNK_Z1), Vector(0, 0, 1)), "shell")
add("PadGoldRing", Part.makeCylinder(L.PAD_R, 6, Vector(_px, _py, 656), Vector(0, 0, 1)).cut(
    Part.makeCylinder(118, 6, Vector(_px, _py, 656), Vector(0, 0, 1))), "shell")
add("PadRing", Part.makeCylinder(110, 4, Vector(_px, _py, 656), Vector(0, 0, 1)).cut(
    Part.makeCylinder(96, 4, Vector(_px, _py, 656), Vector(0, 0, 1))), "shell")
box("PadH_L", 14, 76, 4, _px - 35, -38, 656, "shell")
box("PadH_R", 14, 76, 4, _px + 21, -38, 656, "shell")
box("PadH_C", 42, 14, 4, _px - 21, -7, 656, "shell")
# 头盔 + 深色面罩（放在头盔仓内）
add("Helmet", Part.makeSphere(L.HELMET_R, Vector(*L.HELMET_CENTER)), "shell")
add("HelmetVisor", Part.makeSphere(L.HELMET_R + 2.0, Vector(*L.HELMET_CENTER)).common(
    Part.makeBox(100, 128, 68, Vector(L.HELMET_CENTER[0] + 10, -64, L.HELMET_CENTER[2] - 30))), "shell")

# ---- 12.5 头盔仓包覆（折面侧板/尾板 + 尾灯人字条 + 金条）----
# 侧板：5 点折面沿 X 放样，在斜撑经过的 x 0..110 处收腰（y≤161 让开斜撑 y164..186），前后外鼓
for side, st in ((1, "L"), (-1, "R")):
    def _sp(yo_b, yo_m, zm, yo_t, zt, zb=400.0):
        return [(150.0, zb), (yo_b, zb), (yo_m, zm), (yo_t, zt), (150.0, zt + 10.0)]
    _ts = loft_x([
        (-102.0, _sp(162.0, 172.0, 520.0, 158.0, 640.0)),
        (-30.0, _sp(168.0, 180.0, 540.0, 160.0, 648.0)),
        (45.0, _sp(157.0, 161.0, 510.0, 157.0, 636.0)),
        (100.0, _sp(157.0, 161.0, 520.0, 158.0, 642.0)),
        (130.0, _sp(166.0, 176.0, 540.0, 162.0, 648.0)),
        (190.0, _sp(160.0, 170.0, 520.0, 158.0, 636.0)),
    ])
    add(f"ShellTrunkSide_{st}", _ts if side > 0 else _ts.mirror(Vector(0, 0, 0), Vector(0, 1, 0)), "shell")
add("ShellRearFascia", prism_yz([(-150.0, 392.0), (150.0, 392.0), (150.0, 566.0), (118.0, 652.0),
                                 (-118.0, 652.0), (-150.0, 566.0)], -114.0, -95.0), "shell")
box("ShellFasciaTrim", 5, 224, 12, -118.0, -112.0, 598.0, "shell")
for side, st in ((1, "L"), (-1, "R")):
    for nm, z1 in (("Up", 584.0), ("Dn", 508.0)):
        add(f"ShellTailLight_{st}_{nm}", bar_yz(side * 56.0, 546.0, side * 122.0, z1, 15.0, -118.0, -112.0), "shell")

# ---- 12.6 双垂尾（后掠刀形，外倾 12°）+ 金色前缘 ----
_fin_pts = [(-165.0, 640.0), (75.0, 640.0), (-95.0, 1000.0), (-170.0, 880.0)]
_fin_trim = [(75.0, 640.0), (-95.0, 1000.0), (-109.5, 993.2), (60.5, 633.2)]
for side, st in ((1, "L"), (-1, "R")):
    y0 = side_y0(side, 156.0, 178.0)
    fin = prism_xz(_fin_pts, y0, y0 + 22.0)
    trim = prism_xz(_fin_trim, y0 - 2.0, y0 + 24.0)
    for shp, nm in ((fin, f"ShellFin_{st}"), (trim, f"ShellFinTrim_{st}")):
        shp.rotate(Vector(0, side * 167.0, 640.0), Vector(1, 0, 0), -side * 12.0)
        add(nm, shp, "shell")

# ---- 12.7 防滚架整流罩：宽刀身（y ±196），中脊前凸三折面前脸（x 240→244 / 232 / 214→222），
#      顶部 1002 盖住顶杆（205,980）；内腔按管径 +4mm 切出立柱/顶杆/斜撑 + 金脊条/金顶盖 ----
_fair_c = [(240.0, 704.0), (244.0, 1002.0), (176.0, 1002.0), (186.0, 704.0)]
_fair_m = [(232.0, 704.0), (232.0, 1002.0), (174.0, 1002.0), (182.0, 704.0)]
_fair_s = [(214.0, 704.0), (222.0, 1002.0), (170.0, 1002.0), (178.0, 704.0)]
_fair_env = loft_y([(-196.0, _fair_s), (-120.0, _fair_m), (0.0, _fair_c), (120.0, _fair_m), (196.0, _fair_s)])
_cut = None
for side in (1, -1):
    for c in (Part.makeCylinder(16.5, 320, Vector(205.0, side * 175.0, 690.0), Vector(0, 0, 1)),
              Part.makeCylinder(14.5, 840, Vector(205.0, side * 175.0, 940.0), Vector(-280.0, 0, -786.0).normalize())):
        _cut = c if _cut is None else _cut.fuse(c)
_cut = _cut.fuse(Part.makeCylinder(16.5, 390, Vector(205.0, -195.0, 980.0), Vector(0, 1, 0)))
add("ShellRollFairing", _fair_env.cut(_cut), "shell")
# 金脊条（沿中脊前缘外凸 3mm）+ 金顶盖（随顶面收窄）
add("ShellFairingTrim", prism_xz([(243.0, 703.9), (247.0, 1001.9), (232.0, 1002.2), (228.0, 704.2)], -9, 9), "shell")
add("ShellFairingCap", loft_y([(-198.0, [(224.0, 1000.0), (170.0, 1000.0), (171.0, 1006.0), (223.0, 1006.0)]),
                               (-120.0, [(234.0, 1000.0), (174.0, 1000.0), (175.0, 1006.0), (233.0, 1006.0)]),
                               (0.0, [(246.0, 1000.0), (176.0, 1000.0), (178.0, 1006.0), (244.0, 1006.0)]),
                               (120.0, [(234.0, 1000.0), (174.0, 1000.0), (175.0, 1006.0), (233.0, 1006.0)]),
                               (198.0, [(224.0, 1000.0), (170.0, 1000.0), (171.0, 1006.0), (223.0, 1006.0)])]), "shell")
# ---- 12.8 仪表台整流罩（低矮中脊罩，衔接仪表台与鼻锥）+ 金脊条 ----
_cowl_side = [(777.0, 473.0), (862.0, 473.0), (862.0, 490.0), (824.0, 508.0), (777.0, 502.0)]
_cowl_mid = [(777.0, 473.0), (862.0, 473.0), (862.0, 500.0), (812.0, 530.0), (777.0, 524.0)]
add("ShellCowl", loft_y([(-128.0, _cowl_side), (0.0, _cowl_mid), (128.0, _cowl_side)]), "shell")
add("ShellCowlTrim", prism_xz([(777.0, 526.0), (812.0, 533.0), (862.0, 503.0), (862.0, 496.0), (811.0, 524.0), (777.0, 517.0)], -10, 10), "shell")

# ---- 12.9 尾部双喷口（金环 + 黑喷管 + 自发光蓝环）----
_t = L.THRUSTER
for side, st in ((1, "L"), (-1, "R")):
    cy = side * _t["y"]
    add(f"ShellThruster_{st}", Part.makeCylinder(_t["r"], _t["x1"] - _t["x0"],
        Vector(_t["x0"], cy, _t["z"]), Vector(1, 0, 0)), "shell")
    add(f"ShellThrusterRing_{st}", Part.makeCylinder(_t["r"] + 4.0, 12.0,
        Vector(-150.0, cy, _t["z"]), Vector(1, 0, 0)), "shell")
    add(f"ShellThrusterNozzle_{st}", Part.makeCylinder(_t["nozzle"][2], _t["nozzle"][1] - _t["nozzle"][0],
        Vector(_t["nozzle"][0], cy, _t["z"]), Vector(1, 0, 0)), "shell")
    add(f"ShellThrusterGlow_{st}", Part.makeTorus(_t["glow_r"], _t["glow_tube"],
        Vector(_t["nozzle"][0] + 2, cy, _t["z"]), Vector(1, 0, 0)), "shell")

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
