#!/usr/bin/env python3
"""测试 P0/P1/P2 三项新功能：家长设档位、上下电、轨迹回放数据。
用法：.venv/Scripts/python.exe tools/test_parent_features.py
"""
import asyncio
import sys
import json

import aiohttp


async def get_state(ws, want=None, timeout=5):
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


FAILURES = []


async def main() -> int:
    async with aiohttp.ClientSession() as sess:
        pws = await sess.ws_connect("ws://localhost:8001/ws")
        kws = await sess.ws_connect("ws://localhost:8000/ws")

        s0 = await get_state(pws)
        print(f"[初始] gear={s0['gear']} seat={s0['seat']} hist_len={s0['gps']['history_len']}")

        # 1. 家长设档位 → 3
        await pws.send_str(json.dumps({"type": "gear", "value": 3}))
        s = await get_state(pws, lambda s: s["gear"] == 3)
        ok1 = bool(s) and s["gear"] == 3
        print(f"[1] 家长设档位→ gear={s['gear'] if s else None} {'✅' if ok1 else '❌'}")
        FAILURES.extend([] if ok1 else ["家长设档位"])

        # 2. 上电 → True
        await pws.send_str(json.dumps({"type": "seat", "value": True}))
        s = await get_state(pws, lambda s: s["seat"] is True)
        ok2 = bool(s) and s["seat"] is True
        print(f"[2] 上电→ seat={s['seat'] if s else None} {'✅' if ok2 else '❌'}")
        FAILURES.extend([] if ok2 else ["上电"])

        # 3. 下电 → False
        await pws.send_str(json.dumps({"type": "seat", "value": False}))
        s = await get_state(pws, lambda s: s["seat"] is False)
        ok3 = bool(s) and s["seat"] is False
        print(f"[3] 下电→ seat={s['seat'] if s else None} {'✅' if ok3 else '❌'}")
        FAILURES.extend([] if ok3 else ["下电"])

        # 4. 小车跑起来生成轨迹
        #    断言"点数真的增加"，不能拿 history_len >= 1 当判据——初始点就恒为 1（#23.2）
        before = await get_state(pws)
        n0 = before["gps"]["history_len"] if before else 0
        await kws.send_str(json.dumps({"type": "throttle", "value": 80}))
        await asyncio.sleep(2)
        await kws.send_str(json.dumps({"type": "throttle", "value": 0}))
        await asyncio.sleep(0.3)
        s = await get_state(pws, lambda s: s["gps"]["history_len"] > n0)
        n = s["gps"]["history_len"] if s else 0
        ok4 = s is not None and n > n0
        print(f"[4] 轨迹历史点数 {n0} → {n} {'✅' if ok4 else '❌'}")
        FAILURES.extend([] if ok4 else ["轨迹历史"])
        if s and n:
            print(f"    最新点: lat={s['gps']['lat']} lng={s['gps']['lng']}")

        # 5. 退出前把车停稳：背靠背跑 test_reverse 时它的静止闸要求 |speed| ≤ 0.5 km/h，
        #    只松油门 0.3s 时残余车速约 3.5 km/h（10Hz × 0.88 衰减）会让下一个脚本被拒（#23.2）
        await kws.send_str(json.dumps({"type": "throttle", "value": 0}))
        s = await get_state(pws, lambda s: abs(s["speed"]) <= 0.1, timeout=10)
        ok5 = s is not None
        print(f"[5] 退出前停稳 |speed|≤0.1: {'✅' if ok5 else '❌'}"
              f" speed={s['speed'] if s else None}")
        FAILURES.extend([] if ok5 else ["退出前停稳"])

        await kws.close()
        await pws.close()

    if FAILURES:
        print(f"\n存在失败 ❌: {FAILURES}")
        return 1
    print("\n家长端功能验证完成 ✅")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except Exception as e:
        print(f"测试异常: {type(e).__name__}: {e}")
        sys.exit(2)
