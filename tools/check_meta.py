"""校验 data/meta.json 里的数字都能在对应页面上找到。

和 check_data.py 的第 2 项检查同一个思路：写进 title/description 的数字必须
是页面上已经主张的数字，不能是新造的数字。标题和描述是搜索结果里最先被看到的
地方，错一个数字比没数字更糟。

用法：
  python tools/check_meta.py
"""
from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
META = ROOT / "data" / "meta.json"

MONEY = re.compile(r"\$[\d,]+(?:\.\d+)?")
PERCENT = re.compile(r"\d+(?:\.\d+)?\s?%")
DAYS = re.compile(r"\b(\d{2,3})[- ](?:Day|Days|days)\b")


def page_path(key: str) -> Path:
    return ROOT / "index.html" if key == "" else ROOT / key / "index.html"


def body_text(path: Path) -> str:
    raw = path.read_text(encoding="utf-8")
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)
    txt = html.unescape(re.sub(r"<[^>]+>", " ", body))
    return re.sub(r"\s+", " ", txt)


def tokens(s: str) -> list[str]:
    """取出需要核对的数字：金额、百分比、N-Day。"""
    out = []
    out += [m.group(0).replace(",", "") for m in MONEY.finditer(s)]
    out += [re.sub(r"\s", "", m.group(0)) for m in PERCENT.finditer(s)]
    out += [m.group(1) for m in DAYS.finditer(s)]
    return out


def main() -> int:
    meta = json.loads(META.read_text(encoding="utf-8"))["pages"]
    missing: list[str] = []
    checked = 0
    for key, spec in meta.items():
        path = page_path(key)
        if not path.exists():
            missing.append(f"{key or '(首页)'}：文件不存在")
            continue
        text = body_text(path)
        flat = text.replace(",", "")
        for field in ("title", "description"):
            val = spec.get(field)
            if not val:
                continue
            for tok in tokens(val):
                checked += 1
                if tok not in flat:
                    missing.append(f"{key or '(首页)'} 的 {field}：页面找不到 {tok}")
    print(f"核了 {checked} 个数字，来自 {len(meta)} 页的标题与描述")
    if missing:
        print(f"\n{len(missing)} 处对不上：")
        for m in missing:
            print(f"  [FAIL] {m}")
        return 1
    print("OK：标题与描述里的每个金额/百分比/天数都能在页面上找到")
    return 0


if __name__ == "__main__":
    sys.exit(main())
