"""SEO 检查：以 Google 搜索中心《SEO 新手指南》为标准，逐条核对本站。

移植自 str-rules/tools/check_seo.py（那份按 strrulebook 的 site/ 输出与数据模型写死）。
本副本改了三处路径/模型假设，改动都带注释：
  1. SITE 从 ROOT/site 改成 ROOT（本站页面直接放在仓库根）
  2. 规范 URL 去掉尾斜杠（cleanUrls: true + trailingSlash: false）
  3. 三处校验器假设：纯 @id 引用节点不算实体声明；citation 里的 CreativeWork
     允许指向外部官方页；sitemap 的 lastmod 后面允许跟 changefreq/priority
原始说明：

为什么有这个工具
----------------
以前 SEO 检查散在三个地方：check_site.py 里几条（title 长度、description
长度、canonical 自指）、check_uniqueness.py 里一条（页面独占）、以及每次靠人
临时写脚本。人写的脚本跑完就删，标准也就跟着消失。

2026-11-02 起，标准是固定的那一页：
    https://developers.google.com/search/docs/fundamentals/seo-starter-guide?hl=zh_CN
全文存档在 docs/reference/google-seo-starter-guide.zh_CN.txt，逐条映射在
docs/SEO_STANDARD.md。本工具实现其中可自动化的部分，规则号 SEO-01…SEO-16。

三条纪律
--------
1. 只查 Google 写了要做的事。Google 明说不看的（元关键字、字数、标题顺序、
   E-E-A-T 当排名因子……）一律不查，见 SEO_STANDARD.md §2。
2. 阈值必须有实测来源，写在 SEO_STANDARD.md §4。改阈值等于放宽，要留依据。
3. 不适用要说"不适用"。本站 0 张图片，图片规则报 N/A，不报"通过"——把
   没对象当成通过，下次有了图片也没人会发现。

严重级别
--------
ERROR  违反 Google 要求，或有真实损害 → 退出码 1
WARN   有风险，需要人看一眼 → 不影响退出码
INFO   事实记录（如编号锚占比），用于观察趋势

用法：
    python tools/check_seo.py            # 检查，有 ERROR 时退出码 1
    python tools/check_seo.py --verbose  # 打印每页实测值
"""

from __future__ import annotations

import argparse
import html as H
import itertools
import json
import posixpath
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).parent.parent
SITE = ROOT
BASE = "https://www.rentpermitted.com"
BASE_HOST = urlparse(BASE).netloc  # www.rentpermitted.com

# ---------------------------------------------------------------- 阈值
TITLE_MAX = 60          # Google 结果页按像素截断；check_site.py 也查这条
TITLE_SEPARATORS_MAX = 2
DESC_MIN, DESC_MAX = 80, 160
DESC_PREFIX = 25        # 全站描述开头相同到这里 = 模板化摘要
SIM_MAX = 0.50          # 两页正文 6-gram Jaccard 上限（实测最高 0.073）
URL_DEPTH_MAX = 3
CRAWL_DEPTH_MAX = 3
GRAM3_MAX = 0.025       # 3-gram 占正文上限（实测最高 1.3%）
WORD_MAX = 0.050        # 单词占正文上限（实测最高 9.3%，但那是虚词）
NUMBERED_ANCHOR_MAX = 0.40   # 编号锚占比观察线（实测 31.6%）
ALT_MAX = 125           # alt 文本长度上限（读屏器实践值）

# 图片 alt 里没有信息量的写法
GENERIC_ALT = {
    "image", "photo", "picture", "img", "graphic", "logo", "icon",
    "image of", "photo of", "picture of", "screenshot", "chart", "map",
}
# 锚文本里没有信息量的写法
GENERIC_ANCHOR = {
    "here", "click here", "read more", "learn more", "more", "this",
    "this page", "this link", "see here", "details", "website", "click",
    "link", "source", "sources", "see this", "go",
}
STOPWORDS = set("""
a an the and or but if of to in on at by for with from as is are was were be
been being it its this that these those than then so not no nor do does did
can could should would may might must will shall you your we our they their
he she his her i me my one two more most other into over under about after
before between during through up down out off again further once all any both
each few some such only own same too very just also per via
""".split())

CONTENT_PAGES_EXEMPT = {"privacy/index.html", "affiliate-disclosure/index.html"}


@dataclass
class Page:
    path: Path
    rel: str
    raw: str
    title: str = ""
    h1s: list[str] = field(default_factory=list)
    headings: list[tuple[int, str]] = field(default_factory=list)
    description: str = ""
    canonical: str = ""
    noindex: bool = False
    jsonld: list[dict] = field(default_factory=list)
    anchors: list[tuple[str, str, bool]] = field(default_factory=list)  # (href, text, 是否整块)
    images: list[dict] = field(default_factory=list)
    prose: str = ""
    visible_dates: list[str] = field(default_factory=list)
    has_keywords_meta: bool = False
    intrusive: list[str] = field(default_factory=list)

    @property
    def url(self) -> str:
        # 本站 cleanUrls: true + trailingSlash: false，规范 URL 不带尾斜杠
        parent = self.path.parent.relative_to(SITE).as_posix()
        return BASE + "/" + ("" if parent == "." else parent)


def expected_url(rel: str) -> str:
    if rel == "index.html":
        return BASE + "/"
    parent = rel.rsplit("/", 1)[0]
    return f"{BASE}/{parent}"


def text_of(fragment: str) -> str:
    return re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def load_pages() -> list[Page]:
    pages = []
    for path in sorted(SITE.rglob("*.html")):
        if path.parent.name in {"templates", "tools"}:
            continue
        rel = path.relative_to(SITE).as_posix()
        raw = path.read_text(encoding="utf-8")
        p = Page(path=path, rel=rel, raw=raw)

        m = re.search(r"(?s)<title>(.*?)</title>", raw)
        p.title = text_of(m.group(1)) if m else ""

        for m in re.finditer(r"(?s)<h([1-6])[^>]*>(.*?)</h\1>", raw):
            lvl, txt = int(m.group(1)), text_of(m.group(2))
            p.headings.append((lvl, txt))
            if lvl == 1:
                p.h1s.append(txt)

        m = re.search(r'<meta name="description" content="([^"]*)"', raw)
        p.description = H.unescape(m.group(1)) if m else ""

        m = re.search(r'<link rel="canonical" href="([^"]*)"', raw)
        p.canonical = m.group(1) if m else ""

        m = re.search(r'<meta name="robots" content="([^"]*)"', raw)
        p.noindex = bool(m and "noindex" in m.group(1))

        for m in re.finditer(r'(?s)<script type="application/ld\+json">(.*?)</script>', raw):
            try:
                p.jsonld.append(json.loads(m.group(1)))
            except json.JSONDecodeError as exc:
                print(f"  ! {rel}: JSON-LD 无法解析 ({exc})", file=sys.stderr)

        for m in re.finditer(r"(?s)<a\b([^>]*)>(.*?)</a>", raw):
            href = re.search(r'href="([^"]*)"', m.group(1))
            if href:
                # 整块链接（城市卡片）的"文字"是一张卡片，不是一句话，长度不该按短语判
                block = bool(re.search(r"(?i)<(h[1-6]|dl|div|ul|li|table)\b", m.group(2)))
                p.anchors.append((href.group(1), text_of(m.group(2)), block))

        for m in re.finditer(r"<img\b([^>]*)>", raw):
            attrs = dict(re.findall(r'(\w[\w-]*)="([^"]*)"', m.group(1)))
            p.images.append(attrs)

        # 只取正文容器算密度/相似度：表格的列名天然重复，见 SEO_STANDARD.md §4.1
        body = re.search(r"(?s)<main[^>]*>(.*?)</main>", raw)
        body = body.group(1) if body else raw
        prose = re.sub(
            r"(?s)<(script|style|noscript|nav|header|footer|table|dl|blockquote|figure)\b.*?</\1>",
            " ", body,
        )
        prose = " ".join(
            text_of(m.group(0))
            for m in re.finditer(r"(?s)<(p|li|h[1-6])\b[^>]*>.*?</\1>", prose)
        )
        p.prose = prose

        p.visible_dates = sorted(set(re.findall(r"\b(20\d\d-\d\d-\d\d)\b", raw)))
        p.has_keywords_meta = bool(re.search(r'<meta name="keywords"', raw))

        # 会挡住内容的固定层（Google 的插页式广告条款）。
        for m in re.finditer(r'(?is)<(div|aside|section|dialog)\b([^>]*)>', raw):
            attrs = m.group(2)
            if re.search(r"(cookie|consent|modal|overlay|popup|interstitial)", attrs, re.I):
                p.intrusive.append(attrs.strip()[:70])

        pages.append(p)
    return pages


# ---------------------------------------------------------------- 工具
def walk_entities(obj, depth=0):
    """JSON-LD 里的实体可能在 @graph 里，也可能嵌成 breadcrumb/isPartOf。"""
    if depth > 6:
        return
    if isinstance(obj, dict):
        if "@type" in obj:
            yield obj
        for k, v in obj.items():
            if k in ("@context", "@type"):
                continue
            yield from walk_entities(v, depth + 1)
    elif isinstance(obj, list):
        for item in obj:
            yield from walk_entities(item, depth + 1)


def words(txt: str) -> list[str]:
    return re.findall(r"[a-z']+", txt.lower())


def shingles(ws: list[str], k: int) -> Counter:
    return Counter(" ".join(ws[i:i + k]) for i in range(len(ws) - k + 1))


def jaccard(a: Counter, b: Counter) -> float:
    inter = sum((a & b).values())
    union = sum((a | b).values())
    return inter / union if union else 0.0


class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str, str]] = []   # (severity, rule, where, msg)
        self.measure: list[tuple[str, str]] = []

    def err(self, rule, where, msg):
        self.rows.append(("ERROR", rule, where, msg))

    def warn(self, rule, where, msg):
        self.rows.append(("WARN", rule, where, msg))

    def info(self, rule, where, msg):
        self.rows.append(("INFO", rule, where, msg))

    def metric(self, label, value):
        self.measure.append((label, value))

    @property
    def errors(self):
        return [r for r in self.rows if r[0] == "ERROR"]


# ---------------------------------------------------------------- 规则
def check_robots(rep: Report) -> None:
    """SEO-01 帮助 Google 找到内容：robots.txt 必须放行并指向 sitemap。"""
    path = SITE / "robots.txt"
    if not path.exists():
        rep.err("SEO-01", "robots.txt", "文件不存在——抓取工具拿不到放行指令")
        return
    txt = path.read_text(encoding="utf-8")
    if not re.search(r"(?im)^\s*user-agent\s*:", txt):
        rep.err("SEO-01", "robots.txt", "没有 User-agent 行")
    for m in re.finditer(r"(?im)^\s*disallow\s*:\s*(\S*)", txt):
        if m.group(1) == "/":
            rep.err("SEO-01", "robots.txt", "Disallow: / 会挡住整站")
    if not re.search(rf"(?im)^\s*sitemap\s*:\s*{re.escape(BASE)}/sitemap\.xml\s*$", txt):
        rep.err("SEO-01", "robots.txt", f"没有声明 Sitemap: {BASE}/sitemap.xml")
    rep.metric("robots.txt 大小", f"{len(txt.encode())} 字节")


def check_sitemap(rep: Report, pages: list[Page]) -> set[str]:
    """SEO-02 站点地图：合法 XML、绝对 URL、无 query/大写/下划线、不重复。"""
    path = SITE / "sitemap.xml"
    if not path.exists():
        rep.err("SEO-02", "sitemap.xml", "文件不存在")
        return set()
    raw = path.read_text(encoding="utf-8")
    if not raw.lstrip().startswith("<?xml"):
        rep.err("SEO-02", "sitemap.xml", "缺 XML 声明")
    if "<urlset" not in raw or "sitemaps.org/schemas/sitemap" not in raw:
        rep.err("SEO-02", "sitemap.xml", "缺 urlset 或命名空间，Google 无法解析")
    locs = re.findall(r"<loc>([^<]+)</loc>", raw)
    if not locs:
        rep.err("SEO-02", "sitemap.xml", "没有任何 <loc>")
    seen = {}
    for u in locs:
        if seen.get(u):
            rep.err("SEO-02", "sitemap.xml", f"重复条目 {u}")
        seen[u] = 1
        if not u.startswith("https://"):
            rep.err("SEO-02", "sitemap.xml", f"不是 https 绝对地址 {u}")
        if urlparse(u).netloc != BASE_HOST:
            rep.err("SEO-02", "sitemap.xml", f"host 不是 {BASE_HOST} —— {u}")
        if any(c in u for c in "?#"):
            rep.err("SEO-02", "sitemap.xml", f"带 query 或锚点，Google 会忽略 {u}")
        if u != u.lower():
            rep.err("SEO-02", "sitemap.xml", f"含大写字母 {u}")
        if "_" in u:
            rep.err("SEO-02", "sitemap.xml", f"URL 里有下划线 {u}")
        if not re.search(rf"<url><loc>{re.escape(u)}</loc><lastmod>\d{{4}}-\d{{2}}-\d{{2}}</lastmod>", raw):
            rep.warn("SEO-02", "sitemap.xml", f"缺 lastmod 或格式不统一 {u}")
    # 可索引页必须全部在 sitemap 里（与 check_site.py 同向核对，这里是独立复算）
    indexable = {p.url for p in pages if not p.noindex and p.rel not in CONTENT_PAGES_EXEMPT}
    missing = sorted(indexable - set(locs))
    extra = sorted(set(locs) - indexable)
    for u in missing:
        rep.err("SEO-02", u, "可索引，但不在 sitemap.xml 里")
    for u in extra:
        rep.err("SEO-02", u, "在 sitemap 里，但页面不可索引或不存在")
    depth = max((len(urlparse(u).path.strip("/").split("/")) for u in locs if urlparse(u).path.strip("/")), default=0)
    rep.metric("sitemap 条目 / 最深路径段", f"{len(locs)} 条 / {depth} 段")
    if depth > URL_DEPTH_MAX:
        rep.err("SEO-05", "sitemap.xml", f"最深 {depth} 段，超过 {URL_DEPTH_MAX}")
    return set(locs)


def check_indexability(rep: Report, pages: list[Page]) -> None:
    """SEO-03 只有 404 与 /ai/ 可以 noindex。"""
    for p in pages:
        allowed = p.rel in CONTENT_PAGES_EXEMPT
        if p.noindex and not allowed:
            rep.err("SEO-03", p.rel, "noindex 出现在可索引页面上")
        if not p.noindex and allowed:
            rep.err("SEO-03", p.rel, "本应 noindex（错误页 / 机器可读页）")
    n = sum(1 for p in pages if p.noindex)
    rep.metric("noindex 页数 / 总页数", f"{n} / {len(pages)}")


def check_similarity(rep: Report, pages: list[Page]) -> None:
    """SEO-04 Google 说重复内容不必忧虑；查的是页面有没有独立存在的理由。"""
    sh = {p.rel: shingles(words(p.prose), 6) for p in pages}
    worst = (0.0, "", "")
    pairs = []
    for a, b in itertools.combinations(sorted(sh), 2):
        sim = jaccard(sh[a], sh[b])
        pairs.append(sim)
        if sim > worst[0]:
            worst = (sim, a, b)
        if sim > SIM_MAX:
            rep.err("SEO-04", f"{a} ↔ {b}", f"正文相似度 {sim:.3f} 超过 {SIM_MAX}")
    mean = sum(pairs) / len(pairs) if pairs else 0.0
    rep.metric("两页正文相似度 最高 / 平均", f"{worst[0]:.3f}（{worst[1]} ↔ {worst[2]}） / {mean:.3f}")


def check_titles(rep: Report, pages: list[Page]) -> None:
    """SEO-06 标题链接：独有、简洁、不是 h1 的复制。"""
    seen = {}
    for p in pages:
        if not p.title:
            rep.err("SEO-06", p.rel, "缺 <title>")
            continue
        if len(p.title) > TITLE_MAX:
            rep.err("SEO-06", p.rel, f"<title> {len(p.title)} 字符，超过 {TITLE_MAX}")
        if p.title in seen:
            rep.err("SEO-06", p.rel, f"<title> 与 {seen[p.title]} 完全相同")
        seen[p.title] = p.rel
        if p.h1s and p.title.strip().lower() == p.h1s[0].strip().lower():
            rep.warn("SEO-06", p.rel, "<title> 与 <h1> 完全相同——标题链接浪费了一次说不同话的机会")
        seps = len(re.findall(r"\s[—|·]\s", p.title))
        if seps > TITLE_SEPARATORS_MAX:
            rep.warn("SEO-06", p.rel, f"<title> 有 {seps} 个分隔符，读起来像关键词串")
        for w, n in Counter(x for x in words(p.title) if x not in STOPWORDS).items():
            if n >= 3:
                rep.warn("SEO-06", p.rel, f"<title> 里 {w!r} 出现 {n} 次")
    lens = [len(p.title) for p in pages if p.title]
    if lens:
        rep.metric("<title> 长度 最长 / 最短", f"{max(lens)} / {min(lens)}")


def check_descriptions(rep: Report, pages: list[Page]) -> None:
    """SEO-07 摘要：独有、长度、不是标题的复制、开头不能全站一个模板。"""
    seen = {}
    prefixes = Counter()
    for p in pages:
        if p.rel in ("404.html",):
            continue
        if not p.description:
            rep.err("SEO-07", p.rel, "缺 meta description")
            continue
        if p.description in seen:
            rep.err("SEO-07", p.rel, f"description 与 {seen[p.description]} 完全相同")
        seen[p.description] = p.rel
        n = len(p.description)
        if not DESC_MIN <= n <= DESC_MAX:
            rep.err("SEO-07", p.rel, f"description {n} 字符，要求 {DESC_MIN}–{DESC_MAX}")
        if p.title and p.description.strip() == p.title.strip():
            rep.warn("SEO-07", p.rel, "description 与 <title> 相同")
        prefixes[p.description[:DESC_PREFIX]] += 1
    for pre, n in prefixes.items():
        if n > 1:
            rep.err("SEO-07", "全站", f"{n} 页的 description 用同样开头 {pre!r}——这是模板化的摘要")
    lens = [len(p.description) for p in pages if p.description]
    if lens:
        rep.metric("description 长度 最长 / 最短", f"{max(lens)} / {min(lens)}")


def check_headings(rep: Report, pages: list[Page]) -> None:
    """SEO-08 每页一个 h1、标题不空。

    跳级只报 INFO：Google 原话是「按语义顺序排列标题对屏幕阅读器来说非常棒，
    但从 Google 搜索的角度来看，是否无序也无关紧要」。所以这是无障碍问题，
    不是 SEO 失败。
    """
    for p in pages:
        if p.rel == "404.html":
            continue
        if len(p.h1s) != 1:
            rep.err("SEO-08", p.rel, f"{len(p.h1s)} 个 <h1>，要求恰好 1 个")
        for lvl, txt in p.headings:
            if not txt:
                rep.err("SEO-08", p.rel, f"空 <h{lvl}>")
        prev = 0
        for lvl, txt in p.headings:
            if prev and lvl > prev + 1:
                rep.info("SEO-08", p.rel, f"标题从 h{prev} 跳到 h{lvl}（无障碍问题，非排名因素）")
            prev = lvl


def _built_paths() -> set[str]:
    """站点里真实存在的路径（目录形式的页面记成 /x/y/，文件原样记）。

    只给面包屑用：结构化数据里的 item 不是 <a>，check_site 的死链检查看不见它，
    所以「结构化数据指向 404」只能在这里抓（2026-11-02 就是这么漏的：
    四个 Article 页的面包屑中间项指向 /guides/ 与 /reports/，浏览器里点不出来，
    Google 却照抓，GSC 的 404 报告里一直挂着）。
    """
    out: set[str] = set()
    # rglob("*") 不含 SITE 自己，根路径要单独加，否则每页面包屑第 1 项（Home）都会报错
    if (SITE / "index.html").exists():
        out.add("/")
    for p in SITE.rglob("*"):
        rel = p.relative_to(SITE).as_posix()
        if p.is_dir():
            if (p / "index.html").exists():
                out.add("/" if rel == "." else f"/{rel}/")
        else:
            out.add(f"/{rel}")
    return out


def check_structured_data(rep: Report, pages: list[Page]) -> None:
    """SEO-09 结构化数据：字段齐全、URL 对得上、面包屑位置连续且链得到。

    首页例外：它是整站的根，只有 WebSite + Organization（站点级实体），
    没有页面级实体也没有面包屑可指——这不是缺陷。Google 也没有哪份文档
    要求首页必须写 WebPage。
    """
    built = _built_paths()
    type_count: Counter = Counter()
    for p in pages:
        if p.rel in CONTENT_PAGES_EXEMPT:
            if p.jsonld:
                rep.info("SEO-09", p.rel, "不可索引页上也有 JSON-LD")
            continue
        if not p.jsonld:
            rep.err("SEO-09", p.rel, "没有 JSON-LD——搜索结果里拿不到面包屑和引用关系")
            continue

        is_root = p.rel == "index.html"
        ents = [e for blob in p.jsonld for e in walk_entities(blob)]
        # 只有 @type + @id 的节点是「引用指针」（如 mainEntityOfPage 指向本页），
        # 不是实体声明，不该按必填字段要求它。strrulebook 没有这种写法，原规则没考虑。
        ents = [e for e in ents if set(e.keys()) - {"@type", "@id"}]
        for e in ents:
            t = e.get("@type")
            if not t:
                continue
            type_count[str(t)] += 1
            if e.get("@context") not in (None, "https://schema.org"):
                rep.err("SEO-09", p.rel, f"{t} 的 @context 是 {e.get('@context')!r}")
            url = e.get("url")
            # citation 里的 CreativeWork 描述「被引用的来源」，url 必须指向外部官方页，
            # 这类节点不带 @id；本站自己的页面实体一定带 @id。
            is_citation_ref = t == "CreativeWork" and not e.get("@id")
            if url and not str(url).startswith(BASE) and not is_citation_ref:
                rep.err("SEO-09", p.rel, f"{t} 的 url 不是本站绝对地址：{str(url)[:70]}")
            if t in ("WebPage", "CollectionPage", "Article") and url:
                if str(url).rstrip("/") != p.canonical.rstrip("/"):
                    rep.err("SEO-09", p.rel, f"{t} 的 url 与 canonical 不一致")

            if t == "BreadcrumbList":
                els = e.get("itemListElement") or []
                if len(els) < 2:
                    rep.err("SEO-09", p.rel, f"BreadcrumbList 只有 {len(els)} 项，至少要 2 项")
                for i, it in enumerate(els, 1):
                    if it.get("position") != i:
                        rep.err("SEO-09", p.rel, f"面包屑第 {i} 项 position={it.get('position')}")
                    if not it.get("name"):
                        rep.err("SEO-09", p.rel, f"面包屑第 {i} 项没有 name")
                    if not it.get("item"):
                        rep.err("SEO-09", p.rel, f"面包屑第 {i} 项没有 item")
                    item = str(it.get("item") or "")
                    if item.startswith(BASE):
                        path = item[len(BASE):] or "/"
                        if path not in built:
                            alt = path.rstrip("/") + "/"
                            if alt in built:
                                path = alt
                            else:
                                rep.err(
                                    "SEO-09", p.rel,
                                    f"面包屑第 {i} 项指向不存在的页面：{path}"
                                    "（浏览器里点不出来，但爬虫会照着抓）")
                if els and str(els[-1].get("item", "")).rstrip("/") != p.canonical.rstrip("/"):
                    rep.err("SEO-09", p.rel, "面包屑末项不是本页 URL")

            if t in ("WebPage", "CollectionPage"):
                for key in ("name", "url", "dateModified", "inLanguage"):
                    if not e.get(key):
                        rep.err("SEO-09", p.rel, f"{t} 缺 {key}")

            if t == "Article":
                for key in ("headline", "dateModified"):
                    if not e.get(key):
                        rep.err("SEO-09", p.rel, f"Article 缺 {key}")
                for key in ("author", "publisher"):
                    if not e.get(key):
                        rep.err("SEO-09", p.rel, f"Article 缺 {key}")
                for key in ("datePublished", "image"):
                    if not e.get(key):
                        rep.info("SEO-09", p.rel, f"Article 没有 {key}（推荐字段，不是必填）")

            if t == "ItemList":
                els = e.get("itemListElement") or []
                if e.get("numberOfItems") != len(els):
                    rep.err("SEO-09", p.rel,
                            f"ItemList numberOfItems={e.get('numberOfItems')} 但实际 {len(els)} 项")

            if t in ("WebSite", "Organization"):
                for key in ("name", "url"):
                    if not e.get(key):
                        rep.err("SEO-09", p.rel, f"{t} 缺 {key}")

        # 结构化数据里出现的每个本站 URL 都必须真的能打开。
        # 这类坏链接浏览器里完全看不出来：面包屑显示成文字，用户不会去点。
        for e in ents:
            for key in ("item", "url"):
                u = e.get(key)
                if not isinstance(u, str) or not u.startswith(BASE) or "#" in u:
                    continue
                path = urlparse(u).path
                target = SITE / ("index.html" if path in ("", "/") else
                                 (path.lstrip("/") + "index.html" if path.endswith("/")
                                  else path.lstrip("/")))
                if not target.exists():
                    rep.err("SEO-09", p.rel, f"{e.get('@type')} 的 {key} 指向不存在的页面：{u}")

        if not is_root and not any(
                e.get("@type") in ("WebPage", "CollectionPage", "Article") for e in ents):
            rep.err("SEO-09", p.rel, "没有页面级实体（WebPage / CollectionPage / Article）")
        if is_root and not any(e.get("@type") in ("WebSite", "Organization") for e in ents):
            rep.err("SEO-09", p.rel, "首页既没有 WebSite 也没有 Organization")

    rep.metric("JSON-LD 实体数", ", ".join(f"{k}×{v}" for k, v in sorted(type_count.items())))


def check_images(rep: Report, pages: list[Page]) -> None:
    """SEO-10 图片替代文本。没有图片时说"不适用"，不说"通过"。"""
    total = sum(len(p.images) for p in pages)
    if total == 0:
        rep.metric("图片", "0 张 —— SEO-10 不适用（不是通过）")
        return
    rep.metric("图片", f"{total} 张")
    for p in pages:
        seen: Counter = Counter()
        for img in p.images:
            alt = (img.get("alt") or "").strip()
            if not alt:
                rep.err("SEO-10", p.rel, f"图片没有 alt：{img.get('src', '?')[:60]}")
                continue
            if alt.lower() in GENERIC_ALT:
                rep.err("SEO-10", p.rel, f"alt 没有信息量：{alt!r}")
            if len(alt) > ALT_MAX:
                rep.warn("SEO-10", p.rel, f"alt {len(alt)} 字符，超过 {ALT_MAX}")
            seen[alt] += 1
        for alt, n in seen.items():
            if n > 1:
                rep.warn("SEO-10", p.rel, f"同一 alt 用了 {n} 次：{alt!r}")


def check_anchors(rep: Report, pages: list[Page]) -> None:
    """SEO-11 链接文字：写清楚链接到哪里。编号锚只报 INFO。"""
    total = numbered = cards = 0
    for p in pages:
        for href, txt, block in p.anchors:
            if not txt:
                # <a> 里包图片时文字为空是合法的
                if not p.images:
                    rep.warn("SEO-11", p.rel, f"锚没有文字：{href[:60]}")
                continue
            total += 1
            if re.fullmatch(r"\[\d+\]", txt):
                numbered += 1
                continue
            if block:
                cards += 1
                continue      # 卡片链接不是一句话，不按短语判长度
            low = txt.lower().strip(" .")
            if low in GENERIC_ANCHOR:
                rep.warn("SEO-11", p.rel, f"锚文本没有信息量：{txt!r} → {href[:60]}")
            elif txt.startswith(("http://", "https://")):
                rep.warn("SEO-11", p.rel, f"用 URL 当锚文本：{txt[:60]}")
            elif len(txt) > 100:
                rep.warn("SEO-11", p.rel, f"锚文本 {len(txt)} 字符，太长")
    if total:
        share = numbered / total
        rep.metric("编号锚 [n] 占比", f"{numbered}/{total} = {share:.1%}（观察线 {NUMBERED_ANCHOR_MAX:.0%}）")
        rep.metric("整块卡片链接", f"{cards} 个（长度不按短语判）")
        if share > NUMBERED_ANCHOR_MAX:
            rep.err("SEO-11", "全站",
                    f"编号锚占 {share:.1%}，超过 {NUMBERED_ANCHOR_MAX:.0%}——"
                    f"链接文字已经完全不给信息，需要改回来源名")


def check_density(rep: Report, pages: list[Page]) -> None:
    """SEO-12 关键字堆砌（属网络垃圾政策）。只看正文容器，见 §4.1。"""
    worst3 = (0.0, "", "")
    worst1 = (0.0, "", "")
    for p in pages:
        ws = words(p.prose)
        if len(ws) < 40:
            continue
        grams = shingles(ws, 3)
        total = sum(grams.values())
        if total:
            g, n = grams.most_common(1)[0]
            share = n / total
            if share > worst3[0]:
                worst3 = (share, g, p.rel)
            if share > GRAM3_MAX:
                rep.err("SEO-12", p.rel, f"3-gram {g!r} 占正文 {share:.1%}，超过 {GRAM3_MAX:.0%}")
        cw = Counter(w for w in ws if w not in STOPWORDS and len(w) > 2)
        # 页面自己的主题词反复出现是正常的：cities/index 的标题就是
        # 「Short-term rental rules by city」，正文里 "city" 占 5.2%。
        # 堆砌指的是塞主题**之外**的词，所以标题和 h1 里有的词不参与统计。
        subject = set(words(p.title)) | {w for h in p.h1s for w in words(h)}
        cw = Counter({w: n for w, n in cw.items() if w not in subject})
        if cw:
            w, n = cw.most_common(1)[0]
            share = n / len(ws)
            if share > worst1[0]:
                worst1 = (share, w, p.rel)
            if share > WORD_MAX:
                rep.warn("SEO-12", p.rel, f"单词 {w!r} 占正文 {share:.1%}，超过 {WORD_MAX:.0%}")
    rep.metric("3-gram 最高占比", f"{worst3[0]:.1%}（{worst3[1]!r} @ {worst3[2]}）")
    rep.metric("单词最高占比（去虚词）", f"{worst1[0]:.1%}（{worst1[1]!r} @ {worst1[2]}）")


def check_freshness(rep: Report, pages: list[Page]) -> None:
    """SEO-13 内容是最新的：声明的修改日期必须能在页面上看到。

    首页没有 dateModified，因为它只有 WebSite 实体，而 WebSite 不带日期。
    首页的"最近核对"是一次性卡片，不是页面级更新时间，不去编一个日期给它。
    """
    for p in pages:
        if p.rel in CONTENT_PAGES_EXEMPT or p.rel == "index.html":
            continue
        ents = [e for blob in p.jsonld for e in walk_entities(blob)]
        # 只有 @type + @id 的节点是「引用指针」（如 mainEntityOfPage 指向本页），
        # 不是实体声明，不该按必填字段要求它。strrulebook 没有这种写法，原规则没考虑。
        ents = [e for e in ents if set(e.keys()) - {"@type", "@id"}]
        dm = [e.get("dateModified") for e in ents
              if e.get("@type") in ("WebPage", "CollectionPage", "Article") and e.get("dateModified")]
        if not dm:
            rep.err("SEO-13", p.rel, "页面级实体没有 dateModified")
            continue
        d = str(dm[0])
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
            rep.err("SEO-13", p.rel, f"dateModified={d!r} 不是 YYYY-MM-DD")
            continue
        if d > "2026-12-31":
            rep.warn("SEO-13", p.rel, f"dateModified={d} 在未来")
        if d not in p.visible_dates:
            rep.err("SEO-13", p.rel,
                    f"dateModified={d} 在页面上看不到（页面日期：{p.visible_dates}）")


def check_crawl_depth(rep: Report, pages: list[Page]) -> None:
    """SEO-14 靠链接发现：从首页出发，每个可索引页都在 3 跳以内。"""
    by_dir: dict[str, Page] = {}
    for p in pages:
        by_dir["/" if p.rel == "index.html" else "/" + p.rel.rsplit("/", 1)[0] + "/"] = p

    def resolve(from_rel: str, href: str) -> str | None:
        if href.startswith(("http", "mailto:", "#", "javascript:")):
            if href.startswith(BASE):
                path = urlparse(href).path
            else:
                return None
        else:
            path = href.split("#")[0].split("?")[0]
        if not path:
            return None
        base_dir = "/" + ("" if from_rel == "index.html" else from_rel.rsplit("/", 1)[0] + "/")
        full = path if path.startswith("/") else base_dir + path
        # 城市页用 ../../guides/... 这种相对路径，必须规范化 ".."，
        # 否则 /cities/x/../../guides/y/ 会被当成一个不存在的目录。
        full = posixpath.normpath(full)
        if full.endswith(".html"):
            full = full.rsplit("/", 1)[0]
        key = full.rstrip("/") + "/"
        return key if key in by_dir else None

    dist = {"/": 0}
    frontier = ["/"]
    while frontier:
        nxt = []
        for cur in frontier:
            page = by_dir.get(cur)
            if not page:
                continue
            for href, _, _ in page.anchors:
                tgt = resolve(page.rel, href)
                if tgt and tgt not in dist:
                    dist[tgt] = dist[cur] + 1
                    nxt.append(tgt)
        frontier = nxt

    indexable = [p for p in pages if not p.noindex]
    for p in indexable:
        key = "/" if p.rel == "index.html" else "/" + p.rel.rsplit("/", 1)[0] + "/"
        if key not in dist:
            rep.err("SEO-14", p.rel, "从首页不可达（孤岛页）")
        elif dist[key] > CRAWL_DEPTH_MAX:
            rep.err("SEO-14", p.rel, f"从首页 {dist[key]} 跳，超过 {CRAWL_DEPTH_MAX}")
    if dist:
        rep.metric("从首页爬取深度", f"最深 {max(dist.values())} 跳，覆盖 {len(dist)} 个页面")


def check_non_checks(rep: Report, pages: list[Page]) -> None:
    """SEO-15 / SEO-16：Google 明说不看的东西，只记录，不判失败。"""
    kw = [p.rel for p in pages if p.has_keywords_meta]
    if kw:
        rep.info("SEO-15", ", ".join(kw[:3]),
                 f"{len(kw)} 页有 <meta name=\"keywords\">，Google 不读，属死代码")
    else:
        rep.metric("<meta name=\"keywords\">", "0 页（符合：Google 不使用该标记）")

    intrus = sum(len(p.intrusive) for p in pages)
    rep.metric("固定遮罩/弹窗元素", f"{intrus} 个")
    for p in pages:
        for tag in p.intrusive:
            rep.warn("SEO-16", p.rel, f"可能是插页式遮挡：<{tag}>")


# ---------------------------------------------------------------- 主流程
def main() -> int:
    ap = argparse.ArgumentParser(description="按 Google SEO 新手指南检查 site/")
    ap.add_argument("--verbose", action="store_true", help="打印每页实测值")
    args = ap.parse_args()

    if not (SITE / "index.html").exists():
        print("site/index.html 不存在——先跑 build.py", file=sys.stderr)
        return 2

    pages = load_pages()
    rep = Report()

    check_robots(rep)
    check_sitemap(rep, pages)
    check_indexability(rep, pages)
    check_similarity(rep, pages)
    check_titles(rep, pages)
    check_descriptions(rep, pages)
    check_headings(rep, pages)
    check_structured_data(rep, pages)
    check_images(rep, pages)
    check_anchors(rep, pages)
    check_density(rep, pages)
    check_freshness(rep, pages)
    check_crawl_depth(rep, pages)
    check_non_checks(rep, pages)

    print("=" * 78)
    print(f"SEO 检查（标准：Google 搜索中心《SEO 新手指南》）  {len(pages)} 页")
    print("=" * 78)
    for label, value in rep.measure:
        print(f"  {label:30} {value}")

    print()
    print("=" * 78)
    print("发现")
    print("=" * 78)
    if not rep.rows:
        print("  无。")
    for sev, rule, where, msg in rep.rows:
        print(f"  [{sev:5}] {rule}  {where}")
        print(f"           {msg}")

    if args.verbose:
        print()
        print("=" * 78)
        print("逐页实测")
        print("=" * 78)
        for p in pages:
            ws = words(p.prose)
            print(f"  {p.rel:44} title={len(p.title):3} desc={len(p.description):3} "
                  f"h1={len(p.h1s)} 正文词={len(ws):5} jsonld={len(p.jsonld)}")

    by_rule = Counter(r[1] for r in rep.rows if r[0] == "ERROR")
    print()
    if rep.errors:
        print(f"FAIL — {len(rep.errors)} 个 ERROR", end="")
        if by_rule:
            print("：" + "，".join(f"{k}×{v}" for k, v in sorted(by_rule.items())))
        else:
            print()
        print("  标准与阈值见 docs/SEO_STANDARD.md；修页面，不要改阈值。")
        return 1
    print(f"OK — {len(pages)} 页，SEO-01…SEO-16 无 ERROR"
          f"（WARN {sum(1 for r in rep.rows if r[0] == 'WARN')} 条，"
          f"INFO {sum(1 for r in rep.rows if r[0] == 'INFO')} 条）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
