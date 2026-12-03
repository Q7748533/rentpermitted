#!/usr/bin/env python3
"""AI 引用台账：记录 rentpermitted.com 有没有被 AI 答案引用。

为什么需要它：AI Overview 占住首屏后，排名与点击不再是有效指标。位置 13 和位置 3
一样拿不到点击，唯一能证明内容有用的证据是「这个问题的答案里有没有出现我们」。

台账是人工填的（我们没法自动问 ChatGPT / Perplexity / Gemini），所以这个脚本的职责
不是采集，而是**让手工记录变成结构化、可比较、不能自欺的数据**：

  python tools/ai_citation_ledger.py --check     # 校验结构（重复记录、未知 prompt 等）
  python tools/ai_citation_ledger.py --report    # 20 个 prompt 的最新状态 + 哪些过期没查
  python tools/ai_citation_ledger.py --add --date 2026-12-10 --prompt p04 \
      --platform google_ai_overview --cited no --used no --evidence "截图 xxx"

退出码：--check 有结构问题返回 1。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "data" / "ai_citations.json"
STALE_DAYS = 14


def load() -> dict:
    if not LEDGER.exists():
        sys.exit(f"缺 {LEDGER.relative_to(ROOT)}")
    return json.loads(LEDGER.read_text(encoding="utf-8"))


def check(data: dict) -> list[str]:
    problems: list[str] = []
    prompts = data.get("prompts") or []
    platforms = set(data.get("platforms") or [])
    ids = [p.get("id") for p in prompts]
    if len(prompts) != 20:
        problems.append(f"prompt 应为 20 个，实际 {len(prompts)}")
    if len(set(ids)) != len(ids):
        problems.append("prompt id 有重复")
    if not platforms:
        problems.append("没定义 platforms")
    seen = set()
    for o in data.get("observations") or []:
        pid, plat, day = o.get("prompt_id"), o.get("platform"), o.get("date")
        if pid not in ids:
            problems.append(f"未知 prompt_id {pid}")
        if plat not in platforms:
            problems.append(f"未知 platform {plat}")
        if not o.get("evidence"):
            problems.append(f"{day}/{pid}/{plat} 没有 evidence（一句「查过了」不算记录）")
        for f in ("cited", "data_used"):
            if not isinstance(o.get(f), bool):
                problems.append(f"{day}/{pid}/{plat} 的 {f} 不是 true/false")
        key = (day, pid, plat)
        if key in seen:
            problems.append(f"重复记录 {day}/{pid}/{plat}")
        seen.add(key)
        try:
            dt.date.fromisoformat(day)
        except Exception:  # noqa: BLE001
            problems.append(f"date 格式不对：{day}")
    return problems


def report(data: dict) -> int:
    prompts = data["prompts"]
    platforms = data["platforms"]
    obs = data.get("observations") or []
    by_key = defaultdict(list)
    for o in obs:
        by_key[(o["prompt_id"], o["platform"])].append(o)

    today = dt.date.today()
    print(f"台账：{len(obs)} 条记录 / {len(prompts)} 个 prompt × {len(platforms)} 个平台"
          f" = {len(prompts) * len(platforms)} 个格子，覆盖 {len({(o['prompt_id'], o['platform']) for o in obs})} 个")

    cited = sum(1 for o in obs if o.get("cited") is True)
    partial = sum(1 for o in obs if o.get("cited") == "partial")
    used = sum(1 for o in obs if o.get("data_used") is True)
    print(f"被引用 {cited} 次｜部分引用 {partial} 次｜用了我们的数字 {used} 次")

    print("\n=== 最近一次观测（每个 prompt 取最新）===")
    print(f"{'id':4} {'platform':20} {'date':12} {'cited':6} {'used':5}  prompt")
    stale = []
    for p in prompts:
        rows = []
        for plat in platforms:
            for o in by_key.get((p["id"], plat), []):
                rows.append(o)
        if not rows:
            state = "(从未查过)"
            print(f"{p['id']:4} {'-':20} {'-':12} {'-':6} {'-':5}  {p['text'][:52]}  {state}")
            stale.append((p["id"], p["text"], "never"))
            continue
        last = max(rows, key=lambda o: o["date"])
        days = (today - dt.date.fromisoformat(last["date"])).days
        flag = "  <-- 过期" if days > STALE_DAYS else ""
        if days > STALE_DAYS:
            stale.append((p["id"], p["text"], days))
        print(f"{p['id']:4} {last['platform']:20} {last['date']:12} "
              f"{str(last['cited']):6} {str(last['data_used']):5}  {p['text'][:40]}{flag}")

    if stale:
        print(f"\n有 {len(stale)} 个 prompt 超过 {STALE_DAYS} 天没查（或从未查）：")
        for pid, text, age in stale[:8]:
            print(f"  {pid}  {text[:56]}  ({age} 天)" if age != "never" else f"  {pid}  {text[:56]}  (从未)")
    else:
        print(f"\n全部 prompt 在 {STALE_DAYS} 天内都查过")
    return 0


def add(args: argparse.Namespace) -> int:
    data = load()
    ids = {p["id"] for p in data["prompts"]}
    if args.prompt not in ids:
        sys.exit(f"未知 prompt {args.prompt}")
    if args.platform not in data["platforms"]:
        sys.exit(f"未知 platform {args.platform}")
    for o in data["observations"]:
        if (o["date"], o["prompt_id"], o["platform"]) == (args.date, args.prompt, args.platform):
            sys.exit("这条记录已存在（同日/同 prompt/同平台），改 evidence 请直接编辑 JSON")
    data["observations"].append({
        "date": args.date,
        "prompt_id": args.prompt,
        "platform": args.platform,
        "cited": args.cited,
        "data_used": args.used,
        "evidence": args.evidence,
        "note": args.note or "",
    })
    data["observations"].sort(key=lambda o: (o["date"], o["prompt_id"], o["platform"]))
    LEDGER.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已追加 {args.date} / {args.prompt} / {args.platform}：cited={args.cited} used={args.used}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--add", action="store_true")
    ap.add_argument("--date")
    ap.add_argument("--prompt")
    ap.add_argument("--platform")
    ap.add_argument("--cited", choices=["yes", "no", "partial"])
    ap.add_argument("--used", choices=["yes", "no"])
    ap.add_argument("--evidence")
    ap.add_argument("--note")
    args = ap.parse_args()

    data = load()
    problems = check(data)
    if problems:
        print("RED 台账结构有问题：")
        for p in problems:
            print("  " + p)
        return 1
    print("GREEN 台账结构通过")

    if args.add:
        if not (args.date and args.prompt and args.platform and args.cited and args.used and args.evidence):
            sys.exit("--add 需要 --date --prompt --platform --cited --used --evidence")
        args.cited = {"yes": True, "no": False, "partial": "partial"}[args.cited]
        args.used = {"yes": True, "no": False}[args.used]
        rc = add(args)
        if rc:
            return rc
        data = load()

    if args.check and not args.report and not args.add:
        return 0
    return report(data)


if __name__ == "__main__":
    sys.exit(main())
