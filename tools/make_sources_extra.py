"""生成 data/sources_extra.json：给「只有 1 个官方源」的城市补第二个源，并显式标注每个补充的来源。

规则（按优先级）：
  1. 城市专属：城市自己的第二个官方页面（已逐个抓过确认 200 且含相关关键词）
  2. 州级：该城所在州的州法/州税官方页（取自 data/state_law.json 里已核验过的 source_url）

不猜 URL：每一条要么是城市页上本来就有的链接，要么是 state_law.json 里已核验过的链接，
要么是本脚本 CANDIDATES 里显式写死、并由 verify_extra.py 抓过确认的链接。
"""
import json
from pathlib import Path

R = Path(r"D:\rentpermitted\data")

# 城市专属第二源：全部是本轮检索到、待 verify_extra.py 逐个抓取确认的官方页面
CANDIDATES = {
    "arizona/phoenix": ("https://www.azleg.gov/ars/9/00500-39.htm", "Arizona Revised Statutes 9-500.39 (state preemption)"),
    "california/los-angeles": ("https://finance.lacity.gov/transient-occupancy-tax-requirements", "LA Transient Occupancy Tax requirements (Office of Finance)"),
    "california/san-diego": ("https://www.sandiego.gov/treasurer/taxesfees/tot", "San Diego Transient Occupancy Tax (Treasurer)"),
    "california/san-francisco": ("https://sftreasurer.org/business/taxes-fees/transient-occupancy-tax-tot", "SF Transient Occupancy Tax (Treasurer)"),
    "district-of-columbia/washington-dc": ("https://dlcp.dc.gov/es/node/1840816", "DC DLCP fee schedule (STR license)"),
    "georgia/atlanta": ("https://dor.georgia.gov/state-hotel-motel-faq", "Georgia State Hotel-Motel Fee FAQ"),
    "georgia/savannah": ("https://dor.georgia.gov/state-hotel-motel-faq", "Georgia State Hotel-Motel Fee FAQ"),
    "hawaii/honolulu": ("https://data.capitol.hawaii.gov/hrscurrent/Vol04_Ch0201-0257/HRS0237D/HRS_0237D-0002.htm", "HRS 237D-2 (TAT rate)"),
    "illinois/chicago": ("https://www.chicago.gov/city/en/depts/fin/supp_info/revenue/tax_list/hotel_accommodationstax.html", "Chicago Hotel Accommodations Tax (Finance)"),
    "massachusetts/boston": ("https://www.mass.gov/info-details/room-occupancy-excise-tax", "Massachusetts Room Occupancy Excise Tax"),
    "nevada/las-vegas": ("https://www.leg.state.nv.us/NRS/NRS-244.html", "NRS 244 (county STR licensing)"),
    "new-york/new-york-city": ("https://www.nyc.gov/site/finance/business/business-hotel-room-occupancy-tax.page", "NYC Hotel Room Occupancy Tax (Finance)"),
    "north-carolina/asheville": ("https://www.ashevillenc.gov/service/apply-for-a-homestay-permit/", "Asheville homestay permit application"),
    "oregon/portland": ("https://www.portland.gov/revenue/transient-lodgings-tax", "Portland Transient Lodgings Tax (Revenue)"),
    "south-carolina/charleston": ("https://www.charleston-sc.gov/2317/FAQs", "Charleston STR FAQs (business license)"),
    "texas/dallas": ("https://comptroller.texas.gov/taxes/hotel/", "Texas Hotel Occupancy Tax (Comptroller)"),
    "texas/houston": ("https://www.houstontx.gov/ara/20250417.html", "Houston City Council STR regulations (2025-04-17)"),
    "texas/san-antonio": ("https://comptroller.texas.gov/taxes/hotel/", "Texas Hotel Occupancy Tax (Comptroller)"),
    "washington/seattle": ("https://app.leg.wa.gov/RCW/default.aspx?cite=64.37.020", "RCW 64.37.020 (STR definitions)"),
}
# 州 → 州法台账里的兜底（CANDIDATES 未覆盖时使用）
STATE_FALLBACK_TOPIC = "lodging_tax"

STATE_NAME = {"arizona": "AZ", "california": "CA", "colorado": "CO", "district-of-columbia": "DC",
              "florida": "FL", "georgia": "GA", "hawaii": "HI", "illinois": "IL", "louisiana": "LA",
              "massachusetts": "MA", "nevada": "NV", "new-york": "NY", "north-carolina": "NC",
              "oregon": "OR", "pennsylvania": "PA", "south-carolina": "SC", "tennessee": "TN",
              "texas": "TX", "washington": "WA"}

cities = json.loads((R / "sources.json").read_text(encoding="utf-8"))["cities"]
law = json.loads((R / "state_law.json").read_text(encoding="utf-8"))
law = law["entries"] if isinstance(law, dict) else law

state_urls: dict[str, list[tuple[str, str]]] = {}
for e in law:
    u = (e.get("source_url") or "").strip()
    if not u:
        continue
    st = e["state"]
    state_urls.setdefault(st, [])
    if (u, e.get("statute") or "") not in state_urls[st]:
        state_urls[st].append((u, e.get("statute") or e.get("topic") or ""))

out = {}
for c in cities:
    key = f"{c['state']}/{c['city']}"
    have = {s["url"] for s in c["sources"]}
    if len(have) >= 2:
        continue
    if key in CANDIDATES:
        url, title = CANDIDATES[key]
        out[key] = {"url": url, "title": title, "why": "城市专属第二源（本轮检索，待 verify_extra 抓取确认）"}
        continue
    st = STATE_NAME.get(c["state"])
    # state_law.json 有的条目用两个字码、有的用全名，两处都查
    cand = state_urls.get(st) or state_urls.get(c["state"]) or []
    pick = None
    for u, s in cand:
        if u not in have:
            pick = (u, s)
            break
    if pick:
        out[key] = {"url": pick[0], "title": f"{st} {pick[1]}".strip(), "why": "州级官方源（取自 state_law.json 已核验条目）"}
    else:
        print("!! 无候选:", key)

(R / "sources_extra.json").write_text(
    json.dumps({"_purpose": "给单源城市补的第二个官方源；build_sources.py 合并进 sources.json",
                "_candidate_unverified": True, "cities": out},
               indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"补源 {len(out)} 个城市 → data/sources_extra.json")
for k, v in out.items():
    print(f"  {k:<38} {v['url'][:88]}")
