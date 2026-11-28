"""RentPermitted 数字核对：台账 ↔ 官方原句 ↔ 页面（与 strrulebook 同一套口径）。

三项检查：
  1. 引文逐字命中：台账里的官方原句必须能在 source_url 正文里找到
  2. 页面一致：台账里的 value 必须出现在对应城市页；页面有、台账没有的**法规类**数字列为未核验
  3. 覆盖率：每城 4 个核心字段（许可费 / 税率 / 夜数上限 / 期限）

用法：
  python tools/check_data.py             # 只用缓存
  python tools/check_data.py --fetch     # 抓官方页（403 自动退 Wayback），缓存到 data/cache/
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import sys
import unicodedata
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import sourcetext  # noqa: E402

LEDGER = ROOT / "data" / "verified.json"
SOURCES = ROOT / "data" / "sources.json"
CACHE = ROOT / "data" / "cache"

PROXY = "http://127.0.0.1:10808"
if "--proxy" in sys.argv:
    PROXY = sys.argv[sys.argv.index("--proxy") + 1]

# 字段名 → 核心类别（覆盖率的四格）
FIELD_KIND = {
    "license_fee": "fee", "license_fee_new": "fee", "license_fee_renewal": "fee",
    "str_application_fee": "fee", "application_fee": "fee", "annual_license_fee": "fee",
    "tax_rate": "tax", "tot_rate": "tax", "city_tax_total": "tax",
    "state_excise": "tax", "boston_local_option": "tax", "convention_center": "tax",
    "venue_project_tax": "tax", "nights_cap": "nights", "term": "term",
}
REG_HINT = re.compile(r"(fee|tax|licen|permit|regist)", re.I)
# 市场数据（ADR、营收、入住率）也是数字，但不是法规数字——不算「待核验」
MARKET_HINT = re.compile(r"(ADR|revenue|nightly|bookings?\b|avg|average|market|AirDNA|AirROI|StaySTRA|occupancy rate)", re.I)


def norm_quote(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    for a, b in (("\u2019", "'"), ("\u2018", "'"), ("\u201c", '"'), ("\u201d", '"'),
                 ("\u2013", "-"), ("\u2014", "-"), ("\u2212", "-"), ("\u00a0", " ")):
        s = s.replace(a, b)
    return re.sub(r"\s+", "", s).lower()


def opener():
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))


def fetch_text(url: str) -> str | None:
    try:
        raw = opener().open(
            urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}),
            timeout=40).read().decode("utf-8", "replace")
        return sourcetext.normalize(sourcetext.to_text(raw))
    except Exception as exc:  # noqa: BLE001
        first = str(exc)[:70]
    # 403/406 → Wayback
    try:
        from datetime import datetime
        api = ("https://archive.org/wayback/available?url=" +
               urllib.parse.quote(url, safe="") + "&timestamp=2026")
        data = json.loads(opener().open(api, timeout=40).read().decode("utf-8", "replace"))
        snap = data["archived_snapshots"]["closest"]["url"]
        raw = opener().open(
            urllib.request.Request(snap, headers={"User-Agent": "Mozilla/5.0"}),
            timeout=60).read().decode("utf-8", "replace")
        print(f"  · Wayback 兜底 {url.split('//')[1][:40]} → {snap[:60]}")
        return sourcetext.normalize(sourcetext.to_text(raw))
    except Exception:  # noqa: BLE001
        print(f"  ! 抓取失败 {url.split('//')[1][:50]} — {first}")
        return None


def cache_path(url: str) -> Path:
    return CACHE / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".txt")


def get_source_text(url: str, do_fetch: bool) -> str | None:
    p = cache_path(url)
    if p.exists() and p.stat().st_size > 200:
        return p.read_text(encoding="utf-8")
    if not do_fetch:
        return None
    text = fetch_text(url)
    if text:
        p.write_text(text, encoding="utf-8")
    return text


def page_text(city: str) -> str | None:
    hits = list(ROOT.glob(f"*/{city}/index.html"))
    if not hits:
        return None
    raw = hits[0].read_text(encoding="utf-8", errors="replace")
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body)))


def reg_numbers(text: str) -> set[str]:
    """只取「法规类」数字：金额/税率，附近提到 fee/tax/licence 等，且不在市场数据语境里。"""
    out = set()
    for m in re.finditer(r"\$[\d,]+(?:\.\d{2})?|\d+(?:\.\d+)?%", text):
        window = text[max(0, m.start() - 120): m.end() + 120]
        if REG_HINT.search(window) and not MARKET_HINT.search(window):
            out.add(m.group(0))
    return out


def main() -> int:
    do_fetch = "--fetch" in sys.argv
    ledger = json.loads(LEDGER.read_text(encoding="utf-8"))["entries"]
    cities = [c["city"] for c in json.loads(SOURCES.read_text(encoding="utf-8"))["cities"]]

    print(f"台账 {len(ledger)} 条 · 城市 {len(cities)} 个")
    fail_quote, fail_page, skipped = [], [], []
    for e in ledger:
        src = get_source_text(e["source_url"], do_fetch)
        if src is None:
            skipped.append((e["city"], e["field"]))
        elif norm_quote(e["excerpt"]) not in norm_quote(src):
            fail_quote.append((e["city"], e["field"], e["excerpt"][:70]))
        pt = page_text(e["city"])
        if pt is None:
            fail_page.append((e["city"], e["field"], "找不到城市页"))
        elif e["value"] not in pt:
            fail_page.append((e["city"], e["field"], f"页面无 {e['value']}"))

    ok_q = len(ledger) - len(fail_quote) - len(skipped)
    print(f"\n== 1. 引文逐字命中：{ok_q} 命中 / {len(fail_quote)} 对不上 / {len(skipped)} 未抓")
    for c, f, ex in fail_quote:
        print(f"   [FAIL] {c}.{f} 原句不在来源页：{ex}")

    print(f"== 2. 页面一致：{len(ledger) - len(fail_page)} 页内有值 / {len(fail_page)} 处不一致")
    for c, f, why in fail_page:
        print(f"   [FAIL] {c}.{f} — {why}")

    have = {(e["city"], FIELD_KIND.get(e["field"], "other")) for e in ledger}
    kinds = ("fee", "tax", "nights", "term")
    filled = sum(1 for c in cities for k in kinds if (c, k) in have)
    total = len(cities) * len(kinds)
    print(f"\n== 3. 覆盖率：{filled}/{total} = {filled * 100 // total}%"
          f"（每城 4 格：许可费 / 税率 / 夜数上限 / 期限）")
    empty = [c for c in cities if not any(k[0] == c for k in have)]
    if empty:
        print(f"   一个字段都没有核过的城市：{len(empty)} 个 — {', '.join(empty[:8])}")

    values = {e["value"] for e in ledger}
    print("\n== 4. 页面里出现、台账没有的法规类数字（待核验）")
    total_extra = 0
    for city in cities:
        pt = page_text(city)
        if not pt:
            continue
        extra = sorted(reg_numbers(pt) - values)
        total_extra += len(extra)
        if extra:
            print(f"   {city:16s} {len(extra):2d} 个: {', '.join(extra[:8])}")
    print(f"   合计 {total_extra} 个待核验数字")

    bad = bool(fail_quote or fail_page)
    print("\n" + ("FAIL" if bad else "OK") + "：台账可核对"
          + ("（部分来源未抓，用 --fetch）" if skipped and not do_fetch else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
