"""修全站正文的两种排版残留（2026-11-28 体检发现）。

1. 「 : 」——半角冒号两侧带空格，共 330 处、41 页。生成时把破折号写成了冒号，
   读起来像排版错误：「make our money through affiliate partnerships : clearly
   disclosed」。全部替换成「 — 」。
   为什么安全：真正的英文冒号是紧贴前面单词的（`Rules: Scottsdale cannot ban`），
   带前置空格的「 : 」在 41 页里逐条抽检过，全是破折号的位置。
2. 「..」——句号重复，共 11 处：「…before acting..」→「…before acting.」

用法：
  python tools/fix_prose.py            # 只报告
  python tools/fix_prose.py --apply    # 写入
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPACED_COLON = re.compile(r" : ")
# 只匹配「恰好两个」句点：三点省略号（placeholder 里的 "..."）和路径 "../" 都不动
DOUBLE_PERIOD = re.compile(r"(?<!\.)\.\.(?!\.)(?![./])")


def pages() -> list[Path]:
    out = [ROOT / "index.html"]
    out += sorted(ROOT.glob("*/*/index.html"))
    out += sorted(p for p in ROOT.glob("*/index.html")
                  if len(p.relative_to(ROOT).parts) == 2)
    return [p for p in out if p.exists()]


def counts(text: str) -> tuple[int, int]:
    return len(SPACED_COLON.findall(text)), len(DOUBLE_PERIOD.findall(text))


def fix(text: str) -> str:
    text = SPACED_COLON.sub(" \u2014 ", text)
    return DOUBLE_PERIOD.sub(".", text)


def jsonld_ok(text: str) -> bool:
    blocks = re.findall(
        r'<script type="application/ld\+json">(.*?)</script>', text, re.S)
    for b in blocks:
        try:
            json.loads(b)
        except json.JSONDecodeError:
            return False
    return True


def main() -> int:
    apply_ = "--apply" in sys.argv
    total_c = total_p = 0
    touched = []
    broken = []
    for p in pages():
        before = p.read_text(encoding="utf-8")
        c, d = counts(before)
        if not c and not d:
            continue
        after = fix(before)
        c2, d2 = counts(after)
        rel = str(p.relative_to(ROOT)).replace("\\", "/")
        if c2 or d2:                      # 规则没覆盖干净，别悄悄放过
            broken.append(f"{rel}：替换后还剩 {c2} 个「 : 」/ {d2} 个「..」")
        if not jsonld_ok(after):
            broken.append(f"{rel}：替换后 JSON-LD 解析失败")
        total_c += c
        total_p += d
        touched.append((rel, c, d))
        if apply_:
            p.write_text(after, encoding="utf-8")

    print(f"{'已改' if apply_ else '待改'} {len(touched)} 页；"
          f"「 : 」{total_c} 处、「..」{total_p} 处")
    for rel, c, d in touched:
        print(f"  {rel:44s} : {c:>3}   .. {d:>3}")
    if broken:
        print(f"\n{len(broken)} 条问题：")
        for b in broken:
            print(f"  [FAIL] {b}")
        return 1
    print("\nOK：替换后没有残留，JSON-LD 全部仍可解析")
    return 0


if __name__ == "__main__":
    sys.exit(main())
