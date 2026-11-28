"""州级法规台账：data/state_law.json 的逐条核对。

和 check_data.py 同一套口径（引文逐字命中、缓存、403 退 Wayback），对象换成州级条目。

条目结构：
  {"state":"arizona","topic":"preemption","status":"preempted",
   "statute":"A.R.S. § 9-500.39","value":"...","excerpt":"...",
   "source_url":"https://...","read_on":"2026-11-28","note":"..."}

两类条目：
  - **有引文的**（excerpt + source_url）：必须能在 source_url 正文里逐字找到 excerpt。
  - **否定性结论**（status = none_found 且没有 excerpt）：无法用引文证明「不存在」，
    所以不参与引文核对，但必须写 note 说明查了哪里、以及限制。这类条目会单独列出来，
    让人一眼看到哪些结论只是「没找到」而不是「证明没有」。

用法：
  python tools/check_state_law.py            # 只用缓存
  python tools/check_state_law.py --fetch    # 抓官方页（403 自动退 Wayback），缓存到 data/cache/
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import check_data as cd  # noqa: E402

LEDGER = ROOT / "data" / "state_law.json"
STATES = [
    "arizona", "california", "colorado", "district-of-columbia", "florida",
    "georgia", "hawaii", "illinois", "louisiana", "massachusetts", "nevada",
    "new-york", "north-carolina", "oregon", "pennsylvania", "south-carolina",
    "tennessee", "texas", "washington",
]
TOPICS = ("preemption", "lodging_tax")


def main() -> int:
    do_fetch = "--fetch" in sys.argv
    proxy = "http://127.0.0.1:10808"
    if "--proxy" in sys.argv:
        proxy = sys.argv[sys.argv.index("--proxy") + 1]
    cd.PROXY = proxy

    entries = json.loads(LEDGER.read_text(encoding="utf-8"))["entries"]
    quoted = [e for e in entries if e.get("excerpt") and e.get("source_url")]
    negative = [e for e in entries if e not in quoted]

    print(f"台账 {len(entries)} 条：有引文 {len(quoted)} / 否定性结论 {len(negative)}")

    fails: list[str] = []
    skipped: list[str] = []
    ok = 0
    for e in quoted:
        label = f"{e['state']}.{e['topic']}"
        src = cd.get_source_text(e["source_url"], do_fetch)
        if src is None:
            skipped.append(label)
            continue
        if cd.norm_quote(e["excerpt"]) not in cd.norm_quote(src):
            fails.append(f"{label} 引文不在来源页：{e['excerpt'][:70]}…")
        else:
            ok += 1

    print(f"\n== 引文逐字命中：{ok} 命中 / {len(fails)} 对不上 / {len(skipped)} 未抓")
    for f in fails:
        print(f"   [FAIL] {f}")
    for s in skipped:
        print(f"   [SKIP] {s}（没缓存，加 --fetch）")

    if negative:
        print(f"\n== 否定性结论（无法用引文证明「不存在」，只能说明查了哪里）：{len(negative)} 条")
        for e in negative:
            print(f"   {e['state']}.{e['topic']}: {e.get('status')} — "
                  f"{(e.get('note') or '')[:110]}")

    have = {(e["state"], e["topic"]) for e in entries}
    missing = [(s, t) for s in STATES for t in TOPICS if (s, t) not in have]
    total = len(STATES) * len(TOPICS)
    print(f"\n== 覆盖率：{total - len(missing)}/{total}"
          f" = {(total - len(missing)) * 100 // total}%（19 州 × preemption / lodging_tax）")
    for s, t in missing:
        print(f"   缺 {s}.{t}")

    bad = bool(fails)
    print("\n" + ("FAIL" if bad else "OK") + "：州级台账可核对"
          + ("（部分来源未抓，用 --fetch）" if skipped and not do_fetch else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
