"""修三类会露出内部痕迹的文案（2026-11-28 体检）。

1. 「in this batch」——生成器的批次用语，共 40 处，读者不知道「batch」是什么。
   改成「among the cities we cover」这类面向读者的说法。
2.「L5 sources」——内部置信度分级（L5＝多个来源一致），不该出现在页面上。
   改成「multiple sources agree」，并保留「去官网确认」的提示。
3. 过期的旧数字与不一致的城市数：Denver 正文还写着「$100 for 2 years」，
   而官方是 $150 第一年、一年一续；Texas 州页正文写「3 Texas cities」而表里是 4；
   about 页还写着 26 城 18 州，实际 28 城 19 州。

每条规则都写明期望命中数：命中 0 次就报错，避免「以为改了其实没匹配上」。

用法：
  python tools/fix_copy.py            # 只报告
  python tools/fix_copy.py --apply    # 写入
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# (说明, 正则, 替换, 期望命中数下限)
RULES: list[tuple[str, str, str, int]] = [
    ("批次用语：in this 25-city batch", r"in this 25-city batch", "among the 28 cities we cover", 1),
    ("批次用语：in this batch", r"in this batch", "among the cities we cover", 28),
    ("批次用语：in batch（句末）", r"in batch(?=[.“\"<])", "among the cities we cover", 2),
    ("内部分级：per multiple consistent L5 sources",
     r"per multiple consistent L5 sources", "multiple sources agree", 2),
    ("内部分级：per L5 sources", r"per L5 sources", "sources consistently report", 3),
    ("Denver 旧许可费", r"\$100 for 2 years", "$150 for the first year", 1),
    ("Texas 州页城市数", r"across 3 Texas cities", "across 4 Texas cities", 1),
    ("about 页城市/州数：in 18 states", r"26 US cities in 18 states", "28 US cities in 19 states", 1),
    ("about 页城市/州数：across 18 states",
     r"26 US cities</strong> across 18 states", "28 US cities</strong> across 19 states", 1),
    ("about 页城市数：For each of our", r"For each of our 26 cities", "For each of our 28 cities", 1),
]


def pages() -> list[Path]:
    out = [ROOT / "index.html"]
    out += sorted(ROOT.glob("*/*/index.html"))
    out += sorted(p for p in ROOT.glob("*/index.html")
                  if len(p.relative_to(ROOT).parts) == 2)
    return [p for p in out if p.exists()]


def main() -> int:
    apply_ = "--apply" in sys.argv
    texts = {p: p.read_text(encoding="utf-8") for p in pages()}
    hits: dict[str, int] = {}

    for name, pat, repl, want in RULES:
        rx = re.compile(pat)
        n = 0
        for p, t in texts.items():
            new, k = rx.subn(repl, t)
            if k:
                texts[p] = new
                n += k
        hits[name] = n

    changed = 0
    for p, t in texts.items():
        if t != p.read_text(encoding="utf-8"):
            changed += 1
            if apply_:
                p.write_text(t, encoding="utf-8")

    print(f"{'已改' if apply_ else '待改'} {changed} 页")
    for name, n in hits.items():
        print(f"  {n:>4}  {name}")
    total = sum(hits.values())
    if total == 0:
        print("已全部修过（0 命中），无需再跑")
        return 0
    short = [k for k, (_, _, _, want) in zip(hits, RULES) if hits[k] < want]
    if short:
        print(f"\n{len(short)} 条规则命中不足（可能是部分页面已改、页面结构变了）："
              f"{', '.join(short)}")
        return 1
    print("\nOK：每条规则命中数都达到预期")
    return 0


if __name__ == "__main__":
    sys.exit(main())
