#!/usr/bin/env python3
"""蓝军 #5 验收：大小写漏报与 /xxx 仓库根路径误报的可复跑自测。"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_doc_links as c  # noqa: E402


def make_repo(root: Path) -> None:
    (root / "docs").mkdir()
    (root / "assets").mkdir()
    (root / "software" / "raspberry_pi").mkdir(parents=True)
    (root / "assets" / "logo.png").write_bytes(b"png")
    (root / "software" / "raspberry_pi" / "brain.py").write_text("# ok", encoding="utf-8")


def run_case(label: str, link: str, want: int) -> bool:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        make_repo(root)
        (root / "docs" / "_probe.md").write_text(f"[probe]({link})\n", encoding="utf-8")
        rc = c.main(root)
        ok = rc == want
        print(f"  {'ok  ' if ok else 'FAIL'} {label}: rc={rc} (want {want})")
        return ok


def main() -> int:
    results = [
        run_case("大小写不符 ../Software/... 必须报死链", "../Software/raspberry_pi/brain.py", 1),
        run_case("仓库根绝对路径 /assets/logo.png 必须放行", "/assets/logo.png", 0),
        run_case("正确相对路径 ../software/raspberry_pi/brain.py", "../software/raspberry_pi/brain.py", 0),
        run_case("不存在的仓库根路径 /assets/nope.png 必须报死链", "/assets/nope.png", 1),
    ]
    # 真实仓库的全部现有链接仍须通过
    rc = c.main()
    print(f"  {'ok  ' if rc == 0 else 'FAIL'} 真实仓库现有链接: rc={rc}")
    results.append(rc == 0)
    print(f"\n蓝军 #5 验收：{len(results)} 项，通过 {sum(results)}，失败 {len(results) - sum(results)}")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
