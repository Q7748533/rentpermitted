"""从每个城市页的 Official Resources 区块抽出官方来源，生成 data/sources.json。

来源：页面自己声明的官方链接（<h2 id="official-resources"> 下面的 <li><a>）。
输出按城市分组，供 check_data.py 做引文逐字核验。

用法：python tools/build_sources.py [--quiet]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "sources.json"


def official_links(raw: str) -> list[dict]:
    block = re.search(r'(?s)id="official-resources".*?</ul>', raw)
    if not block:
        return []
    out = []
    for m in re.finditer(r'<a href="(https?://[^"]+)"[^>]*>(.*?)</a>', block.group(0), re.S):
        url, title = m.group(1), re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", m.group(2))).strip()
        out.append({"url": url, "title": title})
    return out


def main() -> int:
    pages = sorted(p for p in ROOT.rglob("index.html") if p.parent != ROOT and p.parts[-2] not in ("tools",))
    cities = []
    for p in pages:
        rel = p.parent.relative_to(ROOT)
        if rel.as_posix().count("/") != 1:
            continue
        state, city = rel.parts
        raw = p.read_text(encoding="utf-8", errors="replace")
        links = official_links(raw)
        cities.append({"state": state, "city": city, "page": f"/{state}/{city}", "sources": links})

    total = sum(len(c["sources"]) for c in cities)
    OUT.write_text(json.dumps({"_purpose": "每个城市页声明的官方来源，供引文核验",
                               "generated_from": "各页 Official Resources 区块",
                               "cities": cities}, indent=1, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    if "--quiet" not in sys.argv:
        print(f"城市 {len(cities)} 个，官方链接 {total} 条 → {OUT.relative_to(ROOT)}")
        for c in cities:
            print(f"  {c['state']}/{c['city']:22s} {len(c['sources'])} 条")
        missing = [f"{c['state']}/{c['city']}" for c in cities if not c["sources"]]
        if missing:
            print("  无官方链接:", ", ".join(missing))
    return 0


if __name__ == "__main__":
    sys.exit(main())
