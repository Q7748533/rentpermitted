#!/usr/bin/env python3
"""生成 /str-rules-by-city —— 28 城逐行可回源的对照表。

为什么要有这一页：AI Overview 占住首屏后，点击目标失效，剩下能争的是「被引用」。
被引用的内容需要可点回原文的具体事实，所以这一页每一行都链到城市页，
城市页里有官方源区块和核验日期。数据来自站点本身（HTML 是事实），不另建数据源。

用法：
  python tools/build_city_comparison.py            # 生成并覆写 str-rules-by-city/index.html
  python tools/build_city_comparison.py --check    # 只核对，不写文件

数据来源：每个城市页的 facts-grid（STR Status / Permit / License Fee / Tax Rate /
Nights Cap / Last Verified）+ id="official-resources" 里的外链数 + data/verified.json 里
有没有逐字引文。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://www.rentpermitted.com"
OUT = ROOT / "str-rules-by-city" / "index.html"

TITLE = "STR Rules by City 2026: 28 US Cities Compared & Sourced"
DESC = ("Compare short-term rental rules in 28 US cities: owner-occupancy, license fees, "
        "tax rates and night limits, each linked to the official source.")
URL = f"{SITE}/str-rules-by-city"

LABELS = ["STR Status", "Permit Required", "License Fee", "Tax Rate",
          "Nights Cap / Spacing", "Application Status", "Last Verified"]

STATE_ABBR = {
    "arizona": "AZ", "california": "CA", "colorado": "CO", "district-of-columbia": "DC",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "illinois": "IL", "louisiana": "LA",
    "massachusetts": "MA", "nevada": "NV", "new-york": "NY", "north-carolina": "NC",
    "oregon": "OR", "pennsylvania": "PA", "south-carolina": "SC", "tennessee": "TN",
    "texas": "TX", "washington": "WA",
}
NAME_OVERRIDE = {
    "washington-dc": "Washington DC", "las-vegas": "Las Vegas", "new-york-city": "New York City",
    "miami-beach": "Miami Beach", "san-antonio": "San Antonio", "san-diego": "San Diego",
    "san-francisco": "San Francisco", "los-angeles": "Los Angeles", "new-orleans": "New Orleans",
}


def display_name(slug: str, state: str) -> str:
    name = NAME_OVERRIDE.get(slug) or slug.replace("-", " ").title()
    return f"{name}, {STATE_ABBR.get(state, state.upper()[:2])}"


def load_ledger() -> dict[str, list[dict]]:
    p = ROOT / "data" / "verified.json"
    if not p.exists():
        return {}
    data = json.loads(p.read_text(encoding="utf-8"))
    entries = data.get("entries", []) if isinstance(data, dict) else data
    out: dict[str, list[dict]] = {}
    for e in entries:
        out.setdefault(e.get("city", "").lower(), []).append(e)
    return out


def strip_tags(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s)
    s = s.replace("&amp;", "&").replace("&#x27;", "'").replace("&quot;", '"')
    return re.sub(r"\s+", " ", s).strip()


def parse_city(path: Path) -> dict:
    h = path.read_text(encoding="utf-8")
    facts: dict[str, str] = {}
    for label, val in re.findall(
        r'<span class="fact-label">([^<]+)</span>\s*<span class="fact-value">(.*?)</span>\s*</div>',
        h, re.S,
    ):
        facts[label.strip()] = strip_tags(val)
    m = re.search(r'<time datetime="(\d{4}-\d{2}-\d{2})"', h)
    verified = m.group(1) if m else ""
    block = re.search(r'id="official-resources".*?(?:</section>|</div>\s*</section>)', h, re.S)
    if block:
        n_src = len(set(re.findall(r'href="(https?://[^"]+)"', block.group(0))))
    else:
        # 这两页（philadelphia / san-antonio）没有 official-resources 区块，官方链接写在正文里，
        # 所以退一步数整页去重后的外部链接数，不假装它有源区块。
        body = re.search(r"<article.*?</article>", h, re.S)
        scope = body.group(0) if body else h
        n_src = len({u for u in re.findall(r'href="(https?://[^"]+)"', scope)
                     if "rentpermitted.com" not in u})
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", h, re.S)
    slug = path.parent.name
    state = path.parent.parent.name
    return dict(slug=slug, state=state, facts=facts, verified=verified,
                n_src=n_src, name=strip_tags(h1.group(1)) if h1 else slug,
                url=f"{SITE}/{state}/{slug}")


def rows() -> list[dict]:
    out = []
    for p in sorted(ROOT.glob("*/*/index.html")):
        if p.parent.name in {"templates", "tools"}:
            continue
        out.append(parse_city(p))
    return out


def cell(text: str, limit: int = 130) -> str:
    t = text.strip() or "—"
    if len(t) > limit:
        t = t[:limit].rstrip(" ,;") + "…"
    return t


def build(rs: list[dict], ledger: dict[str, list[dict]]) -> str:
    quoted = {k for k, v in ledger.items() if any(e.get("excerpt") for e in v)}
    trs = []
    for r in rs:
        f = r["facts"]
        status = (f.get("STR Status") or f.get("Primary Residence")
                  or f.get("Permit Required", ""))
        night = f.get("Nights Cap / Spacing") or f.get("Density Cap", "")
        has_quote = r["slug"] in quoted
        q = '<span class="quote-mark" title="逐字官方引文已录入台账">✓</span>' if has_quote else '<span class="quote-none">—</span>'
        src = (f'<a href="{r["url"]}#official-resources" class="src-count">{r["n_src"]} src</a>'
               if r["n_src"] else "")
        quote = ' <span class="quote-mark" title="逐字官方引文已录入台账">✓</span>' if has_quote else ""
        trs.append(
            "      <tr>"
            f'<th scope="row"><a href="{r["url"]}">{display_name(r["slug"], r["state"])}</a>{src}</th>'
            f'<td>{cell(status, 60)}</td>'
            f'<td>{cell(f.get("License Fee", ""), 80)}</td>'
            f'<td>{cell(f.get("Tax Rate", ""), 60)}</td>'
            f'<td>{cell(night, 80)}</td>'
            f'<td class="nowrap">{r["verified"] or "—"}{quote}</td>'
            "</tr>"
        )

    lastmod = max((r["verified"] for r in rs if r["verified"]), default="2026-12-03")
    n_quote = len(quoted & {r["slug"] for r in rs})

    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "WebSite", "@id": f"{SITE}/#website", "url": f"{SITE}/",
             "name": "RentPermitted", "inLanguage": "en",
             "publisher": {"@type": "Organization", "@id": f"{SITE}/#organization",
                           "name": "RentPermitted", "url": f"{SITE}/"}},
            {"@type": "Organization", "@id": f"{SITE}/#organization", "name": "RentPermitted",
             "url": f"{SITE}/"},
            {"@type": "Article", "@id": f"{URL}#article", "url": URL,
             "image": f"{SITE}/images/og-default.png",
             "headline": "Short-Term Rental Rules by City: 28 US Cities Compared",
             "description": DESC, "datePublished": "2026-12-03", "dateModified": lastmod,
             "inLanguage": "en",
             "author": {"@type": "Organization", "name": "RentPermitted", "url": f"{SITE}/"},
             "publisher": {"@type": "Organization", "@id": f"{SITE}/#organization"},
             "isPartOf": {"@id": f"{SITE}/#website"}},
            {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{SITE}/"},
                {"@type": "ListItem", "position": 2, "name": "STR Rules by City", "item": URL}]},
        ],
    }

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{TITLE}</title>
<meta name="description" content="{DESC}">
<link rel="canonical" href="{URL}">
<meta property="og:title" content="{TITLE}">
<meta property="og:description" content="{DESC}">
<meta property="og:url" content="{URL}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="RentPermitted">
<meta property="og:image" content="{SITE}/images/og-default.png">
<meta name="twitter:image" content="{SITE}/images/og-default.png">
<meta name="twitter:card" content="summary_large_image">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/styles/global.css">
<script type="application/ld+json">
{json.dumps(ld, indent=2, ensure_ascii=False)}
</script>
<script async src="https://www.googletagmanager.com/gtag/js?id=G-MSME4WL2XB"></script>
<script>
window.dataLayer = window.dataLayer || [];
function gtag(){{dataLayer.push(arguments);}}
gtag('js', new Date());
gtag('config', 'G-MSME4WL2XB');
</script>
</head>
<body>
<header class="site-header">
  <a href="/" class="logo">RentPermitted</a>
  <button class="hamburger" aria-label="Toggle navigation" aria-expanded="false">
    <span></span><span></span><span></span>
  </button>
  <nav id="main-nav">
    <a href="/#cities">Browse Cities</a>
    <a href="/#states">By State</a>
    <a href="/str-rules-by-city">Compare</a>
    <a href="/about">About</a>
  </nav>
</header>
<main class="city-page">
  <h1>Short-Term Rental Rules by City: 28 US Cities Compared</h1>
  <article>
    <p>This table puts the {len(rs)} US cities we cover side by side: who may operate, what the license costs, what the tax rate is, and whether there is a night limit. Every row links to the city page, and that page carries the official government sources the figures came from plus the date each one was verified. Last touch: <strong>{lastmod}</strong>.</p>

    <p>It is deliberately short. We cover {len(rs)} cities, not every city in the country — only the ones we can verify line by line against a .gov page. If a city is not here, we have not finished checking it.</p>

    <h2 id="table">The comparison table</h2>
    <div class="table-responsive compare-table">
      <table>
        <thead>
          <tr><th scope="col">City</th><th scope="col">STR status</th><th scope="col">License fee</th><th scope="col">Tax rate</th><th scope="col">Night cap / spacing</th><th scope="col">Verified</th></tr>
        </thead>
        <tbody>
{chr(10).join(trs)}
        </tbody>
      </table>
    </div>

    <h2 id="how">How each row is built</h2>
    <p>Every figure above is taken from the city page, and the city page is built from the city's own regulation, fee schedule or tax notice. Nothing here is copied from a blog, a forum, or another directory.</p>
    <ul>
      <li><strong>Official sources</strong> — the <em>n src</em> count next to each city links to the source list on that city page. If a city page cites three .gov pages, you will find three URLs there.</li>
      <li><strong>Verified</strong> — the date that city's figures were last checked against the source. It is per city, not per site: a city verified in October is not shown as December.</li>
      <li><strong>✓ next to a date</strong> — we keep a verbatim excerpt for {n_quote} of these cities, so the exact sentence behind a number can be re-read rather than taken on trust. No tick means the number is verified but the sentence has not been transcribed into our ledger yet.</li>
      <li><strong>Changes</strong> — a monitor re-fetches every official page daily and flags differences. When a rule actually changes, the city page is updated and its verified date moves.</li>
    </ul>

    <h2 id="limits">What this table is not</h2>
    <p>It is not legal advice, it is not a complete national database, and it is not a booking guide. Larger directories list 100+ markets; we would rather be accurate about {len(rs)} than approximate about 126. County-level and unincorporated-area rules can differ from city rules, and a few cities here (Las Vegas among them) sit in a county whose rules apply outside the city limits — those caveats are written on the city page, not flattened into this table.</p>

    <h2 id="faq">Frequently asked questions</h2>
    <h3>Which US cities in this table allow whole-home short-term rentals?</h3>
    <p>Read the STR status column: it states whether the city permits whole-home rentals, owner-occupied only, or home-share only. Several of the strictest markets in this table allow no whole-home STR at all in residential zones.</p>
    <h3>How much does an STR license cost?</h3>
    <p>The license fee column carries the exact figure each city publishes, including the difference between a new license and a renewal where the city charges both.</p>
    <h3>Why are there only {len(rs)} cities?</h3>
    <p>Because a city page only ships after its rules have been read on an official page and its numbers cross-checked. Adding a city is a research task, not a template job.</p>
  </article>
</main>
<footer class="site-footer">
  <p>RentPermitted — independent short-term rental regulation research. Not legal advice.</p>
  <p><a href="/about">About</a> · <a href="/contact">Contact</a> · <a href="/privacy">Privacy</a> · <a href="/affiliate-disclosure">Affiliate disclosure</a></p>
</footer>
<script>
document.addEventListener("DOMContentLoaded",function(){{var b=document.querySelector(".hamburger");if(!b)return;b.addEventListener("click",function(){{var e=this.getAttribute("aria-expanded")==="true";this.setAttribute("aria-expanded",!e);document.getElementById("main-nav").classList.toggle("active",!e)}})}});
</script>
</body>
</html>
"""


def main() -> int:
    rs = rows()
    if len(rs) < 20:
        print(f"FAIL 只解析到 {len(rs)} 个城市页，预期 28")
        return 1
    missing = [r["slug"] for r in rs
               if not (r["facts"].get("STR Status") or r["facts"].get("Primary Residence")
                       or r["facts"].get("Permit Required"))]
    if missing:
        print(f"FAIL 这些城市页没解析出 STR Status: {missing}")
        return 1
    ledger = load_ledger()
    html = build(rs, ledger)
    quoted = {k for k, v in ledger.items() if any(e.get("excerpt") for e in v)}
    print(f"城市 {len(rs)} 个｜有逐字引文 {len(quoted & {r['slug'] for r in rs})} 个｜"
          f"官方源合计 {sum(r['n_src'] for r in rs)} 条")
    if "--check" in sys.argv:
        same = OUT.exists() and OUT.read_text(encoding="utf-8") == html
        print("GREEN 已是最新" if same else "RED 磁盘与生成结果不一致")
        return 0 if same else 1
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(html, encoding="utf-8")
    print(f"已写入 {OUT.relative_to(ROOT)}（{len(html)} 字节）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
