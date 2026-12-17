"""干杯一号 参数化底盘参考模型（概念件，非制造图）。

用于核对轴距、轮距、离地间隙、电池仓/座椅/防滚架/转向柱布置。
不包含悬架、转向节等生产细节；实车须以选定底盘为准。
**制动件（卡钳/碟片/拉线）本模型不建模**，选型与采购见 `docs/hardware_bom.md` 第 42 项
（线拉机械碟刹，160mm 碟片）与 `docs/powertrain_sizing.md` §7.3 的制动力矩复核。
用法：freecadcmd cad/body_design/scripts/build_chassis_reference.py
"""

import os
import sys

import FreeCAD as App
import Part
from FreeCAD import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cad_utils import add_solid, export_model

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
OUT = os.path.join(BASE, "chassis_reference")

# ---- 设计参数（mm），与 docs/chassis_design.md 对应 ----
WHEELBASE = 1000.0
TRACK = 900.0        # 与 chassis_design 的 SSF ≥1.1（轮距 ≥0.90m）对齐（issue #24）
WHEEL_R = 178.0        # 14 寸轮半径
WHEEL_W = 80.0        # 轮距 900 + 轮宽 80 = 整车宽 980mm ≤ 1000mm 基线
FRAME_L = 1450.0      # +前后防撞 ≈1490mm，落进 chassis_design 的 1400–1600mm
FRAME_W = 460.0        # 两纵梁中心距
RAIL_W = 30.0
FRAME_Z = 120.0        # 车架底面离地
FRAME_TOP = FRAME_Z + RAIL_W
AXLE_Z = WHEEL_R
SEAT_Z = 350.0        # 与 chassis_design 的座椅高度 350–450mm 对齐（issue #24）

doc = App.newDocument("chassis_reference")
shapes = []


def add(name, shape):
    shapes.append(shape)
    add_solid(doc, name, shape)


def box(w, d, h, x, y, z):
    return Part.makeBox(w, d, h, Vector(x, y, z))


def cyl_y(r, length, x, y0, z):
    return Part.makeCylinder(r, length, Vector(x, y0, z), Vector(0, 1, 0))


# ---- 车架：两根纵梁 + 五根横梁 ----
for side in (-1, 1):
    y = side * FRAME_W / 2 - RAIL_W / 2
    add(f"Rail_{'L' if side > 0 else 'R'}",
        box(FRAME_L, RAIL_W, RAIL_W, -FRAME_L / 2, y, FRAME_Z))
for x in (-500, -250, 0, 250, 500):
    add(f"Cross_{x}", box(RAIL_W, FRAME_W, RAIL_W, x - RAIL_W / 2,
                          -FRAME_W / 2, FRAME_Z))

# ---- 前后桥 + 四轮 ----
for name, x in (("Front", WHEELBASE / 2), ("Rear", -WHEELBASE / 2)):
    add(f"Axle_{name}", cyl_y(15, TRACK, x, -TRACK / 2, AXLE_Z))
    for side in (-1, 1):
        # 轮心在 y=±TRACK/2，轮宽沿 Y 对称
        y0 = (-TRACK / 2 - WHEEL_W / 2) if side < 0 else (TRACK / 2 - WHEEL_W / 2)
        add(f"Wheel_{name}_{'L' if side > 0 else 'R'}",
            cyl_y(WHEEL_R, WHEEL_W, x, y0, WHEEL_R))

# ---- 电池仓（低位，放在车架上方）----
add("BatteryBox", box(300, 220, 120, -200, -110, FRAME_TOP))
# 电池仓盖/压条
add("BatteryStrap", box(40, 240, 8, -50, -120, FRAME_TOP + 120))

# ---- 座椅支撑 + 座椅 + 靠背 ----
for y in (-140, 100):
    add(f"SeatPost_{y}", box(50, 40, SEAT_Z - FRAME_TOP,
                             -140, y, FRAME_TOP))
add("SeatBase", box(360, 320, 80, -280, -160, SEAT_Z))
add("SeatBack", box(80, 320, 350, -360, -160, SEAT_Z))

# ---- 防滚架：两根立柱 + 顶横梁 ----
for side in (-1, 1):
    y = side * 160
    add(f"RollPost_{'L' if side > 0 else 'R'}",
        Part.makeCylinder(14, 700, Vector(-320, y, FRAME_Z),
                          Vector(0, 0, 1)))
add("RollTop", Part.makeCylinder(14, 320, Vector(-320, -160, FRAME_Z + 700),
                                 Vector(0, 1, 0)))

# ---- 转向柱 + 方向盘（参考位置，机械转向）----
p0 = Vector(450, 0, 250)
p1 = Vector(280, 0, 600)
axis = p1 - p0
length = axis.Length
axis.normalize()
add("SteeringColumn", Part.makeCylinder(12, length, p0, axis))
add("SteeringWheel", Part.makeTorus(120, 18, p1, axis))

# ---- 前后防撞 ----
add("FrontBumper", box(40, 600, 40, FRAME_L / 2 - 20, -300, 200))
add("RearBumper", box(40, 600, 40, -FRAME_L / 2 - 20, -300, 200))

export_model(doc, OUT, "chassis_reference", shapes, stl_deflection=0.6)
print("VALID", all(s.isValid() for s in shapes),
      "OBJECTS", len(shapes),
      "WHEELBASE", WHEELBASE, "TRACK", TRACK)
