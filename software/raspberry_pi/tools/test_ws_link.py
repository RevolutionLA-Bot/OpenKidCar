#!/usr/bin/env python3
"""端到端验证双端 WS 通信链路（不依赖浏览器/摄像头）。

任何一项不通过都以**非 0 退出码**结束（issue #23.2：旧版本 ok 恒为 True，
只打印"全部链路验证完成 ✅"，把失败也报成成功）。

用法（需先起 twin_server，且带 --dev-allow-no-password 或已登录 cookie）：
    .venv/Scripts/python.exe tools/test_ws_link.py [小车端口] [家长端口]
"""
import asyncio
import json
import sys

import aiohttp

FAILURES = []


def check(name: str, ok: bool, detail: str = ""):
    print(f"{name}: {'✅' if ok else '❌'} {detail}".rstrip())
    if not ok:
        FAILURES.append(name)


async def recv_until(ws, want_type, timeout=5.0):
    """从 ws 持续读消息，直到遇到指定 type 的消息。"""
    try:
        async with asyncio.timeout(timeout):
            async for msg in ws:
                if msg.type == aiohttp.WSMsgType.TEXT:
                    try:
                        d = json.loads(msg.data)
                    except Exception:
                        continue
                    if d.get("type") == want_type:
                        return d
    except (asyncio.TimeoutError, aiohttp.ClientError):
        return None
    return None


async def main() -> int:
    kid_port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    parent_port = int(sys.argv[2]) if len(sys.argv) > 2 else 8001
    sess = aiohttp.ClientSession()

    print(f"连接小车端 WS ({kid_port}/ws) 和家长端 WS ({parent_port}/ws)…")
    try:
        kid = await sess.ws_connect(f"ws://127.0.0.1:{kid_port}/ws")
        parent = await sess.ws_connect(f"ws://127.0.0.1:{parent_port}/ws")
    except Exception as e:
        print(f"连接失败: {type(e).__name__}: {e}")
        await sess.close()
        return 2      # 2 = 链路根本没起来（与"跑通了但有断言失败"区分）

    # 0. 先解除急刹：上一个脚本（如 test_xiaozhi_mcp 的 car.ebrake）可能留下锁存，
    #    这样重复跑整个序列时第 5 步才是真的在测"远程急刹"（#23.2）
    await parent.send_str(json.dumps({"type": "release_ebrk"}))
    await recv_until(kid, "state", timeout=1.0)

    # 1. 两端都应收到状态快照（同一辆车）
    s1 = await recv_until(kid, "state")
    s2 = await recv_until(parent, "state")
    check("[1] 小车端收到状态快照", s1 is not None)
    check("[1] 家长端收到状态快照", s2 is not None)
    if s1 and s2:
        same = (s1["data"]["speed"] == s2["data"]["speed"] and
                abs(s1["data"]["battery_pct"] - s2["data"]["battery_pct"]) < 1)
        check("[1] 双端状态一致", same,
              f"speed={s1['data']['speed']} bat={s1['data']['battery_pct']:.0f}%")

    # 2. 家长端发 call → 小车端应收到
    await parent.send_str(json.dumps({"type": "call"}))
    c = await recv_until(kid, "call")
    check("[2] 家长端 call → 小车端收到", bool(c) and c.get("from") == "parent")

    # 3. 小车端发 video → 家长端应收到
    await kid.send_str(json.dumps({"type": "video", "from": "kid",
                                   "data": "data:image/jpeg;base64,FAKE"}))
    check("[3] 小车端 video → 家长端收到", bool(await recv_until(parent, "video")))

    # 4. 小车端发 audio → 家长端应收到
    await kid.send_str(json.dumps({"type": "audio", "from": "kid",
                                   "data": "data:audio/webm;base64,FAKE"}))
    check("[4] 小车端 audio → 家长端收到", bool(await recv_until(parent, "audio")))

    # 5. 家长端发 remote_ebrk → 小车端应收到急刹状态
    await parent.send_str(json.dumps({"type": "remote_ebrk"}))
    ebrk_ok = False
    for _ in range(80):
        e = await recv_until(kid, "state", timeout=2.0)
        if e and e["data"]["ebrk"] is True:
            ebrk_ok = True
            break
    check("[5] 家长端远程急刹 → 小车端 ebrk=True", ebrk_ok)

    # 5b. 解除急刹：急刹是锁存的，不解除的话后续脚本（test_reverse 等）无法踩油门（#23.2）
    await parent.send_str(json.dumps({"type": "release_ebrk"}))
    released = False
    for _ in range(80):
        e = await recv_until(kid, "state", timeout=2.0)
        if e and e["data"]["ebrk"] is False:
            released = True
            break
    check("[5b] 家长端解除急刹 → 小车端 ebrk=False", released)

    # 6. 小车端**不能**换档（issue #9：档位控制权归家长端）
    await kid.send_str(json.dumps({"type": "gear", "value": 3}))
    gear_changed = False
    refused = False
    for _ in range(40):
        msg = await recv_until(parent, "state", timeout=1.0)
        if msg and msg["data"]["gear"] == 3:
            gear_changed = True
            break
    err = await recv_until(kid, "error", timeout=1.0)
    refused = bool(err)
    check("[6] 小车端换档被拒绝（档位控制权归家长端）",
          (not gear_changed) and refused,
          f"档位是否被改={gear_changed} 是否收到拒绝回执={refused}")

    await kid.close()
    await parent.close()
    await sess.close()

    if FAILURES:
        print(f"\n存在失败 ❌（{len(FAILURES)} 项）: {FAILURES}")
        return 1
    print("\n全部链路验证完成 ✅")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except Exception as e:
        print(f"测试异常: {type(e).__name__}: {e}")
        sys.exit(2)
