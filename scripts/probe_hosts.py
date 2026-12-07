#!/usr/bin/env python3
"""
probe_hosts.py — prueba que alojadores aceptan subidas DESDE GitHub Actions.

Sube un PNG pequeño a cada host y reporta: estado, tiempo y URL devuelta.
Sirve para decidir el alojador primario con evidencia, no por suposicion.
"""
from __future__ import annotations

import io
import json
import time

import requests
from PIL import Image

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
H = {"User-Agent": UA, "Accept": "*/*"}


def muestra() -> bytes:
    img = Image.new("RGB", (900, 900), (30, 30, 40))
    for x in range(900):
        for y in range(0, 900, 90):
            img.putpixel((x, y), (240, 200, 60))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def probar(nombre: str, fn) -> dict:
    t = time.time()
    try:
        url, detalle = fn()
    except Exception as exc:  # noqa: BLE001
        url, detalle = None, f"{type(exc).__name__}: {str(exc)[:120]}"
    return {"host": nombre, "ok": bool(url), "url": url, "detalle": detalle,
            "s": round(time.time() - t, 1)}


def litterbox(blob: bytes):
    r = requests.post("https://litterbox.catbox.moe/resources/internals/api.php",
                      data={"reqtype": "fileupload", "time": "72h"}, headers=H,
                      files={"fileToUpload": ("probe.png", blob, "image/png")}, timeout=(20, 120))
    txt = r.text.strip()
    return (txt if r.status_code == 200 and txt.startswith("http") else None,
            f"HTTP {r.status_code}: {txt[:90]}")


def catbox(blob: bytes):
    r = requests.post("https://catbox.moe/user/api.php", data={"reqtype": "fileupload"},
                      headers=H, files={"fileToUpload": ("probe.png", blob, "image/png")},
                      timeout=(20, 120))
    txt = r.text.strip()
    return (txt if r.status_code == 200 and txt.startswith("http") else None,
            f"HTTP {r.status_code}: {txt[:90]}")


def pixeldrain(blob: bytes):
    r = requests.post("https://pixeldrain.com/api/file", headers=H,
                      files={"file": ("probe.png", blob, "image/png")}, timeout=(20, 120))
    d = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code in (200, 201) and d.get("id"):
        return (f"https://pixeldrain.com/api/file/{d['id']}?download",
                f"HTTP {r.status_code} id={d['id']}")
    return None, f"HTTP {r.status_code}: {r.text[:90]}"


def tempsh(blob: bytes):
    r = requests.post("https://temp.sh/upload", headers=H,
                      files={"file": ("probe.png", blob, "image/png")}, timeout=(20, 120))
    txt = r.text.strip()
    return (txt if r.status_code == 200 and txt.startswith("http") else None,
            f"HTTP {r.status_code}: {txt[:90]}")


def tmpfiles(blob: bytes):
    r = requests.post("https://tmpfiles.org/api/v1/upload", headers=H,
                      files={"file": ("probe.png", blob, "image/png")}, timeout=(20, 120))
    d = r.json().get("data", {}) if "json" in r.headers.get("content-type", "") else {}
    u = d.get("url")
    if u:
        return u.replace("tmpfiles.org/", "tmpfiles.org/dl/"), f"HTTP {r.status_code} {u}"
    return None, f"HTTP {r.status_code}: {r.text[:90]}"


def uguu(blob: bytes):
    r = requests.post("https://uguu.se/upload?output=text", headers=H,
                      files={"files[]": ("probe.png", blob, "image/png")}, timeout=(20, 120))
    txt = r.text.strip()
    return (txt if r.status_code == 200 and txt.startswith("http") else None,
            f"HTTP {r.status_code}: {txt[:90]}")


def bashupload(blob: bytes):
    r = requests.post("https://bashupload.com/", headers=H,
                      files={"file": ("probe.png", blob, "image/png")}, timeout=(20, 120))
    txt = r.text
    for linea in txt.splitlines():
        if "https://bashupload.com/" in linea and "download" in linea:
            return linea.split()[-1] + "?download=1", f"HTTP {r.status_code}"
    return None, f"HTTP {r.status_code}: {txt[:90]}"


def x0(blob: bytes):
    r = requests.post("https://0x0.st", headers=H,
                      files={"file": ("probe.png", blob, "image/png")}, timeout=(20, 120))
    txt = r.text.strip()
    return (txt if r.status_code == 200 and txt.startswith("http") else None,
            f"HTTP {r.status_code}: {txt[:90]}")


def envs(blob: bytes):
    r = requests.post("https://envs.sh", headers=H,
                      files={"file": ("probe.png", blob, "image/png")}, timeout=(20, 120))
    txt = r.text.strip()
    return (txt if r.status_code == 200 and txt.startswith("http") else None,
            f"HTTP {r.status_code}: {txt[:90]}")


def gofile(blob: bytes):
    r = requests.get("https://api.gofile.io/servers", headers=H, timeout=30)
    servers = (r.json().get("data") or {}).get("servers") or []
    if not servers:
        return None, "sin servidores"
    r = requests.post(f"https://{servers[0]['name']}.gofile.io/contents/uploadfile", headers=H,
                      files={"file": ("probe.png", blob, "image/png")}, timeout=(20, 120))
    d = r.json()
    if d.get("status") == "ok":
        return d["data"].get("downloadPage"), "ok"
    return None, str(d)[:90]


def main() -> None:
    blob = muestra()
    pruebas = [("litterbox", litterbox), ("catbox", catbox), ("pixeldrain", pixeldrain),
               ("temp.sh", tempsh), ("tmpfiles", tmpfiles), ("uguu.se", uguu),
               ("bashupload", bashupload), ("0x0.st", x0), ("envs.sh", envs),
               ("gofile", gofile)]
    filas = [probar(n, lambda f=f: f(blob)) for n, f in pruebas]
    print(f"{'HOST':<14}{'OK':<5}{'s':<7}DETALLE")
    for f in filas:
        print(f"{f['host']:<14}{'SI' if f['ok'] else 'NO':<5}{f['s']:<7}{f['detalle'][:70]}")
        if f["url"]:
            print(f"    -> {f['url']}")
    print("\nJSON:" + json.dumps(filas, indent=2))


if __name__ == "__main__":
    main()
