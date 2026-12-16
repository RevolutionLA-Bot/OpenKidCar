"""登录失败限速（纯逻辑，无 web 依赖，可单测）。

规则：
  - 窗口从"第一次失败"起算，**失败不刷新窗口起点**——否则只要有人每隔
    不到一分钟发一次错密码，计数就会一直累加直到把正确密码也锁在门外；
  - 窗口内失败达到上限即限速，**限速期间同样不刷新窗口**，所以等满一个
    窗口一定能解开；
  - 登录成功清零该来源的记录；
  - 过期记录自动清理，避免长期运行后字典无限增长。
"""

from __future__ import annotations

DEFAULT_LIMIT = 10
DEFAULT_WINDOW_MS = 60_000


class LoginGuard:
    def __init__(self, limit: int = DEFAULT_LIMIT,
                 window_ms: int = DEFAULT_WINDOW_MS):
        self.limit = limit
        self.window_ms = window_ms
        self._fails: dict[str, dict] = {}   # ip -> {"count": n, "first": ms}

    def _record(self, ip: str, now_ms: int) -> dict:
        rec = self._fails.get(ip)
        if rec is not None and now_ms - rec["first"] > self.window_ms:
            rec = None                      # 窗口已过期：重新起算
        if rec is None:
            rec = {"count": 0, "first": now_ms}
            self._fails[ip] = rec
        return rec

    def purge(self, now_ms: int) -> None:
        """清掉所有过期记录（长期运行不增长）。"""
        for ip in [k for k, v in self._fails.items()
                   if now_ms - v["first"] > self.window_ms]:
            self._fails.pop(ip, None)

    def allowed(self, ip: str, now_ms: int) -> bool:
        """True = 可以继续校验密码；False = 限速中（等满一个窗口即可解开）。"""
        self.purge(now_ms)
        return self._record(ip, now_ms)["count"] < self.limit

    def record_failure(self, ip: str, now_ms: int) -> None:
        """记一次失败。**不刷新窗口起点**。"""
        self._record(ip, now_ms)["count"] += 1

    def clear(self, ip: str) -> None:
        self._fails.pop(ip, None)

    def count(self, ip: str, now_ms: int) -> int:
        return self._record(ip, now_ms)["count"]
