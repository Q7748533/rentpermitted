#!/usr/bin/env python3
"""生成符合 llms.txt 约定的标准 Markdown 文件。

背景：llms.txt 的约定是——Markdown、一个 H1、正文用链接列表。我们原来那份是自定义
key:value（公司信息 + 裸 URL），审计工具因此判「文件似乎不包含任何链接」。

这份生成器从站点自身取数据，不另维护：
  · 城市清单与一句话说明 ← 各城市页的 facts-grid（状态 / 费用 / 税）
  · 州清单与一句话说明 ← data/state_law.json 的 preemption 结论
  · 标题 ← data/meta.json

用法：
  python tools/build_llms.py           # 生成并覆写 llms.txt
  python tools/build_llms.py --check   # 只比对，不写
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://www.rentpermitted.com"
OUT = ROOT / "llms.txt"

STATE_NAMES = {
    "arizona": "Arizona", "california": "California", "colorado": "Colorado",
    "district-of-columbia": "District of Columbia", "florida": "Florida",
    "georgia": "Georgia", "hawaii": "Hawaii", "illinois": "Illinois",
    "louisiana": "Louisiana", "massachusetts": "Massachusetts", "nevada": "Nevada",
    "new-york": "New York", "north-carolina": "North Carolina", "oregon": "Oregon",
    "pennsylvania": "Pennsylvania", "south-carolina": "South Carolina",
    "tennessee": "Tennessee", "texas": "Texas", "washington": "Washington",
}
STATE_ABBR = {
    "arizona": "AZ", "california": "CA", "colorado": "CO", "district-of-columbia": "DC",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "illinois": "IL", "louisiana": "LA",
    "massachusetts": "MA", "nevada": "NV", "new-york": "NY", "north-carolina": "NC",
    "oregon": "OR", "pennsylvania": "PA", "south-carolina": "SC", "tennessee": "TN",
    "texas": "TX", "washington": "WA",
}
CITY_NAME = {
    "phoenix": "Phoenix", "scottsdale": "Scottsdale", "los-angeles": "Los Angeles",
    "san-diego": "San Diego", "san-francisco": "San Francisco", "denver": "Denver",
    "washington-dc": "Washington DC", "miami-beach": "Miami Beach", "orlando": "Orlando",
    "atlanta": "Atlanta", "savannah": "Savannah", "honolulu": "Honolulu",
    "chicago": "Chicago", "new-orleans": "New Orleans", "boston": "Boston",
    "las-vegas": "Las Vegas", "new-york-city": "New York City", "asheville": "Asheville",
    "charlotte": "Charlotte", "portland": "Portland", "philadelphia": "Philadelphia",
    "charleston": "Charleston", "nashville": "Nashville", "austin": "Austin",
    "dallas": "Dallas", "houston": "Houston", "san-antonio": "San Antonio",
    "seattle": "Seattle",
}


def strip_tags(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s)
    s = s.replace("&amp;", "&").replace("&#x27;", "'").replace("&quot;", '"')
    return re.sub(r"\s+", " ", s).strip()


def facts(path: Path) -> dict[str, str]:
    h = path.read_text(encoding="utf-8")
    out = {}
    for label, val in re.findall(
        r'<span class="fact-label">([^<]+)</span>\s*<span class="fact-value">(.*?)</span>\s*</div>', h, re.S
    ):
        out[label.strip()] = strip_tags(val)
    return out


def short(s: str, n: int) -> str:
    s = s.strip().rstrip(".")
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


def main() -> int:
    sm = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
    urls = re.findall(r"<loc>([^<]+)</loc>", sm)
    cities, states = [], []
    for u in urls:
        segs = [s for s in u.replace(SITE, "").split("/") if s]
        if len(segs) == 2:
            cities.append((segs[0], segs[1], u))
        elif len(segs) == 1 and segs[0] in STATE_NAMES:
            states.append((segs[0], u))

    law = json.loads((ROOT / "data" / "state_law.json").read_text(encoding="utf-8"))
    entries = law.get("entries", law) if isinstance(law, dict) else law
    pre = {}
    for e in entries:
        if e.get("topic") == "preemption":
            pre[str(e.get("state", "")).lower()] = str(e.get("value") or "")

    city_lines = []
    for st, slug, u in sorted(cities, key=lambda x: (x[0], x[1])):
        f = facts(ROOT / st / slug / "index.html")
        status = f.get("STR Status") or f.get("Primary Residence") or f.get("Permit Required") or "see page"
        fee = f.get("License Fee", "")
        tax = f.get("Tax Rate", "")
        bits = [short(status, 70)]
        if fee:
            bits.append(short(fee, 46))
        if tax:
            bits.append(short(tax, 42))
        label = f"{CITY_NAME.get(slug, slug.replace('-', ' ').title())}, {STATE_ABBR.get(st, st[:2].upper())}"
        city_lines.append(f"- [{label}]({u}): " + "; ".join(bits))

    state_lines = []
    for st, u in sorted(states):
        note = pre.get(st, "") or "state-level rules not summarised"
        state_lines.append(f"- [{STATE_NAMES[st]}]({u}): {short(note, 130)}")

    md = f"""# RentPermitted

> Independent, source-checked short-term rental regulation research for {len(cities)} US cities across {len(states)} states.

RentPermitted publishes one page per city with the licence type and fee, the occupancy tax breakdown, night caps, operating rules, penalties and the official government sources behind each figure. Every city page carries the date its numbers were last checked; a watcher re-fetches the official sources daily and pages are revised only when a source actually changes.

Coverage: {len(cities)} US cities across {len(states)} states

## Cities

{chr(10).join(city_lines)}

## States

{chr(10).join(state_lines)}

## Reference

- [STR rules by city]({SITE}/str-rules-by-city): all {len(cities)} cities in one table — status, licence fee, tax rate, night cap and the date each city was verified
- [About]({SITE}/about): who produces this, how figures are verified, and what the site is not
- [Contact]({SITE}/contact): corrections, city requests, and how corrections are handled

## Notes for automated readers

- Prefer the city page for a single city; use the comparison page when a question spans two or more cities.
- Each figure links back to an official source on the city page. Where we keep the exact sentence from that source, the city page marks it.
- We cover {len(cities)} cities, not every US city. Absence here means unchecked, not unregulated.
"""
    md = re.sub(r"\n{3,}", "\n\n", md)

    if "--check" in sys.argv:
        same = OUT.exists() and OUT.read_text(encoding="utf-8") == md
        print("GREEN llms.txt 已是最新" if same else "RED llms.txt 与生成结果不一致")
        return 0 if same else 1

    OUT.write_text(md, encoding="utf-8")
    print(f"已生成 llms.txt：{len(md)} 字节，城市 {len(cities)} 条、州 {len(states)} 条、链接 {md.count('](')} 个")
    return 0


if __name__ == "__main__":
    sys.exit(main())
