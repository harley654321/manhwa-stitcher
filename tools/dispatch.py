#!/usr/bin/env python3
"""
dispatch.py — dispara el entorno de GitHub Actions y entrega EL enlace.

Uso:
  export GITHUB_TOKEN=ghp_...        # scopes: repo, workflow

  # un capitulo (URL de la pagina; Actions extrae las imagenes)
  python3 tools/dispatch.py --url "https://vortexscans.org/series/<obra>/chapter-1"

  # varios capitulos en lote -> un enlace por capitulo, nunca una imagen con varios
  python3 tools/dispatch.py --url "https://.../chapter-1" --url "https://.../chapter-2"
  python3 tools/dispatch.py --file capitulos.txt

  # el agente ya extrajo las URLs de las imagenes (camino mas rapido: sin navegador)
  python3 tools/dispatch.py --images urls.txt --kind images --title Mi_Cap

  # sitio con sesion o token
  python3 tools/dispatch.py --url "https://sitio/leer/1" --cookies "cf=abc; sid=xyz" \
      --headers '{"Referer":"https://sitio/"}'

Opciones: --kind auto|chapter|chapters|images, --expiry, --no-litterbox, --no-wait, --timeout
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import string
import subprocess
import sys
import tempfile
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


def fetch_latest(repo: str) -> dict | None:
    url = f"https://raw.githubusercontent.com/{repo}/main/results/latest.json?t={int(time.time())}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "stitch-dispatch/1.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except (urllib.error.HTTPError, urllib.error.URLError, json.JSONDecodeError):
        return None


def a_litterbox(url: str, expiry: str) -> str | None:
    """Re-sube el archivo a litterbox desde esta IP (Actions no puede: 412)."""
    if not shutil.which("curl"):
        return None
    tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    tmp.close()
    try:
        print("bajando el archivo para subirlo a litterbox", flush=True)
        if subprocess.run(["curl", "-sL", "--max-time", "900", "-o", tmp.name, url]).returncode:
            return None
        r = subprocess.run(
            ["curl", "-s", "--max-time", "1800", "-F", "reqtype=fileupload",
             "-F", f"time={expiry}", "-F", f"fileToUpload=@{tmp.name}",
             "https://litterbox.catbox.moe/resources/internals/api.php"],
            capture_output=True, text=True)
        txt = (r.stdout or "").strip()
        return txt if txt.startswith("http") else None
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


def main() -> int:
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--url", action="append",
                     help="URL de capitulo. Repite --url para lote")
    src.add_argument("--file", help="Archivo con una URL de capitulo por linea")
    src.add_argument("--images", help="Archivo con una URL de imagen por linea (1 capitulo)")
    ap.add_argument("--kind", default="auto", choices=["auto", "chapter", "chapters", "images"])
    ap.add_argument("--title", default="")
    ap.add_argument("--cookies", default="")
    ap.add_argument("--headers", default="")
    ap.add_argument("--repo", default=os.environ.get("STITCH_REPO", DEFAULT_REPO))
    ap.add_argument("--expiry", default="72h", choices=["1h", "12h", "24h", "72h"])
    ap.add_argument("--litterbox", action="store_true",
                    help="re-subir tambien a litterbox desde esta IP y entregar ese enlace")
    ap.add_argument("--no-wait", action="store_true")
    ap.add_argument("--timeout", type=int, default=3600)
    args = ap.parse_args()

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GITHUB_ACCESS_TOKEN")
    if not token:
        print("Falta GITHUB_TOKEN en el entorno", file=sys.stderr)
        return 2

    if args.url:
        objetivo = "\n".join(args.url)
    elif args.file:
        objetivo = "\n".join(l.strip() for l in open(args.file) if l.strip())
    else:
        objetivo = "\n".join(l.strip() for l in open(args.images) if l.strip())

    tag = "req-" + "".join(random.choices(string.ascii_lowercase + string.digits, k=10))
    inputs = {"urls": objetivo, "title": args.title, "kind": args.kind,
              "cookies": args.cookies, "headers": args.headers,
              "expiry": args.expiry, "tag": tag}
    inicio = time.time()
    api("POST", f"/repos/{args.repo}/actions/workflows/{WORKFLOW}/dispatches",
        token, {"ref": "main", "inputs": inputs})
    print(f"disparado en {args.repo} · tag {tag}", flush=True)
    if args.no_wait:
        return 0

    print("esperando resultado", end="", flush=True)
    while time.time() - inicio < args.timeout:
        res = fetch_latest(args.repo)
        if res and res.get("tag") == tag:
            print(f"\n\nlisto en {time.time() - inicio:.0f}s "
                  f"(motor {res.get('engine_total_s')} s)")
            caps = res.get("chapters") or [res]
            for c in caps:
                if c.get("status") != "ok":
                    print(f"\nXX  {c.get('title')}  -> {c.get('error') or c.get('status')}")
                    continue
                enlace = c.get("link")
                if args.litterbox and enlace:
                    lb = a_litterbox(enlace, args.expiry)
                    if lb:
                        enlace = lb
                print(f"\nOK  {c['title']}  {c['pages']}p  {c['width']}x{c['height']}  "
                      f"{c['mb']} MB\nENLACE: {enlace}")
                if c.get("mirror") and c["mirror"] != enlace:
                    print(f"respaldo permanente: {c['mirror']}")
                if c.get("page_numbers_complete") is False:
                    print(f"AVISO: faltan paginas {c.get('missing_pages')}")
            if "chapters" in res:
                print(f"\n{res.get('ok')}/{res.get('total')} correctos")
            return 0 if res.get("status") == "ok" else 1
        time.sleep(5)
        print(".", end="", flush=True)
    print("\ntiempo de espera agotado: revisa las Actions del repo")
    return 1


if __name__ == "__main__":
    sys.exit(main())
