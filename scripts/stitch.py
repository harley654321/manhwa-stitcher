#!/usr/bin/env python3
"""
stitch.py — motor de descarga + union vertical de capitulos.

Entrada (input.json lo escribe prepare_input.py; las env vars son respaldo):
  urls         lista de URLs de imagenes, o UNA url de pagina de capitulo
  title        nombre base del archivo
  expiry       vida del enlace en litterbox: 1h | 12h | 24h | 72h
  include_zip  "1" para subir tambien el ZIP con las paginas originales

Salida:
  out/<TITLE>_FULL.png    imagen unica vertical, pixeles exactos del original
  out/<TITLE>_pages.zip   paginas originales sin recomprimir (opcional)
  out/result.json         metadatos, enlaces y tiempos
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import sys
import time
import zipfile
from collections import Counter
from pathlib import Path

import requests
from PIL import Image

Image.MAX_IMAGE_PIXELS = None  # lienzos enormes permitidos

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
IMG_EXT = re.compile(r"\.(webp|jpe?g|png|avif|gif)(\?|$)", re.I)
UPLOAD_HEADERS = {"User-Agent": UA, "Accept": "*/*"}

# una pagina real de manhwa nunca mide menos que esto: sirve para tirar iconos/emoticonos
MIN_SIDE = 400

T0 = time.time()
TIMING: dict[str, float] = {}


def log(msg: str) -> None:
    print(f"[{time.time() - T0:7.1f}s] {msg}", flush=True)


# --------------------------------------------------------------------------- #
# entrada
# --------------------------------------------------------------------------- #
def parse_urls(raw: str) -> list[str]:
    raw = (raw or "").strip()
    if not raw:
        return []
    if raw.startswith("["):
        return [str(u).strip() for u in json.loads(raw) if str(u).strip()]
    return [u.strip() for u in re.split(r"[\s,]+", raw) if u.strip()]


def page_index(url: str, fallback: int) -> int | None:
    """Numero de pagina segun el nombre del archivo; None si no lo trae."""
    name = url.split("?")[0].rsplit("/", 1)[-1]
    m = re.search(r"(?:page|p)[-_ ]?0*(\d{1,4})", name, re.I)
    return int(m.group(1)) if m else None


def load_input() -> dict:
    cfg: dict = {}
    ip = Path(os.environ.get("INPUT_FILE", "input.json"))
    if ip.is_file():
        try:
            cfg = json.loads(ip.read_text())
        except json.JSONDecodeError:
            cfg = {}
    for key, env in (("urls", "URLS"), ("title", "TITLE"),
                     ("expiry", "EXPIRY"), ("include_zip", "INCLUDE_ZIP")):
        if os.environ.get(env):
            cfg[key] = os.environ[env]
    return cfg


# --------------------------------------------------------------------------- #
# descarga
# --------------------------------------------------------------------------- #
def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": UA,
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        "Accept-Language": "es-PE,es;q=0.9,en;q=0.8",
        "Referer": "https://vortexscans.org/",
        "Sec-Fetch-Dest": "image",
        "Sec-Fetch-Mode": "no-cors",
        "Sec-Fetch-Site": "cross-site",
    })
    return s


def download(s: requests.Session, url: str, tries: int = 4) -> bytes:
    last = None
    for attempt in range(1, tries + 1):
        try:
            r = s.get(url, timeout=(20, 120))
            if r.status_code == 200 and len(r.content) > 512:
                if "text/html" in r.headers.get("content-type", ""):
                    raise ValueError(f"devolvio HTML ({len(r.content)}B)")
                return r.content
            last = f"HTTP {r.status_code} ({len(r.content)}B)"
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {exc}"
        if attempt < tries:
            time.sleep(1.2 * attempt)
            log(f"   reintento {attempt}/{tries - 1} {url[-45:]} -> {last}")
    raise RuntimeError(f"No se pudo descargar {url}: {last}")


def probe(blob: bytes) -> dict:
    with Image.open(io.BytesIO(blob)) as im:
        return {"format": (im.format or "?").lower(), "width": im.width,
                "height": im.height, "mode": im.mode}


# --------------------------------------------------------------------------- #
# union vertical
# --------------------------------------------------------------------------- #
def stitch(blobs: list[bytes], out_path: Path) -> dict:
    """Pega las paginas verticalmente: pixeles intactos, ancho original."""
    metas = [probe(b) for b in blobs]
    width = max(m["width"] for m in metas)
    height = sum(m["height"] for m in metas)
    has_alpha = any("A" in m["mode"] for m in metas)
    bg = (255, 255, 255, 0) if has_alpha else (255, 255, 255)
    canvas = Image.new("RGBA" if has_alpha else "RGB", (width, height), bg)

    y, mismatched = 0, 0
    for blob, m in zip(blobs, metas):
        with Image.open(io.BytesIO(blob)) as im:
            im.load()
            page = im.convert("RGBA" if has_alpha else "RGB")
        x = 0 if page.width == width else (width - page.width) // 2
        if page.width != width:
            mismatched += 1
        canvas.paste(page, (x, y))
        y += page.height
        del page

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG", compress_level=6)
    canvas.close()
    return {"width": width, "height": height,
            "mode": "RGBA" if has_alpha else "RGB",
            "mismatched_widths": mismatched, "alpha": has_alpha}


# --------------------------------------------------------------------------- #
# publicacion
# --------------------------------------------------------------------------- #
def mime_of(path: Path) -> str:
    return {".png": "image/png", ".zip": "application/zip"}.get(path.suffix.lower(),
                                                                "application/octet-stream")


def _post_file(url: str, data: dict, path: Path, timeout: int) -> str | None:
    try:
        with path.open("rb") as fh:
            r = requests.post(url, data=data, headers=UPLOAD_HEADERS,
                              files={"fileToUpload": (path.name, fh, mime_of(path))},
                              timeout=(30, timeout))
        txt = r.text.strip()
        if r.status_code == 200 and txt.startswith("http"):
            return txt
        log(f"   {url.split('/')[2]} respondio {r.status_code}: {txt[:110]!r}")
    except Exception as exc:  # noqa: BLE001
        log(f"   {url.split('/')[2]} fallo: {type(exc).__name__}: {str(exc)[:70]}")
    return None


def upload_catbox(path: Path) -> str | None:
    """catbox.moe: permanente, max 200 MB. Bloquea IPs de datacenter."""
    if path.stat().st_size > 199 * 1024 * 1024:
        return None
    return _post_file("https://catbox.moe/user/api.php", {"reqtype": "fileupload"}, path, 900)


def upload_litterbox(path: Path, expiry: str) -> str | None:
    """litterbox.catbox.moe: temporal, hasta 1 GB. Bloquea IPs de datacenter."""
    return _post_file("https://litterbox.catbox.moe/resources/internals/api.php",
                      {"reqtype": "fileupload", "time": expiry}, path, 1800)


def upload_gofile(path: Path) -> str | None:
    """gofile.io: espejo sin cuenta, archivos grandes."""
    try:
        r = requests.get("https://api.gofile.io/servers", headers=UPLOAD_HEADERS, timeout=30)
        servers = (r.json().get("data") or {}).get("servers") or []
        if not servers:
            return None
        with path.open("rb") as fh:
            r = requests.post(f"https://{servers[0]['name']}.gofile.io/contents/uploadfile",
                              headers=UPLOAD_HEADERS,
                              files={"file": (path.name, fh, mime_of(path))},
                              timeout=(30, 1800))
        data = r.json()
        if data.get("status") == "ok":
            return data["data"].get("downloadPage")
        log(f"   gofile respondio: {str(data)[:110]}")
    except Exception as exc:  # noqa: BLE001
        log(f"   gofile fallo: {type(exc).__name__}: {str(exc)[:70]}")
    return None


def _gh_ctx() -> tuple[str, str] | None:
    token = os.environ.get("GITHUB_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY")
    return (token, repo) if token and repo else None


def upload_github_release(paths: list[Path], tag: str) -> dict[str, str]:
    """Sube los archivos como assets de un release: permanente, rapido, hasta 2 GB."""
    ctx = _gh_ctx()
    if not ctx:
        return {}
    token, repo = ctx
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
         "User-Agent": UA, "X-GitHub-Api-Version": "2022-11-28"}
    api = f"https://api.github.com/repos/{repo}"
    try:
        r = requests.get(f"{api}/releases/tags/{tag}", headers=h, timeout=60)
        if r.status_code == 200:
            rel = r.json()
        else:
            r = requests.post(f"{api}/releases", headers=h, timeout=60, json={
                "tag_name": tag, "name": tag.replace("dl-", "").replace("_", " "),
                "body": "Generado por el motor de descarga y union vertical.",
                "draft": False, "prerelease": False})
            if r.status_code >= 300:
                log(f"   release no creado: {r.status_code} {r.text[:110]}")
                return {}
            rel = r.json()
        out: dict[str, str] = {}
        existing = {a["name"]: a["id"] for a in rel.get("assets", [])}
        for path in paths:
            if path.name in existing:            # reemplaza el asset anterior
                requests.delete(f"{api}/releases/assets/{existing[path.name]}",
                                headers=h, timeout=60)
            with path.open("rb") as fh:
                up = requests.post(
                    f"https://uploads.github.com/repos/{repo}/releases/{rel['id']}/assets",
                    headers={**h, "Content-Type": "application/octet-stream"},
                    params={"name": path.name}, data=fh, timeout=(30, 1800))
            if up.status_code in (200, 201):
                out[path.name] = up.json()["browser_download_url"]
                log(f"   release ok: {path.name} ({path.stat().st_size // 1048576} MB)")
            else:
                log(f"   release fallo {path.name}: {up.status_code} {up.text[:110]}")
        return out
    except Exception as exc:  # noqa: BLE001
        log(f"   release fallo: {type(exc).__name__}: {str(exc)[:80]}")
        return {}


def publish(files: list[Path], title: str, expiry: str) -> dict:
    """Publica el archivo principal y devuelve primario + espejos."""
    t = time.time()
    tag = "dl-" + re.sub(r"[^A-Za-z0-9._-]+", "-", title).lower()[:80]
    hosts: dict[str, str] = {}

    rel = upload_github_release(files, tag)
    for name, url in rel.items():
        hosts[f"github:{name}"] = url

    main_file = files[0]
    primary = rel.get(main_file.name)
    if primary:
        mirror = upload_gofile(main_file)
        if mirror:
            hosts["gofile"] = mirror
    else:
        # fuera de Actions (o si el release falla) se intenta el camino clasico
        primary = upload_litterbox(main_file, expiry) or upload_catbox(main_file)
        if primary:
            hosts["upload"] = primary

    TIMING["upload_s"] = round(time.time() - t, 1)
    mirrors = [u for u in hosts.values() if u != primary]
    return {"primary": primary, "mirrors": mirrors, "hosts": hosts}


# --------------------------------------------------------------------------- #
# un capitulo
# --------------------------------------------------------------------------- #
def auto_title(url: str, idx: int = 0, total: int = 1, base: str = "") -> str:
    """Nombre legible sacado de la URL del capitulo."""
    m = re.search(r"/(?:series|manga|comic|manhwa)/([^/?#]+)(?:/(chapter[^/?#]*))?", url)
    if m:
        name = f"{m.group(1)}__{m.group(2) or 'all'}"
    else:
        name = base or f"capitulo_{idx}"
    if total > 1 and base:
        name = f"{base}_{idx:02d}"
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")[:120] or f"capitulo_{idx}"


def process_chapter(urls: list[str], title: str, expiry: str,
                    include_zip: str, out_dir: Path) -> dict:
    """Descarga, une y publica UN capitulo. urls = pagina o lista de imagenes."""
    if isinstance(urls, str):
        urls = [urls]
    t_ch = time.time()
    timing: dict[str, float] = {"extract_s": 0.0}
    log(f"== capitulo: {title}")

    # modo pagina -> extraer con navegador real
    if len(urls) == 1 and not IMG_EXT.search(urls[0].split("?")[0]):
        t = time.time()
        sys.path.insert(0, str(Path(__file__).parent))
        from extract_pages import extract  # noqa: PLC0415
        urls = extract(urls[0])
        timing["extract_s"] = round(time.time() - t, 1)
        log(f"extraidas {len(urls)} paginas")
    if not urls:
        return {"status": "error", "title": title, "error": "no se encontro ninguna imagen"}

    # orden por numero de pagina (estable)
    indexed = sorted(enumerate(urls),
                     key=lambda p: (page_index(p[1], p[0] + 1) or (p[0] + 1), p[0]))
    urls = [u for _, u in indexed]

    # descarga + descarte de iconos (nunca de paginas reales)
    t = time.time()
    s = session()
    blobs, details, excluded = [], [], []
    for u in urls:
        blob = download(s, u)
        m = probe(blob)
        if m["width"] < MIN_SIDE or m["height"] < MIN_SIDE:
            excluded.append({"url": u, "width": m["width"], "height": m["height"]})
            log(f"  descartada (no es pagina): {m['width']}x{m['height']} {u[-45:]}")
            continue
        details.append({"page": len(details) + 1, "url": u, "format": m["format"],
                        "width": m["width"], "height": m["height"], "bytes": len(blob),
                        "sha256": hashlib.sha256(blob).hexdigest()[:16]})
        blobs.append(blob)
        log(f"  {len(details)} {len(blob) // 1024} KB  {m['width']}x{m['height']}  {m['format']}")
    timing["download_s"] = round(time.time() - t, 1)
    if not blobs:
        return {"status": "error", "title": title, "error": "todas las imagenes fueron descartadas"}

    # integridad de la numeracion
    nums = [page_index(d["url"], 0) for d in details]
    numbered = [n for n in nums if n]
    gaps: list[int] = []
    if numbered and len(numbered) == len(details):
        esperado = list(range(1, len(numbered) + 1))
        if sorted(numbered) != esperado:
            gaps = sorted(set(esperado) - set(numbered))
            log(f"AVISO: numeracion incompleta, faltan {gaps}")
    log(f"anchos: {dict(Counter(d['width'] for d in details))}")

    # union
    t = time.time()
    full = out_dir / f"{title}_FULL.png"
    geo = stitch(blobs, full)
    timing["stitch_s"] = round(time.time() - t, 1)
    log(f"unida: {geo['width']}x{geo['height']}  {full.stat().st_size / 1048576:.1f} MB")

    # zip de originales (bytes exactos del CDN, sin recompresion)
    files = [full]
    if include_zip == "1":
        zp = out_dir / f"{title}_pages.zip"
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_STORED) as zf:
            for i, (blob, d) in enumerate(zip(blobs, details), 1):
                ext = d["format"] if d["format"] in ("webp", "jpeg", "png") else "webp"
                zf.writestr(f"page_{i:03d}.{ext}", blob)
        files.append(zp)
        log(f"zip originales: {zp.stat().st_size / 1048576:.1f} MB")

    links = publish(files, title, expiry)
    zip_url = links["hosts"].get("github:" + files[1].name) if len(files) > 1 else None
    links["mirrors"] = [u for u in links["mirrors"] if u != zip_url]
    timing["total_s"] = round(time.time() - t_ch, 1)

    return {
        "status": "ok" if links["primary"] else "upload_failed",
        "title": title,
        "source": urls[0],
        "pages": len(details),
        "width": geo["width"],
        "height": geo["height"],
        "bytes": full.stat().st_size,
        "mb": round(full.stat().st_size / 1048576, 1),
        "format": "png",
        "lossless": True,
        "page_numbers_complete": not gaps,
        "missing_pages": gaps,
        "excluded_non_pages": excluded,
        "downloads": links,
        "zip_originals": zip_url,
        "timing": timing,
        "pages_detail": details,
    }


# --------------------------------------------------------------------------- #
# principal
# --------------------------------------------------------------------------- #
def main() -> int:
    cfg = load_input()
    raw = cfg.get("urls", "")
    items = raw if isinstance(raw, list) else parse_urls(str(raw))
    items = [str(u).strip() for u in items if str(u).strip()]
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", str(cfg.get("title") or "")).strip("_")
    expiry = str(cfg.get("expiry") or "72h")
    include_zip = str(cfg.get("include_zip", "1"))
    out_dir = Path(os.environ.get("OUT_DIR", "out"))
    out_dir.mkdir(parents=True, exist_ok=True)
    result_path = out_dir / "result.json"

    if not items:
        result_path.write_text(json.dumps({"status": "error", "error": "URLS vacio"}, indent=2))
        log("ERROR: URLS vacio")
        return 1

    # un capitulo (lista de imagenes) vs varios capitulos (varias paginas)
    solo_paginas = [u for u in items if not IMG_EXT.search(u.split("?")[0])]
    if len(items) > 1 and len(solo_paginas) == len(items):
        chapters = [([u], auto_title(u, i, len(items), base)) for i, u in enumerate(items, 1)]
        log(f"modo lote: {len(chapters)} capitulos")
    elif len(items) == 1 and solo_paginas:
        chapters = [([items[0]], base or auto_title(items[0]))]
    else:
        chapters = [(items, base or "chapter")]

    results = []
    for urls, title in chapters:
        try:
            results.append(process_chapter(urls, title, expiry, include_zip, out_dir))
        except Exception as exc:  # noqa: BLE001
            log(f"ERROR en {title}: {type(exc).__name__}: {exc}")
            results.append({"status": "error", "title": title,
                            "error": f"{type(exc).__name__}: {exc}"})

    ok = sum(1 for r in results if r.get("status") == "ok")
    payload: dict = {"status": "ok" if ok == len(results) else ("partial" if ok else "error")}
    if len(results) == 1:
        payload.update(results[0])
    else:
        payload["chapters"] = results
        payload["ok"] = ok
        payload["total"] = len(results)
    payload["engine_total_s"] = round(time.time() - T0, 1)
    result_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False))

    print("\n=== RESULTADO ===")
    for r in results:
        if r.get("status") == "ok":
            print(f"OK  {r['title']}  {r['pages']}p  {r['width']}x{r['height']}  "
                  f"{r['mb']} MB  -> {r['downloads']['primary']}")
        else:
            print(f"XX  {r['title']}  -> {r.get('error')}")
    print(f"\ntiempo total del motor: {payload['engine_total_s']} s")
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
