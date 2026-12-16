"""生成 OpenKidCar Sensor Protection Board v0.1 的 PCB（pcbnew 脚本）。

用法（KiCad 自带 Python）：
  "C:/Program Files/KiCad/10.0/bin/python.exe" build_pcb.py
"""

import os

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
BOARD_PATH = os.path.join(HERE, "OpenKidCar_SensorProtection.kicad_pcb")
# 官方 KiCad 10 封装库；装在别处时用环境变量 KICAD_FOOTPRINT_DIR 指过去
LIB = os.environ.get("KICAD_FOOTPRINT_DIR",
                     r"C:\Program Files\KiCad\10.0\share\kicad\footprints")

FP = {
    "R": ("Resistor_THT.pretty", "R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal"),
    "C": ("Capacitor_THT.pretty", "C_Disc_D5.0mm_W2.5mm_P5.00mm"),
    "D": ("Diode_THT.pretty", "D_DO-35_SOD27_P7.62mm_Horizontal"),
    "J2": ("Connector_PinHeader_2.54mm.pretty", "PinHeader_1x02_P2.54mm_Vertical"),
    "J10": ("Connector_PinHeader_2.54mm.pretty", "PinHeader_1x10_P2.54mm_Vertical"),
    "J12": ("Connector_PinHeader_2.54mm.pretty", "PinHeader_1x12_P2.54mm_Vertical"),
    "MH": ("MountingHole.pretty", "MountingHole_3.2mm_M3"),
}

# ref: (footprint key, value, x, y, {pin: net})
COMPS = {
    "J1": ("J10", "SensorHarness", 6, 10, {
        1: "+5V", 2: "+5V", 3: "GND", 4: "GND", 5: "A0_IN",
        6: "A1_IN", 7: "A2_IN", 8: "A4_IN", 9: "A5_IN", 10: "GND"}),
    "J3": ("J12", "ToMega", 94, 10, {
        1: "+5V", 2: "+5V", 3: "GND", 4: "GND", 5: "A0_PROT", 6: "A1_PROT",
        7: "A2_PROT", 8: "A3_PROT", 9: "A4_PROT", 10: "A5_PROT", 11: "GND", 12: "GND"}),
    "J2": ("J2", "Battery24V", 6, 50, {1: "BAT24_IN", 2: "GND"}),
    "R1": ("R", "1k", 16, 16, {1: "A0_IN", 2: "A0_PROT"}),
    "R2": ("R", "1k", 16, 22, {1: "A1_IN", 2: "A1_PROT"}),
    "R3": ("R", "1k", 16, 28, {1: "A2_IN", 2: "A2_PROT"}),
    "R7": ("R", "1k", 16, 34, {1: "A4_IN", 2: "A4_PROT"}),
    "R8": ("R", "1k", 16, 40, {1: "A5_IN", 2: "A5_PROT"}),
    "R4": ("R", "30k", 18, 50, {1: "BAT24_IN", 2: "A3_DIV"}),
    "R5": ("R", "4.7k", 28.16, 58, {1: "A3_DIV", 2: "GND"}),
    "R6": ("R", "1k", 40, 50, {1: "A3_DIV", 2: "A3_PROT"}),
    "C1": ("C", "100nF", 46, 16, {1: "A0_PROT", 2: "GND"}),
    "C2": ("C", "100nF", 46, 22, {1: "A1_PROT", 2: "GND"}),
    "C3": ("C", "100nF", 46, 28, {1: "A2_PROT", 2: "GND"}),
    "C5": ("C", "100nF", 46, 34, {1: "A4_PROT", 2: "GND"}),
    "C6": ("C", "100nF", 46, 40, {1: "A5_PROT", 2: "GND"}),
    "C4": ("C", "100nF", 56, 50, {1: "A3_PROT", 2: "GND"}),
    "D1": ("D", "5.1V", 66, 16, {1: "A0_PROT", 2: "GND"}),
    "D2": ("D", "5.1V", 66, 22, {1: "A1_PROT", 2: "GND"}),
    "D3": ("D", "5.1V", 66, 28, {1: "A2_PROT", 2: "GND"}),
    "D5": ("D", "5.1V", 66, 34, {1: "A4_PROT", 2: "GND"}),
    "D6": ("D", "5.1V", 66, 40, {1: "A5_PROT", 2: "GND"}),
    "D4": ("D", "5.1V", 68, 50, {1: "A3_PROT", 2: "GND"}),
    "H1": ("MH", "M3", 4, 3, {}),
    "H2": ("MH", "M3", 96, 3, {}),
    "H3": ("MH", "M3", 4, 67, {}),
    "H4": ("MH", "M3", 96, 67, {}),
}
NETS = ["+5V", "GND", "A0_IN", "A0_PROT", "A1_IN", "A1_PROT", "A2_IN", "A2_PROT",
        "A3_DIV", "A3_PROT", "A4_IN", "A4_PROT", "A5_IN", "A5_PROT", "BAT24_IN"]

# 从零创建板子，保证脚本可重复运行
board = pcbnew.NewBoard(BOARD_PATH)
ds = board.GetDesignSettings()
# 常规厂商能力：钻孔 >= 0.3 mm、环宽 >= 0.13 mm -> 过孔直径 >= 0.56 mm
ds.m_ViasMinSize = pcbnew.FromMM(0.56)
ds.m_MinThroughDrill = pcbnew.FromMM(0.3)
ds.m_ViasMinAnnularWidth = pcbnew.FromMM(0.13)
for x1, y1, x2, y2 in [(0, 0, 100, 0), (100, 0, 100, 70),
                       (100, 70, 0, 70), (0, 70, 0, 0)]:
    seg = pcbnew.PCB_SHAPE(board)
    seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
    seg.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(x1), pcbnew.FromMM(y1)))
    seg.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(x2), pcbnew.FromMM(y2)))
    seg.SetLayer(pcbnew.Edge_Cuts)
    seg.SetWidth(pcbnew.FromMM(0.15))
    board.Add(seg)

net = {}
for name in NETS:
    ni = pcbnew.NETINFO_ITEM(board, name)
    board.Add(ni)
    net[name] = ni

for ref, (key, val, x, y, pins) in COMPS.items():
    libdir, fname = FP[key]
    fp = pcbnew.FootprintLoad(os.path.join(LIB, libdir), fname)
    fp.SetFPID(pcbnew.LIB_ID(libdir.replace(".pretty", ""), fname))
    fp.SetReference(ref)
    fp.SetValue(val)
    if key == "MH":
        fp.SetExcludedFromBOM(False)
    fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
    board.Add(fp)
    for pad in fp.Pads():
        num = pad.GetNumber()
        n = pins.get(int(num)) if num.isdigit() else None
        if n:
            pad.SetNet(net[n])


def trk(x1, y1, x2, y2, n, w=0.4, layer=pcbnew.F_Cu):
    t = pcbnew.PCB_TRACK(board)
    t.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(x1), pcbnew.FromMM(y1)))
    t.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(x2), pcbnew.FromMM(y2)))
    t.SetWidth(pcbnew.FromMM(w))
    t.SetLayer(layer)
    t.SetNet(net[n])
    board.Add(t)


def via(x, y, n):
    v = pcbnew.PCB_VIA(board)
    v.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
    v.SetWidth(pcbnew.FromMM(0.8))
    v.SetDrill(pcbnew.FromMM(0.4))
    v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    v.SetNet(net[n])
    board.Add(v)


# +5V 两条总线
trk(6, 10, 6, 8, "+5V", 0.5)
trk(6, 8, 94, 8, "+5V", 0.5)
trk(94, 8, 94, 10, "+5V", 0.5)
trk(6, 12.54, 94, 12.54, "+5V", 0.5)
trk(50, 8, 50, 12.54, "+5V", 0.5)   # 连接两条 +5V 支路

# 五路单端通道：J1 -> R -> (C,D 并联到地) -> J3
ROWS = [
    ("A0", 16, 5, 20.16, "A0_IN", "A0_PROT"),
    ("A1", 22, 6, 22.70, "A1_IN", "A1_PROT"),
    ("A2", 28, 7, 25.24, "A2_IN", "A2_PROT"),
    ("A4", 34, 8, 30.32, "A4_IN", "A4_PROT"),
    ("A5", 40, 9, 32.86, "A5_IN", "A5_PROT"),
]
for name, y, j1pin, j3y, nin, nout in ROWS:
    j1y = 10 + (j1pin - 1) * 2.54
    trk(6, j1y, 16, y, nin)
    bus = y - 2
    trk(26.16, y, 26.16, bus, nout)
    trk(26.16, bus, 78, bus, nout)
    trk(46, bus, 46, y, nout)
    trk(66, bus, 66, y, nout)
    trk(78, bus, 94, j3y, nout)

# A3：24V -> 30k/4.7k 分压 -> 1k -> 滤波/钳位 -> J3.8（走底层绕开其他信号）
trk(6, 50, 18, 50, "BAT24_IN")
trk(28.16, 50, 28.16, 58, "A3_DIV")
trk(28.16, 50, 40, 50, "A3_DIV")
trk(50.16, 50, 50.16, 47.5, "A3_PROT")
trk(50.16, 47.5, 78, 47.5, "A3_PROT")
trk(56, 47.5, 56, 50, "A3_PROT")
trk(68, 47.5, 68, 50, "A3_PROT")
via(78, 47.5, "A3_PROT")
trk(78, 47.5, 97, 47.5, "A3_PROT", 0.4, pcbnew.B_Cu)
trk(97, 47.5, 97, 27.78, "A3_PROT", 0.4, pcbnew.B_Cu)
trk(97, 27.78, 94, 27.78, "A3_PROT", 0.4, pcbnew.B_Cu)

# 顶层 + 底层 GND 铺铜（顶层给 A*_PROT 模拟走线提供参考平面）
for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
    zone = pcbnew.ZONE(board)
    zone.SetLayer(layer)
    zone.SetNet(net["GND"])
    zone.SetMinThickness(pcbnew.FromMM(0.25))
    outline = zone.Outline()
    outline.NewOutline()
    for x, y in [(0.5, 0.5), (99.5, 0.5), (99.5, 69.5), (0.5, 69.5)]:
        outline.Append(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
    board.Add(zone)

    # 安装孔周围禁止铺铜（避免 NPTH 与 GND 铜皮间距违规）
    for hx, hy in [(4, 3), (96, 3), (4, 67), (96, 67)]:
        keep = pcbnew.ZONE(board)
        keep.SetLayer(layer)
        keep.SetIsRuleArea(True)
        keep.SetDoNotAllowPads(False)
        keep.SetDoNotAllowTracks(False)
        keep.SetDoNotAllowVias(False)
        keep.SetDoNotAllowFootprints(False)
        keep.SetDoNotAllowZoneFills(True)
        ko = keep.Outline()
        ko.NewOutline()
        for x, y in [(max(0.5, hx - 4), max(0.5, hy - 4)),
                     (min(99.5, hx + 4), max(0.5, hy - 4)),
                     (min(99.5, hx + 4), min(69.5, hy + 4)),
                     (max(0.5, hx - 4), min(69.5, hy + 4))]:
            ko.Append(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
        board.Add(keep)

pcbnew.ZONE_FILLER(board).Fill(board.Zones())

pcbnew.SaveBoard(BOARD_PATH, board)
print("SAVED", BOARD_PATH, "footprints", len(board.GetFootprints()),
      "tracks", len(board.GetTracks()))
