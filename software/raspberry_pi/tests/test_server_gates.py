"""服务端三道闸单测（issue #28.4 / #9）。

这三道闸上一轮是靠实跑验证的，改后端逻辑时不会红——现在补上单测：
  1. 小车端 WS 不能换档（档位控制权归家长端）；
  2. 家长端换档有"车辆静止"前置；
  3. `/api/control`（AI/MCP 通道）不接受档位动作。

外加 WS 跨站 Origin 闸（#20.2）。

运行：python -m unittest discover -s tests -v
"""

import asyncio
import importlib
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

ts = importlib.import_module("digital_twin.backend.twin_server")
core = ts.core


class FakeRequest:
    """够 control_handler 用的最小请求对象。"""

    def __init__(self, headers=None, json_body=None, peer=("127.0.0.1", 1234)):
        self.headers = headers or {}
        self._json = json_body
        self.transport = types.SimpleNamespace(
            get_extra_info=lambda k: peer if k == "peername" else None)

    async def json(self):
        if self._json is None:
            raise ValueError("bad json")
        return self._json


class TestKidGearGate(unittest.TestCase):
    def test_kid_gear_is_refused(self):
        before = core.brain.gear
        reply = core.handle_kid_command({"type": "gear", "value": 4})
        self.assertIsNotNone(reply, "小车端换档必须有回执")
        self.assertEqual(reply.get("type"), "error")
        self.assertEqual(core.brain.gear, before, "档位不得被小车端改动")

    def test_kid_other_commands_still_work(self):
        """对照组：非档位命令不受影响（证明闸不是把所有东西都拒了）。"""
        self.assertIsNone(core.handle_kid_command({"type": "light", "value": True}))


class TestParentGearStandstillGate(unittest.TestCase):
    def test_refused_while_moving(self):
        core.ceb.speed = 10.0
        before = core.brain.gear
        reply = core.handle_parent_command({"type": "gear", "value": 3})
        self.assertIsNotNone(reply)
        self.assertEqual(reply.get("type"), "error")
        self.assertEqual(core.brain.gear, before, "行驶中不得换档")

    def test_allowed_when_standing(self):
        core.ceb.speed = 0.0
        reply = core.handle_parent_command({"type": "gear", "value": 3})
        self.assertIsNone(reply)
        self.assertEqual(core.brain.gear, 3)

    def test_invalid_gear_refused(self):
        core.ceb.speed = 0.0
        before = core.brain.gear
        reply = core.handle_parent_command({"type": "gear", "value": 9})
        self.assertIsNotNone(reply)
        self.assertEqual(reply.get("type"), "error")
        self.assertEqual(core.brain.gear, before)


class TestMcpGearGate(unittest.TestCase):
    def test_api_control_rejects_gear(self):
        for value in (-1, 4, "三档"):
            req = FakeRequest({"Content-Type": "application/json"},
                              {"action": "gear", "value": value})
            resp = asyncio.run(ts.control_handler(req))
            self.assertEqual(resp.status, 400, f"gear={value} 应被拒")
            self.assertIn("unknown action", resp.text)

    def test_api_control_allows_light(self):
        req = FakeRequest({"Content-Type": "application/json"},
                          {"action": "light", "value": True})
        resp = asyncio.run(ts.control_handler(req))
        self.assertEqual(resp.status, 200)


class TestOriginGate(unittest.TestCase):
    def test_cross_site_refused(self):
        req = types.SimpleNamespace(headers={"Origin": "https://evil.example"})
        self.assertFalse(ts._origin_allowed(req))

    def test_local_and_non_browser_allowed(self):
        for headers in ({"Origin": "http://127.0.0.1:8000"},
                        {"Origin": "http://localhost:8000"},
                        {}):
            req = types.SimpleNamespace(headers=headers)
            self.assertTrue(ts._origin_allowed(req), f"{headers} 应放行")

    def test_api_control_cross_site_refused(self):
        req = FakeRequest({"Content-Type": "application/json",
                           "Origin": "https://evil.example"},
                          {"action": "light", "value": True})
        resp = asyncio.run(ts.control_handler(req))
        self.assertEqual(resp.status, 403)


if __name__ == "__main__":
    unittest.main()
