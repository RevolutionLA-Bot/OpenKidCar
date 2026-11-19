#!/usr/bin/env python3
"""检查 docs/ 下所有 Markdown 文档的相对链接是否指向真实存在的文件。

用法：
    python tools/check_doc_links.py

规则：
  - 只检查相对链接；http(s)://、mailto:、纯锚点 #... 一律跳过。
  - 链接路径以「当前 md 文件所在目录」为基准解析（与 GitCode/GitHub 渲染一致）。
  - 路径后的 #L10 / #section 等锚点不参与文件存在性判断。
  - 发现任一死链时，逐条打印 `文件:行号 -> 链接`，并以退出码 1 结束。

零依赖，Python 3.x 可直接运行。建议在提交任何 docs/ 改动前本地跑一遍。
"""

from __future__ import annotations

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


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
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
            # 相对链接以当前文件所在目录为基准
            resolved = (md.parent / path_part).resolve()
            if not resolved.exists():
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
