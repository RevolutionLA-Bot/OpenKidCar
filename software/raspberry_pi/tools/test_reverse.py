#!/usr/bin/env python3
"""测试倒车 R 档完整链路：家长设 R → 速度变负 → GPS 反向移动。

issue #9 之后档位只能由**家长端**设置，所以换档命令走 8001 的 WS；
任何一项不通过都以非 0 退出码结束（issue #23.2）。

用法：.venv/Scripts/python.exe tools/test_reverse.py
"""
import asyncio
import json
import sys

import aiohttp

FAILURES = []


async def get_state(ws, want=None, timeout=6):
    try:
        async with asyncio.timeout(timeout):
            async for msg in ws:
                if msg.type == aiohttp.WSMsgType.TEXT:
                    d = json.loads(msg.data)
                    if d.get("type") == "state":
                        s = d["data"]
                        if want is None or want(s):
                            return s
    except (asyncio.TimeoutError, aiohttp.ClientError):
        return None
    return None


def check(name, ok, detail=""):
    print(f"{name}: {'✅' if ok else '❌'} {detail}".rstrip())
    if not ok:
        FAILURES.append(name)


async def main() -> int:
    async with aiohttp.ClientSession() as sess:
        kws = await sess.ws_connect("ws://127.0.0.1:8000/ws")     # 小车端：只读 + 油门
        pws = await sess.ws_connect("ws://127.0.0.1:8001/ws")     # 家长端：换档

        # 0. 起步前等静止（上一个脚本可能留下残余车速；静止闸 |speed| ≤ 0.5 km/h 会拒绝换档）
        await kws.send_str(json.dumps({"type": "throttle", "value": 0}))
        await pws.send_str(json.dumps({"type": "release_ebrk"}))   # 清掉可能的急刹锁存
        s = await get_state(kws, lambda s: abs(s["speed"]) <= 0.5 and not s["ebrk"], timeout=10)
        check("[0] 起步前静止且未急刹", bool(s),
              f"speed={s['speed'] if s else None} ebrk={s['ebrk'] if s else None}")

        # 1. 家长设 R 档（-1）
        await pws.send_str(json.dumps({"type": "gear", "value": -1}))
        s = await get_state(kws, lambda s: s["gear"] == -1)
        check("[1] 家长设 R 档", bool(s) and s["gear"] == -1,
              f"gear={s['gear'] if s else None}")

        # 2. 踩油门，速度应为负
        await kws.send_str(json.dumps({"type": "throttle", "value": 80}))
        s = await get_state(kws, lambda s: s["speed"] < -0.1)
        check("[2] R 档踩油门 → 速度为负", bool(s) and s["speed"] < 0,
              f"speed={s['speed'] if s else None}")

        # 3. 记录倒车前 GPS，确认反向移动
        s1 = await get_state(kws, lambda s: s["speed"] < -0.1)
        if s1 is None:
            check("[3] 倒车 GPS 反向移动", False, "没有拿到倒车状态")
        else:
            g1 = s1["gps"]
            await asyncio.sleep(1.5)
            s2 = await get_state(kws, lambda s: abs(s["gps"]["lat"] - g1["lat"]) > 1e-6)
            if s2 is None:
                check("[3] 倒车 GPS 反向移动", False, "1.5 秒后 GPS 没有变化")
            else:
                g2 = s2["gps"]
                moved = abs(g2["lat"] - g1["lat"]) > 1e-7 or abs(g2["lng"] - g1["lng"]) > 1e-7
                check("[3] 倒车 GPS 反向移动", moved, f"lat {g1['lat']}→{g2['lat']}")

        # 4. 复位：先收油门等停稳，再由家长回 D1（行驶中换档会被服务端拒绝）
        await kws.send_str(json.dumps({"type": "throttle", "value": 0}))
        await get_state(kws, lambda s: abs(s["speed"]) <= 0.5)
        await pws.send_str(json.dumps({"type": "gear", "value": 1}))
        s = await get_state(kws, lambda s: s["gear"] == 1)
        check("[4] 复位", bool(s), f"gear={s['gear'] if s else None} speed={s['speed'] if s else None}")

        await kws.close()
        await pws.close()

    if FAILURES:
        print(f"\n存在失败 ❌: {FAILURES}")
        return 1
    print("\n倒车链路验证完成 ✅")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except Exception as e:
        print(f"测试异常: {type(e).__name__}: {e}")
        sys.exit(2)
