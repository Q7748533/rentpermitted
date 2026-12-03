"""校验 llms.txt：格式符合 llms.txt 约定，且与实际站点一致。

格式要求（来自 llmstxt.org 的约定，也是第三方审计工具在查的）：
  · Markdown 文本
  · 至少一个 H1（`# `），且是文件第一行
  · 正文用 Markdown 链接（`- [标题](url): 说明`），不是裸 URL

一致性要求：
  · 每个链接都对应站点上真实存在的页面
  · 城市链接数 = 磁盘上的城市页数；州链接数 = 有城市页的州目录数
  · `Coverage: N US cities across M states` 与实际一致

用法：python tools/check_llms.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LLMS = ROOT / "llms.txt"
BASE = "https://www.rentpermitted.com"


def disk_pages() -> tuple[set[str], set[str]]:
    cities, states = set(), set()
    for p in ROOT.rglob("index.html"):
        if p.parent.name in {"templates", "tools"} or p.parent == ROOT:
            continue
        parts = p.parent.relative_to(ROOT).parts
        if len(parts) == 2:
            cities.add(f"/{parts[0]}/{parts[1]}")
        elif len(parts) == 1:
            states.add(f"/{parts[0]}")
    return cities, states


def main() -> int:
    if not LLMS.exists():
        print("缺 llms.txt")
        return 1
    text = LLMS.read_text(encoding="utf-8")
    problems: list[str] = []

    # --- 格式 ---
    if not text.startswith("# "):
        problems.append("第一行不是 H1（`# 标题`），llms.txt 约定要求有 H1")
    if len(re.findall(r"(?m)^# ", text)) != 1:
        problems.append(f"H1 数量是 {len(re.findall(r'(?m)^# ', text))}，应为 1")
    links = re.findall(r"\[[^\]]+\]\((https://www\.rentpermitted\.com[^)]*)\)", text)
    if not links:
        problems.append("没有任何 Markdown 链接（审计工具会判「文件似乎不包含任何链接」）")
    bare = re.findall(r"(?m)^\s*-\s+(https://www\.rentpermitted\.com\S+)\s*$", text)
    if bare:
        problems.append(f"{len(bare)} 个裸 URL 列表项没写成 Markdown 链接")

    cities, states_disk = disk_pages()
    state_dirs = {"/" + c.split("/")[1] for c in cities}

    # --- 链接可达 ---
    bad = []
    for u in links:
        path = u.replace(BASE, "").rstrip("/")
        if not path:
            continue
        if not (ROOT / path.lstrip("/") / "index.html").exists():
            bad.append(path)
    if bad:
        problems.append(f"{len(bad)} 个链接在磁盘上不存在: {bad[:5]}")

    listed_cities = {u.replace(BASE, "").rstrip("/") for u in links} & cities
    listed_states = {u.replace(BASE, "").rstrip("/") for u in links} & state_dirs
    if len(listed_cities) != len(cities):
        problems.append(f"列出 {len(listed_cities)} 个城市页，磁盘上 {len(cities)} 个")
    if len(listed_states) != len(state_dirs):
        missing = sorted(state_dirs - listed_states)
        problems.append(f"列出 {len(listed_states)} 个州 hub，磁盘上 {len(state_dirs)} 个，缺 {missing}")

    cov = re.search(r"Coverage: (\d+) US cities across (\d+) states", text)
    if not cov:
        problems.append("没找到 `Coverage: N US cities across M states` 行")
    else:
        if int(cov.group(1)) != len(cities):
            problems.append(f"Coverage 写 {cov.group(1)} 城，实际 {len(cities)}")
        if int(cov.group(2)) != len(state_dirs):
            problems.append(f"Coverage 写 {cov.group(2)} 州，实际 {len(state_dirs)}")

    print(f"llms.txt：H1 {len(re.findall(r'(?m)^# ', text))} 个 · Markdown 链接 {len(links)} 个 · "
          f"城市 {len(listed_cities)}/{len(cities)} · 州 {len(listed_states)}/{len(state_dirs)}")
    if problems:
        for p in problems:
            print("RED  " + p)
        return 1
    print("GREEN llms.txt 格式合规且与实际站点一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
