#!/usr/bin/env python3
"""
dispatch.py — dispara el entorno de GitHub Actions desde el agente y espera el enlace.

Uso:
  export GITHUB_TOKEN=ghp_...        # token con permisos repo + workflow
  python3 tools/dispatch.py --url "https://vortexscans.org/series/<obra>/chapter-1"
  python3 tools/dispatch.py --urls "https://.../page-0001.webp,https://.../page-0002.webp" --title Mi_Cap
  python3 tools/dispatch.py --url "..." --no-wait      # solo dispara, no espera

Opciones: --repo, --expiry {1h,12h,24h,72h}, --no-zip, --timeout segundos
Salida: imprime el enlace directo y el JSON completo del resultado.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import string
import sys
import time
import urllib.error
import urllib.request

DEFAULT_REPO = "harley654321/manhwa-stitcher"
WORKFLOW = "stitch.yml"
API = "https://api.github.com"


def api(method: str, path: str, token: str, body: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{API}{path}", data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    req.add_header("User-Agent", "stitch-dispatch/1.0")
    if data:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read()
        return json.loads(raw) if raw.strip() else {}


def make_tag() -> str:
    return "req-" + "".join(random.choices(string.ascii_lowercase + string.digits, k=10))


def fetch_latest(repo: str) -> dict | None:
    url = f"https://raw.githubusercontent.com/{repo}/main/results/latest.json?t={int(time.time())}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "stitch-dispatch/1.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except (urllib.error.HTTPError, urllib.error.URLError, json.JSONDecodeError):
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--url", action="append",
                     help="URL del capitulo. Repite --url para varios (lote)")
    src.add_argument("--urls", help="URLs de imagenes separadas por coma o salto de linea")
    src.add_argument("--file", help="Archivo con una URL de capitulo por linea")
    ap.add_argument("--title", default="")
    ap.add_argument("--repo", default=os.environ.get("STITCH_REPO", DEFAULT_REPO))
    ap.add_argument("--expiry", default="72h", choices=["1h", "12h", "24h", "72h"])
    ap.add_argument("--no-zip", action="store_true")
    ap.add_argument("--no-wait", action="store_true")
    ap.add_argument("--timeout", type=int, default=1800)
    args = ap.parse_args()

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GITHUB_ACCESS_TOKEN")
    if not token:
        print("Falta GITHUB_TOKEN en el entorno", file=sys.stderr)
        return 2

    tag = make_tag()
    if args.url:
        objetivo = "\n".join(args.url)
    elif args.file:
        objetivo = "\n".join(l.strip() for l in open(args.file) if l.strip())
    else:
        objetivo = args.urls
    inputs = {
        "urls": objetivo,
        "title": args.title,
        "expiry": args.expiry,
        "include_zip": "0" if args.no_zip else "1",
        "tag": tag,
    }
    started = time.time()
    api("POST", f"/repos/{args.repo}/actions/workflows/{WORKFLOW}/dispatches",
        token, {"ref": "main", "inputs": inputs})
    print(f"disparado en {args.repo} · tag {tag}", flush=True)

    if args.no_wait:
        return 0

    print("esperando resultado", end="", flush=True)
    while time.time() - started < args.timeout:
        res = fetch_latest(args.repo)
        if res and res.get("tag") == tag:
            print(f"\n\nLISTO en {time.time() - started:.0f}s")
            caps = res.get("chapters") or [res]
            for c in caps:
                if c.get("status") == "ok":
                    print(f"\nOK  {c['title']}  {c['pages']}p  {c['width']}x{c['height']}  {c['mb']} MB")
                    print(f"    {c['downloads']['primary']}")
                    for m in c["downloads"].get("mirrors", []):
                        print(f"    espejo: {m}")
                    if c.get("zip_originals"):
                        print(f"    zip: {c['zip_originals']}")
                else:
                    print(f"\nXX  {c.get('title')}  -> {c.get('error') or c.get('status')}")
            if "chapters" in res:
                print(f"\n{res.get('ok')}/{res.get('total')} correctos · "
                      f"motor {res.get('engine_total_s')} s")
            print("\nJSON completo:")
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0 if res.get("status") == "ok" else 1
        time.sleep(5)
        print(".", end="", flush=True)
    print("\ntiempo de espera agotado: revisa las Actions del repo")
    return 1


if __name__ == "__main__":
    sys.exit(main())
