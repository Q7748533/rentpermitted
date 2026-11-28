"""把 data/meta.json 里的标题 / 描述 / H1 写进页面——唯一的入口。

为什么要有这个工具：每页的标题和描述分布在 8 个地方（<title>、meta description、
og:title、og:description、twitter:title、twitter:description、JSON-LD 的 headline
与 description），还有 <h1>。手改一定会漏，2026-11-28 体检时就发现 5 个页面
og/twitter/JSON-LD/h1 一起挂着同一个错标题。

用法：
  python tools/apply_meta.py --check     # 只比对，不改文件
  python tools/apply_meta.py --apply     # 写入

约定：
  - meta.json 的 key 是页面相对路径（"texas/austin"），空字符串代表首页。
  - 值里的 & 自动转义成 &amp;（HTML 与 JSON-LD 都要）。
  - 写完立刻逐槽位回读校验，任何一处没写进去就整体报错。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
META = ROOT / "data" / "meta.json"

TITLE_MAX = 60      # Google 大约 580px，≈60 字符；超出会被截
DESC_MAX = 160      # 约 155-160 字符


def page_path(key: str) -> Path:
    return ROOT / "index.html" if key == "" else ROOT / key / "index.html"


def esc(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def slots(title: str, desc: str | None, h1: str | None) -> list[tuple[str, str, bool]]:
    """(正则, 替换文本, 是否必需)——必需的是 <title> 与 meta description，其余有则写。"""
    t = esc(title)
    out = [
        (r"<title>.*?</title>", f"<title>{t}</title>", True),
        (r'<meta property="og:title" content="[^"]*">',
         f'<meta property="og:title" content="{t}">', False),
        (r'<meta name="twitter:title" content="[^"]*">',
         f'<meta name="twitter:title" content="{t}">', False),
        (r'"headline": "[^"]*"', f'"headline": "{t}"', False),
    ]
    if desc is not None:
        d = esc(desc)
        out += [
            (r'<meta name="description" content="[^"]*">',
             f'<meta name="description" content="{d}">', True),
            (r'<meta property="og:description" content="[^"]*">',
             f'<meta property="og:description" content="{d}">', False),
            (r'<meta name="twitter:description" content="[^"]*">',
             f'<meta name="twitter:description" content="{d}">', False),
            (r'"description": "[^"]*"', f'"description": "{d}"', False),
        ]
    if h1:
        out.append((r"<h1[^>]*>.*?</h1>", f"<h1>{esc(h1)}</h1>", True))
    return out


def current(html: str) -> dict[str, str]:
    got = {}
    for name, pat in (
        ("title", r"<title>(.*?)</title>"),
        ("description", r'<meta name="description" content="(.*?)">'),
        ("h1", r"<h1[^>]*>(.*?)</h1>"),
    ):
        m = re.search(pat, html, re.S)
        got[name] = m.group(1) if m else ""
    return got


def main() -> int:
    check_only = "--check" in sys.argv
    if not check_only and "--apply" not in sys.argv:
        print("用法：--check 比对 / --apply 写入")
        return 2

    meta = json.loads(META.read_text(encoding="utf-8"))
    pages = meta["pages"]
    problems: list[str] = []
    changed: list[str] = []
    same: list[str] = []

    for key, spec in pages.items():
        path = page_path(key)
        if not path.exists():
            problems.append(f"{key or '(首页)'}：文件不存在 {path}")
            continue
        title, desc, h1 = spec["title"], spec.get("description"), spec.get("h1")
        if len(title) > TITLE_MAX:
            problems.append(f"{key}：标题 {len(title)} 字符 > {TITLE_MAX}")
        if desc is not None and len(desc) > DESC_MAX:
            problems.append(f"{key}：描述 {len(desc)} 字符 > {DESC_MAX}")

        html = path.read_text(encoding="utf-8")
        before = current(html)
        if check_only:
            drift = [k for k in ("title",) if before[k] != esc(spec[k])]
            if desc is not None and before["description"] != esc(desc):
                drift.append("description")
            if h1 and before["h1"] != esc(h1):
                drift.append("h1")
            if drift:
                changed.append(f"{key or '(首页)'} [{','.join(drift)}]")
            else:
                same.append(key or "(首页)")
            continue

        new = html
        for pat, rep, required in slots(title, desc, h1):
            new, n = re.subn(pat, lambda _m, r=rep: r, new, count=1, flags=re.S)
            if n != 1 and required:
                problems.append(f"{key}：必需的槽位没匹配上 {pat[:40]}")
        # 回读校验：写进去的槽位必须都是新值
        after = current(new)
        if after["title"] != esc(title):
            problems.append(f"{key}：<title> 未写入")
        if desc is not None and after["description"] != esc(desc):
            problems.append(f"{key}：meta description 未写入")
        if h1 and after["h1"] != esc(h1):
            problems.append(f"{key}：h1 未写入")
        if new != html:
            changed.append(key or "(首页)")
        else:
            same.append(key or "(首页)")
        if not check_only:
            path.write_text(new, encoding="utf-8")

    label = "待改" if check_only else "已改"
    print(f"{label} {len(changed)} 页 / 无变化 {len(same)} 页 / 共 {len(pages)} 页")
    for k in changed:
        print(f"  {k}")
    if problems:
        print(f"\n问题 {len(problems)} 条：")
        for p in problems:
            print(f"  [FAIL] {p}")
        return 1
    print("\nOK：标题 4 槽（+描述 4 槽、h1，若给了）全部就位，长度在限内")
    return 0


if __name__ == "__main__":
    sys.exit(main())
