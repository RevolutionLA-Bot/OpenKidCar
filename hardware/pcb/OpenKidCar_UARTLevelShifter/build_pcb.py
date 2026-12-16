"""生成 OpenKidCar UART Level Shifter v0.1 PCB（pcbnew 脚本）。

用法（KiCad 自带 Python）：
  "C:/Program Files/KiCad/10.0/bin/python.exe" build_pcb.py
"""

import os

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
BOARD_PATH = os.path.join(HERE, "OpenKidCar_UARTLevelShifter.kicad_pcb")
LIB = r"C:\Program Files\KiCad\10.0\share\kicad\footprints"

FP = {
    "U1": ("Package_SO.pretty", "SSOP-8_2.95x2.8mm_P0.65mm"),
    "C": ("Capacitor_THT.pretty", "C_Disc_D5.0mm_W2.5mm_P5.00mm"),
    "J4": ("Connector_PinHeader_2.54mm.pretty", "PinHeader_1x04_P2.54mm_Vertical"),
    "MH": ("MountingHole.pretty", "MountingHole_3.2mm_M3"),
}

# ref: (fp key, value, x, y, {pin: net})
COMPS = {
    "U1": ("U1", "TXS0102DCT", 28, 24, {
        1: "MEGA_RX1", 2: "GND", 3: "+3V3", 4: "PI_TX",
        5: "PI_RX", 6: "+3V3", 7: "+5V", 8: "MEGA_TX1"}),
    "C1": ("C", "100nF", 40, 32, {1: "+3V3", 2: "GND"}),
    "C2": ("C", "100nF", 40, 16, {1: "+5V", 2: "GND"}),
    "J1": ("J4", "MegaUART", 6, 10, {
        1: "+5V", 2: "GND", 3: "MEGA_TX1", 4: "MEGA_RX1"}),
    "J2": ("J4", "PiUART", 6, 26, {
        1: "+3V3", 2: "GND", 3: "PI_TX", 4: "PI_RX"}),
    "H1": ("MH", "M3", 4, 3, {}),
    "H2": ("MH", "M3", 56, 3, {}),
    "H3": ("MH", "M3", 4, 42, {}),
    "H4": ("MH", "M3", 56, 42, {}),
}
NETS = ["+5V", "+3V3", "GND", "MEGA_TX1", "MEGA_RX1", "PI_TX", "PI_RX"]

board = pcbnew.NewBoard(BOARD_PATH)
ds = board.GetDesignSettings()
ds.m_ViasMinSize = pcbnew.FromMM(0.4)
ds.m_MinThroughDrill = pcbnew.FromMM(0.2)
ds.m_ViasMinAnnularWidth = pcbnew.FromMM(0.1)
for x1, y1, x2, y2 in [(0, 0, 60, 0), (60, 0, 60, 45),
                       (60, 45, 0, 45), (0, 45, 0, 0)]:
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


def trk(x1, y1, x2, y2, n, w=0.25, layer=pcbnew.F_Cu):
    t = pcbnew.PCB_TRACK(board)
    t.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(x1), pcbnew.FromMM(y1)))
    t.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(x2), pcbnew.FromMM(y2)))
    t.SetWidth(pcbnew.FromMM(w))
    t.SetLayer(layer)
    t.SetNet(net[n])
    board.Add(t)


def via(x, y, n, dia=0.4, drill=0.2):
    v = pcbnew.PCB_VIA(board)
    v.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
    v.SetWidth(pcbnew.FromMM(dia))
    v.SetDrill(pcbnew.FromMM(drill))
    v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    v.SetNet(net[n])
    board.Add(v)


# 顶层信号（U1 外侧引脚直接出线）
trk(6, 17.62, 10, 17.62, "MEGA_RX1")
trk(10, 17.62, 10, 21, "MEGA_RX1")
trk(10, 21, 22, 23.03, "MEGA_RX1")
trk(22, 23.03, 26.3, 23.03, "MEGA_RX1")

trk(6, 15.08, 12, 15.08, "MEGA_TX1")
trk(12, 15.08, 12, 12, "MEGA_TX1")
trk(12, 12, 36, 12, "MEGA_TX1")
trk(36, 12, 36, 20, "MEGA_TX1")
trk(36, 20, 29.7, 23.03, "MEGA_TX1")

trk(6, 31.08, 10, 31.08, "PI_TX")
trk(10, 31.08, 10, 29, "PI_TX")
trk(10, 29, 22, 24.97, "PI_TX")
trk(22, 24.97, 26.3, 24.97, "PI_TX")

trk(6, 33.62, 8, 33.62, "PI_RX")
trk(8, 33.62, 8, 38, "PI_RX")
trk(8, 38, 34, 38, "PI_RX")
trk(34, 38, 34, 28, "PI_RX")
trk(34, 28, 29.7, 24.97, "PI_RX")

# 焊盘内过孔：U1 内部电源/地引脚 + 顶层信号无法到达时使用
via(26.3, 23.67, "GND")     # pin2
via(26.3, 24.33, "+3V3")    # pin3
via(29.7, 24.33, "+3V3")    # pin6
via(29.7, 23.67, "+5V")     # pin7

# 底层电源
trk(6, 10, 8, 10, "+5V", 0.3, pcbnew.B_Cu)
trk(8, 10, 8, 6, "+5V", 0.3, pcbnew.B_Cu)
trk(8, 6, 48, 6, "+5V", 0.3, pcbnew.B_Cu)
trk(48, 6, 48, 14, "+5V", 0.3, pcbnew.B_Cu)
trk(48, 14, 34, 14, "+5V", 0.3, pcbnew.B_Cu)
trk(40, 14, 40, 16, "+5V", 0.3, pcbnew.B_Cu)
trk(34, 14, 34, 22, "+5V", 0.3, pcbnew.B_Cu)
trk(34, 22, 29.7, 23.67, "+5V", 0.3, pcbnew.B_Cu)

trk(6, 26, 4, 26, "+3V3", 0.3, pcbnew.B_Cu)
trk(4, 26, 4, 36, "+3V3", 0.3, pcbnew.B_Cu)
trk(4, 36, 40, 36, "+3V3", 0.3, pcbnew.B_Cu)
trk(40, 36, 40, 32, "+3V3", 0.3, pcbnew.B_Cu)
trk(20, 36, 20, 27, "+3V3", 0.3, pcbnew.B_Cu)
trk(20, 27, 29.7, 27, "+3V3", 0.3, pcbnew.B_Cu)
trk(26.3, 27, 26.3, 24.33, "+3V3", 0.3, pcbnew.B_Cu)
trk(29.7, 27, 29.7, 24.33, "+3V3", 0.3, pcbnew.B_Cu)

# 底层 GND 铺铜 + 安装孔禁铺
zone = pcbnew.ZONE(board)
zone.SetLayer(pcbnew.B_Cu)
zone.SetNet(net["GND"])
zone.SetMinThickness(pcbnew.FromMM(0.25))
outline = zone.Outline()
outline.NewOutline()
for x, y in [(0.5, 0.5), (59.5, 0.5), (59.5, 44.5), (0.5, 44.5)]:
    outline.Append(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
board.Add(zone)
for hx, hy in [(4, 3), (56, 3), (4, 42), (56, 42)]:
    keep = pcbnew.ZONE(board)
    keep.SetLayer(pcbnew.B_Cu)
    keep.SetIsRuleArea(True)
    keep.SetDoNotAllowPads(False)
    keep.SetDoNotAllowTracks(False)
    keep.SetDoNotAllowVias(False)
    keep.SetDoNotAllowFootprints(False)
    keep.SetDoNotAllowZoneFills(True)
    ko = keep.Outline()
    ko.NewOutline()
    for x, y in [(max(0.5, hx - 4), max(0.5, hy - 4)),
                 (min(59.5, hx + 4), max(0.5, hy - 4)),
                 (min(59.5, hx + 4), min(44.5, hy + 4)),
                 (max(0.5, hx - 4), min(44.5, hy + 4))]:
        ko.Append(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
    board.Add(keep)
pcbnew.ZONE_FILLER(board).Fill(board.Zones())
pcbnew.SaveBoard(BOARD_PATH, board)
print("SAVED", BOARD_PATH, "footprints", len(board.GetFootprints()),
      "tracks", len(board.GetTracks()))
