#!/usr/bin/env python3
"""干杯助手 MCP 工具链路验证（issue #23.2 / #9 / #25.2）。

旧版本直接 POST /api/control，**绕过了它本该测的 MCP 链路**，而且还测 `car.gear`
（该工具已因"档位控制权归家长端"移除）。

现在用**真实的 MCP `tools/call` 处理路径**：
  - 只把 py-xiaozhi 的传输层（WebsocketProtocol / Opus）替换成内存桩；
  - 工具表、`_mcp_call`、以及它最终调用的 twin_server `/api/control` 都是真的；
  - 断言：car.light/strip/mute/horn/ebrake 生效，**car.gear 必须报错且车状态不变**。

用法（需先起 twin_server 8000/8001）：
    .venv/Scripts/python.exe tools/test_xiaozhi_mcp.py
"""
import asyncio
import json
import sys
import types
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def stub_py_xiaozhi():
    """把 py-xiaozhi 的 src.* 换成内存桩（只桩传输层，工具表与处理逻辑用真的）。"""
    def mod(name, **attrs):
        m = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(m, k, v)
        sys.modules[name] = m
        return m

    class _Cfg:
        @staticmethod
        def initialize_config():
            return None

    class _Opus:
        @staticmethod
        def setup_opus():
            return None

    class _Protocol:
        """记录发出去的 MCP 消息，不连任何服务器。"""

        def __init__(self):
            self.sent = []

        def on_incoming_audio(self, cb): pass
        def on_incoming_json(self, cb): pass
        def on_network_error(self, cb): pass
        def on_audio_channel_opened(self, cb): pass
        def on_audio_channel_closed(self, cb): pass

        async def send_mcp_message(self, payload):
            self.sent.append(payload)

    class _Codec:
        def __init__(self, *a, **k): pass
        def initialize(self): pass

    mod("src")
    mod("src.utils")
    mod("src.utils.config_manager", initialize_config=_Cfg.initialize_config)
    mod("src.utils.opus_loader", setup_opus=_Opus.setup_opus)
    mod("src.constants")
    mod("src.constants.constants", ListeningMode=types.SimpleNamespace(MANUAL="manual"))
    mod("src.protocols")
    mod("src.protocols.websocket_protocol", WebsocketProtocol=_Protocol)
    mod("src.audio_codecs")
    mod("src.audio_codecs.opus_codec", OpusCodec=_Codec, parse_opus_toc=lambda d: None)


def read_state():
    with urllib.request.urlopen("http://127.0.0.1:8000/healthz", timeout=5) as r:
        return json.loads(r.read().decode())


async def read_state_ws():
    """从 /ws 读一帧真实状态快照（断言服务端状态变化，而不是只看 MCP 回执）。"""
    import aiohttp
    try:
        async with aiohttp.ClientSession() as sess:
            async with sess.ws_connect("http://127.0.0.1:8000/ws") as ws:
                for _ in range(200):
                    msg = await asyncio.wait_for(ws.receive(), timeout=3)
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        d = json.loads(msg.data)
                        if d.get("type") == "state":
                            return d["data"]
    except Exception:
        return None
    return None


async def main() -> int:
    stub_py_xiaozhi()
    from digital_twin.backend import xiaozhi_bridge as xb

    async def _noop_audio(_b64):
        return None

    async def _noop_log(_text):
        return None

    session = xb.XiaozhiSession(on_audio=_noop_audio, on_log=_noop_log)
    protocol = session.protocol
    failures = []

    print("== tools/list（来自真实 _MCP_TOOLS）==")
    tools = [t["name"] for t in session._mcp_tools_list()]
    print("  ", tools)
    if "car.gear" in tools:
        failures.append("工具表里仍有 car.gear")

    print("\n== tools/call（真实 _mcp_call → twin_server /api/control）==")
    calls = [
        ("car.light", {"on": True}),
        ("car.strip", {"on": True}),
        ("car.mute", {"on": True}),
        ("car.horn", {"on": True}),
        ("car.ebrake", {}),
        ("car.gear", {"gear": 3}),        # 必须报错
        ("car.gear", {"gear": -1}),       # 必须报错
        ("car.gear", {"gear": "三档"}),   # 必须报错
    ]
    for rid, (name, args) in enumerate(calls, start=1):
        # 走**真实分发**：模拟小智服务器发来的 MCP JSON-RPC tools/call（#23.2）
        session._handle_incoming_json({
            "type": "mcp",
            "payload": {"jsonrpc": "2.0", "id": rid, "method": "tools/call",
                        "params": {"name": name, "arguments": args}},
        })
        for _ in range(30):                      # 等 create_task 里的响应落地
            await asyncio.sleep(0.05)
            if protocol.sent and protocol.sent[-1].get("id") == rid:
                break
        last = protocol.sent[-1] if protocol.sent else {}
        is_err = "error" in last
        print(f"  {name}({args}) → {'error' if is_err else 'result'}: "
              f"{json.dumps(last, ensure_ascii=False)[:110]}")
        if name == "car.gear" and not is_err:
            failures.append(f"{name} 应当报错却返回了结果")
        if name != "car.gear" and is_err:
            failures.append(f"{name} 本应成功却报错：{last.get('error')}")

    print("\n== 状态核对（走 /ws 读真实状态）==")
    state = await read_state_ws()
    if state is None:
        failures.append("读不到 /ws 状态快照")
    else:
        shown = {k: state.get(k) for k in ("light", "strip", "mute", "horn", "ebrk", "gear")}
        print("  state:", shown)
        for field in ("light", "strip", "mute", "horn", "ebrk"):
            if state.get(field) is not True:
                failures.append(f"car.* 执行后 state.{field} 不是 True")
        if state.get("gear") == 3:
            failures.append("car.gear 被拒了但档位还是变了")

    # 收尾：解除 car.ebrake 的锁存（尽力而为；让后续脚本/重复运行不受影响，#23.2）
    try:
        import aiohttp
        async with aiohttp.ClientSession() as sess:
            async with sess.ws_connect("http://127.0.0.1:8001/ws") as pws:
                await pws.send_str(json.dumps({"type": "release_ebrk"}))
                await asyncio.sleep(0.3)
    except Exception:
        pass

    if failures:
        print(f"\n存在失败 ❌: {failures}")
        return 1
    print("\nMCP 工具链路验证通过 ✅（car.gear 已不可用）")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except Exception as e:
        print(f"测试异常: {type(e).__name__}: {e}")
        sys.exit(2)
