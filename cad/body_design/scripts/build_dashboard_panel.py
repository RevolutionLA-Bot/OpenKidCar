"""驾驶台按键面板（非承重 3D 打印件）。

5 个 12mm 按键 + 1 个 22mm 自锁急停 + 4 个 M4 安装孔。
用法：freecadcmd cad/body_design/scripts/build_dashboard_panel.py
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
OUT = os.path.join(BASE, "dashboard_panel")

W, H, T = 200.0, 70.0, 5.0
BUTTON_X = (-75.0, -45.0, -15.0, 15.0, 45.0)
ESTOP_X = 78.0


def cyl(r, h, x, y, z):
    return Part.makeCylinder(r, h, Vector(x, y, z), Vector(0, 0, 1))


doc = App.newDocument("dashboard_panel")
panel = Part.makeBox(W, H, T, Vector(-W / 2, -H / 2, 0))

cuts = []
for x in BUTTON_X:
    cuts.append(cyl(6.1, T + 2, x, 0, -1))     # 12mm 按键
cuts.append(cyl(11.2, T + 2, ESTOP_X, 0, -1))  # 22mm 急停
for x in (-W / 2 + 10, W / 2 - 10):
    for y in (-H / 2 + 7, H / 2 - 7):
        cuts.append(cyl(2.2, T + 2, x, y, -1))  # M4 安装孔

for c in cuts:
    panel = panel.cut(c)

# 背面加两道加强筋（仍是非承重面板）
for y in (-24, 24):
    panel = panel.fuse(Part.makeBox(160, 4, 6, Vector(-80, y - 2, T)))

add_solid(doc, "DashboardPanel", panel)
export_model(doc, OUT, "dashboard_panel", [panel])
print("VALID", panel.isValid(), "VOLUME_CM3", round(panel.Volume / 1000.0, 1))
