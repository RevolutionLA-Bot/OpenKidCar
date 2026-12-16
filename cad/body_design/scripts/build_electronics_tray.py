"""电子设备安装托盘（非承重 3D 打印件）。

容纳：树莓派 4B + Arduino Mega 2560 + 24V→5V 降压模块 + 保险分线盒。
用法：freecadcmd cad/body_design/scripts/build_electronics_tray.py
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
OUT = os.path.join(BASE, "electronics_tray")

# ---- 参数（mm）----
W, D = 240.0, 160.0          # 托盘外廓
BASE_T = 4.0                 # 底板厚
LIP_H, WALL_T = 10.0, 3.0    # 围边高度/壁厚
STAND_H = 6.0                # 主板支撑柱高度
TAB_L, TAB_W = 16.0, 24.0    # 安装耳
PI_C = (-60.0, 35.0)         # 树莓派中心
PI_HOLE = (58.0, 49.0)       # 树莓派孔距（M2.5）
MEGA_C = (48.0, 35.0)        # Mega 中心
MEGA_HOLE = (75.0, 43.2)     # Mega 孔距近似值，用 ±3.5mm 长槽容错


def box(w, d, h, x, y, z):
    return Part.makeBox(w, d, h, Vector(x, y, z))


def cyl(r, h, x, y, z):
    return Part.makeCylinder(r, h, Vector(x, y, z), Vector(0, 0, 1))


doc = App.newDocument("electronics_tray")

# 底板 + 围边
tray = box(W, D, BASE_T, -W / 2, -D / 2, 0)
outer = box(W, D, LIP_H, -W / 2, -D / 2, BASE_T)
inner = box(W - 2 * WALL_T, D - 2 * WALL_T, LIP_H + 1,
            -W / 2 + WALL_T, -D / 2 + WALL_T, BASE_T)
ring = outer.cut(inner)
tray = tray.fuse(ring)

# 左右安装耳（M4）
tray = tray.fuse(box(TAB_L, TAB_W, BASE_T, -W / 2 - TAB_L, -TAB_W / 2, 0))
tray = tray.fuse(box(TAB_L, TAB_W, BASE_T, W / 2, -TAB_W / 2, 0))

cuts = []
# 安装耳孔
for x in (-W / 2 - TAB_L / 2, W / 2 + TAB_L / 2):
    cuts.append(cyl(2.2, BASE_T + 2, x, 0, -1))

# 树莓派支撑柱 + 过孔
for sx in (-PI_HOLE[0] / 2, PI_HOLE[0] / 2):
    for sy in (-PI_HOLE[1] / 2, PI_HOLE[1] / 2):
        cx, cy = PI_C[0] + sx, PI_C[1] + sy
        tray = tray.fuse(cyl(4.5, STAND_H, cx, cy, BASE_T))
        cuts.append(cyl(1.4, BASE_T + STAND_H + 2, cx, cy, -1))

# Mega 支撑柱（长圆槽，允许 ±3.5mm 孔距误差）
for sx in (-MEGA_HOLE[0] / 2, MEGA_HOLE[0] / 2):
    for sy in (-MEGA_HOLE[1] / 2, MEGA_HOLE[1] / 2):
        cx, cy = MEGA_C[0] + sx, MEGA_C[1] + sy
        tray = tray.fuse(box(14, 10, STAND_H, cx - 7, cy - 5, BASE_T))
        cuts.append(cyl(1.8, BASE_T + STAND_H + 2, cx - 3.5, cy, -1))
        cuts.append(cyl(1.8, BASE_T + STAND_H + 2, cx + 3.5, cy, -1))
        cuts.append(box(7, 3.6, BASE_T + STAND_H + 2, cx - 3.5, cy - 1.8, -1))

# 底部模块固定孔（降压模块 / 保险分线盒，M3）
for x in (-95, -45, -5, 55):
    for y in (-60, -30):
        cuts.append(cyl(1.7, BASE_T + 2, x, y, -1))

# 左右壁走线缺口（18mm 宽）
for yc in (-45, 45):
    cuts.append(box(WALL_T + 2, 18, LIP_H + 2, -W / 2 - 1, yc - 9, BASE_T))
    cuts.append(box(WALL_T + 2, 18, LIP_H + 2, W / 2 - WALL_T - 1, yc - 9, BASE_T))

for c in cuts:
    tray = tray.cut(c)

obj = add_solid(doc, "ElectronicsTray", tray)
export_model(doc, OUT, "electronics_tray", [tray])
print("VALID", tray.isValid(), "VOLUME_CM3", round(tray.Volume / 1000.0, 1),
      "BBOX", tray.BoundBox.XLength, tray.BoundBox.YLength, tray.BoundBox.ZLength)
