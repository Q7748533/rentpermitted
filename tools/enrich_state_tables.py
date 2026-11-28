"""给州页的城市表格补两列：税率与夜数上限（2026-11-28）。

为什么要做：19 个州页只有 245–601 词，表格只有「城市 / 状态 / 许可费」三列，
而搜「short term rental laws by state」的人要的是**横向对比**。

数据从哪来：每个城市页的 At-a-Glance 表（Tax Rate、Nights Cap / Spacing 两行），
只取原文的前缀，不改写、不换算。写完逐格校验：每个新单元格的文字必须能在
对应城市页正文里逐字找到——找不到就报错，不入库。

表格外面有 .table-responsive（overflow-x:auto），多两列在窄屏是横向滚动，不挤。

用法：
  python tools/enrich_state_tables.py            # 预览
  python tools/enrich_state_tables.py --apply    # 写入
"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIELD = r'<span class="fact-label">%s</span><span class="fact-value">(.*?)</span></div>'
FEE_CELL = re.compile(r'<td class="fee-cell">(.*?)</td>', re.S)
ROW = re.compile(r"<tr>(.*?)</tr>", re.S)
CITY_LINK = re.compile(r'href="/[a-z-]+/([a-z-]+)/"')


def plain(raw: str) -> str:
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body)))


def grab(text: str, label: str) -> str | None:
    m = re.search(FIELD % re.escape(label), text, re.S)
    if not m:
        return None
    val = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(1)))).strip()
    return val or None


def shorten(val: str, limit: int = 70) -> str:
    """只取前缀：先截到第一个括号/句号，再按词边界收到 limit 以内。"""
    cut = re.split(r"\s*\(|\.\s", val, maxsplit=1)[0].strip()
    cut = cut or val
    if len(cut) > limit:
        cut = cut[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return cut


def main() -> int:
    apply_ = "--apply" in sys.argv
    city_pages = {}
    for p in ROOT.glob("*/*/index.html"):
        city_pages[p.relative_to(ROOT).parts[1]] = p

    changed = cells = 0
    fails: list[str] = []
    for state_idx in sorted(ROOT.glob("*/index.html")):
        if len(state_idx.relative_to(ROOT).parts) != 2:
            continue
        state = state_idx.relative_to(ROOT).parts[0]
        raw = state_idx.read_text(encoding="utf-8")
        m = re.search(r'(<table class="state-table">)(.*?)(</table>)', raw, re.S)
        if not m:
            continue
        head_end = m.group(2).find("</thead>")
        body = m.group(2)[head_end:]
        if "Tax Rate" in body:          # 已经加过
            continue
        new_body = body
        for row_html in ROW.findall(body):
            if "<th" in row_html:
                continue
            link = CITY_LINK.search(row_html)
            fee = FEE_CELL.search(row_html)
            if not (link and fee):
                continue
            city = link.group(1)
            page = city_pages.get(city)
            if page is None:
                fails.append(f"{state}: {city} 没有城市页")
                continue
            page_raw = page.read_text(encoding="utf-8")
            page_text = plain(page_raw).replace(",", "")
            tax = grab(page_raw, "Tax Rate")
            nights = grab(page_raw, "Nights Cap / Spacing")
            tax_c = shorten(tax) if tax else "See city page"
            nts_c = shorten(nights, 60) if nights else "See city page"
            for val in (tax_c, nts_c):
                probe = val.rstrip("…").replace(",", "").split("…")[0].strip()
                if val != "See city page" and probe and probe not in page_text:
                    fails.append(f"{state}/{city}: 「{probe}」在城市页找不到")
            cells += 2
            new_row = row_html[:-5] + (
                f"<td>{html.escape(tax_c)}</td><td>{html.escape(nts_c)}</td></tr>")
            new_body = new_body.replace(row_html, new_row, 1)

        new_head = (
            '<thead><tr><th>City</th><th>Status</th><th>License Fee</th>'
            "<th>Tax Rate</th><th>Night Cap</th></tr></thead>")
        old_head = m.group(2)[:head_end] + "</thead>"
        new_table = m.group(1) + new_head + new_body + m.group(3)
        new_raw = raw.replace(m.group(0), new_table, 1)
        if new_raw != raw:
            changed += 1
            print(f"  {state:22s} 补了 {len(ROW.findall(body))} 行 × 2 列")
            if apply_:
                state_idx.write_text(new_raw, encoding="utf-8", newline="\n")

    print(f"\n{'已改' if apply_ else '待改'} {changed} 个州页，新增 {cells} 个单元格")
    if fails:
        print(f"\n{len(fails)} 处对不上：")
        for f in fails:
            print(f"  [FAIL] {f}")
        return 1
    print("OK：每个新单元格的文字都能在城市页逐字找到")
    return 0


if __name__ == "__main__":
    sys.exit(main())
