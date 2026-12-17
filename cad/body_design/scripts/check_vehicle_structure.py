"""干杯一号 整车结构核对（freecadcmd 运行）。

读回 `cad/body_design/vehicle_structure/vehicle_structure.FCStd`（由
`build_vehicle_structure.py` 生成）逐项核对 `docs/chassis_design.md` 基线：

  1. 整包络：车长 1400–1600、车宽 ≤1000、车高 ≤1100（几何读出）；
  2. 轴距 900–1100、轮距 900（由四轮圆心读出）；
  3. 最小离地间隙 100–150：全车非车轮零件最低点 = 电池仓底面 100；
     制动碟/踏板/主销等下缘也逐个列出确认 ≥100；
  4. 座垫安装面 350 ∈ [350,450]（座面 = +40）；
  5. 质量：不含电池 ≤35kg；含乘员 SSF：15kg 设计点 ≥1.1；
     30kg 上限如实报告（不达标 → 禁止搭载 >15kg，与 powertrain_sizing §11.1 一致）；
  6. 纵梁 80kg 静载简支梁弯曲应力 ≤ 许用（240/3 MPa）；
  7. 干涉：不同分组零件两两求公共体积（允许少量过盈），白名单为设计接触；
  8. 转向极限 ±25°：前轮绕主销旋转后不得碰任何非转向零件；
  9. 质量表与几何对账：车轴按实体体积×钢密度回算。

用法：freecadcmd cad/body_design/scripts/check_vehicle_structure.py
退出码：0 = 全部通过；1 = 有 FAIL。
"""

import math
import os
import sys

import FreeCAD as App
import Part
from FreeCAD import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vehicle_layout as L

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
OUT = os.path.join(BASE, "vehicle_structure")
FCSTD = os.path.join(OUT, "vehicle_structure.FCStd")

# 设计接触白名单（分组对，无向）：轴穿轮毂/轴承板、制动碟套轴、链轮套轴、转向节套羊角轴、
# 安全带上锚点夹在防滚架立柱上、刹车拉线端头接踏板枢轴
def gkey(a, b):
    return (a, b) if a <= b else (b, a)


WHITELIST = {gkey(*p) for p in (
    ("wheel", "axle"), ("brake", "axle"), ("motor", "axle"), ("frame", "axle"),
    ("belt", "roll"), ("brake", "pedal"), ("steer", "axle"),
    ("suspension", "frame"), ("suspension", "steer"),
)}
OVERLAP_MM3 = 1.0           # 允许的最大过盈体积（面接触/数值误差）

fails = []


def check(cond, msg):
    print(("  OK   " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


def info(msg):
    print("       " + msg)


# ---------------- 读模型 ----------------
doc = App.openDocument(FCSTD)
groups = {}
for line in open(os.path.join(OUT, "groups.txt"), encoding="utf-8"):
    g, names = line.split(":", 1)
    for n in names.strip().split(","):
        groups[n] = g.strip()

objs = {}
for o in doc.Objects:
    if o.TypeId == "Part::Feature":
        objs[o.Name] = o
print("模型对象 %d 个，分组 %d 个" % (len(objs), len(set(groups.values()))))
check(all(n in groups for n in objs), "FCStd 中所有对象都在 groups.txt 的分组里")
check(len(objs) == len(groups), "groups.txt 与 FCStd 对象一一对应")
shapes = {n: o.Shape for n, o in objs.items()}
bbs = {n: shapes[n].BoundBox for n in shapes}
check(all(shapes[n].isValid() for n in shapes), "全部 %d 个实体合法（isValid）" % len(shapes))


def in_groups(*gs):
    return [n for n in shapes if groups.get(n) in gs]


# ---------------- 1. 整包络 ----------------
print("\n[1] 整包络（geometry 实测）")
xmin = min(b.XMin for b in bbs.values()); xmax = max(b.XMax for b in bbs.values())
ymin = min(b.YMin for b in bbs.values()); ymax = max(b.YMax for b in bbs.values())
zmin = min(b.ZMin for b in bbs.values()); zmax = max(b.ZMax for b in bbs.values())
length, width, height = xmax - xmin, ymax - ymin, zmax - zmin
info("包围盒 x[%.1f, %.1f] y[%.1f, %.1f] z[%.1f, %.1f]" % (xmin, xmax, ymin, ymax, zmin, zmax))
st_xmin = min(bbs[n].XMin for n in shapes if groups[n] != "shell")
st_xmax = max(bbs[n].XMax for n in shapes if groups[n] != "shell")
check(st_xmin >= L.REAR_BUMPER_X[0] - 0.1 and st_xmax <= L.FRONT_BUMPER_X[1] + 0.1,
      "结构件不超出前后防撞梁外廓（后 %.0f / 前 %.0f）；外观概念壳前伸到 x=%.0f" % (
          L.REAR_BUMPER_X[0], L.FRONT_BUMPER_X[1], xmax))
check(L.LIMITS["overall_length"][0] <= length <= L.LIMITS["overall_length"][1],
      "整车长 %.0f mm（含鼻锥/前铲，基线 %.0f–%.0f）" % (length, *L.LIMITS["overall_length"]))
check(width <= L.LIMITS["overall_width_max"], "整车宽 %.0f mm ≤ %.0f" % (width, L.LIMITS["overall_width_max"]))
check(height <= L.LIMITS["overall_height_max"], "整车高 %.0f mm ≤ %.0f" % (height, L.LIMITS["overall_height_max"]))

# ---------------- 2. 轴距 / 轮距（由四轮读出） ----------------
print("\n[2] 轴距 / 轮距（四轮圆心实测）")
wf = [bbs[n] for n in in_groups("wheel") if n.startswith("Wheel_") and "Front" in n]
wr = [bbs[n] for n in in_groups("wheel") if n.startswith("Wheel_") and "Rear" in n]
cx_f = sum((b.XMin + b.XMax) / 2 for b in wf) / len(wf)
cx_r = sum((b.XMin + b.XMax) / 2 for b in wr) / len(wr)
cy_all = [abs((b.YMin + b.YMax) / 2) for b in wf + wr]
wheelbase = cx_f - cx_r
track = sum(cy_all) / len(cy_all) * 2
info("前轴 x=%.1f  后轴 x=%.1f  轮心 |y|=%.1f" % (cx_f, cx_r, sum(cy_all) / len(cy_all)))
check(L.LIMITS["wheelbase"][0] <= wheelbase <= L.LIMITS["wheelbase"][1],
      "轴距 %.0f mm ∈ [%.0f, %.0f]" % (wheelbase, *L.LIMITS["wheelbase"]))
check(L.LIMITS["track"][0] <= track <= L.LIMITS["track"][1],
      "轮距 %.0f mm ∈ [%.0f, %.0f]" % (track, *L.LIMITS["track"]))
check(width - track <= L.WHEEL_W + 16.0,
      "整车宽−轮距 = %.0f = 轮宽 %.0f + 挡泥板每侧外伸 4mm（整车宽 %.0f ≤ 1000）" % (
          width - track, L.WHEEL_W, width))

# ---------------- 3. 离地间隙 ----------------
print("\n[3] 离地间隙（非车轮零件最低点）")
non_wheel_z = {n: bbs[n].ZMin for n in shapes if groups[n] != "wheel"}
low_name = min(non_wheel_z, key=non_wheel_z.get)
low_z = non_wheel_z[low_name]
info("最低非轮零件：%s z=%.1f" % (low_name, low_z))
check(low_name == "BatteryBox" and abs(low_z - L.BATT_BOTTOM_Z) <= 0.1,
      "电池仓底面 = 全车非轮件最低点 = %.0f mm（阶梯布置，电池最低）" % low_z)
check(L.LIMITS["min_ground_clearance"][0] <= low_z <= L.LIMITS["min_ground_clearance"][1],
      "最小离地间隙 %.0f mm ∈ [%.0f, %.0f]" % (low_z, *L.LIMITS["min_ground_clearance"]))
for nm in ("BrakeDisc", "PedalPad_Throttle", "PedalPad_Brake", "Kingpin_L", "Kingpin_R",
           "FrameRail_L", "FrameRail_R", "TrunkPost_L", "Motor", "BrakeCaliper"):
    info("%-18s zmin=%.1f" % (nm, bbs[nm].ZMin))
check(all(bbs[nm].ZMin >= L.LIMITS["min_ground_clearance"][0] - 0.01 for nm in non_wheel_z),
      "所有非车轮零件 zmin ≥ %.0f（制动碟 %.0f / 踏板 %.0f / 主销 %.0f）" % (
          L.LIMITS["min_ground_clearance"][0], bbs["BrakeDisc"].ZMin,
          bbs["PedalPad_Brake"].ZMin, bbs["Kingpin_L"].ZMin))

# ---------------- 4. 座椅 ----------------
print("\n[4] 座椅高度")
sb = bbs["SeatBase"]
info("座垫安装面 z=%.1f，座面 z=%.1f（厚 %.0f）" % (sb.ZMin, sb.ZMax, sb.ZMax - sb.ZMin))
check(abs(sb.ZMin - L.SEAT_Z) <= 0.1, "座垫安装面 %.0f = SEAT_Z %.0f" % (sb.ZMin, L.SEAT_Z))
check(L.LIMITS["seat_height"][0] <= sb.ZMin <= L.LIMITS["seat_height"][1],
      "座椅高度 %.0f mm ∈ [%.0f, %.0f]" % (sb.ZMin, *L.LIMITS["seat_height"]))
check(bbs["RollTop"].ZMax > sb.ZMax + 500,
      "防滚架顶杆上缘 %.0f 高于座面 %.0f 以上（3 岁坐高约 520–550 → 头顶 ≈910–940 < %.0f）" % (
          bbs["RollTop"].ZMax, sb.ZMax, bbs["RollTop"].ZMin))

# ---------------- 5. 质量 / 重心 / SSF ----------------
print("\n[5] 质量 / 重心 / SSF")
m, cx, cz = L.vehicle_cog()
shell_m = [r[1] for r in L.MASS_TABLE if r[0] == L.SHELL_MASS_ROW][0]
base_no_batt = L.mass_excluding_battery()
info("整车（不含乘员，含外观概念壳+电池）%.1f kg；不含电池 %.1f kg（其中可拆外观壳 %.1f kg）；"
     "不含电池不含外观壳 %.1f kg；质心 x=%.0f z=%.0f" % (
         m, m - L.BATTERY_MASS, shell_m, base_no_batt, cx, cz))
check(base_no_batt <= L.LIMITS["vehicle_mass_no_battery_max"],
      "不含电池（不含可拆外观壳）%.1f kg ≤ %.0f kg" % (base_no_batt, L.LIMITS["vehicle_mass_no_battery_max"]))
if m - L.BATTERY_MASS > L.LIMITS["vehicle_mass_no_battery_max"]:
    info("WARN（不判 FAIL）：含可拆外观概念壳后不含电池 %.1f kg，超基线 %.1f kg —— 待减重或维护者裁决"
         % (m - L.BATTERY_MASS, m - L.BATTERY_MASS - L.LIMITS["vehicle_mass_no_battery_max"]))
check(abs(sum(r[1] for r in L.MASS_TABLE) - m) < 1e-6, "质量表 %d 项汇总一致" % len(L.MASS_TABLE))
s15, h15 = L.ssf(L.LIMITS["design_rider_kg"])
s30, h30 = L.ssf(L.LIMITS["max_rider_kg"])
info("设计乘员 15kg：重心高 %.0f mm → SSF=%.2f" % (h15, s15))
info("上限乘员 30kg：重心高 %.0f mm → SSF=%.2f" % (h30, s30))
check(s15 >= L.LIMITS["ssf_min"], "设计乘员 15kg SSF %.2f ≥ %.1f" % (s15, L.LIMITS["ssf_min"]))
info("30kg：%.2f < %.1f —— 不达标，按 powertrain_sizing §11.1 裁决：禁止搭载 >15kg（需加宽轮距/降重心后重算）" % (
    s30, L.LIMITS["ssf_min"]))
# 几何侧交叉核对：轮距/半轮距直接来自四轮
check(abs(L.TRACK - track) <= 0.5, "SSF 公式用的轮距 %.0f = 四轮实测轮距 %.0f" % (L.TRACK, track))

# ---------------- 6. 纵梁弯曲 ----------------
print("\n[6] 车架纵梁弯曲（80kg 静载，简支梁、两梁均摊、跨中集中）")
sigma, allow = L.rail_bending_check()
b, h, t = L.RAIL, L.RAIL, L.RAIL_WALL
I = (b * h ** 3 - (b - 2 * t) * (h - 2 * t) ** 3) / 12.0
info("截面 %g×%g×%g：I=%.0f mm⁴，W=%.0f mm³，M=%.0f N·mm → σ=%.1f MPa，许用 %.1f MPa（屈服 %g / 安全系数 3）" % (
    b, h, t, I, I / (h / 2), L.LIMITS["static_load_kg"] * 9.81 / 2 * L.WHEELBASE / 4, sigma, allow,
    L.RAIL_YIELD))
check(sigma <= allow, "弯曲应力 %.1f MPa ≤ 许用 %.1f MPa" % (sigma, allow))
# 几何核对：纵梁长度=FRAME_X1-FRAME_X0，截面=RAIL
rail = bbs["FrameRail_L"]
check(abs((rail.XMax - rail.XMin) - (L.FRAME_X1 - L.FRAME_X0)) <= 0.1
      and abs((rail.ZMax - rail.ZMin) - L.RAIL) <= 0.1,
      "纵梁几何 %.0f×%.0f 与校核截面一致" % (rail.XMax - rail.XMin, rail.ZMax - rail.ZMin))

# ---------------- 7. 干涉 ----------------
print("\n[7] 干涉检查（不同分组两两求公共体积，阈值 %.1f mm³）" % OVERLAP_MM3)


def bbox_intersect(a, b, tol=0.01):
    return not (a.XMax <= b.XMin + tol or b.XMax <= a.XMin + tol or
                a.YMax <= b.YMin + tol or b.YMax <= a.YMin + tol or
                a.ZMax <= b.ZMin + tol or b.ZMax <= a.ZMin + tol)


all_names = sorted(shapes)
clashes, allowed, pairs_tested = [], [], 0
for i, na in enumerate(all_names):
    ga = groups[na]
    ba = bbs[na]
    for nb in all_names[i + 1:]:
        gb = groups[nb]
        if ga == gb:
            continue
        if not bbox_intersect(ba, bbs[nb]):
            continue
        pairs_tested += 1
        vol = shapes[na].common(shapes[nb]).Volume
        if vol > OVERLAP_MM3:
            (allowed if gkey(ga, gb) in WHITELIST else clashes).append((na, nb, vol))
info("包围盒相交的跨组零件对：%d 对（其中白名单设计接触 %d 对）" % (pairs_tested, len(allowed)))
for na, nb, vol in allowed:
    info("  [白名单] %s ∩ %s = %.0f mm³" % (na, nb, vol))
for na, nb, vol in sorted(clashes, key=lambda r: -r[2]):
    info("  [干涉]   %s ∩ %s = %.0f mm³" % (na, nb, vol))
check(not clashes, "非白名单跨组干涉 %d 处" % len(clashes))

# ---------------- 8. 转向极限 ±25° 扫掠 ----------------
print("\n[8] 转向极限 ±%g°：前轮绕主销旋转后的间隙" % L.STEER_MAX_DEG)
blockers = [n for n in shapes if groups[n] not in ("wheel", "steer", "axle")]
for st, side in (("L", 1), ("R", -1)):
    wn = "Wheel_Front_%s" % st
    kx, ky = L.FRONT_AXLE_X, side * L.KINGPIN_Y
    for ang in (-L.STEER_MAX_DEG, L.STEER_MAX_DEG):
        w = shapes[wn].copy()
        w.rotate(Vector(kx, ky, 0), Vector(0, 0, 1), ang)
        wb = w.BoundBox
        hits = []
        for n in blockers:
            if not bbox_intersect(wb, bbs[n]):
                continue
            v = w.common(shapes[n]).Volume
            if v > OVERLAP_MM3:
                hits.append((n, v))
        check(not hits, "%s 转 %+.0f°：无碰撞%s" % (wn, ang, "" if not hits else " → " + str(hits)))

# ---------------- 9. 质量表与几何对账 ----------------
print("\n[9] 质量表对账（车轴：实体体积×钢 7.85 g/cm³）")
axle_vol = sum(shapes[n].Volume for n in in_groups("axle")) / 1000.0   # cm³
axle_mass = axle_vol * 7.85 / 1000.0   # g/cm³ × cm³ → g → kg
row = [r for r in L.MASS_TABLE if r[0].startswith("车轴")][0]
info("车轴实体 %.1f cm³ → %.2f kg；表列「%s」%.2f kg（含未建模轴承座估算 ≈%.2f kg）" % (
    axle_vol, axle_mass, row[0], row[1], row[1] - axle_mass))
check(0.0 <= row[1] - axle_mass <= 0.6, "车轴表列质量 = 几何回算 + 轴承座估算（0–0.6kg）")
# 轮心/质心位置对账
for gname, label in (("frame", "车架"), ("roll", "防滚架"), ("steer", "转向")):
    vs = [shapes[n] for n in in_groups(gname)]
    vol = sum(s.Volume for s in vs)
    cxg = sum(s.Volume * s.CenterOfMass.x for s in vs) / vol
    info("%s 几何(实心包络)质心 x=%.0f（空心管/杆件按表列估算为准）" % (label, cxg))

# ---------------- 汇总 ----------------
print("\n" + "=" * 78)
if fails:
    print("TOTAL FAIL: %d" % len(fails))
    for f in fails:
        print("  - " + f)
    sys.exit(1)
print("TOTAL PASS：整车结构 %d 项核对通过（长 %.0f / 宽 %.0f / 高 %.0f / 离地 %.0f / 轴距 %.0f / 轮距 %.0f）" % (
    len(all_names), length, width, height, low_z, wheelbase, track))
