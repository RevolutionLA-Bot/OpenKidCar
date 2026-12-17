"""电子托盘布局的唯一数据源（纯 Python，不依赖 FreeCAD）。

`build_electronics_tray.py` 与 `check_tray_holes.py` 都从这里取数，
避免"建模用的孔位"和"核对用的孔位"各写一套而互相漂移。

板子的安装孔坐标与板框尺寸**不是写死的**，而是运行时从
`hardware/pcb/<板名>/<板名>.kicad_pcb` 里读出来的，所以托盘孔位
永远跟 PCB 一致；托盘上要改的只有下面 `BOARD_PLACEMENT` 里的板中心。

坐标约定：KiCad 的 Y 轴向下、FreeCAD 的 Y 轴向上，所以 PCB 坐标
相对板中心的偏移在放进托盘时要把 Y 取反。
"""

import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)                      # cad/body_design
ROOT = os.path.dirname(os.path.dirname(BASE))     # 仓库根
PCB_DIR = os.path.join(ROOT, "hardware", "pcb")

# ---- 托盘外廓（mm）----
W, D = 240.0, 220.0          # 托盘外廓（D 由 160 加到 220 以容纳 4 块自研板）
BASE_T = 4.0                 # 底板厚
LIP_H, WALL_T = 10.0, 3.0    # 围边高度/壁厚
STAND_H = 6.0                # 主板支撑柱高度
TAB_L, TAB_W = 16.0, 24.0    # 安装耳

INNER_X = (-W / 2 + WALL_T, W / 2 - WALL_T)
INNER_Y = (-D / 2 + WALL_T, D / 2 - WALL_T)

# ---- 原有主板（树莓派 4B / Arduino Mega 2560）----
PI_C = (-69.5, 76.0)
PI_HOLE = (58.0, 49.0)       # 树莓派孔距（M2.5）
PI_SIZE = (85.0, 56.0)       # 树莓派 4B 板框
MEGA_C = (35.8, 76.0)
MEGA_HOLE = (75.0, 43.2)     # Mega 孔距近似值，用 ±3.5mm 长槽容错；**待实物核对**
MEGA_SLOT = 3.5
MEGA_SIZE = (101.6, 53.3)    # Mega 2560 板框

# ---- 在产自研板在托盘上的板中心（板框中心），孔位由 .kicad_pcb 读出 ----
# OpenKidCar_SafetyBoard 已废弃、不投产（issue #18），不再占托盘孔位；
# 它的文件与 BOM 仅作设计留档保留。
BOARD_PLACEMENT = [
    ("OpenKidCar_SensorProtection", (52.0, 5.0)),
    ("OpenKidCar_UARTLevelShifter", (-82.0, -70.5)),
    ("OpenKidCar_IOBreakout", (-62.0, 0.0)),
]

# ---- 降压模块 / 保险分线盒通用固定孔（M3）----
# 原坐标 x∈{-95,-45,-5,55}, y∈{-60,-30} 与新增的自研板安装柱冲突，改到右下空区。
MODULE_HOLES = [(60.0, -90.0), (100.0, -90.0), (60.0, -60.0), (100.0, -60.0)]

# ---- 安装柱尺寸 ----
BOSS_R_PI = 4.5              # 树莓派 M2.5 支撑柱半径
BOSS_R_BOARD = 4.0           # 自研板 M3 支撑柱半径
HOLE_R_PI = 1.4              # M2.5 过孔半径
HOLE_R_M3 = 1.7              # M3 过孔半径（3.4mm，供 M3 螺丝穿过）


def _balanced_block(txt, start):
    depth, i = 0, start
    while i < len(txt):
        c = txt[i]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return txt[start:i + 1]
        i += 1
    raise ValueError("unbalanced s-expression")


def read_board(board):
    """从 .kicad_pcb 读板框（Edge.Cuts 包围盒）与 M3 安装孔坐标。

    返回 {"outline": (x0, y0, x1, y1), "holes": [(x, y), ...]}（KiCad 原始坐标）。
    """
    path = os.path.join(PCB_DIR, board, board + ".kicad_pcb")
    with open(path, encoding="utf-8") as fh:
        txt = fh.read()

    xs, ys = [], []
    for m in re.finditer(r"\(gr_(?:line|rect|arc|poly)\b", txt):
        blk = _balanced_block(txt, m.start())
        if '"Edge.Cuts"' not in blk:
            continue
        for sm in re.finditer(r"\((?:start|end|mid)\s+([-\d.]+)\s+([-\d.]+)\)", blk):
            xs.append(float(sm.group(1)))
            ys.append(float(sm.group(2)))

    holes = []
    pos = 0
    while True:
        m = re.search(r'\(footprint\s+"(MountingHole:[^"]+)"', txt[pos:])
        if not m:
            break
        start = pos + m.start()
        blk = _balanced_block(txt, start)
        at = re.search(r"\n\s*\(at\s+([-\d.]+)\s+([-\d.]+)", blk)
        if at:
            holes.append((float(at.group(1)), float(at.group(2))))
        pos = start + len(blk)

    if not xs or not holes:
        raise ValueError("板 %s 解析失败：Edge.Cuts 或 MountingHole 缺失" % board)
    return {
        "path": path,
        "outline": (min(xs), min(ys), max(xs), max(ys)),
        "holes": holes,
    }


def board_geometry(board, centre):
    """把板放到托盘坐标上。返回 {"rect": (x0, y0, x1, y1), "holes": [(x, y)]}。"""
    g = read_board(board)
    x0, y0, x1, y1 = g["outline"]
    cx_pcb, cy_pcb = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    cx, cy = centre

    def tx(px, py):
        return (cx + (px - cx_pcb), cy - (py - cy_pcb))   # Y 轴取反

    rect = (cx - (x1 - x0) / 2.0, cy - (y1 - y0) / 2.0,
            cx + (x1 - x0) / 2.0, cy + (y1 - y0) / 2.0)
    return {
        "name": board,
        "rect": rect,
        "holes": [tx(px, py) for px, py in g["holes"]],
        "pcb_outline": g["outline"],
        "pcb_holes": g["holes"],
    }


def all_boards():
    return [board_geometry(name, c) for name, c in BOARD_PLACEMENT]


def all_board_holes():
    """[(board, (x, y)), ...]，共 12 个 M3 孔位（3 块在产板 × 4，托盘坐标）。"""
    out = []
    for b in all_boards():
        for h in b["holes"]:
            out.append((b["name"], h))
    return out


def main_rects():
    """树莓派 / Mega 的板框（托盘坐标），用于干涉检查。"""
    return {
        "RaspberryPi4B": (PI_C[0] - PI_SIZE[0] / 2, PI_C[1] - PI_SIZE[1] / 2,
                          PI_C[0] + PI_SIZE[0] / 2, PI_C[1] + PI_SIZE[1] / 2),
        "ArduinoMega2560": (MEGA_C[0] - MEGA_SIZE[0] / 2,
                            MEGA_C[1] - MEGA_SIZE[1] / 2,
                            MEGA_C[0] + MEGA_SIZE[0] / 2,
                            MEGA_C[1] + MEGA_SIZE[1] / 2),
    }


if __name__ == "__main__":
    for b in all_boards():
        print(b["name"], "rect", tuple(round(v, 2) for v in b["rect"]),
              "holes", [(round(x, 2), round(y, 2)) for x, y in b["holes"]])
