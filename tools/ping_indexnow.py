#!/usr/bin/env python3
"""Tell IndexNow (Bing, Yandex, Seznam, Naver) that some URLs changed.

IndexNow only speeds up *discovery*: it asks a crawler to come back now instead
of waiting for the next pass. It does not change ranking, and it does nothing
for Google (Google never joined).

The protocol needs a key hosted on the site itself:

    https://<canonical-host>/<key>.txt      <- file content is the key

This script refuses to run when that file is missing, when its content does not
match its filename, or when a URL is not on the canonical host. The last check is
the one that matters here: the apex domain 308-redirects to www, so pinging an
apex URL would "succeed" while pointing the crawler at a redirect.

Usage:
  python tools/ping_indexnow.py --dry-run
  python tools/ping_indexnow.py                          # every URL in sitemap.xml
  python tools/ping_indexnow.py /nevada/las-vegas        # one changed page
  python tools/ping_indexnow.py --list changed.txt       # one URL per line
  python tools/ping_indexnow.py --all

Exit code 0 = accepted (200/202), 1 = rejected or misconfigured.
"""

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

ENDPOINT = "https://api.indexnow.org/indexnow"
MAX_URLS = 10_000
KEY_RE = re.compile(r"^[A-Za-z0-9-]{8,128}$")
ROOT = Path(__file__).resolve().parent.parent


def canonical_host() -> str:
    """Read the canonical host off sitemap.xml rather than hardcoding it."""
    sm = ROOT / "sitemap.xml"
    if not sm.exists():
        sys.exit("FAIL sitemap.xml not found; cannot determine canonical host")
    locs = re.findall(r"<loc>([^<]+)</loc>", sm.read_text(encoding="utf-8"))
    if not locs:
        sys.exit("FAIL sitemap.xml has no <loc> entries")
    hosts = {urlparse(u).netloc for u in locs}
    if len(hosts) != 1:
        sys.exit(f"FAIL sitemap.xml mixes hosts: {sorted(hosts)}")
    return hosts.pop()


def find_key(explicit: str | None) -> tuple[str, str]:
    """Return (key, key_location_url). Refuses ambiguity."""
    if explicit:
        candidates = [Path(explicit)]
    else:
        candidates = [
            p
            for p in ROOT.glob("*.txt")
            if KEY_RE.match(p.stem) and p.stem not in {"llms", "robots"}
        ]
    good = []
    for p in candidates:
        if not p.exists():
            sys.exit(f"FAIL key file not found: {p}")
        content = p.read_text(encoding="utf-8").strip()
        if content == p.stem:
            good.append((p.stem, p, content))
        else:
            print(f"skip {p.name}: content does not equal filename")
    if not good:
        sys.exit("FAIL no usable IndexNow key file at repo root")
    if len(good) > 1:
        names = ", ".join(p.name for _, p, _ in good)
        sys.exit(f"FAIL more than one key file, ambiguous: {names}")
    key, path, _ = good[0]
    return key, path.name


def collect_urls(args, host: str) -> list[str]:
    if args.list:
        raw = [
            line.strip()
            for line in Path(args.list).read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
    elif args.urls:
        raw = args.urls
    else:
        raw = re.findall(
            r"<loc>([^<]+)</loc>", (ROOT / "sitemap.xml").read_text(encoding="utf-8")
        )

    urls, bad = [], []
    for item in raw:
        if item.startswith("/"):
            urls.append(f"https://{host}{item}")
            continue
        if not item.startswith(("http://", "https://")):
            bad.append((item, "not a path or URL"))
            continue
        got = urlparse(item).netloc
        if got != host:
            bad.append((item, f"host {got} != canonical {host}"))
            continue
        urls.append(item)

    if bad:
        print("FAIL these URLs are not on the canonical host:")
        for u, why in bad:
            print(f"  {u}  ({why})")
        sys.exit(
            f"Canonical host is {host}. The apex 308-redirects here, so it must not be pinged."
        )
    if not urls:
        sys.exit("FAIL nothing to ping")
    return urls


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("urls", nargs="*", help="paths or absolute URLs")
    ap.add_argument("--list", help="file with one path/URL per line")
    ap.add_argument("--all", action="store_true", help="every URL in sitemap.xml (default)")
    ap.add_argument("--dry-run", action="store_true", help="print payload, send nothing")
    ap.add_argument("--key-file", help="explicit key file (for testing the guard)")
    args = ap.parse_args()

    host = canonical_host()
    key, key_name = find_key(args.key_file)
    urls = collect_urls(args, host)

    if len(urls) > MAX_URLS:
        sys.exit(f"FAIL {len(urls)} URLs exceeds the protocol limit of {MAX_URLS}")

    payload = {
        "host": host,
        "key": key,
        "keyLocation": f"https://{host}/{key_name}",
        "urlList": urls,
    }

    print(f"host        {host}")
    print(f"key file    {key_name} (public by design)")
    print(f"keyLocation {payload['keyLocation']}")
    print(f"urls        {len(urls)}")
    for u in urls[:5]:
        print(f"  {u}")
    if len(urls) > 5:
        print(f"  ... and {len(urls) - 5} more")

    if args.dry_run:
        print("\nDRY RUN -- nothing sent")
        return 0

    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        ENDPOINT,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            code = resp.status
            text = resp.read().decode("utf-8", "replace").strip()
    except urllib.error.HTTPError as e:
        code = e.code
        text = e.read().decode("utf-8", "replace").strip()
    except urllib.error.URLError as e:
        print(f"FAIL network: {e.reason}")
        return 1

    meaning = {
        200: "OK - URLs accepted",
        202: "Accepted - key validated, URLs will be processed",
        400: "Bad request - malformed payload",
        403: "Forbidden - key file not reachable or content mismatch",
        422: "Unprocessable - URLs do not belong to host, or key invalid",
        429: "Too many requests - slow down",
    }.get(code, "Unexpected status")
    print(f"\nHTTP {code}  {meaning}")
    if text:
        print(text[:500])
    return 0 if code in (200, 202) else 1


if __name__ == "__main__":
    sys.exit(main())
