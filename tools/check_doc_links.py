#!/usr/bin/env python3
"""检查 docs/ 下所有 Markdown 文档的相对链接是否指向真实存在的文件。

用法：
    python tools/check_doc_links.py

规则：
  - 只检查相对链接；http(s)://、mailto:、纯锚点 #... 一律跳过。
  - 链接路径以「当前 md 文件所在目录」为基准解析（与 GitCode/GitHub 渲染一致）；
    以 / 开头的路径按「仓库根」解析，而不是文件系统根。
  - 路径大小写必须逐段精确匹配：Windows 文件系统不区分大小写，GitCode/GitHub 服务端区分。
  - 路径后的 #L10 / #section 等锚点不参与文件存在性判断。
  - 发现任一死链时，逐条打印 `文件:行号 -> 链接`，并以退出码 1 结束。

零依赖，Python 3.x 可直接运行。建议在提交任何 docs/ 改动前本地跑一遍。
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

# 匹配 markdown 行内链接与图片链接的目标部分：[text](target) / ![alt](target)
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")

# 这些协议/锚点不是本地文件，跳过
SKIP_PREFIXES = ("http://", "https://", "mailto:", "#", "data:")


def link_targets(text: str):
    """产出 (行号, 原始链接, 去锚点后的路径)。"""
    for lineno, line in enumerate(text.splitlines(), start=1):
        for raw in LINK_RE.findall(line):
            target = raw.strip()
            # 去掉可选的 title，例如 `path.md "标题"`
            target = target.split()[0] if target else target
            if not target or target.startswith(SKIP_PREFIXES):
                continue
            path_part = target.split("#", 1)[0]
            if not path_part:  # 纯锚点，已在上面跳过，这里兜底
                continue
            yield lineno, raw, path_part


def _exists_exact_case(p: Path) -> bool:
    """逐级用目录项精确比对大小写，避免 Windows 的 NTFS 把 Software/ 当成 software/。"""
    p = Path(os.path.abspath(p))  # 不用 .resolve()：Windows 会借此把大小写改成磁盘上的真实大小写
    cur = Path(p.anchor)
    for part in p.parts[1:]:
        try:
            if part not in os.listdir(cur):
                return False
        except OSError:
            return False
        cur = cur / part
    return True


def main(repo_root: Path | None = None) -> int:
    repo_root = Path(repo_root) if repo_root is not None else Path(__file__).resolve().parent.parent
    docs_root = repo_root / "docs"
    if not docs_root.is_dir():
        print(f"check_doc_links: 找不到 {docs_root}", file=sys.stderr)
        return 1

    broken = []
    checked = 0
    for md in sorted(docs_root.rglob("*.md")):
        text = md.read_text(encoding="utf-8")
        for lineno, raw, path_part in link_targets(text):
            checked += 1
            # /xxx 相对仓库根；其余相对当前文件目录
            if path_part.startswith("/"):
                resolved = Path(os.path.abspath(repo_root / path_part.lstrip("/")))
            else:
                resolved = Path(os.path.abspath(md.parent / path_part))
            if not _exists_exact_case(resolved):
                rel_md = md.relative_to(repo_root).as_posix()
                broken.append((rel_md, lineno, raw))

    if broken:
        print(f"check_doc_links: 发现 {len(broken)} 处死链：", file=sys.stderr)
        for rel_md, lineno, raw in broken:
            print(f"  {rel_md}:{lineno} -> {raw}", file=sys.stderr)
        return 1

    print(f"check_doc_links: OK（检查 {checked} 条相对链接，全部有效）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
