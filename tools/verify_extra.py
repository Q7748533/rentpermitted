"""抓一遍 data/sources_extra.json 里补的源，确认 200 / 有正文 / 不是 JS 空壳。

判据（与 watch_sources.py 一致，走 sourcetext）：
  · 正文 < 400 字符 → 疑似空壳
  · 正文里没有任何法规/税/许可相关词 → 疑似抓错页
  · 403/406 → 记下来（watch_sources 会自动退 Wayback）
用法：python tools/verify_extra.py [--proxy URL]
"""
from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import sourcetext  # noqa: E402

EXTRA = ROOT / "data" / "sources_extra.json"
PROXY = "http://127.0.0.1:10808"
if "--proxy" in sys.argv:
    PROXY = sys.argv[sys.argv.index("--proxy") + 1]

KEY = re.compile(r"short[\s-]?term|rental|occupan|lodg|accommodation|licen|permit|"
                 r"\btax\b|NRS|RCW|HRS|ARS|statute|ordinance", re.I)


def opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))


def main() -> int:
    data = json.loads(EXTRA.read_text(encoding="utf-8"))
    bad = []
    for key, v in data["cities"].items():
        url = v["url"]
        try:
            raw = opener().open(
                urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}),
                timeout=45).read().decode("utf-8", "replace")
            text = sourcetext.normalize(sourcetext.to_text(raw))
            status = "200"
        except urllib.error.HTTPError as exc:
            text, status = "", f"HTTP {exc.code}"
            if exc.code in (403, 406):  # 与 watch_sources 一致：退 Wayback 再看
                try:
                    api = ("https://archive.org/wayback/available?url=" +
                           urllib.parse.quote(url, safe="") + "&timestamp=2026")
                    snap = json.loads(opener().open(api, timeout=40).read().decode("utf-8", "replace"))
                    wb = snap["archived_snapshots"]["closest"]["url"]
                    raw = opener().open(urllib.request.Request(wb, headers={"User-Agent": "Mozilla/5.0"}),
                                        timeout=60).read().decode("utf-8", "replace")
                    text = sourcetext.normalize(sourcetext.to_text(raw))
                    status = f"{exc.code}→WB"
                except Exception:  # noqa: BLE001
                    pass
        except Exception as exc:  # noqa: BLE001
            text, status = "", type(exc).__name__
        n = len(text)
        kw = len(KEY.findall(text[:40000])) if text else 0
        if not (status == "200" or "→WB" in status):
            verdict = "抓不到"
            bad.append((key, status, n, kw))
        elif n < 400:
            verdict = "空壳"
            bad.append((key, status, n, kw))
        elif kw == 0:
            verdict = "无关键词"
            bad.append((key, status, n, kw))
        else:
            verdict = "OK"
        print(f"  {verdict:<8} {key:<38} {status:<6} {n:>7}字 {kw:>3}词  {url[:70]}")
    print()
    if bad:
        print(f"需要处理 {len(bad)} 条：")
        for key, status, n, kw in bad:
            print(f"  - {key}（{status}，{n} 字，{kw} 词）")
        return 1
    print(f"全部 {len(data['cities'])} 条通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
