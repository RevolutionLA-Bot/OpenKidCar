"""MCP 工具表检查（issue #9 / #25.2）。

档位控制权归家长端：AI 助手不能挂档。xiaozhi_bridge 顶层 import 需要 py-xiaozhi
（未部署），所以这里直接解析源码里的工具表与动作映射，而不是 import 模块。

运行：python -m unittest discover -s tests -v
"""

import re
import unittest
from pathlib import Path

BRIDGE = Path(__file__).resolve().parents[1] / "digital_twin" / "backend" / "xiaozhi_bridge.py"


def tool_names() -> list[str]:
    s = BRIDGE.read_text(encoding="utf-8")
    block = s[s.index("_MCP_TOOLS = ["):s.index("def _mcp_tools_list")]
    return re.findall(r'"name":\s*"([^"]+)"', block)


def action_map() -> dict:
    s = BRIDGE.read_text(encoding="utf-8")
    block = s[s.index("action_map = {"):s.index("if name not in action_map")]
    return dict(re.findall(r'"([^"]+)":\s*\("([a-z]+)"', block))


class TestMcpTools(unittest.TestCase):
    def test_gear_tool_is_gone(self):
        """工具表里不能有 car.gear（孩子/AI 不能挂档）。"""
        self.assertNotIn("car.gear", tool_names())
        self.assertNotIn("gear", action_map().values())

    def test_ebrake_tool_still_exists(self):
        """急刹是安全方向指令，必须保留。"""
        self.assertIn("car.ebrake", tool_names())
        self.assertEqual(action_map()["car.ebrake"], "ebrk")

    def test_no_tool_can_shift_gears_through_the_bridge(self):
        """工具表里所有动作都不允许是档位。"""
        for name, action in action_map().items():
            self.assertNotEqual(action, "gear", f"{name} 不应映射到档位")


if __name__ == "__main__":
    unittest.main()
