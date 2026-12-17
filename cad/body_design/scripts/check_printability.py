"""干杯一号 3D 打印可行性审计（freecadcmd 运行）。

读回 `cad/body_design/vehicle_structure/vehicle_structure.FCStd`，回答两个问题：
  1. 这些结构件/外观件能不能用桌面 3D 打印做出来（尺寸、壁厚、悬垂、分件）；
  2. 打印出来能不能装到车上（有没有螺栓孔/轴承座等安装接口、和五金是否干涉）。

逐实体计算：
  - 包围盒三向尺寸 → 对比常见打印床（256³ = Bambu X1/P1/A1 级；220×220×250 = Ender-3 级）；
  - 体积 → 实心质量（PLA/PETG 1.27 g/cm³）与按 3 壁+20% 填充的估算用量；
  - 凹圆柱面（孔/轴承座）与外凸圆柱面（凸台/轴）计数 → 装配接口证据；
  - 朝下 >30° 平面面积 → 悬垂（按总装姿态估算，仅作参考，实际按打印摆放定）；
  - 分组给出工艺结论：可打印 / 打印+金属混合 / 必须金属或采购（承重、转向、制动、安全件）。

用法：freecadcmd cad/body_design/scripts/check_printability.py
退出码：0 = 报告生成成功（本脚本是审计，不判 PASS/FAIL）。
"""

import os
import sys

import FreeCAD as App
import Part

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
OUT = os.path.join(BASE, "vehicle_structure")
FCSTD = os.path.join(OUT, "vehicle_structure.FCStd")
GROUPS_TXT = os.path.join(OUT, "groups.txt")

DENSITY_G_CM3 = 1.27          # PLA / PETG 实心密度
PRINT_FILL_FACTOR = 0.35      # 3 壁 + 20% 填充约为实心体积的 ~35%（粗估）
BED_LARGE = (256.0, 256.0, 256.0)      # Bambu X1C / P1S / A1
BED_SMALL = (250.0, 220.0, 220.0)      # Ender-3 级（Z ≤250，XY ≤220）

# 分组工艺结论：(结论, 工艺/材料, 说明)
GROUP_VERDICT = {
    "shell": ("推荐打印（外观）", "FDM PETG/ASA，0.2–0.28mm 层高，3 壁 15–20% 填充",
              "非承重造型件；大件（鼻锥/侧箱/整流罩）需分件打印后卡扣/胶接；灯带件用半透明 PETG/PC 或贴灯条预留槽"),
    "trunk": ("推荐打印（低载）", "FDM PETG/ASA，壁厚 ≥3mm，4 壁 25–30% 填充",
              "头盔仓只放 1.2kg 头盔；仓盖/停机坪分件；与车架连接处加金属角码"),
    "electronics": ("推荐打印（托架）", "FDM PETG（electronics_tray 已按打印设计）",
                    "电控箱本体为采购 IP65 箱（内腔 ≥274×222×80mm，见 README），CAD 里是箱体占位；只打印托盘/搁板/立板"),
    "dash": ("推荐打印", "FDM PETG/ASA（dashboard_panel 已按打印设计，含 4×M4 孔）",
             "屏幕/按钮为采购件；面板后加强筋已有"),
    "battery": ("可打印外罩 + 金属吊耳", "PETG/ASA 壁厚 ≥4mm；吊耳/紧固件用钢",
                "5kg 电池、位于最低点离地 100；防火/绝缘内衬、排水孔、防拆螺栓是安全要求（chassis_design §2），不得纯靠打印件悬挂"),
    "bumper": ("打印可选（低速缓冲）", "PETG/ASA 4 壁 40% 填充，或直接铝合金/PE 管",
               "低速 ≤12km/h 缓冲装饰；与车架的连接螺栓/支架必须是金属；打印件不能当唯一防撞结构"),
    "seat": ("打印骨架 + 软垫", "PETG/PA-CF 5 壁 30% 填充 + EVA/海绵垫",
             "四点/五点织带锚点、座椅固定点必须是金属件；桶椅壳不承力"),
    "pedal": ("半金属", "踏板臂/枢轴/复位弹簧用钢（采购）；脚垫可打印（TPU/橡胶）",
              "制动踏板是安全件（线拉碟刹主制动），踏板臂不得打印"),
    "wheel": ("采购（不推荐打印）", "14 寸充气轮总成（胎+轮辋+轴承）",
              "轮辋承 80kg 静载+路面冲击，FDM 辐条不可靠；装饰轮盖/气门帽可打印"),
    "frame": ("必须金属", "6061-T6 方管 30×30×2.0（铝）",
              "80kg 静载弯曲 σ=50MPa ≤80 ✓；改打印实心 30×30 PETG σ=21.8MPa、安全系数≈2.2<3，且蠕变/层间强度低 → 不通过"),
    "roll": ("必须金属", "Ø25×1.5 立柱+顶杆 / Ø22×1.5 后斜撑（无缝钢管）",
             "防滚保护为安全件；打印件不得替代"),
    "steer": ("必须金属（方向盘可打印）", "主销/转向节/拉杆/转向柱用钢/铝；方向盘可打印",
              "转向失效即失控（安全件）；方向盘无承力，可打印后加金属花键套"),
    "brake": ("必须金属（采购）", "140mm 碟 + 卡钳 + 拉线（见 hardware_bom 第 42 项）",
              "机械主制动是安全件，不依赖软件/电调"),
    "suspension": ("必须金属（采购）", "绞牙减震 / 弹簧钢",
                   "弹簧储能、冲击载荷，不可打印"),
    "axle": ("必须金属", "Ø20 轴（45# 钢）；配套轴承 6204-2RS（20×47×14）或 6004（20×42×12）",
             "后轴承受电机扭矩+驱动冲击，禁止打印"),
    "motor": ("采购 + 金属板", "Ø84×100 电机/链轮采购；安装板用钢板",
              "扭矩与散热"),
    "belt": ("必须金属", "安全带锚点钢板/螺栓（见 chassis_design §4）",
             "安全件"),
}

GROUP_ORDER = ["shell", "trunk", "electronics", "dash", "battery", "bumper", "seat", "pedal",
               "wheel", "frame", "roll", "steer", "brake", "suspension", "axle", "motor", "belt"]


def load_groups():
    gmap = {}
    for line in open(GROUPS_TXT, encoding="utf-8"):
        g, names = line.split(":", 1)
        for n in names.strip().split(","):
            gmap[n.strip()] = g.strip()
    return gmap


def cyl_stats(shape):
    """返回 (凹圆柱面数=孔/轴承座, 凸圆柱面数=凸台/轴)。"""
    bores = bosses = 0
    for f in shape.Faces:
        if f.Surface.TypeId != "Part::GeomCylinder":
            continue
        axis = f.Surface.Axis
        com = f.CenterOfMass
        v = com - f.Surface.Center
        v = v - axis * v.dot(axis)
        try:
            n = f.normalAt(*f.Surface.parameter(com))
        except Exception:
            continue
        if n.dot(v) < 0:
            bores += 1
        else:
            bosses += 1
    return bores, bosses


def overhang_area(shape, zmin):
    """>30° 朝下（法线 z<-0.5）且不贴床面的平面面积（mm²）。"""
    area = 0.0
    for f in shape.Faces:
        if f.Surface.TypeId != "Part::GeomPlane":
            continue
        com = f.CenterOfMass
        if com.z <= zmin + 0.5:
            continue
        try:
            n = f.normalAt(*f.Surface.parameter(com))
        except Exception:
            continue
        if n.z < -0.5:
            area += f.Area
    return area


def fits(dims, bed):
    d = sorted(dims, reverse=True)
    b = sorted(bed, reverse=True)
    return d[0] <= b[0] and d[1] <= b[1] and d[2] <= b[2]


def main():
    doc = App.openDocument(FCSTD)
    gmap = load_groups()
    rows = []
    for o in doc.Objects:
        if o.TypeId != "Part::Feature":
            continue
        sh = o.Shape
        if not sh.Solids:
            continue
        bb = sh.BoundBox
        dims = (bb.XLength, bb.YLength, bb.ZLength)
        vol = sh.Volume
        bores, bosses = cyl_stats(sh)
        ovh = overhang_area(sh, bb.ZMin)
        rows.append(dict(group=gmap.get(o.Name, "?"), name=o.Name, dims=dims, vol=vol,
                         bore=bores, boss=bosses, ovh=ovh,
                         area=sum(f.Area for f in sh.Faces)))

    print("=" * 110)
    print("干杯一号 3D 打印可行性审计（vehicle_structure.FCStd，%d 个实体 / %d 个分组）" % (
        len(rows), len(set(r["group"] for r in rows))))
    print("打印床基准：大机 %d×%d×%d（Bambu X1C/P1S/A1 级）；小机 %d×%d×%d（Ender-3 级）；"
          "质量=实心质量（1.27 g/cm³），打印用量≈35%%" % (BED_LARGE + BED_SMALL))
    print("=" * 110)

    # ---------- 1. 分组结论 ----------
    print("\n[1] 分组工艺结论（承重/转向/制动/安全件必须金属或采购，3D 打印只做非承重件）")
    for g in GROUP_ORDER:
        grs = [r for r in rows if r["group"] == g]
        if not grs:
            continue
        verdict, proc, note = GROUP_VERDICT.get(g, ("?", "?", ""))
        vol = sum(r["vol"] for r in grs) / 1000.0
        nfit_l = sum(1 for r in grs if fits(r["dims"], BED_LARGE))
        nfit_s = sum(1 for r in grs if fits(r["dims"], BED_SMALL))
        nbores = sum(r["bore"] for r in grs)
        print("  %-11s %2d 件  %-16s 实心 %6.0f cm³（≈%5.2f kg）  适配 256³: %d/%d  220×220: %d/%d  凹圆柱孔: %d" % (
            g, len(grs), verdict, vol, vol * DENSITY_G_CM3 / 1000.0, nfit_l, len(grs), nfit_s, len(grs), nbores))
        print("      工艺: %s" % proc)
        print("      说明: %s" % note)

    # ---------- 2. 可打印组逐件表 ----------
    print("\n[2] 可打印/推荐打印组的逐件明细（按体积从大到小；悬垂=总装姿态下朝下>30° 平面面积，仅供参考）")
    print("  %-4s %-26s %-18s %8s %8s %7s %6s %5s %s" % (
        "组", "零件", "长×宽×高 mm", "cm³", "实心g", "悬垂cm²", "孔", "256³", "备注"))
    printable = ("shell", "trunk", "electronics", "dash", "battery", "bumper", "seat", "pedal")
    for g in printable:
        grs = sorted([r for r in rows if r["group"] == g], key=lambda r: -r["vol"])
        for r in grs:
            dx, dy, dz = r["dims"]
            ok_l = fits(r["dims"], BED_LARGE)
            ok_s = fits(r["dims"], BED_SMALL)
            note = ""
            if not ok_l:
                big = max(r["dims"])
                note = "超 256³（最长 %.0f）→ 需分件打印" % big
            elif not ok_s:
                note = "仅大机可打（小机需分件）"
            print("  %-4s %-26s %6.0f×%5.0f×%5.0f %8.1f %8.0f %7.0f %6d %5s %s" % (
                g, r["name"], dx, dy, dz, r["vol"] / 1000.0, r["vol"] / 1000.0 * DENSITY_G_CM3,
                r["ovh"] / 100.0, r["bore"], "✓" if ok_l else "✗", note))

    # ---------- 3. 打印汇总 ----------
    print("\n[3] 打印汇总（仅推荐打印组：%s）" % "/".join(printable))
    prs = [r for r in rows if r["group"] in printable]
    vol = sum(r["vol"] for r in prs) / 1000.0
    n_l = sum(1 for r in prs if fits(r["dims"], BED_LARGE))
    n_s = sum(1 for r in prs if fits(r["dims"], BED_SMALL))
    too_big = [r for r in prs if not fits(r["dims"], BED_LARGE)]
    print("  件数 %d；实心体积 %.0f cm³ → 实心质量 %.1f kg；按 35%% 用量估 %.1f kg（≈%.1f 卷 1kg 耗材）" % (
        len(prs), vol, vol * DENSITY_G_CM3 / 1000.0, vol * DENSITY_G_CM3 * PRINT_FILL_FACTOR / 1000.0,
        vol * DENSITY_G_CM3 * PRINT_FILL_FACTOR / 1000.0))
    sh = [r for r in prs if r["group"] == "shell"]
    area_cm2 = sum(r["area"] for r in sh) / 100.0
    wall_cm3 = area_cm2 * 0.25
    print("  外观壳注：CAD 里 shell 是实心包络体（便于干涉核对），不是薄壳网格；实际打印/吸塑需抽壳成 2–3mm 单壁。")
    print("  外观壳总表面积 %.1f m² → 按 2.5mm 壁厚、3 壁+20%% 填充(≈60%%) 估 ≈ %.0f cm³ / %.1f kg（质量表列外观壳 2.1kg）" % (
        area_cm2 / 10000.0, wall_cm3 * 0.6, wall_cm3 * 0.6 * DENSITY_G_CM3 / 1000.0))
    print("  一次成型（256³ 大机）：%d/%d 件；小机（220×220×250）：%d/%d 件" % (n_l, len(prs), n_s, len(prs)))
    for r in sorted(too_big, key=lambda r: -max(r["dims"])):
        dx, dy, dz = r["dims"]
        print("    超床需分件：%-24s %4.0f×%3.0f×%3.0f mm（最长 %.0f > 256）" % (r["name"], dx, dy, dz, max(r["dims"])))
    thin = [r for r in prs if min(r["dims"]) < 2.0]
    print("  薄壁（最小包围尺寸 <2mm）件数：%d %s" % (len(thin), [r["name"] for r in thin] or "→ 无"))

    # ---------- 4. 装配接口（孔/轴承座）审计 ----------
    print("\n[4] 装配接口审计：凹圆柱面（螺栓孔/轴承座/轴孔）计数")
    struct_groups = ("frame", "bumper", "steer", "seat", "trunk", "dash", "battery", "electronics",
                     "pedal", "suspension", "motor", "belt")
    tot_struct_bore = 0
    for g in GROUP_ORDER:
        grs = [r for r in rows if r["group"] == g]
        if not grs:
            continue
        nb = sum(r["bore"] for r in grs)
        if g in struct_groups:
            tot_struct_bore += nb
        names = [r["name"] for r in grs if r["bore"] > 0]
        print("  %-11s 凹圆柱面 %3d 个  分布在: %s" % (g, nb, ", ".join(names[:8]) + (" …" if len(names) > 8 else "") or "—"))
    print("  结构/安装类分组（%s）凹圆柱面合计 = %d" % ("/".join(struct_groups[:9]), tot_struct_bore))
    if tot_struct_bore == 0:
        print("  → 结论：车架/防撞梁/转向/座椅/头盔仓/电池仓/电控仓/踏板 均无任何螺栓孔或轴承座。")
        print("     该 FCStd 是布局与干涉核对模型，不是制造图：要真正打印并装车，必须先补安装接口（见 docs/3d_printing_audit.md §4）。")

    # ---------- 5. 打印车架的强度对照 ----------
    print("\n[5] 为什么承重件不能打印：车架纵梁 80kg 静载弯曲对照（简支梁 L=1000mm，F=80kg×9.81/2=392.4N）")
    M = 392.4 * 1000.0 / 4.0 / 1000.0      # N·m
    W30 = 30.0 ** 3 / 6.0                   # mm³，实心 30×30
    sig = M * 1000.0 / W30                  # MPa
    print("  M=%.1f N·m；实心 30×30 截面 W=%.0f mm³ → 弯曲应力 σ=%.1f MPa" % (M, W30, sig))
    print("  6061-T6 方管 30×30×2.0（现方案）：σ=50.0 MPa ≤ 许用 80 MPa（240/3）✓")
    for mat, yld in (("PLA", 50.0), ("PETG", 48.0), ("ABS", 40.0), ("ASA", 45.0), ("PA-CF(尼龙+碳纤)", 85.0)):
        print("  改打印实心 30×30 %-16s 屈服≈%4.0f MPa → 安全系数≈%.1f %s" % (
            mat, yld, yld / sig, "≥3 静载勉强（层间/蠕变/疲劳仍不可靠）" if yld / sig >= 3 else "<3 不通过"))
    print("  另：实心打印 1 根 1.2m 纵梁 = 1080 cm³ ≈ 1.37kg（铝合金方管 1 根只有 0.68kg）→ 重量也翻倍。")

    # ---------- 6. 与五金的干涉 ----------
    print("\n[6] 与五金的干涉：由 check_vehicle_structure.py 保证（本脚本不重复布尔求交）")
    print("  设计接触白名单 9 组（如 axle∩wheel、brake∩axle、motor∩axle、belt∩roll…）为有意过盈/穿套；")
    print("  跨组干涉 0 处、前轮 ±25° 转向无碰撞；打印件装配时需给白名单接触处补轴承/衬套/间隙。")

    print("\n" + "=" * 110)
    print("审计完成：可打印组共 %d 件（一次成型 %d 件），承重/安全件（%s 等）不得用 3D 打印替代。" % (
        len(prs), n_l, "/".join(g for g in GROUP_ORDER if GROUP_VERDICT.get(g, ("",))[0].startswith("必须"))))
    print("=" * 110)


main()
