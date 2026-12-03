"""从每个城市页的 Official Resources 区块抽出官方来源，并补州页的州级来源，生成 data/sources.json。

来源分三层，全部有出处、不猜 URL：
  1. 城市页 <h2 id="official-resources"> 下的 <li><a>（原逻辑）
  2. 没有该区块的页面 → 取页面上所有外部 <a>（philadelphia 与 san-antonio 属于这种，
     它们的官方链接写在正文里，区块缺失是页面的问题，不是没有源）
  3. data/sources_extra.json：给只有 1 个源的城市补的第二个源，每条都带 why，
     且已由 tools/verify_extra.py 逐条抓取确认（200 或 403→Wayback、有正文、含法规/税词）
州级来源来自 data/state_law.json 里已核验过的 source_url，按州去重。

用法：python tools/build_sources.py [--quiet]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "sources.json"
EXTRA = ROOT / "data" / "sources_extra.json"
LAW = ROOT / "data" / "state_law.json"

# 州代码 → 站点目录名（州页路径）
CODE2DIR = {"AZ": "arizona", "CA": "california", "CO": "colorado", "DC": "district-of-columbia",
            "FL": "florida", "GA": "georgia", "HI": "hawaii", "IL": "illinois", "LA": "louisiana",
            "MA": "massachusetts", "NV": "nevada", "NY": "new-york", "NC": "north-carolina",
            "OR": "oregon", "PA": "pennsylvania", "SC": "south-carolina", "TN": "tennessee",
            "TX": "texas", "WA": "washington"}
NAME2CODE = {"alabama": "AL", "alaska": "AK", "arizona": "AZ", "california": "CA", "colorado": "CO",
             "connecticut": "CT", "delaware": "DE", "district of columbia": "DC", "florida": "FL",
             "georgia": "GA", "hawaii": "HI", "idaho": "ID", "illinois": "IL", "indiana": "IN",
             "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA", "maine": "ME",
             "maryland": "MD", "massachusetts": "MA", "michigan": "MI", "minnesota": "MN",
             "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
             "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
             "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
             "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
             "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT",
             "virginia": "VA", "washington": "WA", "west virginia": "WV", "wisconsin": "WI",
             "wyoming": "WY"}
# 页面上出现但不该当官方源的
SKIP_HOST = re.compile(r"(facebook|twitter|x\.com|instagram|linkedin|youtube|tiktok|pinterest|"
                       r"google|schema\.org|w3\.org|gmpg|creativecommons|host-compliance)", re.I)


def _anchors(html: str) -> list[dict]:
    out = []
    for m in re.finditer(r'<a\s+href="(https?://[^"]+)"[^>]*>(.*?)</a>', html, re.S):
        url = m.group(1)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", m.group(2))).strip()
        if SKIP_HOST.search(url) or len(title) < 6:
            continue
        out.append({"url": url, "title": title})
    return out


# 裸域名门户首页的处置：换成具体页，或直接丢弃（首页会天天报「变了」，且不含我们的数据）
# 每条都经过 verify：200（或 403→Wayback）+ 正文 ≥400 字 + 含相关词；找不到具体页的宁可丢弃。
ROOT_ACTIONS: dict[str, str | None] = {
    "https://aztaxes.gov/": "https://azdor.gov/business/transaction-privilege-tax",
    "https://www.miamidade.gov/": "https://wwwx.miamidade.gov/Apps/RER/EPSPortal/PlanReview/CUApplications/Menu",
    "https://www.myfloridalicense.com/": "https://www.myfloridalicense.com/dbpr/hr/vacation-rentals/",
    "https://www.orangecountyfl.net/": None,
    "https://tax.mecknc.gov/": None,
    "https://abc.austintexas.gov/": None,
}


def apply_root_actions(links: list[dict]) -> list[dict]:
    out, seen = [], set()
    for s in links:
        url = ROOT_ACTIONS.get(s["url"], s["url"])
        if url is None or url in seen:
            continue
        seen.add(url)
        out.append({**s, "url": url})
    return out


def official_links(raw: str) -> tuple[list[dict], str]:
    """返回 (链接列表, 来源说明)。"""
    block = re.search(r'(?s)id="official-resources".*?</ul>', raw)
    if block:
        links, how = [], "official-resources"
        for m in re.finditer(r'<a href="(https?://[^"]+)"[^>]*>(.*?)</a>', block.group(0), re.S):
            url, title = m.group(1), re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", m.group(2))).strip()
            links.append({"url": url, "title": title})
        return apply_root_actions(links), how
    return apply_root_actions(_anchors(raw)), "body-anchors(缺 official-resources 区块)"


def state_sources() -> list[dict]:
    law = json.loads(LAW.read_text(encoding="utf-8"))
    law = law["entries"] if isinstance(law, dict) else law
    groups: dict[str, list[dict]] = {}
    for e in law:
        url = (e.get("source_url") or "").strip()
        if not url:
            continue
        raw_state = (e.get("state") or "").strip()
        slug = raw_state.lower()
        if slug in CODE2DIR.values():          # state_law.json 用的是站点目录名（arizona / new-york）
            dir_name = slug
        elif raw_state in CODE2DIR:            # 两个字码
            dir_name = CODE2DIR[raw_state]
        else:                                  # 全名
            code = NAME2CODE.get(slug, "")
            dir_name = CODE2DIR.get(code, "")
        if not dir_name:
            continue
        code = next((c for c, d in CODE2DIR.items() if d == dir_name), dir_name)
        label = (e.get("statute") or "").strip() or (e.get("topic") or "").strip()
        title = f"{code} — {label}"[:120]
        bucket = groups.setdefault(dir_name, [])
        if not any(s["url"] == url for s in bucket):
            bucket.append({"url": url, "title": title})
    return [{"state": d, "page": f"/{d}", "sources": groups[d]} for d in sorted(groups)]


def extra_for(key: str, extra: dict) -> list[dict]:
    """sources_extra.json 支持一条或多条。"""
    v = extra.get(key)
    if not v:
        return []
    return v if isinstance(v, list) else [v]


def ledger_urls() -> dict[str, list[str]]:
    """data/verified.json 里每条台账记录的 source_url，按城市分组——我们引用了什么就监控什么。"""
    p = ROOT / "data" / "verified.json"
    if not p.exists():
        return {}
    doc = json.loads(p.read_text(encoding="utf-8"))
    out: dict[str, list[str]] = {}
    for e in doc.get("entries", []):
        u = (e.get("source_url") or "").strip()
        if u:
            out.setdefault(e.get("city", ""), [])
            if u not in out[e["city"]]:
                out[e["city"]].append(u)
    return out


def main() -> int:
    extra = {}
    if EXTRA.exists():
        extra = json.loads(EXTRA.read_text(encoding="utf-8")).get("cities", {})
    ledger = ledger_urls()

    pages = sorted(p for p in ROOT.rglob("index.html") if p.parent != ROOT and p.parts[-2] != "tools")
    cities = []
    for p in pages:
        rel = p.parent.relative_to(ROOT)
        if rel.as_posix().count("/") != 1:
            continue
        state, city = rel.parts
        raw = p.read_text(encoding="utf-8", errors="replace")
        links, how = official_links(raw)
        key = f"{state}/{city}"
        for add in extra_for(key, extra):
            if not any(s["url"] == add["url"] for s in links):
                links.append({"url": add["url"], "title": add.get("title", "")})
                how += " +extra"
        for u in ledger.get(city, []):
            if not any(s["url"] == u for s in links):
                links.append({"url": u, "title": "台账引用（data/verified.json）"})
                how += " +ledger"
        cities.append({"state": state, "city": city, "page": f"/{state}/{city}",
                       "sources": links, "how": how})

    states = state_sources()

    OUT.write_text(json.dumps({"_purpose": "每个城市页与州页声明的官方来源，供引文核验与变更监控",
                               "generated_from": "各页 Official Resources 区块 + 正文外链 + "
                                                 "data/sources_extra.json + data/state_law.json",
                               "cities": cities, "states": states},
                              indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    total = sum(len(c["sources"]) for c in cities)
    stotal = sum(len(s["sources"]) for s in states)
    if "--quiet" not in sys.argv:
        print(f"城市 {len(cities)} 个 / 城市源 {total} 条；州 {len(states)} 个 / 州源 {stotal} 条 "
              f"→ {OUT.relative_to(ROOT)}")
        thin = [f"{c['state']}/{c['city']}={len(c['sources'])}" for c in cities if len(c["sources"]) < 2]
        zero = [f"{c['state']}/{c['city']}" for c in cities if not c["sources"]]
        print("  仅 1 源:", ", ".join(thin) if thin else "无")
        print("  0 源:", ", ".join(zero) if zero else "无")
        fallback = [f"{c['state']}/{c['city']}" for c in cities if "body-anchors" in c["how"]]
        print("  靠正文外链兜底的页面:", ", ".join(fallback) if fallback else "无")
    return 0


if __name__ == "__main__":
    sys.exit(main())
