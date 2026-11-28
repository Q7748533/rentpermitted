"""把州页表格里过期的数字对齐到城市页（2026-11-28）。

背景：11-27 改城市页时（Austin $836.30→$736.60、Denver $100/2年→$150/1年、
SF $450→$925 等），州页的汇总表没跟着改，于是同一站在两个页面上说了两个数：
  Colorado 州页「$100 every 2 years」vs Denver 页「$150 year one」
  California 州页「$450/2 years」      vs SF 页「$925 + $450/2年」
  Texas 州页「$248–$836」（$836 就是 Austin 的旧价）vs 四城现价 $275–$736.60
  DC 州页「$99」                      vs DC 页「$104.50」
另外 Hawaii 与 North Carolina 的 fee 单元格被截断在半句上（「…L5 so」「…Miscel」）。

原则：以城市页为准（城市页有 At-a-Glance 表与来源），州页跟着改。
DC 的 $104.50 两侧都还没有官方原文，标在报告里，不当成已核实。

用法：
  python tools/fix_state_numbers.py            # 只报告
  python tools/fix_state_numbers.py --apply    # 写入
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# (说明, 文件, 原字符串, 新字符串, 期望命中数)
RULES: list[tuple[str, str, str, str, int]] = [
    ("CO 汇总表许可费", "colorado", '<span class="fact-value">$100</span>',
     '<span class="fact-value">$150</span>', 1),
    ("CO By the Numbers 区间", "colorado", "<strong>$100–$100</strong>",
     "<strong>$150–$150</strong>", 1),
    ("CO 正文旧费用句", "colorado", "A $100 biennial license fee.",
     "A $150 license fee the first year, renewed annually.", 1),
    ("CO 城市表格单元格", "colorado", "$100 every 2 years",
     "$150 first year, renew yearly", 1),

    ("DC 汇总表许可费", "district-of-columbia", '<span class="fact-value">$99</span>',
     '<span class="fact-value">$104.50</span>', 1),
    ("DC By the Numbers 区间", "district-of-columbia", "<strong>$99–$99</strong>",
     "<strong>$104.50–$104.50</strong>", 1),
    ("DC 正文旧费用句", "district-of-columbia", "The biennial license fee is $99.",
     "The biennial license fee is $104.50.", 1),
    ("DC 城市表格单元格", "district-of-columbia", "$99.00 every 2 years",
     "$104.50 every 2 years", 1),

    ("CA SF 单元格", "california", ">$450/2 years<",
     ">$925 certificate + $450 registration<", 1),

    ("TX 汇总表区间", "texas", '<span class="fact-value">$248–$836</span>',
     '<span class="fact-value">$275–$736.60</span>', 1),
    ("TX By the Numbers 区间", "texas", "<strong>$248–$836</strong>",
     "<strong>$275–$736.60</strong>", 1),
    ("TX Dallas 单元格", "texas", ">$248/year<", ">$285/year<", 1),

    ("NC 截断的 fee 单元格", "north-carolina", "Development Services: Miscel<",
     "Development Services: Miscellaneous)<", 1),

    ("HI 截断的 fee 单元格", "hawaii", " (per multiple consistent L5 so<", "<", 1),

    ("Honolulu 句子里残留的内部用语", "hawaii/honolulu",
     "NUC registration fee sources consistently report (consistently $1,000/$500).",
     "NUC registration fee: sources consistently report $1,000 initial / $500 annual renewal.", 4),
    ("Honolulu 替换后多出的括号", "hawaii/honolulu", "annual renewal.).", "annual renewal.", 1),
]


def main() -> int:
    apply_ = "--apply" in sys.argv
    hits: dict[str, int] = {}
    changed: list[str] = []

    cache: dict[str, str] = {}
    for name, rel, old, new, want in RULES:
        p = ROOT / rel / "index.html"
        if not p.exists():
            print(f"  [FAIL] {name}：文件不存在 {p}")
            return 1
        text = cache.get(rel) or p.read_text(encoding="utf-8")
        n = text.count(old)
        hits[name] = n
        if n:
            cache[rel] = text.replace(old, new)
        else:
            cache[rel] = text

    for rel, text in cache.items():
        p = ROOT / rel / "index.html"
        if text != p.read_text(encoding="utf-8"):
            changed.append(rel)
            if apply_:
                p.write_text(text, encoding="utf-8")

    total = sum(hits.values())
    print(f"{'已改' if apply_ else '待改'} {len(changed)} 个文件；替换 {total} 处")
    for name, n in hits.items():
        print(f"  {n:>3}  {name}")
    if total == 0:
        print("已全部对齐（0 命中），无需再跑")
        return 0
    short = [k for k, (_, _, _, _, want) in zip(hits, RULES) if hits[k] < want]
    if short:
        print(f"\n{len(short)} 条命中不足：{', '.join(short)}")
        return 1
    print("\nOK：州页数字已对齐到城市页")
    return 0


if __name__ == "__main__":
    sys.exit(main())
