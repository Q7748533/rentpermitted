"""每日/每周盯官方页：抓 data/sources.json 里的每个来源，和上次的正文哈希比，报「变了 / 新增 / 抓不到」。

监控对象两层：
  · cities 段——28 个城市页的官方源（每个城市至少 2 个：城市自己的页 + 城市专属或州级第二源）
  · states 段——19 个州页引用的 30 个州法官方源（来自 data/state_law.json 已核验条目）

只做一件事：告诉你「哪一页动了」，不判断内容对错——判断交给 tools/check_data.py 的引文核验。
同一个 URL 被多个城市/州引用时只抓一次，报告里列出所有引用方。
PDF 跳过：正文抽取不可靠，哈希会天天变，假警报比漏报更浪费时间。

用法：
  python tools/watch_sources.py            # 用现有缓存做对比（不联网）
  python tools/watch_sources.py --fetch    # 先抓一遍（403 自动退 Wayback），再报变化
  python tools/watch_sources.py --fetch --new  # 只给还没有基线的 URL 补基线（几十秒）
状态文件：data/sources_state.json
退出码：有变化 1 / 无变化 0（有变化不等于失败）
"""
from __future__ import annotations

import hashlib
import json
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import sourcetext  # noqa: E402

SOURCES = ROOT / "data" / "sources.json"
STATE = ROOT / "data" / "sources_state.json"
CACHE = ROOT / "data" / "cache"

PROXY = "http://127.0.0.1:10808"
if "--proxy" in sys.argv:
    PROXY = sys.argv[sys.argv.index("--proxy") + 1]


def opener():
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))


def fetch(url: str) -> str | None:
    try:
        raw = opener().open(
            urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}),
            timeout=45).read().decode("utf-8", "replace")
        return sourcetext.normalize(sourcetext.to_text(raw))
    except Exception as exc:  # noqa: BLE001
        first = str(exc)[:70]
    try:
        api = "https://archive.org/wayback/available?url=" + urllib.parse.quote(url, safe="") + "&timestamp=2026"
        data = json.loads(opener().open(api, timeout=40).read().decode("utf-8", "replace"))
        snap = data["archived_snapshots"]["closest"]["url"]
        raw = opener().open(urllib.request.Request(snap, headers={"User-Agent": "Mozilla/5.0"}),
                            timeout=60).read().decode("utf-8", "replace")
        print(f"  · Wayback {url.split('//')[1][:40]}")
        return sourcetext.normalize(sourcetext.to_text(raw))
    except Exception:  # noqa: BLE001
        print(f"  ! 抓不到 {url.split('//')[1][:50]} — {first}")
        return None


def collect() -> tuple[dict[str, dict], int, int]:
    """→ {url: {owners, title}}, PDF 跳过数, 源条目数"""
    doc = json.loads(SOURCES.read_text(encoding="utf-8"))
    by_url: dict[str, dict] = {}
    total = 0
    skipped_pdf = 0
    for c in doc.get("cities", []):
        for s in c["sources"]:
            total += 1
            if s["url"].lower().endswith((".pdf", ".xlsx", ".docx")):
                skipped_pdf += 1
                continue
            e = by_url.setdefault(s["url"], {"owners": [], "title": s.get("title", "")})
            e["owners"].append(c["city"])
    for st in doc.get("states", []):
        for s in st["sources"]:
            total += 1
            if s["url"].lower().endswith((".pdf", ".xlsx", ".docx")):
                skipped_pdf += 1
                continue
            e = by_url.setdefault(s["url"], {"owners": [], "title": s.get("title", "")})
            e["owners"].append(st["state"] + "(州)")
    return by_url, skipped_pdf, total


def main() -> int:
    do_fetch = "--fetch" in sys.argv
    # --new：只抓还没有基线的 URL（补基线用，不重抓全站，几十秒而不是十几分钟）
    only_new = "--new" in sys.argv
    by_url, skipped_pdf, total = collect()
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"sources": {}}
    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    changed, new, failed, same = [], [], [], 0
    for url, meta in by_url.items():
        key = hashlib.sha1(url.encode()).hexdigest()[:16]
        cache = CACHE / f"{key}.txt"
        text = None
        if do_fetch and (not only_new or url not in state["sources"]):
            text = fetch(url)
            if text:
                cache.write_text(text, encoding="utf-8")
        elif cache.exists():
            text = cache.read_text(encoding="utf-8")
        if not text:
            failed.append((meta["owners"], url))
            continue
        h = hashlib.sha256(text.encode()).hexdigest()[:16]
        prev = state["sources"].get(url)
        if prev is None:
            new.append((meta["owners"], url))
        elif prev["hash"] != h:
            changed.append((meta["owners"], url, prev["last_seen"]))
        else:
            same += 1
        state["sources"][url] = {"hash": h, "last_seen": now,
                                 "owners": meta["owners"], "title": meta["title"]}

    print(f"源条目 {total} · 唯一 URL {len(by_url)} · 跳过 PDF {skipped_pdf}｜"
          f"无变化 {same} · 变了 {len(changed)} · 首次 {len(new)} · 抓不到 {len(failed)}")
    for owners, url, when in changed:
        print(f"  [变了] {','.join(owners)[:34]:34s} {url}  （上次 {when[:10]}）")
    for owners, url in failed:
        print(f"  [抓不到] {','.join(owners)[:34]:34s} {url}")
    if new:
        print(f"  首次纳入 {len(new)} 条（已记基线）")

    if do_fetch:
        STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
