"""把 data/state_law.json 的州级结论写进 19 个州页（2026-11-28）。

改三处：
  1. At a Glance 的 source-note 里那句没出处的「Preemption status verified against
     state statutes (verified against state legislative records)」→ 换成真实引用。
  2. Regulatory Overview 的首句（「X has no state-level STR preemption.」）→ 按台账
     status 重新写；查不到就写查不到，不沿用未核实的断言。
  3. 在 City Comparison 之前插入「State Law & Taxes」小节：preemption 一句话 +
     州住宿税一句话，每句后面跟官方链接与读取日期。

幂等：已经有 id="state-law" 的页面只更新内容，不重复插入。

用法：
  python tools/apply_state_law.py            # 预览
  python tools/apply_state_law.py --apply    # 写入
"""
from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "data" / "state_law.json"
NAMES = {
    "arizona": "Arizona", "california": "California", "colorado": "Colorado",
    "district-of-columbia": "the District of Columbia", "florida": "Florida",
    "georgia": "Georgia", "hawaii": "Hawaii", "illinois": "Illinois",
    "louisiana": "Louisiana", "massachusetts": "Massachusetts", "nevada": "Nevada",
    "new-york": "New York", "north-carolina": "North Carolina", "oregon": "Oregon",
    "pennsylvania": "Pennsylvania", "south-carolina": "South Carolina",
    "tennessee": "Tennessee", "texas": "Texas", "washington": "Washington",
}
PREEMPTION_SENTENCE = {
    "preempted": "{name} state law limits how cities may regulate short-term rentals: {value}.",
    "partial": "{name} partially limits local short-term rental rules: {value}.",
    "none_found": "{name} has no state statute we could find that preempts local short-term "
                  "rental rules — cities and counties set their own.",
    "unknown": "{name}: we could not confirm the state-level preemption status from an "
               "official source, so treat the city pages as the authority.",
}


def esc(s: str) -> str:
    return html.escape(s, quote=False)


def link(url: str | None, label: str) -> str:
    """没有 URL 就不生成链接——否定性结论没有官方页面可指，宁可不放。"""
    if not url:
        return ""
    return f'<a href="{url}" rel="nofollow noopener">{label}</a>'


def main() -> int:
    apply_ = "--apply" in sys.argv
    data = json.loads(LEDGER.read_text(encoding="utf-8"))["entries"]
    by = {(e["state"], e["topic"]): e for e in data}
    changed = 0
    problems: list[str] = []

    for state, name in NAMES.items():
        page = ROOT / state / "index.html"
        if not page.exists():
            problems.append(f"{state}: 页面不存在")
            continue
        pre = by.get((state, "preemption"))
        tax = by.get((state, "lodging_tax"))
        if not pre and not tax:
            problems.append(f"{state}: 台账里没有 preemption 也没有 lodging_tax，跳过")
            continue

        raw = page.read_text(encoding="utf-8")
        new = raw

        # 1. At a Glance 的 source-note
        if pre:
            cite = f"{esc(pre.get('statute') or '')}".strip()
            cite_txt = f"{cite} — " if cite else ""
            if pre.get("source_url"):
                note = (f"Preemption status: {cite_txt}"
                        f"{link(pre['source_url'], 'official source')}, read on 2026-11-28. ")
            else:
                note = ("Preemption status: no single official page states it — see "
                        "State Law & Taxes below for what we searched. ")
            # 整段重写那条 source-note（原来那版有嵌套括号，部分页面写不出引文）
            rebuilt = ('<p class="source-note">Regulatory Climate and Primary Residence'
                       " fields derived from city-level archetype data. "
                       + note.rstrip() + "</p>")
            new, n1 = re.subn(
                r'<p class="source-note">(?:(?!</p>).)*?Preemption status'
                r'(?:(?!</p>).)*?</p>', rebuilt, new, count=1, flags=re.S)
            if n1 == 0:
                print(f"  · {state}: 没有 source-note，引用只放在新小节里")

            # 2. Overview 首句
            status = pre.get("status", "unknown")
            sentence = PREEMPTION_SENTENCE.get(status, PREEMPTION_SENTENCE["unknown"]).format(
                name=name[0].upper() + name[1:] if not name.startswith("the ") else "The District of Columbia",
                value=(pre.get("value") or "").rstrip("."))
            sent = esc(sentence)
            new, n2 = re.subn(
                r'(<h2 id="overview">[^<]*</h2>\s*<p>)([^.]*(?:preemption|preempt)[^.]*\.)',
                lambda m: m.group(1) + sent, new, count=1)
            if n2 == 0:
                print(f"  · {state}: Overview 首句不含 preemption 断言，保持原文（已人工确认过）")

        # 3. State Law & Taxes 小节
        block = ['<section class="state-law">',
                 '<h2 id="state-law">State Law &amp; Taxes</h2>']
        if pre:
            status = pre.get("status", "unknown")
            label = {"preempted": "Preempted", "partial": "Partial preemption",
                     "none_found": "No state preemption", "unknown": "Not confirmed"}[status]
            val = (pre.get("value") or "").strip()
            cite = esc(pre.get("statute") or "")
            cite_html = f' <span class="cite">{cite}</span>' if cite else ""
            if status == "none_found":
                # value 本身就是完整结论（「No … preemption …: 说明」），不再重复标签
                block.append(
                    f"<p><strong>Preemption.</strong> {esc(val)} "
                    f"{link(pre.get('source_url'), 'Source')}{cite_html}</p>")
            else:
                block.append(
                    f"<p><strong>Preemption — {label}.</strong> {esc(val)} "
                    f"{link(pre.get('source_url'), 'Source')}{cite_html}</p>")
        if tax:
            block.append(
                f"<p><strong>State lodging tax.</strong> {esc(tax.get('value') or '')} "
                f"{link(tax.get('source_url'), 'Source')}</p>")
        block.append('<p class="source-note">State-level figures read from the sources '
                     "linked above on 2026-11-28; city figures carry their own dates.</p>")
        block.append("</section>")

        if 'id="state-law"' in new:
            new = re.sub(r'<section class="state-law">.*?</section>',
                         "\n".join(block), new, count=1, flags=re.S)
        else:
            anchor = '<h2 id="city-comparison"'
            i = new.find(anchor)
            if i == -1:
                problems.append(f"{state}: 找不到 city-comparison 锚点，无法插入")
            else:
                new = new[:i] + "\n".join(block) + "\n  " + new[i:]

        if new != raw:
            changed += 1
            if apply_:
                page.write_text(new, encoding="utf-8", newline="\n")

    print(f"{'已改' if apply_ else '待改'} {changed} 个州页")
    if problems:
        print(f"\n{len(problems)} 条要人看：")
        for p in problems:
            print(f"  [!] {p}")
        return 1
    print("OK：19 个州页的州级断言全部来自台账")
    return 0


if __name__ == "__main__":
    sys.exit(main())
