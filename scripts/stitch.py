#!/usr/bin/env python3
"""
stitch.py — motor de descarga + union vertical de capitulos.

Entrada (variables de entorno):
  URLS          lista de URLs de imagenes (una por linea / comas / JSON array)
                o UNA url de pagina de capitulo (se extrae con navegador real)
  TITLE         nombre base del archivo (ej. "DemonKing_Ch01")
  EXPIRY        tiempo de vida en litterbox: 1h | 12h | 24h | 72h  (def. 72h)
  INCLUDE_ZIP   "1" para subir tambien el ZIP con las paginas originales
  MAX_MB        tamano maximo por archivo subido (def. 950)
  OUT_DIR       carpeta de salida (def. out)

Salida:
  out/<TITLE>_FULL.png      imagen unica vertical (pixeles exactos, sin recomprimir)
  out/result.json           metadatos + enlaces de descarga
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
from pathlib import Path

import requests
from PIL import Image

Image.MAX_IMAGE_PIXELS = None  # permitir lienzos enormes

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
IMG_EXT = re.compile(r"\.(webp|jpe?g|png|avif|gif)(\?|$)", re.I)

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


def page_index(url: str, fallback: int) -> int:
    """Orden real por numero de pagina en el nombre del archivo."""
    name = url.split("?")[0].rsplit("/", 1)[-1]
    m = re.search(r"(?:page|p)[-_ ]?0*(\d{1,4})", name, re.I) or \
        re.search(r"0*(\d{1,4})", name)
    return int(m.group(1)) if m else fallback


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
                ctype = r.headers.get("content-type", "")
                if "text/html" in ctype:
                    raise ValueError(f"devolvio HTML en vez de imagen ({len(r.content)}B)")
                return r.content
            last = f"HTTP {r.status_code} ({len(r.content)}B)"
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {exc}"
        time.sleep(1.2 * attempt)
        log(f"   reintento {attempt}/{tries - 1} {url[-40:]} -> {last}")
    raise RuntimeError(f"No se pudo descargar {url}: {last}")


# --------------------------------------------------------------------------- #
# union vertical
# --------------------------------------------------------------------------- #
def stitch(blobs: list[bytes], out_path: Path) -> dict:
    """Pega las paginas verticalmente. Pixeles intactos, ancho original."""
    metas, modes = [], set()
    for blob in blobs:                       # pasada 1: metadatos (sin decodificar)
        with Image.open(io.BytesIO(blob)) as im:
            metas.append({"w": im.width, "h": im.height, "mode": im.mode})
            modes.add(im.mode)

    width = max(m["w"] for m in metas)
    height = sum(m["h"] for m in metas)
    has_alpha = any("A" in m for m in modes) or any(m in ("LA", "PA") for m in modes)
    canvas = Image.new("RGBA" if has_alpha else "RGB",
                       (width, height), (255, 255, 255, 0) if has_alpha else (255, 255, 255))
    y = 0
    mismatched = 0
    for blob, m in zip(blobs, metas):
        with Image.open(io.BytesIO(blob)) as im:
            im.load()
            page = im.convert("RGBA" if has_alpha else "RGB")
        if page.width != width:              # nunca se escala: se centra
            mismatched += 1
            x = (width - page.width) // 2
        else:
            x = 0
        canvas.paste(page, (x, y))
        y += page.height
        del page
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG", compress_level=6)
    canvas.close()
    return {"width": width, "height": height, "mode": "RGBA" if has_alpha else "RGB",
            "mismatched_widths": mismatched, "alpha": has_alpha}


# --------------------------------------------------------------------------- #
# subida
# --------------------------------------------------------------------------- #
UPLOAD_HEADERS = {"User-Agent": UA, "Accept": "*/*"}


def _post_file(url: str, data: dict, path: Path, mime: str, timeout: int) -> str | None:
    """POST multipart; devuelve la URL o None (con el motivo en el log)."""
    try:
        with path.open("rb") as fh:
            r = requests.post(url, data=data, headers=UPLOAD_HEADERS,
                              files={"fileToUpload": (path.name, fh, mime)},
                              timeout=(30, timeout))
        txt = r.text.strip()
        if r.status_code == 200 and txt.startswith("http"):
            return txt
        log(f"   {url.split('/')[2]} respondio {r.status_code}: {txt[:120]!r}")
        return None
    except Exception as exc:  # noqa: BLE001
        log(f"   {url.split('/')[2]} fallo: {type(exc).__name__}: {str(exc)[:80]}")
        return None


def mime_of(path: Path) -> str:
    return "image/png" if path.suffix.lower() == ".png" else "application/zip"


def upload_catbox(path: Path) -> str | None:
    """catbox.moe: permanente, max 200 MB."""
    if path.stat().st_size > 199 * 1024 * 1024:
        log("   catbox omitido: supera 200 MB")
        return None
    return _post_file("https://catbox.moe/user/api.php", {"reqtype": "fileupload"},
                      path, mime_of(path), 900)


def upload_litterbox(path: Path, expiry: str) -> str | None:
    """litterbox.catbox.moe: temporal, hasta 1 GB."""
    return _post_file("https://litterbox.catbox.moe/resources/internals/api.php",
                      {"reqtype": "fileupload", "time": expiry},
                      path, mime_of(path), 1800)


def upload_0x0(path: Path) -> str | None:
    """0x0.st: ultimo recurso (512 MB)."""
    try:
        with path.open("rb") as fh:
            r = requests.post("https://0x0.st", headers=UPLOAD_HEADERS,
                              files={"file": (path.name, fh, mime_of(path))},
                              timeout=(30, 900))
        txt = r.text.strip()
        return txt if txt.startswith("http") else None
    except Exception as exc:  # noqa: BLE001
        log(f"   0x0.st fallo: {type(exc).__name__}")
        return None


def publish(path: Path, expiry: str) -> dict:
    """Sube a todos los hosts posibles; el primero que responde es el primario."""
    t = time.time()
    links: dict[str, str] = {}
    lb = upload_litterbox(path, expiry)
    if lb:
        links["litterbox"] = lb
    cb = upload_catbox(path)
    if cb:
        links["catbox"] = cb
    if not links:
        z = upload_0x0(path)
        if z:
            links["0x0"] = z
    TIMING["upload_s"] = round(time.time() - t, 1)
    primary = links.get("catbox") or links.get("litterbox") or links.get("0x0")
    return {"primary": primary, "mirrors": [v for k, v in links.items() if v != primary],
            "hosts": links}


# --------------------------------------------------------------------------- #
# principal
# --------------------------------------------------------------------------- #
def load_input() -> dict:
    """input.json (lo escribe prepare_input.py) manda; las env vars son respaldo."""
    cfg = {}
    ip = Path(os.environ.get("INPUT_FILE", "input.json"))
    if ip.is_file():
        try:
            cfg = json.loads(ip.read_text())
        except json.JSONDecodeError:
            cfg = {}
    if os.environ.get("URLS"):
        cfg["urls"] = os.environ["URLS"]
    if os.environ.get("TITLE"):
        cfg["title"] = os.environ["TITLE"]
    if os.environ.get("EXPIRY"):
        cfg["expiry"] = os.environ["EXPIRY"]
    if os.environ.get("INCLUDE_ZIP"):
        cfg["include_zip"] = os.environ["INCLUDE_ZIP"]
    return cfg


def main() -> int:
    cfg = load_input()
    raw = cfg.get("urls", "")
    urls = raw if isinstance(raw, list) else parse_urls(str(raw))
    urls = [str(u).strip() for u in urls if str(u).strip()]
    title = re.sub(r"[^A-Za-z0-9._-]+", "_", str(cfg.get("title") or "chapter")).strip("_") or "chapter"
    expiry = str(cfg.get("expiry") or "72h")
    include_zip = str(cfg.get("include_zip", "1"))
    out_dir = Path(os.environ.get("OUT_DIR", "out"))
    out_dir.mkdir(parents=True, exist_ok=True)
    result_path = out_dir / "result.json"

    def fail(msg: str) -> int:
        log(f"ERROR: {msg}")
        result_path.write_text(json.dumps({"status": "error", "error": msg}, indent=2))
        return 1

    if not urls:
        return fail("URLS vacio")

    # modo pagina -> extraer con navegador real
    if len(urls) == 1 and not IMG_EXT.search(urls[0].split("?")[0]):
        log(f"modo pagina: {urls[0]}")
        t = time.time()
        sys.path.insert(0, str(Path(__file__).parent))
        from extract_pages import extract  # noqa: PLC0415
        urls = extract(urls[0])
        TIMING["extract_s"] = round(time.time() - t, 1)
        log(f"extraidas {len(urls)} paginas")
    else:
        TIMING["extract_s"] = 0.0

    if not urls:
        return fail("no se encontro ninguna imagen")

    # orden por numero de pagina (estable)
    indexed = sorted(enumerate(urls), key=lambda p: (page_index(p[1], p[0] + 1), p[0]))
    urls = [u for _, u in indexed]

    # descarga
    t = time.time()
    s = session()
    blobs, details = [], []
    for i, u in enumerate(urls, 1):
        blob = download(s, u)
        with Image.open(io.BytesIO(blob)) as im:
            details.append({"page": i, "url": u, "format": (im.format or "?").lower(),
                            "width": im.width, "height": im.height, "bytes": len(blob),
                            "sha256": hashlib.sha256(blob).hexdigest()[:16]})
        blobs.append(blob)
        log(f"  {i}/{len(urls)} {len(blob) // 1024} KB  {details[-1]['width']}x{details[-1]['height']}  {details[-1]['format']}")
    TIMING["download_s"] = round(time.time() - t, 1)

    # union
    t = time.time()
    full = out_dir / f"{title}_FULL.png"
    geo = stitch(blobs, full)
    TIMING["stitch_s"] = round(time.time() - t, 1)
    log(f"unida: {geo['width']}x{geo['height']}  {full.stat().st_size / 1048576:.1f} MB")

    # zip de originales (bytes exactos del CDN)
    zip_link = None
    if include_zip == "1":
        zp = out_dir / f"{title}_pages.zip"
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_STORED) as zf:   # STORED = sin recomprimir
            for i, (blob, d) in enumerate(zip(blobs, details), 1):
                ext = d["format"] if d["format"] in ("webp", "jpeg", "png") else "webp"
                zf.writestr(f"page_{i:03d}.{ext}", blob)
        log(f"zip originales: {zp.stat().st_size / 1048576:.1f} MB")
        zip_link = upload_litterbox(zp, expiry) or upload_catbox(zp)

    # subida
    links = publish(full, expiry)
    TIMING["total_s"] = round(time.time() - T0, 1)

    result = {
        "status": "ok" if links["primary"] else "upload_failed",
        "title": title,
        "source": urls[0],
        "pages": len(urls),
        "width": geo["width"],
        "height": geo["height"],
        "bytes": full.stat().st_size,
        "mb": round(full.stat().st_size / 1048576, 1),
        "format": "png",
        "lossless": True,
        "downloads": links,
        "zip_originals": zip_link,
        "timing": TIMING,
        "pages_detail": details,
    }
    result_path.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    log(f"LISTO -> {links['primary']}")
    print("\n=== RESULT JSON ===")
    print(json.dumps({k: result[k] for k in
                      ("status", "title", "pages", "width", "height", "mb", "downloads",
                       "zip_originals", "timing")}, indent=2, ensure_ascii=False))
    return 0 if links["primary"] else 1


if __name__ == "__main__":
    sys.exit(main())
