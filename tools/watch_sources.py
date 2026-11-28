"""每日/每周盯官方页：抓 data/sources.json 里的每个来源，和上次的正文哈希比，报「变了 / 新增 / 抓不到」。

与 strrulebook 的 monitor.py 同一个思路，但只做一件事：告诉你「哪一页动了」，
不判断内容对错——判断交给 tools/check_data.py 的引文核验。

用法：
  python tools/watch_sources.py            # 用现有缓存做对比（不联网）
  python tools/watch_sources.py --fetch    # 先抓一遍（403 自动退 Wayback），再报变化
状态文件：data/sources_state.json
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
        return None


def main() -> int:
    do_fetch = "--fetch" in sys.argv
    cities = json.loads(SOURCES.read_text(encoding="utf-8"))["cities"]
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"sources": {}}
    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    changed, new, failed, same = [], [], [], 0
    for c in cities:
        for s in c["sources"]:
            url = s["url"]
            key = hashlib.sha1(url.encode()).hexdigest()[:16]
            cache = CACHE / f"{key}.txt"
            text = None
            if do_fetch:
                text = fetch(url)
                if text:
                    cache.write_text(text, encoding="utf-8")
            elif cache.exists():
                text = cache.read_text(encoding="utf-8")
            if not text:
                failed.append((c["city"], url))
                continue
            h = hashlib.sha256(text.encode()).hexdigest()[:16]
            prev = state["sources"].get(url)
            if prev is None:
                new.append((c["city"], url))
            elif prev["hash"] != h:
                changed.append((c["city"], url, prev["last_seen"]))
            else:
                same += 1
            state["sources"][url] = {"hash": h, "last_seen": now, "city": c["city"],
                                     "title": s.get("title", "")}

    print(f"来源 {len(state['sources'])} 条 · 无变化 {same} · 变了 {len(changed)} · "
          f"首次 {len(new)} · 抓不到 {len(failed)}")
    for city, url, when in changed:
        print(f"  [变了] {city:14s} {url}  （上次 {when[:10]}）")
    for city, url in failed:
        print(f"  [抓不到] {city:14s} {url}")
    if new:
        print(f"  首次纳入 {len(new)} 条（已记基线）")

    if do_fetch:
        STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
