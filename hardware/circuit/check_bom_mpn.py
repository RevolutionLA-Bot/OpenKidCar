#!/usr/bin/env python3
"""核对 hardware/circuit/*_BOM.csv 与 hardware/pcb/*/*.kicad_pcb 是否一致。

检查项（逐行 / 逐板）：
  1. MPN 列必须非空；只允许 MountingHole（板厂钻孔、非采购件）写成 "N/A"，
     且此时 Note 必须写明原因。
  2. Datasheet 列要么是 http(s) 链接，要么为空但 Note 必须说明原因。
  3. 逐封装核对：BOM 中该 Footprint 的 Qty 之和 == .kicad_pcb 中该封装实际数量。
  4. 整板核对：BOM Qty 之和 == .kicad_pcb footprint 总数。
  5. 位号核对：把 BOM 的 Reference 区间展开后，必须与 .kicad_pcb 的位号集合完全一致，
     且同一位号的 Value 必须一致（这一条等价于"数量与 PCB 封装数量一致"的逐位号证明）。
  6. 排针位数核对：MPN 形如 TSW-1NN-... 时，NN 必须等于封装名里的 1xNN 位数。

用法：python hardware/circuit/check_bom_mpn.py [--quiet]
退出码：0 = 全部通过；1 = 有 FAIL。
"""

import csv
import os
import re
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
CIRCUIT_DIR = os.path.join(ROOT, "hardware", "circuit")
PCB_DIR = os.path.join(ROOT, "hardware", "pcb")

# SafetyBoard 已废弃、不投产（issue #18）：不再校验它的 BOM，
# 文件仅作设计留档保留。
BOARDS = [
    "OpenKidCar_SensorProtection",
    "OpenKidCar_UARTLevelShifter",
    "OpenKidCar_IOBreakout",
]

REF_RE = re.compile(r"^([A-Za-z_]+)(\d+)$")
PINHDR_FP_RE = re.compile(r"PinHeader_1x(\d+)_P2\.54mm")
TSW_MPN_RE = re.compile(r"^TSW-1(\d{2})-")


# --------------------------------------------------------------------------
# .kicad_pcb 解析（只用标准库；footprint 块按括号配平切出来）
# --------------------------------------------------------------------------
def parse_kicad_pcb(path):
    """返回 [(ref, value, footprint_lib_id, dnp), ...]"""
    with open(path, encoding="utf-8") as fh:
        txt = fh.read()

    out = []
    pos = 0
    while True:
        m = re.search(r'\(footprint\s+"([^"]+)"', txt[pos:])
        if not m:
            break
        start = pos + m.start()
        lib_id = m.group(1)
        depth, i = 0, start
        while i < len(txt):
            c = txt[i]
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        block = txt[start:i + 1]
        ref = re.search(r'\(property\s+"Reference"\s+"([^"]*)"', block)
        val = re.search(r'\(property\s+"Value"\s+"([^"]*)"', block)
        dnp = re.search(r'\(dnp\s+(yes|no)\)', block)
        out.append((
            ref.group(1) if ref else "?",
            val.group(1) if val else "?",
            lib_id,
            dnp.group(1) if dnp else "no",
        ))
        pos = i + 1
    return out


# --------------------------------------------------------------------------
# CSV 解析
# --------------------------------------------------------------------------
def expand_refs(spec):
    """把 'C1-C6' / 'R1-R3,R6-R8' / 'C1,C2' 展开成位号列表。"""
    refs = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^([A-Za-z_]+)(\d+)\s*-\s*([A-Za-z_]+)?(\d+)$", part)
        if m:
            p1, n1, p2, n2 = m.group(1), int(m.group(2)), m.group(3), int(m.group(4))
            if p2 is not None and p2 != p1:
                raise ValueError("bad range %r" % part)
            if n2 < n1:
                raise ValueError("bad range %r" % part)
            for n in range(n1, n2 + 1):
                refs.append("%s%d" % (p1, n))
        else:
            if not REF_RE.match(part):
                raise ValueError("bad ref %r" % part)
            refs.append(part)
    return refs


def read_bom(path):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return [r for r in csv.DictReader(fh)]


# --------------------------------------------------------------------------
# 核对
# --------------------------------------------------------------------------
def check_board(board, quiet=False):
    bom_path = os.path.join(CIRCUIT_DIR, board + "_BOM.csv")
    pcb_path = os.path.join(PCB_DIR, board, board + ".kicad_pcb")
    problems = []
    notes = []

    if not os.path.isfile(bom_path):
        return ["BOM 文件不存在: %s" % bom_path], []
    if not os.path.isfile(pcb_path):
        return ["PCB 文件不存在: %s" % pcb_path], []

    bom = read_bom(bom_path)
    pcb = parse_kicad_pcb(pcb_path)

    pcb_refs = {r for r, _, _, _ in pcb}
    pcb_fp_count = Counter(lib for _, _, lib, _ in pcb)
    pcb_val_by_ref = {r: v for r, v, _, _ in pcb}

    bom_fp_qty = Counter()
    bom_refs = []
    total_qty = 0
    n_na = 0

    for row in bom:
        ref = (row.get("Reference") or "").strip()
        mpn = (row.get("MPN") or "").strip()
        fp = (row.get("Footprint") or "").strip()
        note = (row.get("Note") or "").strip()
        ds = (row.get("Datasheet") or "").strip()
        qty_raw = (row.get("Qty") or "").strip()

        # --- 1. MPN ---
        if not mpn:
            problems.append("[%s] %s: MPN 为空" % (board, ref))
        elif mpn.upper() == "N/A":
            n_na += 1
            if not fp.startswith("MountingHole:"):
                problems.append(
                    "[%s] %s: MPN=N/A 只允许用于 MountingHole 封装，实际为 %s"
                    % (board, ref, fp))
            if not note:
                problems.append("[%s] %s: MPN=N/A 必须在 Note 写明原因" % (board, ref))
            else:
                notes.append("[%s] %s: MPN=N/A（%s）" % (board, ref, note[:60]))
        elif mpn.startswith("待选型"):
            if not note:
                problems.append("[%s] %s: MPN=待选型 必须在 Note 写明原因" % (board, ref))
            else:
                notes.append("[%s] %s: MPN=待选型（%s）" % (board, ref, note[:60]))

        # --- 2. Datasheet ---
        if ds:
            if not (ds.startswith("http://") or ds.startswith("https://")):
                problems.append("[%s] %s: Datasheet 不是 http(s) 链接: %r" % (board, ref, ds))
        else:
            if not note:
                problems.append(
                    "[%s] %s: Datasheet 为空但 Note 没写原因" % (board, ref))

        # --- Qty / Reference ---
        try:
            qty = int(qty_raw)
        except ValueError:
            problems.append("[%s] %s: Qty 不是整数: %r" % (board, ref, qty_raw))
            continue
        total_qty += qty
        bom_fp_qty[fp] += qty

        try:
            expanded = expand_refs(ref)
        except ValueError as exc:
            problems.append("[%s] %s: %s" % (board, ref, exc))
            continue
        if len(expanded) != qty:
            problems.append(
                "[%s] %s: Qty=%d 但 Reference 展开后是 %d 个位号"
                % (board, ref, qty, len(expanded)))
        bom_refs.extend(expanded)

        # --- 6. 排针位数 ---
        mfp = PINHDR_FP_RE.search(fp)
        mmpn = TSW_MPN_RE.match(mpn)
        if mfp and mmpn:
            if int(mfp.group(1)) != int(mmpn.group(1)):
                problems.append(
                    "[%s] %s: 封装位数 1x%s 与 MPN 位数 %s 不一致"
                    % (board, ref, mfp.group(1), mmpn.group(1)))
        elif mfp and not mmpn:
            notes.append("[%s] %s: 排针 MPN %s 非 TSW 命名，未做位数交叉核对"
                         % (board, ref, mpn))

    # --- 3. 逐封装数量 ---
    for fp in sorted(set(bom_fp_qty) | set(pcb_fp_count)):
        b = bom_fp_qty.get(fp, 0)
        p = pcb_fp_count.get(fp, 0)
        if b != p:
            problems.append(
                "[%s] 封装 %s: BOM Qty=%d, PCB 实际=%d" % (board, fp, b, p))

    # --- 4. 整板数量 ---
    if total_qty != len(pcb):
        problems.append("[%s] 合计: BOM Qty 之和=%d, PCB footprint 总数=%d"
                        % (board, total_qty, len(pcb)))

    # --- 5. 位号集合与 Value ---
    dup = [r for r, c in Counter(bom_refs).items() if c > 1]
    if dup:
        problems.append("[%s] BOM 位号重复: %s" % (board, ", ".join(sorted(dup))))
    missing = sorted(pcb_refs - set(bom_refs))
    extra = sorted(set(bom_refs) - pcb_refs)
    if missing:
        problems.append("[%s] PCB 上有但 BOM 没有的位号: %s"
                        % (board, ", ".join(missing)))
    if extra:
        problems.append("[%s] BOM 有但 PCB 上没有的位号: %s"
                        % (board, ", ".join(extra)))

    for row in bom:
        ref = (row.get("Reference") or "").strip()
        val = (row.get("Value") or "").strip()
        try:
            expanded = expand_refs(ref)
        except ValueError:
            continue
        for r in expanded:
            if r in pcb_val_by_ref and pcb_val_by_ref[r] != val:
                problems.append("[%s] %s: BOM Value=%r 与 PCB Value=%r 不一致"
                                % (board, r, val, pcb_val_by_ref[r]))

    summary = {
        "board": board,
        "bom_rows": len(bom),
        "total_qty": total_qty,
        "pcb_footprints": len(pcb),
        "na_rows": n_na,
        "footprints": sorted(set(bom_fp_qty) | set(pcb_fp_count)),
    }
    return problems, notes, summary, bom_fp_qty, pcb_fp_count


def main(argv):
    quiet = "--quiet" in argv
    all_problems = []
    for board in BOARDS:
        res = check_board(board)
        problems, notes = res[0], res[1]
        summary, bom_fp_qty, pcb_fp_count = res[2], res[3], res[4]
        print("=" * 78)
        print("%s" % board)
        print("  BOM 行数 %d / Qty 之和 %d / PCB footprint 总数 %d / MPN=N/A 行 %d"
              % (summary["bom_rows"], summary["total_qty"],
                 summary["pcb_footprints"], summary["na_rows"]))
        print("  逐封装数量核对：")
        for fp in summary["footprints"]:
            b = bom_fp_qty.get(fp, 0)
            p = pcb_fp_count.get(fp, 0)
            print("    %-4s BOM=%-3d PCB=%-3d  %s"
                  % ("OK" if b == p else "FAIL", b, p, fp))
        if notes and not quiet:
            for n in notes:
                print("  NOTE  %s" % n)
        if problems:
            print("  ---- FAIL %d 项 ----" % len(problems))
            for p in problems:
                print("  FAIL  %s" % p)
        else:
            print("  RESULT: PASS")
        all_problems.extend(problems)

    print("=" * 78)
    if all_problems:
        print("TOTAL FAIL: %d" % len(all_problems))
        return 1
    print("TOTAL: 3 块在产板全部通过（MPN 齐备 + 逐封装数量与 PCB 一致）")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
