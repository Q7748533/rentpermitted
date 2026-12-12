"""比对「州页城市表格」与「城市页 At-a-Glance」的许可费是否一致。

为什么要有：11-27 改城市页之后，州页表格没跟着改，于是同一站在两个页面上说了两个价——
Texas 州页的 Austin 行一直挂着 $836.30/$385.30，而 Austin 页早就是 $736.60/$369.60。
这类漂移靠人眼看不过来（19 个州页、28 行），必须每次改完城市页就跑一遍。

判据：州页 fee-cell 里出现的每个金额，都必须能在对应城市页正文里找到。

用法：
  python tools/check_state_tables.py
"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MONEY = re.compile(r"\$[\d,]+(?:\.\d+)?")


def text_of(raw: str) -> str:
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body)))


def main() -> int:
    city_pages = {}
    for p in ROOT.glob("*/*/index.html"):
        parts = p.relative_to(ROOT).parts
        city_pages[parts[1]] = p

    fails: list[str] = []
    rows_checked = 0
    for state_idx in sorted(ROOT.glob("*/index.html")):
        if len(state_idx.relative_to(ROOT).parts) != 2:
            continue
        state = state_idx.relative_to(ROOT).parts[0]
        raw = state_idx.read_text(encoding="utf-8")
        table = re.search(r'<table class="state-table">(.*?)</table>', raw, re.S)
        if not table:
            continue
        for row in re.findall(r"<tr>(.*?)</tr>", table.group(1), re.S):
            city_link = re.search(r'href="/[a-z-]+/([a-z-]+)/?"', row)
            fee_cell = re.search(r'<td class="fee-cell">(.*?)</td>', row, re.S)
            if not (city_link and fee_cell):
                continue
            city = city_link.group(1)
            page = city_pages.get(city)
            if page is None:
                fails.append(f"{state}: 表格里的 {city} 没有对应城市页")
                continue
            rows_checked += 1
            city_text = text_of(page.read_text(encoding="utf-8")).replace(",", "")
            for tok in MONEY.findall(html.unescape(fee_cell.group(1))):
                if tok.replace(",", "") not in city_text:
                    fails.append(f"{state} 的 {city} 行写 {tok}，但 {city} 页找不到这个数")

    print(f"核了 {rows_checked} 行州页城市表格")
    if fails:
        print(f"\n{len(fails)} 处不一致：")
        for f in fails:
            print(f"  [FAIL] {f}")
        return 1
    print("OK：州页表格里的每个金额都能在城市页找到")
    return 0


if __name__ == "__main__":
    sys.exit(main())
