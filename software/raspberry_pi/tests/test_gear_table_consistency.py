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

    def test_readme_states_the_same_max(self):
        s = README.read_text(encoding="utf-8")
        top = max(firmware_gears())
        self.assertIn(f"{top} km/h", s, "README 没有声明当前最高档速度")
        # 旧上限不应再出现在 README 的合规声明里
        self.assertNotIn("10/15/20/25 km/h（原", s)

    def test_top_gear_is_the_standard_limit(self):
        """最高档必须是 12 km/h（GB 6675.2-2025 的 3–6 岁档）。"""
        self.assertEqual(max(firmware_gears()), 12)


if __name__ == "__main__":
    unittest.main()
