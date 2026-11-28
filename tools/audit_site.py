"""全站体检：结构、标签、文案残留、内部链接、sitemap。

为什么要有这个工具：2026-11-28 改完标题和正文后需要一次性确认「没有改坏」。
之前这些检查都是临时脚本，跑完就没了；现在固定下来，每次改完页面跑一遍。

检查项：
  1. 页面数、每页 1 个 <title> / 1 个 meta description / 1 个 <h1>
  2. 标题与描述长度、是否重复
  3. canonical 存在且与路径一致（本站 canonical 不带尾斜杠）
  4. JSON-LD 可解析；og/twitter 标题与 <title> 一致
  5. 文案残留：「 : 」「..」、内部用语 batch / L5 / L1-L4、&amp;amp;
  6. 站内链接都能落到文件
  7. sitemap 与页面一一对应

用法：
  python tools/audit_site.py
"""
from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://www.rentpermitted.com"
EXCLUDE_SITEMAP = {"privacy", "affiliate-disclosure"}

LEAK = [
    ("空格冒号「 : 」", re.compile(r" : ")),
    ("双句号「..」", re.compile(r"(?<!\.)\.\.(?!\.)(?![./])")),
    ("内部用语 batch", re.compile(r"\bbatch\b", re.I)),
    ("内部置信度 L5/L4/L3", re.compile(r"\bL[345]\b")),
    ("重复转义 &amp;amp;", re.compile(r"&amp;amp;")),
]


def pages() -> list[Path]:
    out = [ROOT / "index.html"]
    out += sorted(ROOT.glob("*/*/index.html"))
    out += sorted(p for p in ROOT.glob("*/index.html")
                  if len(p.relative_to(ROOT).parts) == 2)
    return [p for p in out if p.exists()]


def url_of(p: Path) -> str:
    rel = p.relative_to(ROOT).parent
    return f"{SITE}/" if str(rel) == "." else f"{SITE}/{rel.as_posix()}"


def main() -> int:
    fails: list[str] = []
    ps = pages()
    titles: dict[str, str] = {}
    descs: dict[str, str] = {}

    for p in ps:
        rel = p.relative_to(ROOT).as_posix().replace("/index.html", "") or "首页"
        h = p.read_text(encoding="utf-8")

        # 1. 基本标签
        n_title = len(re.findall(r"<title>", h))
        n_desc = len(re.findall(r'<meta name="description"', h))
        n_h1 = len(re.findall(r"<h1[^>]*>", h))
        if (n_title, n_desc, n_h1) != (1, 1, 1):
            fails.append(f"{rel}：title {n_title} / desc {n_desc} / h1 {n_h1}（各应为 1）")

        t = re.search(r"<title>(.*?)</title>", h, re.S)
        d = re.search(r'<meta name="description" content="(.*?)">', h, re.S)
        title = html.unescape(t.group(1)) if t else ""
        desc = html.unescape(d.group(1)) if d else ""

        # 2. 长度与重复
        if title:
            if len(title) > 60:
                fails.append(f"{rel}：标题 {len(title)} 字符（上限 60）")
            if title in titles:
                fails.append(f"{rel}：标题与 {titles[title]} 重复")
            titles[title] = rel
        if desc:
            if not 110 <= len(desc) <= 160:
                fails.append(f"{rel}：描述 {len(desc)} 字符（应在 110-160）")
            if desc in descs:
                fails.append(f"{rel}：描述与 {descs[desc]} 重复")
            descs[desc] = rel

        # 3. canonical
        c = re.search(r'<link rel="canonical" href="([^"]+)">', h)
        if not c:
            fails.append(f"{rel}：缺 canonical")
        elif c.group(1) != url_of(p):
            fails.append(f"{rel}：canonical 是 {c.group(1)}，应为 {url_of(p)}")

        # 4. JSON-LD 与 og/twitter 标题
        for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', h, re.S):
            try:
                json.loads(block)
            except json.JSONDecodeError as exc:
                fails.append(f"{rel}：JSON-LD 解析失败 {exc}")
        for attr in ('property="og:title"', 'name="twitter:title"'):
            m = re.search(rf'<meta {attr} content="(.*?)">', h)
            if m and html.unescape(m.group(1)) != title:
                fails.append(f"{rel}：{attr} 与 <title> 不一致")

        # 4b. 标签配对（2026-11-28 加：一次手误把 <p> 开标签弄丢，页面照样能渲染，
        # 直到肉眼看到才发现——这类问题必须由工具兜住）
        for tag in ("p", "div", "section", "table", "tr", "td", "th", "ul", "li", "details"):
            opens = len(re.findall(rf"<{tag}[\s>]", h))
            closes = len(re.findall(rf"</{tag}>", h))
            if opens != closes:
                fails.append(f"{rel}：<{tag}> 开合不配对（{opens} 开 / {closes} 闭）")

        # 5. 文案残留
        for name, rx in LEAK:
            n = len(rx.findall(h))
            if n:
                fails.append(f"{rel}：残留 {name} × {n}")

        # 6. 站内链接
        for href in re.findall(r'href="(/[^"#?]*)"', h):
            target = ROOT / href.strip("/")
            if href in ("/", ""):
                continue
            if not (target.is_dir() and (target / "index.html").exists()) \
               and not target.exists():
                fails.append(f"{rel}：站内链接指向不存在的 {href}")

    # 7. sitemap
    sm = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
    locs = set(re.findall(r"<loc>([^<]+)</loc>", sm))
    expected = set()
    for p in ps:
        rel = p.relative_to(ROOT).parent.as_posix()
        if rel in EXCLUDE_SITEMAP:
            continue
        expected.add(url_of(p))
    for u in expected - locs:
        fails.append(f"sitemap 缺 {u}")
    for u in locs - expected:
        fails.append(f"sitemap 多出 {u}")

    print(f"页面 {len(ps)} 个；标题 {len(titles)} 个唯一；描述 {len(descs)} 个唯一；"
          f"sitemap {len(locs)} 条")
    if fails:
        print(f"\n{len(fails)} 条问题：")
        for f in fails:
            print(f"  [FAIL] {f}")
        return 1
    print("\nOK：结构、标签、文案、内链、sitemap 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
