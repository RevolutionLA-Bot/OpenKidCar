"""核对电子托盘上的 12 个在产自研板 M3 安装孔（3 块在产板 × 4）。

检查项：
  1. 三块在产板各 4 个安装孔，孔距与 issue #22 给的数值（92×64 / 52×39 / 92×74）
     交叉核对——本脚本的孔距是直接读 .kicad_pcb 的，不是抄来的
     （SafetyBoard 已废弃、不投产，不作核对对象）。
  2. 12 个孔位都在托盘内腔（围边以内）。
  3. 12 个孔位都落在各自板框以内。
  4. 三块在产板板框互不干涉，也不与树莓派 / Mega 干涉。
  5. 若本脚本被 freecadcmd 运行（能 import FreeCAD），额外加载导出的
     electronics_tray.step，确认这 12 个位置在实体上确实是通孔（无材料），
     且孔旁有材料。

用法：
  python      cad/body_design/scripts/check_tray_holes.py
  freecadcmd  cad/body_design/scripts/check_tray_holes.py
退出码：0 = 全部通过；1 = 有 FAIL。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tray_layout as L

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
STEP = os.path.join(BASE, "electronics_tray", "electronics_tray.step")

# issue #22 16.3 给出的孔距（mm），用于交叉核对
ISSUE_PITCH = {
    "OpenKidCar_SensorProtection": (92.0, 64.0),
    "OpenKidCar_UARTLevelShifter": (52.0, 39.0),
    "OpenKidCar_IOBreakout": (92.0, 74.0),
    # SafetyBoard 已废弃、不投产（issue #18），不再作为托盘核对对象
}
TOL = 1e-6

problems = []


def fail(msg):
    problems.append(msg)
    print("  FAIL  %s" % msg)


def rect_overlap(a, b, margin=0.0):
    return not (a[2] + margin <= b[0] or b[2] + margin <= a[0] or
                a[3] + margin <= b[1] or b[3] + margin <= a[1])


def inside(rect, pt, tol=0.0):
    return (rect[0] - tol <= pt[0] <= rect[2] + tol and
            rect[1] - tol <= pt[1] <= rect[3] + tol)


boards = L.all_boards()
inner = (L.INNER_X[0], L.INNER_Y[0], L.INNER_X[1], L.INNER_Y[1])
print("=" * 78)
print("托盘外廓 %.1f × %.1f mm（含安装耳），内腔 x∈[%.1f, %.1f] y∈[%.1f, %.1f]"
      % (L.W + 2 * L.TAB_L, L.D, inner[0], inner[2], inner[1], inner[3]))

# ---- 1 / 2 / 3 ----
total_holes = 0
for b in boards:
    name = b["name"]
    print("-" * 78)
    print(name)
    xs = sorted({round(x, 3) for x, _ in b["pcb_holes"]})
    ys = sorted({round(y, 3) for _, y in b["pcb_holes"]})
    pitch = (round(xs[-1] - xs[0], 3), round(ys[-1] - ys[0], 3))
    exp = ISSUE_PITCH.get(name)
    print("  .kicad_pcb 实测孔距 %.1f × %.1f mm；issue 给 %s × %s mm"
          % (pitch[0], pitch[1], exp[0], exp[1]))
    if exp and (abs(pitch[0] - exp[0]) > 1e-3 or abs(pitch[1] - exp[1]) > 1e-3):
        fail("%s 实测孔距 %s 与 issue 数值 %s 不一致" % (name, pitch, exp))
    else:
        print("    OK   孔距与 issue 一致")
    if len(b["pcb_holes"]) != 4:
        fail("%s 安装孔数量 %d != 4" % (name, len(b["pcb_holes"])))

    print("  托盘孔位：%s" % [(round(x, 2), round(y, 2)) for x, y in b["holes"]])
    for h in b["holes"]:
        total_holes += 1
        if not inside(inner, h):
            fail("%s 孔位 %s 落在托盘内腔之外" % (name, h))
        if not inside(b["rect"], h):
            fail("%s 孔位 %s 落在自身板框 %s 之外"
                 % (name, h, tuple(round(v, 2) for v in b["rect"])))
    print("    板框 %s" % (tuple(round(v, 2) for v in b["rect"]),))
    if not (inner[0] <= b["rect"][0] and b["rect"][2] <= inner[2] and
            inner[1] <= b["rect"][1] and b["rect"][3] <= inner[3]):
        fail("%s 板框超出托盘内腔" % name)
    else:
        print("    OK   板框在托盘内腔内")

print("-" * 78)
print("孔统计：%d" % total_holes)
if total_holes != 12:
    fail("托盘上的在产自研板安装孔应为 12 个，实际 %d 个" % total_holes)

# ---- 4 ----
print("-" * 78)
print("干涉检查")
rects = dict(L.main_rects())
for b in boards:
    rects[b["name"]] = b["rect"]
names = list(rects)
for i in range(len(names)):
    for j in range(i + 1, len(names)):
        if rect_overlap(rects[names[i]], rects[names[j]]):
            fail("%s 与 %s 板框干涉" % (names[i], names[j]))
print("  参与干涉检查的板框：%d 个（4 块自研板 + 树莓派 + Mega）" % len(rects))
for k in names:
    print("    %-28s %s" % (k, tuple(round(v, 2) for v in rects[k])))

# ---- 5 ----
print("-" * 78)
try:
    import FreeCAD  # noqa: F401
    import Part
    from FreeCAD import Vector
except ImportError:
    print("MODEL 未验证：当前解释器没有 FreeCAD（请用 freecadcmd 运行本脚本）")
else:
    if not os.path.isfile(STEP):
        fail("找不到导出模型 %s" % STEP)
    else:
        shape = Part.read(STEP)
        bb = shape.BoundBox
        print("MODEL %s" % STEP)
        print("  BBOX %.1f × %.1f × %.1f mm" % (bb.XLength, bb.YLength, bb.ZLength))
        z_mid_floor = L.BASE_T / 2.0
        z_mid_boss = L.BASE_T + L.STAND_H / 2.0
        ok = 0
        for name, (x, y) in L.all_board_holes():
            # 孔中心应无材料；孔旁 2.5mm 处应有材料
            c_floor = shape.isInside(Vector(x, y, z_mid_floor), 0.01, True)
            c_boss = shape.isInside(Vector(x, y, z_mid_boss), 0.01, True)
            s_floor = shape.isInside(Vector(x + 2.5, y, z_mid_floor), 0.01, True)
            s_boss = shape.isInside(Vector(x + 2.5, y, z_mid_boss), 0.01, True)
            if c_floor or c_boss:
                fail("%s 孔位 (%.2f, %.2f) 在模型上不是通孔" % (name, x, y))
            elif not (s_floor and s_boss):
                fail("%s 孔位 (%.2f, %.2f) 旁边没有支撑柱材料" % (name, x, y))
            else:
                ok += 1
        print("  通孔核对：%d / %d 通过" % (ok, len(L.all_board_holes())))
        if ok == len(L.all_board_holes()):
            print("  OK   12 个孔位在导出模型上都是通孔且带支撑柱")

print("=" * 78)
if problems:
    print("TOTAL FAIL: %d" % len(problems))
    sys.exit(1)
print("TOTAL: 3 块在产板 12 个 M3 孔位全部在托盘上、落在板框内，且与 .kicad_pcb 一致")
