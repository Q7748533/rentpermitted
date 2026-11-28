"""州页的「Verified May 2026」改成按城市页推导的真实日期（2026-11-28）。

问题：州页自己不做独立核验，它汇总的是城市页。11-27 把 Denver / Boston / SF /
Austin 的许可费重核到 November 2026 之后，州页仍统一写「Verified May 2026」——
这既过期，也让人以为整页都核过。改日期当然不行（那是把没做的事说成做了）。

做法：日期从城市页自己的 Last Verified 读出来，按州汇总：
  - 所有城市同月 → 直接就那个月
  - 有差异 → 写区间（May 2026 – November 2026），副标题里点名哪个城是哪个月
副标题与 JSON-LD dateModified 一起更新（页面今天确实改了）。

用法：
  python tools/fix_state_dates.py            # 预览
  python tools/fix_state_dates.py --apply    # 写入
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CITY_DATES = re.compile(
    r'<span class="fact-label">Last Verified</span>'
    r'<span class="fact-value"><time datetime="(\d{4}-\d{2}-\d{2})"')
META_DATE = re.compile(
    r"Data verified (January|February|March|April|May|June|July|August|"
    r"September|October|November|December) (\d{4})")
SUB_VERIFIED = re.compile(r" Verified (?:May|August|November|October) \d{4}\.")
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]


def label_of(iso: str) -> str:
    """'2026-11-28' → 'November 2026'。日期字符串是唯一真相，不读人写的月份标签
    ——有些城市页的 <time> 里塞了一整段来源说明，读它会把句子当月份。"""
    year, month = iso.split("-")[0], int(iso.split("-")[1])
    return f"{MONTHS[month - 1]} {year}"


def city_info() -> dict[str, dict[str, dict[str, str]]]:
    out: dict[str, dict[str, dict[str, str]]] = {}
    for p in ROOT.glob("*/*/index.html"):
        parts = p.relative_to(ROOT).parts
        raw = p.read_text(encoding="utf-8")
        m = CITY_DATES.search(raw)
        if m:
            iso = m.group(1)
        else:
            m2 = META_DATE.search(raw)
            if not m2:
                print(f"  [WARN] {parts[0]}/{parts[1]}：找不到核对日期")
                continue
            iso = f"{m2.group(2)}-{MONTHS.index(m2.group(1)) + 1:02d}-01"
        out.setdefault(parts[0], {})[parts[1]] = {"date": iso, "label": label_of(iso)}
    return out


def pretty(slug: str) -> str:
    """'los-angeles' → 'Los Angeles'；'washington-dc' → 'Washington DC'。"""
    out = " ".join(w.capitalize() for w in slug.split("-"))
    return out.replace("Dc", "DC")


def breakdown(cities: dict[str, dict[str, str]]) -> tuple[str, str]:
    """返回 (fact 单元格用的区间/月份, 副标题用的点名句)。"""
    groups: dict[str, list[str]] = {}
    for name, info in cities.items():
        groups.setdefault(info["label"], []).append(name)
    labels = sorted(groups, key=lambda s: max(cities[n]["date"] for n in groups[s]))
    if len(groups) == 1:
        only = labels[0]
        sentence = only if len(cities) == 1 else f"{only} for all {len(cities)} cities"
        return only, sentence
    fact = f"{labels[0]} – {labels[-1]}"
    parts = []
    for lab in labels:
        names = [pretty(n) for n in sorted(groups[lab])]
        if len(names) <= 3:
            parts.append(f"{lab} for {', '.join(names)}")
        else:
            parts.append(f"{lab} for {len(names)} cities")
    return fact, "; ".join(parts)


def main() -> int:
    apply_ = "--apply" in sys.argv
    data = city_info()
    changed = 0
    for state_idx in sorted(ROOT.glob("*/index.html")):
        if len(state_idx.relative_to(ROOT).parts) != 2:
            continue
        state = state_idx.relative_to(ROOT).parts[0]
        cities = data.get(state)
        if not cities:
            print(f"  [SKIP] {state}：没有城市页")
            continue
        fact, sentence = breakdown(cities)
        newest = max(c["date"] for c in cities.values())
        raw = state_idx.read_text(encoding="utf-8")
        new = raw

        sub = re.search(r'(<p class="subtitle">)(.*?)(</p>)', new, re.S)
        if sub:
            inner, k = SUB_VERIFIED.subn(
                f" City figures verified per city page: {sentence}.", sub.group(2), count=1)
            if k:
                new = new[:sub.start(2)] + inner + new[sub.end(2):]
        else:
            print(f"  [WARN] {state}：没有 subtitle 段")

        row_pat = re.compile(
            r'<div><span class="fact-label">Last Verified</span>'
            r'<span class="fact-value"><time datetime="[^"]*">[^<]*</time></span></div>')
        row_new = (f'<div><span class="fact-label">City data verified</span>'
                   f'<span class="fact-value"><time datetime="{newest}">{fact}</time></span></div>')
        new, n = row_pat.subn(row_new, new, count=1)
        if n == 0:
            print(f"  [WARN] {state}：At a Glance 里没有 Last Verified 行")

        new = re.sub(r'"dateModified": "[^"]*"', '"dateModified": "2026-11-28"', new, count=1)

        if new != raw:
            changed += 1
            print(f"  {state:22s} {fact:26s} | {sentence}")
            if apply_:
                state_idx.write_text(new, encoding="utf-8", newline="\n")

    print(f"\n{'已改' if apply_ else '待改'} {changed} 个州页")
    return 0


if __name__ == "__main__":
    sys.exit(main())
