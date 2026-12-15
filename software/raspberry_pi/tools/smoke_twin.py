"""数字孪生本地冒烟测试：启动后端，检查双端首页与 /healthz，然后退出。

用法（在 software/raspberry_pi 目录）：
    .venv/Scripts/python.exe tools/smoke_twin.py
"""

import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "digital_twin" / "backend" / "twin_server.py"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http_status(url: str) -> int:
    try:
        with urllib.request.urlopen(url, timeout=1.5) as resp:
            return resp.status
    except Exception:
        return 0


def main() -> int:
    kid_port, parent_port = free_port(), free_port()
    proc = subprocess.Popen(
        [sys.executable, str(SERVER), str(kid_port), str(parent_port),
         "--dev-allow-no-password"],
        cwd=ROOT,
    )
    try:
        deadline = time.time() + 20
        kid_url = f"http://127.0.0.1:{kid_port}"
        parent_url = f"http://127.0.0.1:{parent_port}"
        while time.time() < deadline:
            if http_status(kid_url + "/healthz") == 200:
                break
            if proc.poll() is not None:
                print("服务提前退出")
                return 1
            time.sleep(0.2)
        else:
            print("等待服务启动超时")
            return 1

        checks = {
            "healthz": http_status(kid_url + "/healthz"),
            "kid": http_status(kid_url + "/"),
            "parent": http_status(parent_url + "/"),
        }
        print(checks)
        return 0 if all(v == 200 for v in checks.values()) else 1
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
