"""修 rentpermitted 页面上的失效官方链接（13 条 404 → 已核实的现址）。

每条替换都满足：新地址返回 200，且页面正文里确实讲 short-term rental（2026-11-27 验证）。
不改 Atlanta（403，不是 404）。

用法：python tools/fix_dead_links.py [--apply]
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APPLY = "--apply" in sys.argv

DEN_MAIN = ("https://www.denvergov.org/Government/Agencies-Departments-Offices/"
            "Agencies-Departments-Offices-Directory/Business-Licensing/"
            "Business-licenses/Short-term-rentals")

MAP = {
    # 旧地址（404）→ 现在的官方页
    "https://www.scottsdaleaz.gov/business/short-term-rentals":
        "https://www.scottsdaleaz.gov/codes-and-ordinances/vacation-and-short-term-rentals",
    "https://planning.lacity.gov/plans-policies/home-sharing-ordinance":
        "https://planning.lacity.gov/node/133665",
    "https://sf.gov/information/short-term-rentals":
        "https://www.sf.gov/departments/office-short-term-rentals",
    "https://www.denvergov.org/Government/Agencies-Departments-Offices/Agencies-Departments-Offices-Directory/Excise-and-Licenses/Business-Licensing/Short-Term-Rentals":
        DEN_MAIN,
    "https://www.denvergov.org/Online-Services-Hub/Business-Licensing/Short-Term-Rental-License":
        DEN_MAIN,
    "https://www.denvergov.org/content/denvergov/en/treasury-division/taxes/lodgers-tax.html":
        "https://www.denvergov.org/content/dam/denvergov/Portals/571/documents/TaxGuide/TaxGuideTopic97_ShortTermRentals.pdf",
    "https://www.miamibeachfl.gov/city-hall/code-compliance/short-term-rentals/":
        "https://www.miamibeachfl.gov/business/vacation-short-term-rentals/",
    "https://www.orlando.gov/Building-Development/Short-Term-Rental":
        "https://www.orlando.gov/Initiatives/Home-Sharing-Registration",
    "https://www.chicago.gov/city/en/depts/bacp/supp_info/sharedhousing.html":
        "https://www.chicago.gov/city/en/depts/bacp/supp_info/sharedhousingandaccomodationslicensing.html",
    "https://www.clarkcountynv.gov/business-license/short-term-rental.php":
        "https://www.clarkcountynv.gov/business/doing_business_with_clark_county/divisions/regulated_business/short_term_rentals/",
    "https://www.portland.gov/bds/short-term-rentals":
        "https://www.portland.gov/bds/astr-permits/before-you-apply",
    "https://www.nashville.gov/departments/codes/short-term-rental-permits":
        "https://www.nashville.gov/departments/codes/short-term-rentals",
    "https://dallascityhall.com/departments/sustainable-development/Pages/short-term-rental.aspx":
        "https://dallascityhall.com/departments/budget/financialtransparency/Pages/Short-Term-Rentals.aspx",
    "https://www.seattle.gov/business-regulations/rentals/short-term-rentals":
        "https://www.seattle.gov/business-regulations/short-term-rentals",
}

total = 0
for page in sorted(ROOT.rglob("index.html")):
    raw = page.read_text(encoding="utf-8")
    orig = raw
    hits = []
    for old, new in MAP.items():
        n = raw.count(old)
        if n:
            hits.append((old, n))
            raw = raw.replace(old, new)
    if raw != orig:
        rel = page.parent.relative_to(ROOT).as_posix()
        for old, n in hits:
            print(f"  {rel:28s} ×{n}  {old.split('//')[1][:66]}")
        total += sum(n for _, n in hits)
        if APPLY:
            page.write_text(raw, encoding="utf-8")

print(f"\n共替换 {total} 处" + ("" if APPLY else "（dry-run，未写入）"))
sys.exit(0)
