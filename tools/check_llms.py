"""校验 llms.txt 与实际站点一致：每个 URL 必须有对应页面，条数与覆盖数字必须对得上。

会在这些情况下失败（exit 1）：
  · llms.txt 里出现站点上不存在的 URL
  · city_pages 的 total 与列出的城市页数、或与磁盘上的城市页数不一致
  · state_hubs 列出的数量与实际州目录数不一致
  · coverage 行里的城市/州数字与实际不一致
  · 出现明显的陈旧标记（如写死 18 states 而实际 19）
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
    """→ (城市页路径集合, 州目录集合)，路径形如 /texas/austin"""
    cities, states = set(), set()
    for p in ROOT.rglob("index.html"):
        rel = p.parent.relative_to(ROOT)
        if p.parent == ROOT or p.parts[-2] == "tools":
            continue
        parts = rel.parts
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
    cites, _ = disk_pages()
    # 州目录 = 有城市页的顶层目录（privacy / affiliate-disclosure 这类单页目录不算）
    state_dirs = {"/" + c.split("/")[1] for c in cites}

    urls = re.findall(r"https://www\.rentpermitted\.com(/[A-Za-z0-9/_.-]*)", text)
    urls = [u.rstrip("/") for u in urls if not u.lower().endswith((".xml", ".txt", ".pdf"))]
    bad = []
    for u in sorted(set(urls)):
        if u in ("", "/"):
            continue
        target = ROOT / u.lstrip("/") / "index.html"
        if not target.exists():
            bad.append(u)

    listed_cities = {u for u in urls if u.count("/") == 2}
    listed_states = {u for u in urls if u.count("/") == 1 and u in state_dirs}

    problems = []
    if bad:
        problems.append(f"llms.txt 里有 {len(bad)} 个不存在的页面: {bad[:6]}")
    m = re.search(r"^  total: (\d+)$", text, re.M)
    if not m:
        problems.append("没找到 city_pages.total")
    elif int(m.group(1)) != len(listed_cities):
        problems.append(f"total={m.group(1)}，但列出了 {len(listed_cities)} 个城市页")
    if len(listed_cities) != len(cites):
        problems.append(f"列出 {len(listed_cities)} 个城市页，磁盘上有 {len(cites)} 个")
    if len(listed_states) != len(state_dirs):
        missing = sorted(state_dirs - listed_states)
        problems.append(f"列出 {len(listed_states)} 个州 hub，磁盘上 {len(state_dirs)} 个，缺 {missing}")

    cov = re.search(r"# Coverage: (\d+) US cities across (\d+) states", text)
    if not cov:
        problems.append("没找到 Coverage 行")
    else:
        if int(cov.group(1)) != len(cites):
            problems.append(f"Coverage 写 {cov.group(1)} 城，实际 {len(cites)}")
        if int(cov.group(2)) != len(state_dirs):
            problems.append(f"Coverage 写 {cov.group(2)} 州，实际 {len(state_dirs)}")

    print(f"llms.txt：城市页 {len(listed_cities)}/{len(cites)} · 州 hub {len(listed_states)}/{len(state_dirs)} · "
          f"URL 总数 {len(set(urls))}")
    if problems:
        for p in problems:
            print("RED  " + p)
        return 1
    print("GREEN llms.txt 与实际站点一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
