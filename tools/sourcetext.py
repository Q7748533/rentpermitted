"""抓取 + 正文提取。被两处复用：人工提炼字段前「看清原文」，以及变更检测。

只做两件事：拿 HTML，定位正文区，还原成按行文本。
不做字段解析 —— 法规的表述方式每城都不一样，正则硬提必然出错（见 references/semi.md）。

为什么要建一棵树而不是用正则去标签：Denver 这类站把整页包在一个 <form> 里、
外面还套着上百条的多语言菜单。正则要么把正文一起删掉，要么把菜单一起留下。
留下菜单的后果不是页面难看，是**相似度被稀释**——「费率从 $50 改成 $75」这种
真实变化会被 95% 的阈值吃掉，而告警永远不会响。
"""

from __future__ import annotations

import html as htmlmod
import re
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr"}

# 整块丢弃：不是正文
DROP_TAGS = {"script", "style", "noscript", "svg", "iframe", "nav", "aside", "footer", "header"}

# 结构性标签永远不按 class 丢弃。Denver 的 <body> 带着
# class="... site-search-always-visble ..."，按子串匹配会把整个页面清空。
STRUCTURAL = {"html", "body", "main", "article", "head"}

# 按 class/id 丢弃：菜单、面包屑、cookie 条这些。
# 必须按词边界匹配，且词表要短 —— 长词表会误杀。
# 真实事故：Austin 的正文容器 class 里带 coh-style-language-rtl，
# 一个 "language" 就把整篇文章连同容器一起丢了，页面变成只剩 <title>。
# 所以这里只留「几乎不可能是正文容器」的词：banner / social / share / language
# 全部移除，它们太容易出现在 CMS 的样式类名里。
NOISE_ATTR = re.compile(
    r"(?:^|[\s_-])(nav|navbar|navigation|menu|megamenu|breadcrumb|breadcrumbs|"
    r"sidebar|cookie|consent|toolbar|modal|popup|skip-link|site-footer|page-footer)"
    r"(?:$|[\s_-])",
    re.I,
)

BLOCK_TAGS = {"p", "div", "section", "article", "main", "li", "tr", "td", "th",
              "h1", "h2", "h3", "h4", "h5", "h6", "br", "ul", "ol", "table", "dd", "dt"}

CANDIDATE_TAGS = {"div", "section", "article", "main", "td", "body"}


def fetch(url: str, timeout: int = 30, bare_ua: bool = False) -> str:
    """bare_ua=True 时不覆盖 User-Agent，交给 urllib 发默认的 Python-urllib/x.y。

    为什么需要这个开关：Akamai 的 bot 检测会校验 TLS 指纹（JA3）与 UA 是否自洽。
    本模块的 UA 是 Chrome/120，但底层是 Python 的 ssl 栈，两者不匹配即 403；
    而自称 Python-urllib 时指纹与声明一致，反而放行。实测 mass.gov：
    默认 UA 200 / 任意浏览器 UA 403（UA、Accept、Accept-Language 任意组合都 403）。

    只对个别站开，不做全局默认 —— 有些站对 Python UA 回 200 但内容是挑战页，
    全局改会把挑战页当正文抓进来，那比抓不到更糟（会建出错误基线）。
    """
    headers = {
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    }
    if not bare_ua:
        headers["User-Agent"] = UA
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        ctype = r.headers.get("Content-Type", "")
    charset = "utf-8"
    m = re.search(r"charset=([\w-]+)", ctype)
    if m:
        charset = m.group(1)
    return raw.decode(charset, errors="replace")


class Node:
    __slots__ = ("tag", "attrs", "children", "text", "_cached")

    def __init__(self, tag: str, attrs: dict[str, str]):
        self.tag = tag
        self.attrs = attrs
        self.children: list["Node"] = []
        self.text: str = ""
        self._cached: str | None = None

    def dropped(self) -> bool:
        if self.tag in STRUCTURAL:
            return False
        if self.tag in DROP_TAGS:
            return True
        marker = f'{self.attrs.get("class", "")} {self.attrs.get("id", "")}'
        if marker.strip() and NOISE_ATTR.search(marker):
            return True
        if self.attrs.get("role") in ("navigation", "banner", "contentinfo", "search"):
            return True
        if "hidden" in self.attrs or self.attrs.get("aria-hidden") == "true":
            return True
        return False

    def plain(self) -> str:
        if self._cached is not None:
            return self._cached
        parts: list[str] = []
        self._walk(parts)
        self._cached = re.sub(r"\s+", " ", "".join(parts)).strip()
        return self._cached

    def _walk(self, out: list[str]) -> None:
        if self.dropped():
            return
        if self.tag == "a":
            out.append(" ")
        for child in self.children:
            if isinstance(child, str):
                out.append(child)
            else:
                child._walk(out)
        if self.tag in ("a", "p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "td", "th", "div", "br"):
            out.append(" ")

    def link_chars(self) -> int:
        if self.dropped():
            return 0
        if self.tag == "a":
            return len(self.plain())
        return sum(c.link_chars() for c in self.children if isinstance(c, Node))

    def all_nodes(self):
        if self.dropped():
            return
        yield self
        for c in self.children:
            if isinstance(c, Node):
                yield from c.all_nodes()

    def render(self, out: list[str]) -> None:
        if self.dropped():
            return
        if self.tag in BLOCK_TAGS:
            out.append("\n")
        for child in self.children:
            if isinstance(child, str):
                out.append(child)
            else:
                child.render(out)
        if self.tag in BLOCK_TAGS:
            out.append("\n")


class Tree(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("body", {})
        self.stack = [self.root]

    def set_cdata_mode(self, elem, *args, **kwargs):  # noqa: D401
        """不进入 CDATA 模式。

        默认实现里，遇到 <script> 就把后面全部当文本，直到出现 </script>。
        只要有一个 script 没闭合（austintexas.gov 的页面就有），整份文档剩下的部分
        都会被当成脚本文本丢掉 —— 结果是一个只剩 <title> 的树，而且不报错。
        脚本内容本来就要整块丢弃，所以按普通标签解析更安全。
        """
        return

    def handle_starttag(self, tag, attrs):
        node = Node(tag, {k: (v or "") for k, v in attrs})
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(Node(tag, {k: (v or "") for k, v in attrs}))

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if data.strip():
            self.stack[-1].children.append(data)


def to_text(page: str) -> str:
    # 0. 先剥掉闭合的 script/style。未闭合的那种交给 set_cdata_mode 处理。
    page = re.sub(r"(?is)<script\b[^>]*>.*?</script\s*>", " ", page)
    page = re.sub(r"(?is)<style\b[^>]*>.*?</style\s*>", " ", page)

    tree = Tree()
    tree.feed(page)
    tree.close()

    # 打分：正文长度减去链接文字长度。父容器总比子容器长，
    # 所以在得分接近的候选里取**最紧凑**的那个，落到真正的内容区而不是 <body>。
    scored = []
    for node in tree.root.all_nodes():
        if node.tag not in CANDIDATE_TAGS:
            continue
        length = len(node.plain())
        if length < 200:
            continue
        score = length - node.link_chars()
        if score > 0:
            scored.append((score, length, node))

    if not scored:
        best = tree.root
    else:
        top = max(s for s, _, _ in scored)
        near = [x for x in scored if x[0] >= 0.85 * top]
        best = min(near, key=lambda x: x[1])[2]

    out: list[str] = []
    best.render(out)
    raw = htmlmod.unescape("".join(out)).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in raw.split("\n")]
    text = "\n".join(ln for ln in lines if ln)

    # 兜底：正文短得离谱，但整页明明有字 —— 说明是选择器/噪声词误杀了正文。
    # 宁可返回带导航的粗文本，也不要返回一个「看起来正常、其实是空的」结果：
    # 空的提取会让变更检测把「页面正常」报成「内容全变了」。
    if len(text) < 400:
        m = re.search(r"(?is)<body\b[^>]*>(.*)</body\s*>", page)
        fallback = m.group(1) if m else page
        for tag in ("script", "style", "noscript", "svg", "iframe", "nav", "aside", "footer", "header"):
            fallback = re.sub(rf"(?is)<{tag}\b[^>]*>.*?</{tag}>", " ", fallback)
        plain = htmlmod.unescape(re.sub(r"(?s)<[^>]+>", "\n", fallback)).replace("\xa0", " ")
        plain_lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in plain.split("\n")]
        plain = "\n".join(ln for ln in plain_lines if ln)
        if len(plain) > max(len(text) * 3, 400):
            return plain

    # 语义兜底：页面有 <main>，但它比选中的容器长得多（≥3×）——说明打分器落到了
    # 页脚/侧栏这类样板区。nola.gov 两页就是这样：选中 438 / 539 字符的页脚
    # （"Skip to main content"、投票日横幅、反馈表单、二维码），而 <main> 里有
    # 4,766 / 17,277 字符正文。
    # 这类错误比抓取失败更难发现：提取成功、相似度永远 100%、正文改了也不会报。
    # 用 3× 作门槛——只有当前选择明显不可能是正文时才覆盖。
    m = re.search(r"(?is)<main\b[^>]*>(.*)</main\s*>", page)
    if m:
        plain = htmlmod.unescape(re.sub(r"(?s)<[^>]+>", "\n", m.group(1))).replace("\xa0", " ")
        plain_lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in plain.split("\n")]
        main_text = "\n".join(ln for ln in plain_lines if ln)
        if len(main_text) >= 3 * len(text):
            return main_text

    return text


def normalize(text: str) -> str:
    """去掉每次抓取都会变的东西，否则相似度永远到不了 100%。

    只清「生成痕迹」：GUID、带时间的戳、超长十六进制串、CMS 缓存戳。
    不动普通日期 —— 「生效日从 7 月 1 日改到 10 月 1 日」是必须被看见的变化。
    """
    t = text
    t = re.sub(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", " ", t, flags=re.I)
    t = re.sub(r"\b\d{1,2}:\d{2}(:\d{2})?\s*(am|pm)?\b", " ", t, flags=re.I)
    t = re.sub(r"\b[0-9a-f]{16,}\b", " ", t, flags=re.I)
    t = re.sub(r"\b(seamlessts|uniqueid|applied|v)=\d+\b", " ", t, flags=re.I)
    # WordPress 的访问计数器：每刷新一次数字就变，会连续触发「数字变了」告警，
    # 而它和法规毫无关系。实测 housing.lacity.gov 连报三天。
    # 只清这一种固定句式，不动正文里的普通数字。
    t = re.sub(r"\(\s*Visited\s+[\d,]+\s+times?\s*,\s*[\d,]+\s+visits?\s+today\s*\)", " ", t, flags=re.I)
    t = re.sub(r"\bVisited\s+[\d,]+\s+times?\s*,\s*[\d,]+\s+visits?\s+today\b", " ", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip()


def word_tokens(text: str) -> list[str]:
    """词序列。保留数字和百分号 —— 费率变了必须能看出来。"""
    return re.findall(r"[a-z0-9$%.,]+", text.lower())


def save_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    import sys

    for u in sys.argv[1:]:
        print(f"\n{'=' * 70}\n{u}\n{'=' * 70}")
        print(to_text(fetch(u)))
