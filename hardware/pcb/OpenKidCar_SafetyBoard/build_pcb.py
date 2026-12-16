"""生成 OpenKidCar Safety Control Board v0.1 PCB（pcbnew 脚本）。

用法（KiCad 自带 Python）：
  "C:/Program Files/KiCad/10.0/bin/python.exe" build_pcb.py
"""

import os

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
BOARD_PATH = os.path.join(HERE, "OpenKidCar_SafetyBoard.kicad_pcb")
# 官方 KiCad 10 封装库；装在别处时用环境变量 KICAD_FOOTPRINT_DIR 指过去
LIB = os.environ.get("KICAD_FOOTPRINT_DIR",
                     r"C:\Program Files\KiCad\10.0\share\kicad\footprints")

FP = {
    "J2": ("Connector_PinHeader_2.54mm.pretty", "PinHeader_1x02_P2.54mm_Vertical"),
    "D": ("Diode_THT.pretty", "D_DO-41_SOD81_P10.16mm_Horizontal"),
    "MH": ("MountingHole.pretty", "MountingHole_3.2mm_M3"),
}

COMPS = {
    "J1": ("J2", "24V_IN", 6, 10, {1: "+24V_IN", 2: "GND"}),
    "J2": ("J2", "ESTOP", 6, 26, {1: "+24V_IN", 2: "COIL_P"}),
    "J3": ("J2", "CONTACTOR", 52, 26, {1: "COIL_P", 2: "GND"}),
    "J4": ("J2", "24V_SENSE", 52, 10, {1: "+24V_IN", 2: "GND"}),
    "D1": ("D", "1N4007", 30, 38, {1: "COIL_P", 2: "GND"}),
    "H1": ("MH", "M3", 4, 3, {}),
    "H2": ("MH", "M3", 66, 3, {}),
    "H3": ("MH", "M3", 4, 47, {}),
    "H4": ("MH", "M3", 66, 47, {}),
}
NETS = ["+24V_IN", "COIL_P", "GND"]

board = pcbnew.NewBoard(BOARD_PATH)
ds = board.GetDesignSettings()
# 常规厂商能力：钻孔 >= 0.3 mm、环宽 >= 0.13 mm -> 过孔直径 >= 0.56 mm
ds.m_ViasMinSize = pcbnew.FromMM(0.56)
ds.m_MinThroughDrill = pcbnew.FromMM(0.3)
ds.m_ViasMinAnnularWidth = pcbnew.FromMM(0.13)
for x1, y1, x2, y2 in [(0, 0, 70, 0), (70, 0, 70, 50),
                       (70, 50, 0, 50), (0, 50, 0, 0)]:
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


def trk(x1, y1, x2, y2, n, w=0.4):
    t = pcbnew.PCB_TRACK(board)
    t.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(x1), pcbnew.FromMM(y1)))
    t.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(x2), pcbnew.FromMM(y2)))
    t.SetWidth(pcbnew.FromMM(w))
    t.SetLayer(pcbnew.F_Cu)
    t.SetNet(net[n])
    board.Add(t)


# +24V_IN：J1.1 -> J2.1 与 J4.1
trk(6, 10, 10, 10, "+24V_IN")
trk(10, 10, 10, 26, "+24V_IN")
trk(10, 26, 6, 26, "+24V_IN")
trk(10, 22, 48, 22, "+24V_IN")
trk(48, 22, 48, 10, "+24V_IN")
trk(48, 10, 52, 10, "+24V_IN")

# COIL_P：J2.2 -> D1.1 -> J3.1
trk(6, 28.54, 14, 28.54, "COIL_P")
trk(14, 28.54, 14, 38, "COIL_P")
trk(14, 38, 30, 38, "COIL_P")
trk(30, 38, 30, 26, "COIL_P")
trk(30, 26, 52, 26, "COIL_P")

# 顶层 + 底层 GND 铺铜 + 安装孔禁铺
for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
    zone = pcbnew.ZONE(board)
    zone.SetLayer(layer)
    zone.SetNet(net["GND"])
    zone.SetMinThickness(pcbnew.FromMM(0.25))
    outline = zone.Outline()
    outline.NewOutline()
    for x, y in [(0.5, 0.5), (69.5, 0.5), (69.5, 49.5), (0.5, 49.5)]:
        outline.Append(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
    board.Add(zone)
    for hx, hy in [(4, 3), (66, 3), (4, 47), (66, 47)]:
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
                     (min(69.5, hx + 4), max(0.5, hy - 4)),
                     (min(69.5, hx + 4), min(49.5, hy + 4)),
                     (max(0.5, hx - 4), min(49.5, hy + 4))]:
            ko.Append(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
        board.Add(keep)
pcbnew.ZONE_FILLER(board).Fill(board.Zones())
pcbnew.SaveBoard(BOARD_PATH, board)
print("SAVED", BOARD_PATH, "footprints", len(board.GetFootprints()),
      "tracks", len(board.GetTracks()))
