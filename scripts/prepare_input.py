#!/usr/bin/env python3
"""
prepare_input.py — normaliza la entrada del workflow a input.json.

Acepta las tres formas de disparo:
  workflow_dispatch  -> github.event.inputs
  repository_dispatch-> github.event.client_payload
  variables sueltas  -> URLS / TITLE / EXPIRY

Imprime "mode=page" o "mode=images" para $GITHUB_OUTPUT.
"""
from __future__ import annotations

import json
import os
import re

IMG = re.compile(r"\.(webp|jpe?g|png|avif|gif)(\?|$)", re.I)


def load_json_env(name: str) -> dict:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return {}
    try:
        val = json.loads(raw)
        return val if isinstance(val, dict) else {}
    except json.JSONDecodeError:
        return {}


def main() -> None:
    data = {**load_json_env("PAYLOAD_JSON"), **load_json_env("INPUT_JSON")}
    for key, env in (("urls", "URLS"), ("title", "TITLE"),
                     ("expiry", "EXPIRY"), ("include_zip", "INCLUDE_ZIP")):
        if os.environ.get(env):
            data[key] = os.environ[env]

    urls = data.get("urls") or ""
    if isinstance(urls, list):
        urls = "\n".join(str(u) for u in urls)
    urls = str(urls).strip()
    if urls.startswith("["):
        urls = "\n".join(json.loads(urls))
    items = [u.strip() for u in re.split(r"[\s,]+", urls) if u.strip()]

    title = str(data.get("title") or "").strip()
    if not title and len(items) == 1:
        src = items[0] if items else "chapter"
        m = re.search(r"/(?:series|manga|comic|manhwa)/([^/?#]+)(?:/(chapter[^/?#]*))?", src)
        title = f"{m.group(1)}__{m.group(2) or 'all'}" if m else "chapter"
    title = re.sub(r"[^A-Za-z0-9._-]+", "_", title).strip("_")[:120]

    mode = "images"
    if any(not IMG.search(u.split("?")[0]) for u in items):
        mode = "page"

    out = {
        "urls": items,
        "title": title,
        "expiry": str(data.get("expiry") or "72h"),
        "include_zip": str(data.get("include_zip") or "1"),
    }
    with open("input.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2, ensure_ascii=False)

    print(f"mode={mode}")
    print(f"title={title}")
    print(f"count={len(items)}", flush=True)


if __name__ == "__main__":
    main()
