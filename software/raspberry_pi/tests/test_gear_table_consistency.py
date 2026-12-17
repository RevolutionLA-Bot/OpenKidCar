"""档位速度表一致性检查（issue #17 验收项）。

固件档位表、PRD 档位表、仿真小脑档位表、README 声明四处必须一致——
历史上这四个地方各写各的（10/15/20/25），降速到 12 km/h 时最容易漏改一处。

运行：python -m unittest discover -s tests -v
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
FIRMWARE = REPO / "firmware" / "arduino" / "src" / "main.cpp"
PRD = REPO / "docs" / "product_requirements.md"
SIM = REPO / "software" / "raspberry_pi" / "car_brain" / "cerebellum_sim.py"
README = REPO / "README.md"
ROADMAP = REPO / "docs" / "roadmap.md"


def firmware_gears():
    s = FIRMWARE.read_text(encoding="utf-8")
    m = re.search(r"GEAR_SPEED_MAX\[\]\s*=\s*\{([^}]*)\}", s)
    assert m, "main.cpp 里找不到 GEAR_SPEED_MAX"
    vals = [int(x) for x in m.group(1).split(",")]
    return vals[1:]            # 下标 0 是占位


def firmware_reverse():
    s = FIRMWARE.read_text(encoding="utf-8")
    m = re.search(r"R_SPEED_MAX\s*=\s*(\d+)", s)
    assert m, "main.cpp 里找不到 R_SPEED_MAX"
    return int(m.group(1))


def sim_gears():
    s = SIM.read_text(encoding="utf-8")
    m = re.search(r"GEAR_SPEED_MAX\s*=\s*\{([^}]*)\}", s)
    assert m, "cerebellum_sim.py 里找不到 GEAR_SPEED_MAX"
    return [int(v) for _, v in re.findall(r"(\d+)\s*:\s*(\d+)", m.group(1))]


def prd_gears():
    """从 PRD 档位表读出每档上限：| 一档 | 0–4 km/h | ... |"""
    s = PRD.read_text(encoding="utf-8")
    out = []
    for label in ("一档", "二档", "三档", "四档"):
        m = re.search(rf"\|\s*{label}\s*\|\s*0[–-](\d+)\s*km/h", s)
        assert m, f"PRD 里找不到 {label} 的速度上限"
        out.append(int(m.group(1)))
    return out


def prd_reverse():
    s = PRD.read_text(encoding="utf-8")
    m = re.search(r"\|\s*R\s*档\s*\|\s*0[–-](\d+)\s*km/h", s)
    assert m, "PRD 里找不到 R 档速度上限"
    return int(m.group(1))


class TestGearTableConsistency(unittest.TestCase):
    def test_firmware_matches_prd(self):
        self.assertEqual(firmware_gears(), prd_gears(),
                         "固件 GEAR_SPEED_MAX 与 PRD 档位表不一致")
        self.assertEqual(firmware_reverse(), prd_reverse(),
                         "固件 R_SPEED_MAX 与 PRD R 档不一致")

    def test_firmware_matches_simulator(self):
        self.assertEqual(firmware_gears(), sim_gears(),
                         "固件档位表与仿真小脑档位表不一致")

    @staticmethod
    def _parse_decl(text: str):
        """档位声明形如 "4 / 6 / 9 / 12 km/h，R 档 3 km/h"：
        单位只写在最后，所以不能按 "N km/h" 逐个匹配。"""
        head = text.split("R 档")[0]
        gears = [int(x) for x in re.findall(r"\d+", head)]
        m = re.search(r"R\s*档\s*(\d+)", text)
        return gears, (int(m.group(1)) if m else None)

    def test_readme_gear_table_matches(self):
        """解析 README 的档位声明（不是 grep 字符串——否则把档位表改坏也测不出来）。"""
        s = README.read_text(encoding="utf-8")
        m = re.search(r"四档速度上限：(.*)", s)
        self.assertIsNotNone(m, "README 里找不到档位上限声明")
        gears, rev = self._parse_decl(m.group(1))
        self.assertEqual(gears, firmware_gears(),
                         f"README 档位声明 {gears} 与固件 {firmware_gears()} 不一致")
        self.assertEqual(rev, firmware_reverse(), "README 的 R 档与固件不一致")

    def test_roadmap_gear_table_matches(self):
        """docs/roadmap.md 的档位表同样要解析（上一轮完全没覆盖）。"""
        s = ROADMAP.read_text(encoding="utf-8")
        m = re.search(r"档位.*?（4 档可切换：(.*)", s)
        self.assertIsNotNone(m, "roadmap 里找不到档位声明")
        gears, rev = self._parse_decl(m.group(1))
        self.assertEqual(gears, firmware_gears(),
                         f"roadmap 档位 {gears} 与固件 {firmware_gears()} 不一致")
        self.assertEqual(rev, firmware_reverse(), "roadmap 的 R 档与固件不一致")

    def test_old_gear_table_is_not_claimed_as_current(self):
        """旧上限只能以"已废止"的形态出现。"""
        s = README.read_text(encoding="utf-8")
        for line in s.splitlines():
            if "10/15/20/25" in line:
                self.assertIn("废止", line, f"旧档位表出现在未标注废止的行：{line}")

    def test_top_gear_is_the_standard_limit(self):
        """最高档必须是 12 km/h（GB 6675.2-2025 的 3–6 岁档）。"""
        self.assertEqual(max(firmware_gears()), 12)


if __name__ == "__main__":
    unittest.main()
