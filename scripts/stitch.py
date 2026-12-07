#!/usr/bin/env python3
"""
stitch.py — motor de descarga + union vertical de capitulos.

Entrada (input.json lo escribe prepare_input.py; las env vars son respaldo):
  urls      URL de capitulo (una o varias = lote) o lista de URLs de imagenes
  title     nombre base del archivo
  kind      auto | chapter | chapters | images   (desambigua el lote)
  cookies   "a=1; b=2" para sitios que exigen sesion
  headers   JSON {"Referer": "...", "Authorization": "..."} para sitios con token
  expiry    vida del enlace temporal (1h|12h|24h|72h) si se usa litterbox

Salida:
  out/<TITLE>_FULL.png    UNA imagen vertical por capitulo, pixeles exactos
  out/result.json         enlaces, medidas, integridad y tiempos
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import requests
from PIL import Image

Image.MAX_IMAGE_PIXELS = None  # lienzos enormes permitidos

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
IMG_EXT = re.compile(r"\.(webp|jpe?g|png|avif|gif)(\?|$)", re.I)
UPLOAD_HEADERS = {"User-Agent": UA, "Accept": "*/*"}
MIN_SIDE = 400      # una pagina real de manhwa nunca mide menos que esto
T0 = time.time()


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


def parse_cookies(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for parte in (raw or "").split(";"):
        if "=" in parte:
            k, v = parte.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def load_input() -> dict:
    cfg: dict = {}
    ip = Path(os.environ.get("INPUT_FILE", "input.json"))
    if ip.is_file():
        try:
            cfg = json.loads(ip.read_text())
        except json.JSONDecodeError:
            cfg = {}
    for key, env in (("urls", "URLS"), ("title", "TITLE"), ("kind", "KIND"),
                     ("cookies", "COOKIES"), ("headers", "HEADERS"), ("expiry", "EXPIRY")):
        if os.environ.get(env):
            cfg[key] = os.environ[env]
    if isinstance(cfg.get("headers"), str) and cfg["headers"].strip().startswith("{"):
        try:
            cfg["headers"] = json.loads(cfg["headers"])
        except json.JSONDecodeError:
            cfg["headers"] = {}
    return cfg


def page_index(url: str, fallback: int) -> int | None:
    """Numero de pagina segun el nombre del archivo; None si no lo trae."""
    name = url.split("?")[0].rsplit("/", 1)[-1]
    m = re.search(r"(?:page|p)[-_ ]?0*(\d{1,4})", name, re.I)
    return int(m.group(1)) if m else None


# --------------------------------------------------------------------------- #
# descarga
# --------------------------------------------------------------------------- #
def variantes(cfg: dict, url: str) -> list[dict]:
    """Cabeceras a probar: navegador normal, mismo origen y sin referer."""
    base = {"User-Agent": UA,
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
            "Accept-Language": "es-PE,es;q=0.9,en;q=0.8"}
    origen = f"{urlsplit(url).scheme}://{urlsplit(url).netloc}"
    v = [
        {**base, "Referer": cfg.get("referer") or origen + "/",
         "Sec-Fetch-Dest": "image", "Sec-Fetch-Mode": "no-cors",
         "Sec-Fetch-Site": "cross-site"},
        {**base, "Referer": origen + "/",
         "Sec-Fetch-Dest": "image", "Sec-Fetch-Mode": "no-cors",
         "Sec-Fetch-Site": "same-origin"},
        {**base},
    ]
    extra = cfg.get("headers") or {}
    return [{**vi, **extra} for vi in v]


def session(cfg: dict) -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": UA})
    galletas = parse_cookies(cfg.get("cookies", ""))
    if galletas:
        for host in {urlsplit(u).netloc for u in cfg.get("_hosts", []) if u}:
            s.cookies.update({k: v for k, v in galletas.items()})
    return s


def download(s: requests.Session, url: str, cfg: dict, tries: int = 3) -> bytes:
    ultimo = None
    for vi, cab in enumerate(variantes(cfg, url)):
        for intento in range(1, tries + 1):
            try:
                r = s.get(url, headers=cab, timeout=(20, 120))
                if r.status_code == 200 and len(r.content) > 512:
                    if "text/html" in r.headers.get("content-type", ""):
                        raise ValueError(f"devolvio HTML ({len(r.content)}B)")
                    return r.content
                ultimo = f"HTTP {r.status_code} ({len(r.content)}B)"
                if r.status_code in (401, 403, 404, 410):
                    break                      # probar la siguiente variante
            except Exception as exc:  # noqa: BLE001
                ultimo = f"{type(exc).__name__}: {exc}"
            time.sleep(1.2 * intento)
        log(f"   variante {vi + 1} fallo en {url[-45:]}: {ultimo}")
    raise RuntimeError(f"No se pudo descargar {url}: {ultimo}")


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

    y, distintos = 0, 0
    for blob, m in zip(blobs, metas):
        with Image.open(io.BytesIO(blob)) as im:
            im.load()
            page = im.convert("RGBA" if has_alpha else "RGB")
        if page.width != width:
            distintos += 1
        canvas.paste(page, (0 if page.width == width else (width - page.width) // 2, y))
        y += page.height
        del page

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG", compress_level=3)
    canvas.close()
    return {"width": width, "height": height, "mismatched_widths": distintos}


# --------------------------------------------------------------------------- #
# publicacion
# --------------------------------------------------------------------------- #
def mime_of(path: Path) -> str:
    return "image/png" if path.suffix.lower() == ".png" else "application/octet-stream"


def _post_file(url: str, data: dict, path: Path, timeout: int) -> str | None:
    try:
        with path.open("rb") as fh:
            r = requests.post(url, data=data, headers=UPLOAD_HEADERS,
                              files={"fileToUpload": (path.name, fh, mime_of(path))},
                              timeout=(30, timeout))
        txt = r.text.strip()
        if r.status_code == 200 and txt.startswith("http"):
            return txt
        log(f"   {url.split('/')[2]} respondio {r.status_code}: {txt[:100]!r}")
    except Exception as exc:  # noqa: BLE001
        log(f"   {url.split('/')[2]} fallo: {type(exc).__name__}: {str(exc)[:70]}")
    return None


def upload_catbox(path: Path) -> str | None:
    """catbox.moe: permanente, 200 MB. Rechaza IPs de datacenter (412)."""
    if path.stat().st_size > 199 * 1024 * 1024:
        return None
    return _post_file("https://catbox.moe/user/api.php", {"reqtype": "fileupload"}, path, 900)


def upload_litterbox(path: Path, expiry: str) -> str | None:
    """litterbox: temporal, 1 GB. Rechaza IPs de datacenter (412)."""
    return _post_file("https://litterbox.catbox.moe/resources/internals/api.php",
                      {"reqtype": "fileupload", "time": expiry}, path, 1800)


def upload_0xl1r(path: Path) -> str | None:
    """0xl1r.cfd: enlace CRUDO (bytes del archivo, no una pagina). Verificado."""
    try:
        with path.open("rb") as fh:
            r = requests.post("https://0xl1r.cfd/upload", headers=UPLOAD_HEADERS,
                              files={"file": (path.name, fh, mime_of(path))},
                              timeout=(30, 1800))
        d = r.json()
        enlace = d.get("link")
        if r.status_code == 200 and isinstance(enlace, str) and enlace.startswith("http"):
            log(f"   0xl1r ok: {enlace}")
            return enlace
        log(f"   0xl1r respondio {r.status_code}: {str(d)[:100]}")
    except Exception as exc:  # noqa: BLE001
        log(f"   0xl1r fallo: {type(exc).__name__}: {str(exc)[:70]}")
    return None


def upload_pomf(path: Path) -> str | None:
    """pomf.lain.la: enlace CRUDO, acepta archivos grandes. Verificado."""
    try:
        with path.open("rb") as fh:
            r = requests.post("https://pomf.lain.la/upload.php", headers=UPLOAD_HEADERS,
                              files={"files[]": (path.name, fh, mime_of(path))},
                              timeout=(30, 1800))
        d = r.json()
        archivos = d.get("files") or []
        if d.get("success") and archivos:
            enlace = archivos[0].get("url")
            log(f"   pomf ok: {enlace}")
            return enlace
        log(f"   pomf respondio {r.status_code}: {str(d)[:100]}")
    except Exception as exc:  # noqa: BLE001
        log(f"   pomf fallo: {type(exc).__name__}: {str(exc)[:70]}")
    return None


def upload_github_release(path: Path, tag: str) -> str | None:
    """Asset de un Release: permanente, CDN rapido, hasta 2 GB. Primario."""
    token = os.environ.get("GITHUB_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not (token and repo):
        return None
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
                log(f"   release no creado: {r.status_code} {r.text[:100]}")
                return None
            rel = r.json()
        for a in rel.get("assets", []):
            if a["name"] == path.name:
                requests.delete(f"{api}/releases/assets/{a['id']}", headers=h, timeout=60)
        with path.open("rb") as fh:
            up = requests.post(
                f"https://uploads.github.com/repos/{repo}/releases/{rel['id']}/assets",
                headers={**h, "Content-Type": "application/octet-stream"},
                params={"name": path.name}, data=fh, timeout=(30, 1800))
        if up.status_code in (200, 201):
            return up.json()["browser_download_url"]
        log(f"   release fallo: {up.status_code} {up.text[:100]}")
    except Exception as exc:  # noqa: BLE001
        log(f"   release fallo: {type(exc).__name__}: {str(exc)[:80]}")
    return None


def publish(path: Path, title: str, expiry: str) -> dict:
    """Enlace directo y respaldo permanente, subidos a la vez."""
    t = time.time()
    tag = "dl-" + re.sub(r"[^A-Za-z0-9._-]+", "-", title).lower()[:80]
    forzado = (os.environ.get("HOST") or "auto").strip().lower()
    directos = {"0xl1r": upload_0xl1r, "pomf": upload_pomf}
    orden = ([directos[forzado]] if forzado in directos
             else [upload_0xl1r, upload_pomf])
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_respaldo = pool.submit(upload_github_release, path, tag)
        primario = None
        for subir in orden:
            primario = subir(path)
            if primario:
                break
        respaldo = f_respaldo.result()
    if not primario:
        primario = respaldo or upload_litterbox(path, expiry) or upload_catbox(path)
    TIMING["upload_s"] = round(time.time() - t, 1)
    return {"primary": primario,
            "mirror": respaldo if respaldo != primario else None}


TIMING: dict[str, float] = {}


# --------------------------------------------------------------------------- #
# un capitulo
# --------------------------------------------------------------------------- #
def auto_title(url: str, idx: int = 0, total: int = 1, base: str = "") -> str:
    m = re.search(r"/(?:series|manga|comic|manhwa)/([^/?#]+)(?:/(chapter[^/?#]*))?", url)
    nombre = f"{m.group(1)}__{m.group(2) or 'all'}" if m else (base or f"capitulo_{idx}")
    if total > 1 and base:
        nombre = f"{base}_{idx:02d}"
    return re.sub(r"[^A-Za-z0-9._-]+", "_", nombre).strip("_")[:120] or f"capitulo_{idx}"


def process_chapter(urls: list[str], title: str, cfg: dict, out_dir: Path) -> dict:
    """Descarga, une y publica UN capitulo. urls = pagina o lista de imagenes."""
    if isinstance(urls, str):
        urls = [urls]
    t_ch = time.time()
    timing = {"extract_s": 0.0}
    log(f"== capitulo: {title}")

    if len(urls) == 1 and not IMG_EXT.search(urls[0].split("?")[0]):
        t = time.time()
        sys.path.insert(0, str(Path(__file__).parent))
        from extract_pages import extract  # noqa: PLC0415
        urls = extract(urls[0], cfg.get("cookies", ""), cfg.get("headers") or {})
        timing["extract_s"] = round(time.time() - t, 1)
        log(f"extraidas {len(urls)} paginas")
    if not urls:
        return {"status": "error", "title": title, "error": "no se encontro ninguna imagen"}

    indexed = sorted(enumerate(urls),
                     key=lambda p: (page_index(p[1], p[0] + 1) or (p[0] + 1), p[0]))
    urls = [u for _, u in indexed]

    cfg["_hosts"] = urls
    t = time.time()
    s = session(cfg)
    blobs, details, excluidas = [], [], []
    for u in urls:
        blob = download(s, u, cfg)
        m = probe(blob)
        if m["width"] < MIN_SIDE or m["height"] < MIN_SIDE:
            excluidas.append({"url": u, "width": m["width"], "height": m["height"]})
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

    nums = [page_index(d["url"], 0) for d in details]
    numeradas = [n for n in nums if n]
    huecos: list[int] = []
    if numeradas and len(numeradas) == len(details):
        esperado = list(range(1, len(numeradas) + 1))
        if sorted(numeradas) != esperado:
            huecos = sorted(set(esperado) - set(numeradas))
            log(f"AVISO: numeracion incompleta, faltan {huecos}")
    log(f"anchos: {dict(Counter(d['width'] for d in details))}")

    t = time.time()
    full = out_dir / f"{title}_FULL.png"
    geo = stitch(blobs, full)
    timing["stitch_s"] = round(time.time() - t, 1)
    log(f"unida: {geo['width']}x{geo['height']}  {full.stat().st_size / 1048576:.1f} MB")

    links = publish(full, title, cfg.get("expiry", "72h"))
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
        "page_numbers_complete": not huecos,
        "missing_pages": huecos,
        "excluded_non_pages": excluidas,
        "link": links["primary"],
        "mirror": links["mirror"],
        "timing": timing,
        "pages_detail": details,
    }


# --------------------------------------------------------------------------- #
# principal
# --------------------------------------------------------------------------- #
def repartir(items: list[str], kind: str, base: str) -> list[tuple[list[str], str]]:
    """Decide que es cada cosa: lista de imagenes (1 capitulo) o N capitulos."""
    paginas = [u for u in items if not IMG_EXT.search(u.split("?")[0])]
    imagenes = [u for u in items if IMG_EXT.search(u.split("?")[0])]

    if kind == "images" or (kind == "auto" and not paginas):
        return [(imagenes or items, base or "chapter")]
    if kind == "chapter" or (kind == "auto" and len(paginas) == 1):
        if len(paginas) > 1:
            log("AVISO: kind=chapter con varias URLs; se usa solo la primera")
        return [([paginas[0]], base or auto_title(paginas[0]))]
    # kind == "chapters" o auto con varias paginas -> un capitulo por URL
    return [([u], auto_title(u, i, len(paginas), base)) for i, u in enumerate(paginas, 1)]


def main() -> int:
    cfg = load_input()
    raw = cfg.get("urls", "")
    items = raw if isinstance(raw, list) else parse_urls(str(raw))
    items = [str(u).strip() for u in items if str(u).strip()]
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", str(cfg.get("title") or "")).strip("_")
    out_dir = Path(os.environ.get("OUT_DIR", "out"))
    out_dir.mkdir(parents=True, exist_ok=True)
    result_path = out_dir / "result.json"

    if not items:
        result_path.write_text(json.dumps({"status": "error", "error": "URLS vacio"}, indent=2))
        log("ERROR: URLS vacio")
        return 1

    capitulos = repartir(items, str(cfg.get("kind") or "auto"), base)
    log(f"a procesar: {len(capitulos)} capitulo(s)")

    resultados = []
    for urls, title in capitulos:
        try:
            resultados.append(process_chapter(urls, title, cfg, out_dir))
        except Exception as exc:  # noqa: BLE001
            log(f"ERROR en {title}: {type(exc).__name__}: {exc}")
            resultados.append({"status": "error", "title": title,
                               "error": f"{type(exc).__name__}: {exc}"})

    ok = sum(1 for r in resultados if r.get("status") == "ok")
    payload: dict = {"status": "ok" if ok == len(resultados) else ("partial" if ok else "error")}
    if len(resultados) == 1:
        payload.update(resultados[0])
    else:
        payload.update({"chapters": resultados, "ok": ok, "total": len(resultados)})
    payload["engine_total_s"] = round(time.time() - T0, 1)
    result_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False))

    print("\n=== RESULTADO ===")
    for r in resultados:
        if r.get("status") == "ok":
            print(f"OK  {r['title']}  {r['pages']}p  {r['width']}x{r['height']}  "
                  f"{r['mb']} MB\n    {r['link']}")
        else:
            print(f"XX  {r['title']}  -> {r.get('error')}")
    print(f"\ntiempo total del motor: {payload['engine_total_s']} s")
    return 0 if ok == len(resultados) else 1


if __name__ == "__main__":
    sys.exit(main())
