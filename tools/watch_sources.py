"""每日/每周盯官方页：抓 data/sources.json 里的每个来源，和上次的正文哈希比，报「变了 / 新增 / 来源切换 / 抓不到」。

监控对象两层：
  · cities 段——28 个城市页的官方源（每个城市至少 2 个）
  · states 段——19 个州页引用的 30 个州法官方源（来自 data/state_law.json 已核验条目）

只做一件事：告诉你「哪一页动了」，判断交给 tools/check_data.py 的引文核验。

三个反假警报的设计（都是踩出来的）：
  1. 走 Wayback 时剥掉它自己的工具栏（`TIMESTAMPS The Wayback Machine - <url>`）。
     不剥的话，直连和 Wayback 抓同一页会得到不同文本，每天报「变了」。
  2. state 里记抓取模式（direct / wayback）。模式切换且哈希不同 → 归到「来源切换」而不是「变了」，
     因为那多半是快照比线上旧，不是页面改版。
  3. 变化时留一份带日期的快照 data/cache/history/<hash>/<YYYY-MM-DD>.txt，
     否则只留最新一份就回答不了「今天这次到底改了什么」。

同一个 URL 被多个城市/州引用时只抓一次。PDF 跳过（正文抽取不可靠会让哈希天天变）。
state 里不在 sources.json 的旧 URL 会被清掉。

用法：
  python tools/watch_sources.py                  # 用现有缓存做对比（不联网）
  python tools/watch_sources.py --fetch           # 先抓一遍（403 自动退 Wayback），再报变化
  python tools/watch_sources.py --fetch --new     # 只给还没有基线的 URL 补基线（几十秒）
  python tools/watch_sources.py --fetch --rebaseline  # 全部重抓并只写基线，不报变化（改抓取逻辑后用）
状态文件：data/sources_state.json
退出码：有内容变化 1 / 无变化 0（有变化不等于失败）
"""
from __future__ import annotations

import hashlib
import json
import re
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
HISTORY = CACHE / "history"

PROXY = "http://127.0.0.1:10808"
if "--proxy" in sys.argv:
    PROXY = sys.argv[sys.argv.index("--proxy") + 1]

# Wayback 工具栏在正文里的样子：`TIMESTAMPS The Wayback Machine - http://web.archive.org/web/2…`
WB_BANNER = re.compile(r"TIMESTAMPS\s+The Wayback Machine\s*-\s*\S+", re.I)
WB_URL = re.compile(r"https?://web\.archive\.org/web/\d+\S*", re.I)


def opener():
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))


def fetch(url: str) -> tuple[str | None, str]:
    """→ (正文, 抓取模式)。模式是 direct / wayback / failed。"""
    try:
        raw = opener().open(
            urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}),
            timeout=45).read().decode("utf-8", "replace")
        return sourcetext.normalize(sourcetext.to_text(raw)), "direct"
    except Exception as exc:  # noqa: BLE001
        first = str(exc)[:70]
    try:
        api = "https://archive.org/wayback/available?url=" + urllib.parse.quote(url, safe="") + "&timestamp=2026"
        data = json.loads(opener().open(api, timeout=40).read().decode("utf-8", "replace"))
        snap = data["archived_snapshots"]["closest"]["url"]
        raw = opener().open(urllib.request.Request(snap, headers={"User-Agent": "Mozilla/5.0"}),
                            timeout=60).read().decode("utf-8", "replace")
        text = sourcetext.normalize(sourcetext.to_text(raw))
        # 剥掉 Wayback 自己的工具栏，否则直连/Wayback 切换会被当成内容变化
        text = WB_BANNER.sub("", text)
        text = WB_URL.sub("", text)
        print(f"  · Wayback {url.split('//')[1][:40]}")
        return text, "wayback"
    except Exception:  # noqa: BLE001
        print(f"  ! 抓不到 {url.split('//')[1][:50]} — {first}")
        return None, "failed"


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


def snapshot(hash16: str, text: str, day: str) -> None:
    d = HISTORY / hash16
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{day}.txt"
    if not p.exists():
        p.write_text(text, encoding="utf-8")


def main() -> int:
    do_fetch = "--fetch" in sys.argv
    only_new = "--new" in sys.argv
    rebaseline = "--rebaseline" in sys.argv
    by_url, skipped_pdf, total = collect()
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"sources": {}}
    now = datetime.now(timezone.utc).astimezone()
    now_iso, today = now.isoformat(timespec="seconds"), now.strftime("%Y-%m-%d")

    changed, new, failed, switched = [], [], [], []
    same = 0
    fresh: dict[str, dict] = {}
    for url, meta in by_url.items():
        key = hashlib.sha1(url.encode()).hexdigest()[:16]
        cache = CACHE / f"{key}.txt"
        prev = state["sources"].get(url)
        text, mode = None, "cache"
        if do_fetch and (not only_new or prev is None):
            text, mode = fetch(url)
            if text:
                cache.write_text(text, encoding="utf-8")
        elif cache.exists():
            text = cache.read_text(encoding="utf-8")
        if not text:
            failed.append((meta["owners"], url))
            if prev:  # 抓不到时保留旧基线，明天再试
                fresh[url] = prev
            continue
        h = hashlib.sha256(text.encode()).hexdigest()[:16]
        entry = {"hash": h, "mode": mode, "last_seen": now_iso,
                 "owners": meta["owners"], "title": meta["title"]}
        fresh[url] = entry
        if rebaseline:
            snapshot(h, text, today) if prev and prev["hash"] != h else None
            continue
        if prev is None:
            new.append((meta["owners"], url))
        elif prev["hash"] == h:
            same += 1
        elif prev.get("mode") and prev["mode"] != mode:
            switched.append((meta["owners"], url, prev.get("mode"), mode))
            snapshot(h, text, today)
        else:
            changed.append((meta["owners"], url, prev["last_seen"]))
            snapshot(h, text, today)

    # 清掉已不在 sources.json 里的旧 URL（换源、丢源后留下的）
    dropped = len(state["sources"]) - len([u for u in state["sources"] if u in by_url])
    state["sources"] = fresh

    if rebaseline:
        print(f"[基线重置] 源条目 {total} · 唯一 URL {len(by_url)} · 跳过 PDF {skipped_pdf}｜"
              f"写入基线 {len(fresh)} 条 · 抓不到 {len(failed)}")
        for owners, url in failed:
            print(f"  [抓不到] {','.join(owners)[:34]:34s} {url}")
        STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        return 0

    print(f"源条目 {total} · 唯一 URL {len(by_url)} · 跳过 PDF {skipped_pdf}｜"
          f"无变化 {same} · 变了 {len(changed)} · 来源切换 {len(switched)} · 首次 {len(new)} · "
          f"抓不到 {len(failed)}")
    for owners, url, when in changed:
        print(f"  [变了] {','.join(owners)[:34]:34s} {url}  （上次 {when[:10]}）")
    for owners, url, om, nm in switched:
        print(f"  [来源切换 {om}→{nm}] {','.join(owners)[:30]:30s} {url}")
    for owners, url in failed:
        print(f"  [抓不到] {','.join(owners)[:34]:34s} {url}")
    if new:
        print(f"  首次纳入 {len(new)} 条（已记基线）")
    if dropped:
        print(f"  state 清理掉 {dropped} 条已不在 sources.json 的旧 URL")

    if do_fetch:
        STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
