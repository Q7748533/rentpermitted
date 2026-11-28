"""核对台账与监控的覆盖：data/verified.json 里每条记录的 source_url 是否在 sources.json 的监控列表里。

不在的会被列出来——那些正是「我们引用了、但页面变了没人知道」的来源。
用法：python tools/check_watch_coverage.py [--fix]（--fix 写进 data/sources_extra.json 的 city 条目）
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERIFIED = ROOT / "data" / "verified.json"
SOURCES = ROOT / "data" / "sources.json"


def main() -> int:
    v = json.loads(VERIFIED.read_text(encoding="utf-8"))
    entries = v["entries"]
    src = json.loads(SOURCES.read_text(encoding="utf-8"))
    watched = {s["url"] for c in src.get("cities", []) for s in c["sources"]}
    watched |= {s["url"] for st in src.get("states", []) for s in st["sources"]}

    city_dir = {}
    for c in src.get("cities", []):
        city_dir[c["city"]] = c["page"]

    gaps = []
    seen = set()
    for e in entries:
        u = (e.get("source_url") or "").strip()
        if not u or u in seen:
            continue
        seen.add(u)
        if u not in watched:
            gaps.append((e["city"], u))
    print(f"台账 {len(entries)} 条 / 唯一 source_url {len(seen)} 条 / 被监控 "
          f"{len(seen) - len(gaps)} 条 / 未监控 {len(gaps)} 条")
    for city, u in gaps:
        print(f"  未监控 {city:<16} {u}")
    return 1 if gaps else 0


if __name__ == "__main__":
    sys.exit(main())
