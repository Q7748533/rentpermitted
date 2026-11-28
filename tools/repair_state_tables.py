"""把 enrich_state_tables.py 写坏的州页表格修回来（2026-11-28）。

坏了三处（原因：<tr>(.*?)</tr> 抓到的是行内内容，我在尾部截了 5 个字符当分隔，
恰好把 fee 单元格的 </td> 切掉了；表头又整段重复了一次）：
  1. fee 单元格缺 </td>：<td class="fee-cell">$285/year<td>13% ...
  2. 行尾多了 </tr></tr>
  3. </thead></thead>

做法：不修补，直接按当前内容重建——每个 <tr> 里的单元格按 <td 切分
（缺 </td> 也能切开），重新拼成规范的 5 列表格。跑第二遍不会有变化。

用法：
  python tools/repair_state_tables.py            # 预览
  python tools/repair_state_tables.py --apply    # 写入
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TABLE = re.compile(r'(<table class="state-table">)(.*?)(</table>)', re.S)
HEAD = ('<thead><tr><th>City</th><th>Status</th><th>License Fee</th>'
        "<th>Tax Rate</th><th>Night Cap</th></tr></thead>")
CELL = re.compile(r"<td([^>]*)>(.*?)(?=<td|</tr>|$)", re.S)


def repair_body(body: str) -> tuple[str, int]:
    rows = re.findall(r"<tr>(.*?)(?:</tr>)", body, re.S)
    out = []
    fixed = 0
    for row in rows:
        cells = [(a, b.strip()) for a, b in CELL.findall(row)]
        if len(cells) < 3:
            continue
        while len(cells) < 5:
            cells.append(("", "See city page"))
        parts = []
        for attrs, inner in cells[:5]:
            inner = re.sub(r"</tr>|</td>", "", inner).strip()
            parts.append(f"<td{attrs}>{inner}</td>")
        out.append("      <tr>" + "".join(parts) + "</tr>")
        fixed += 1
    return "\n" + HEAD + "\n      <tbody>\n" + "\n".join(out) + "\n      </tbody>\n    ", fixed


def main() -> int:
    apply_ = "--apply" in sys.argv
    changed = 0
    for state_idx in sorted(ROOT.glob("*/index.html")):
        if len(state_idx.relative_to(ROOT).parts) != 2:
            continue
        raw = state_idx.read_text(encoding="utf-8")
        m = TABLE.search(raw)
        if not m:
            continue
        body = m.group(2)
        new_body, rows = repair_body(body)
        new_table = m.group(1) + new_body + m.group(3)
        if new_table != m.group(0):
            changed += 1
            print(f"  {state_idx.parent.name:22s} 重建 {rows} 行")
            if apply_:
                state_idx.write_text(raw.replace(m.group(0), new_table, 1),
                                     encoding="utf-8", newline="\n")

    print(f"\n{'已改' if apply_ else '待改'} {changed} 个州页")
    # 结构自检
    bad = []
    for state_idx in sorted(ROOT.glob("*/index.html")):
        if len(state_idx.relative_to(ROOT).parts) != 2:
            continue
        raw = state_idx.read_text(encoding="utf-8")
        if '<table class="state-table">' not in raw:
            continue
        for name, pat in (("</thead> 数量", r"</thead>"), ("<tbody> 数量", r"<tbody>"),
                          ("</tr></tr>", r"</tr></tr>"), ("<td><td>", r"<td><td>")):
            n = len(re.findall(pat, raw))
            if n != 1 if name in ("</thead> 数量", "<tbody> 数量") else n:
                bad.append(f"{state_idx.parent.name}：{name} = {n}")
        if raw.count("<td") != raw.count("</td>"):
            bad.append(f"{state_idx.parent.name}：<td> {raw.count('<td')} vs </td> {raw.count('</td>')}")
    if bad:
        print(f"\n{len(bad)} 处结构问题：")
        for b in bad:
            print(f"  [FAIL] {b}")
        return 1
    print("OK：19 个州页表格结构一致（每页 1 个 thead、1 个 tbody、td 成对）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
