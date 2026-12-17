"""生成 OpenKidCar IO Breakout v0.1 PCB（pcbnew 脚本）。

用法（KiCad 自带 Python）：
  "C:/Program Files/KiCad/10.0/bin/python.exe" build_pcb.py
"""

import os

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
BOARD_PATH = os.path.join(HERE, "OpenKidCar_IOBreakout.kicad_pcb")
# 官方 KiCad 10 封装库；装在别处时用环境变量 KICAD_FOOTPRINT_DIR 指过去
LIB = os.environ.get("KICAD_FOOTPRINT_DIR",
                     r"C:\Program Files\KiCad\10.0\share\kicad\footprints")

FP = {
    "J2": ("Connector_PinHeader_2.54mm.pretty", "PinHeader_1x02_P2.54mm_Vertical"),
    "J3": ("Connector_PinHeader_2.54mm.pretty", "PinHeader_1x03_P2.54mm_Vertical"),
    "J6": ("Connector_PinHeader_2.54mm.pretty", "PinHeader_1x06_P2.54mm_Vertical"),
    "J7": ("Connector_PinHeader_2.54mm.pretty", "PinHeader_1x07_P2.54mm_Vertical"),
    "J16": ("Connector_PinHeader_2.54mm.pretty", "PinHeader_1x16_P2.54mm_Vertical"),
    "R": ("Resistor_THT.pretty", "R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal"),
    "MH": ("MountingHole.pretty", "MountingHole_3.2mm_M3"),
}

# ref: (fp key, value, x, y, {pin: net})
COMPS = {
    "J1": ("J16", "MegaIO", 10, 10, {
        1: "D22", 2: "D23", 3: "D24", 4: "D25", 5: "D26", 6: "D27",
        7: "D9", 8: "D10", 9: "D2", 10: "D3", 11: "D4", 12: "D5",
        13: "D11", 14: "GND", 15: "GND", 16: "+5V"}),
    "J2": ("J7", "Buttons", 94, 10, {
        1: "D22", 2: "D23", 3: "D24", 4: "D25", 5: "D26", 6: "D27", 7: "GND"}),
    "J3": ("J2", "ESC", 94, 34, {1: "D9", 2: "GND"}),
    "J4": ("J3", "ServoBench", 94, 44, {1: "D10", 2: "+5V", 3: "GND"}),
    "J5": ("J6", "Lights", 94, 56, {
        1: "D2", 2: "D3", 3: "D4", 4: "D5", 5: "+5V", 6: "GND"}),
    "J6": ("J2", "Strip", 56, 74, {1: "D11_R", 2: "GND"}),
    # 灯带数据线串 330R（docs/powertrain_sizing.md:171）；灯带 5V/电源地走分线盒，不进本板
    "R1": ("R", "330", 30, 60, {1: "D11", 2: "D11_R"}),
    "H1": ("MH", "M3", 4, 3, {}),
    "H2": ("MH", "M3", 96, 3, {}),
    "H3": ("MH", "M3", 4, 77, {}),
    "H4": ("MH", "M3", 96, 77, {}),
}
NETS = ["+5V", "GND", "D22", "D23", "D24", "D25", "D26", "D27",
        "D9", "D10", "D2", "D3", "D4", "D5", "D11", "D11_R"]

board = pcbnew.NewBoard(BOARD_PATH)
ds = board.GetDesignSettings()
# 常规厂商能力：钻孔 >= 0.3 mm、环宽 >= 0.13 mm -> 过孔直径 >= 0.56 mm
ds.m_ViasMinSize = pcbnew.FromMM(0.56)
ds.m_MinThroughDrill = pcbnew.FromMM(0.3)
ds.m_ViasMinAnnularWidth = pcbnew.FromMM(0.13)
for x1, y1, x2, y2 in [(0, 0, 100, 0), (100, 0, 100, 80),
                       (100, 80, 0, 80), (0, 80, 0, 0)]:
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


def trk(x1, y1, x2, y2, n, w=0.3, layer=pcbnew.F_Cu):
    t = pcbnew.PCB_TRACK(board)
    t.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(x1), pcbnew.FromMM(y1)))
    t.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(x2), pcbnew.FromMM(y2)))
    t.SetWidth(pcbnew.FromMM(w))
    t.SetLayer(layer)
    t.SetNet(net[n])
    board.Add(t)


def j1y(pin):
    return 10 + (pin - 1) * 2.54


# 顶层：单列 J1 到各外部连接器的直接扇出（源/目标 y 顺序一致）
TOP = [
    (1, 94, 10, "D22"), (2, 94, 12.54, "D23"), (3, 94, 15.08, "D24"),
    (4, 94, 17.62, "D25"), (5, 94, 20.16, "D26"), (6, 94, 22.7, "D27"),
    (7, 94, 34, "D9"), (8, 94, 44, "D10"),
    (9, 94, 56, "D2"), (10, 94, 58.54, "D3"),
    (11, 94, 61.08, "D4"), (12, 94, 63.62, "D5"),
]
for pin, tx, ty, n in TOP:
    trk(10, j1y(pin), tx, ty, n)

# 灯带数据线：J1.13 -> R1.1（330R）-> R1.2 -> J6.1
trk(10, j1y(13), 30, 60, "D11")
trk(40.16, 60, 56, 74, "D11_R")

# 底层：+5V 从 J1.16 到 J4.2（舵机）/ J5.5（灯光），x=98.5 绕过所有信号线。
# 走线宽度 0.4 → 0.6mm：舵机堵转 2–3A，0.4mm 铜箔（约 1.3A）不够（issue #21 15.5）。
# 底部横段放在 y=79.17：右下角 H4 安装孔（96,77）要求孔间距 ≥0.25mm、
# 板边要求 ≥0.5mm，0.6mm 线宽时可用窗口只有 y∈[78.85, 79.5]，所以取中。
trk(10, 48.1, 12, 48.1, "+5V", 0.6, pcbnew.B_Cu)
trk(12, 48.1, 12, 79.17, "+5V", 0.6, pcbnew.B_Cu)
trk(12, 79.17, 98.5, 79.17, "+5V", 0.6, pcbnew.B_Cu)
trk(98.5, 79.17, 98.5, 66.16, "+5V", 0.6, pcbnew.B_Cu)
trk(98.5, 66.16, 94, 66.16, "+5V", 0.6, pcbnew.B_Cu)
trk(98.5, 79.17, 98.5, 46.54, "+5V", 0.6, pcbnew.B_Cu)
trk(98.5, 46.54, 94, 46.54, "+5V", 0.6, pcbnew.B_Cu)

# 顶层 + 底层 GND 铺铜 + 安装孔禁铺
for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
    zone = pcbnew.ZONE(board)
    zone.SetLayer(layer)
    zone.SetNet(net["GND"])
    zone.SetMinThickness(pcbnew.FromMM(0.25))
    outline = zone.Outline()
    outline.NewOutline()
    for x, y in [(0.5, 0.5), (99.5, 0.5), (99.5, 79.5), (0.5, 79.5)]:
        outline.Append(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
    board.Add(zone)
    for hx, hy in [(4, 3), (96, 3), (4, 77), (96, 77)]:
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
                     (min(99.5, hx + 4), min(79.5, hy + 4)),
                     (max(0.5, hx - 4), min(79.5, hy + 4))]:
            ko.Append(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
        board.Add(keep)
pcbnew.ZONE_FILLER(board).Fill(board.Zones())
pcbnew.SaveBoard(BOARD_PATH, board)
print("SAVED", BOARD_PATH, "footprints", len(board.GetFootprints()),
      "tracks", len(board.GetTracks()))
