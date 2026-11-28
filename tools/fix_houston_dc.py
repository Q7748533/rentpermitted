"""Houston 与 DC 的许可费纠错（2026-11-28，两处都有官方页面）。

Houston：页面上写「$90/year」共 9 处，官方是 $275 + $33.10 管理费。
  出处（2025-04-17 市议会新闻稿）：https://www.houstontx.gov/ara/20250417.html
    原文「The annual registration fee is $275 per rental property.」
  市议会 coversheet 补充「in addition to the City's administrative fee」（$33.10）。
  所以第一年 $308.10，之后每年 $275。$90 是 2025 年该条例通过之前的旧口径。

DC：页面上写「$104.50/2 years」共 11 处，官方是 $99。
  出处（DLCP 费用表）：https://dlcp.dc.gov/es/node/1840816
    原文「Short-Term Rental STR License: $99 Vacation Rental License: $99
          Both licenses run for a two-year term.」
  $104.50 是更早的构成（$70 处理费 + $25 背书费 + 10% 技术费），DLCP 现行费用表不再这样列。

日期口径：只重新核了许可费，不是整页复核，所以写「许可费 11 月复核，其余仍是 5 月」，
不整页跳成 November——那是把没做的事说成做了。

用法：
  python tools/fix_houston_dc.py            # 只报告
  python tools/fix_houston_dc.py --apply    # 写入
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOU = "texas/houston"
DC = "district-of-columbia/washington-dc"

RULES: list[tuple[str, str, str, str, int]] = [
    # Houston
    ("HOU FAQ 里的旧价", HOU,
     "$90/year registration with zero regulatory barriers",
     "$275/year registration plus a $33.10 admin fee, with zero regulatory barriers", 3),
    ("HOU 申请步骤", HOU,
     "Register STR with City of Houston ($90/year)",
     "Register STR with City of Houston ($275/year + $33.10 admin fee)", 2),
    ("HOU 概览卡片", HOU,
     "STR registration ($90/year)",
     "STR registration ($275/year + $33.10 admin fee)", 1),
    ("HOU 正文「最便宜」的说法", HOU,
     "Houston has the cheapest STR registration among the cities we cover at $90/year, "
     "with no primary residence requirement, no density caps, and no night limits.",
     "Houston charges $275/year plus a $33.10 admin fee — still low for a major city, "
     "with no primary residence requirement, no density caps, and no night limits.", 1),
    ("HOU 评分表备注", HOU, "$90/year is as cheap as it gets.",
     "$275/year plus $33.10 is still low for a major city.", 1),
    ("HOU 投资人场景", HOU, "$90 and you&#x27;re done.", "$308.10 and you&#x27;re done.", 1),
    ("HOU 全国最便宜的说法", HOU, "Cheapest compliance cost in the country.",
     "Among the lowest compliance costs of the major cities we cover.", 1),

    # DC
    ("DC 旧价全部改成 $99", DC, "$104.50", "$99", 11),

    # 两页的日期口径
    ("HOU Last Verified", HOU, '<time datetime="2026-05-15">May 2026</time>',
     '<time datetime="2026-11-28">November 2026</time>', 1),
    ("HOU 副标题日期", HOU, "zoning rules: updated May 2026.",
     "zoning rules: license fee re-checked November 2026, other figures May 2026.", 1),
    ("HOU 页脚核对说明", HOU, '<p class="meta">Data verified May 2026.',
     '<p class="meta">License fee verified November 2026 against houstontx.gov; '
     "other figures May 2026.", 1),
    ("DC Last Verified", DC, '<time datetime="2026-05-15">May 2026</time>',
     '<time datetime="2026-11-28">November 2026</time>', 1),
    ("DC 副标题日期", DC, "zoning rules: updated May 2026.",
     "zoning rules: license fee re-checked November 2026, other figures May 2026.", 1),
    ("DC 页脚核对说明", DC, '<p class="meta">Data verified May 2026.',
     '<p class="meta">License fee verified November 2026 against dlcp.dc.gov; '
     "other figures May 2026.", 1),
]


def main() -> int:
    apply_ = "--apply" in sys.argv
    texts = {rel: (ROOT / rel / "index.html").read_text(encoding="utf-8")
             for rel in (HOU, DC)}
    hits: dict[str, int] = {}
    for name, rel, old, new, want in RULES:
        n = texts[rel].count(old)
        hits[name] = n
        if n:
            texts[rel] = texts[rel].replace(old, new)

    changed = []
    for rel, t in texts.items():
        p = ROOT / rel / "index.html"
        if t != p.read_text(encoding="utf-8"):
            changed.append(rel)
            if apply_:
                p.write_text(t, encoding="utf-8")

    print(f"{'已改' if apply_ else '待改'} {len(changed)} 页；替换 {sum(hits.values())} 处")
    for name, n in hits.items():
        print(f"  {n:>3}  {name}")
    # 残留检查
    for rel, t in texts.items():
        left90 = t.count("$90/")
        left104 = t.count("$104.50")
        if left90 or left104:
            print(f"  [FAIL] {rel} 仍有 $90/ × {left90}、$104.50 × {left104}")
            return 1
    short = [k for k, (_, _, _, _, want) in zip(hits, RULES) if hits[k] < want]
    if sum(hits.values()) == 0:
        print("已全部修过（0 命中），无需再跑")
        return 0
    if short:
        print(f"\n{len(short)} 条命中不足：{', '.join(short)}")
        return 1
    print("\nOK：两页都没有 $90/ 与 $104.50 残留")
    return 0


if __name__ == "__main__":
    sys.exit(main())
