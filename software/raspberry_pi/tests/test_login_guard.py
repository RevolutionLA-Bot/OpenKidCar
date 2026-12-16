"""登录限速单测（issue #11）。

历史缺陷：失败时同时 `count += 1` 和 `first = now`，窗口起点被不断后移，
计数永远不归零——只要有人每隔不到一分钟发一次错密码，正确密码也会被 429。

运行：python -m unittest discover -s tests -v
"""

import unittest

from car_brain.login_guard import LoginGuard


class TestLoginGuardWindow(unittest.TestCase):
    def test_failures_do_not_refresh_window(self):
        """失败不刷新窗口起点：60 秒后计数必须归零。"""
        g = LoginGuard(limit=10, window_ms=60_000)
        g.record_failure("ip", 0)
        self.assertEqual(g.count("ip", 0), 1)
        g.record_failure("ip", 30_000)
        self.assertEqual(g.count("ip", 30_000), 2)
        # 若失败会刷新窗口起点，这里会是 3（改前的行为）
        self.assertEqual(g.count("ip", 61_000), 0)

    def test_slow_drip_cannot_accumulate_to_lockout(self):
        """每 30 秒一次错密码、持续 10 分钟：永远不该把正确密码锁死。"""
        g = LoginGuard(limit=10, window_ms=60_000)
        t = 0
        for _ in range(20):
            self.assertTrue(g.allowed("ip", t), f"t={t}ms 不应被限速")
            g.record_failure("ip", t)
            t += 30_000
        self.assertTrue(g.allowed("ip", t))

    def test_burst_locks_then_recovers_after_window(self):
        """窗口内连续 10 次 → 限速；等满一个窗口后恢复。"""
        g = LoginGuard(limit=10, window_ms=60_000)
        for i in range(10):
            self.assertTrue(g.allowed("ip", i * 100))
            g.record_failure("ip", i * 100)
        self.assertFalse(g.allowed("ip", 1_000))          # 已限速
        # 限速期间的请求不刷新窗口 → 等满 60 秒一定解开
        for t in (10_000, 20_000, 30_000, 40_000, 50_000):
            self.assertFalse(g.allowed("ip", t))
        self.assertTrue(g.allowed("ip", 60_101))

    def test_success_clears_record(self):
        g = LoginGuard(limit=3, window_ms=60_000)
        for i in range(3):
            g.record_failure("ip", i * 10)
        self.assertFalse(g.allowed("ip", 100))
        g.clear("ip")
        self.assertTrue(g.allowed("ip", 100))
        self.assertEqual(g.count("ip", 100), 0)

    def test_purge_drops_expired_records(self):
        """过期记录被清理，长期运行不会无限增长。"""
        g = LoginGuard(limit=10, window_ms=60_000)
        for i in range(50):
            g.record_failure(f"10.0.0.{i}", 0)
        self.assertEqual(len(g._fails), 50)
        g.allowed("10.0.0.0", 60_001)      # 任意一次请求触发清理
        self.assertEqual(len(g._fails), 1)  # 只剩本次请求重建的那一条

    def test_limit_is_per_source(self):
        g = LoginGuard(limit=2, window_ms=60_000)
        g.record_failure("a", 0)
        g.record_failure("a", 0)
        self.assertFalse(g.allowed("a", 0))
        self.assertTrue(g.allowed("b", 0))   # 另一台设备不受影响


if __name__ == "__main__":
    unittest.main()
