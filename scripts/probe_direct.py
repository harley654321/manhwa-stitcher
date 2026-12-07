#!/usr/bin/env python3
"""
probe_direct.py — prueba alojadores y exige ENLACE DIRECTO de verdad.

Para cada host: sube el archivo real, toma el enlace devuelto y lo descarga.
Solo cuenta como bueno si la descarga es HTTP 200, content-type de archivo,
y el sha256 coincide byte a byte con el original. Una pagina HTML con visor
no pasa la prueba.

Uso: python3 probe_direct.py /ruta/archivo.png
"""
from __future__ import annotations

import hashlib
import json
import sys
import time

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
H = {"User-Agent": UA, "Accept": "*/*"}


def sha256_de(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def subir_kappa(base: str):
    def fn(path):
        with path.open("rb") as fh:
            r = requests.post(f"{base}/api/upload", headers=H,
                              files={"file": (path.name, fh, "image/png")},
                              timeout=(30, 1800))
        try:
            d = r.json()
        except ValueError:
            return None, f"HTTP {r.status_code}: {r.text[:90]}"
        return d.get("link"), f"HTTP {r.status_code} {str(d)[:90]}"
    return fn


def subir_simple(base: str, campo: str = "file", ruta_link: str = ""):
    def fn(path):
        with path.open("rb") as fh:
            r = requests.post(f"{base}/upload", headers=H,
                              files={campo: (path.name, fh, "image/png")},
                              timeout=(30, 1800))
        txt = r.text.strip()
        try:
            d = r.json()
        except ValueError:
            return None, f"HTTP {r.status_code}: {txt[:90]}"
        for clave in ("link", "url", "download", "direct", "file"):
            if isinstance(d.get(clave), str) and d[clave].startswith("http"):
                return d[clave], f"HTTP {r.status_code}"
        ident = d.get("id") or (d.get("data") or {}).get("id")
        if ident and ruta_link:
            return f"{base}{ruta_link.format(id=ident)}", f"HTTP {r.status_code} id={ident}"
        return None, f"HTTP {r.status_code}: {txt[:90]}"
    return fn


def subir_tmpfiles(path):
    with path.open("rb") as fh:
        r = requests.post("https://tmpfiles.org/api/v1/upload", headers=H,
                          files={"file": (path.name, fh, "image/png")}, timeout=(30, 900))
    try:
        u = r.json()["data"]["url"]
    except (ValueError, KeyError):
        return None, f"HTTP {r.status_code}: {r.text[:90]}"
    return u.replace("tmpfiles.org/", "tmpfiles.org/dl/"), f"HTTP {r.status_code}"


def subir_fileditch(path):
    with path.open("rb") as fh:
        r = requests.post("https://fileditch.com/upload.php", headers=H,
                          files={"files[]": (path.name, fh, "image/png")}, timeout=(30, 1800))
    try:
        d = r.json()
        if d.get("success") and d.get("files"):
            return d["files"][0]["url"], f"HTTP {r.status_code}"
        return None, f"HTTP {r.status_code}: {str(d)[:90]}"
    except ValueError:
        return None, f"HTTP {r.status_code}: {r.text[:90]}"


def subir_buzzheavier(path):
    with path.open("rb") as fh:
        r = requests.put(f"https://w.buzzheavier.com/{path.name}", headers=H, data=fh,
                         timeout=(30, 1800))
    try:
        d = r.json()
        ident = (d.get("data") or {}).get("id")
        if ident:
            return f"https://buzzheavier.com/{ident}", f"HTTP {r.status_code}"
        return None, f"HTTP {r.status_code}: {str(d)[:90]}"
    except ValueError:
        return None, f"HTTP {r.status_code}: {r.text[:90]}"


def subir_oshi(path):
    with path.open("rb") as fh:
        r = requests.put("https://oshi.at", headers=H, data=fh, timeout=(30, 1800))
    txt = r.text.strip()
    for linea in txt.splitlines():
        if linea.startswith("https://"):
            return linea.split()[0], f"HTTP {r.status_code}"
    return None, f"HTTP {r.status_code}: {txt[:90]}"


def subir_filebin(path):
    bin_id = "stitch-" + hashlib.sha1(str(time.time()).encode()).hexdigest()[:10]
    with path.open("rb") as fh:
        r = requests.post(f"https://filebin.net/{bin_id}/{path.name}", headers=H, data=fh,
                          timeout=(30, 1800))
    if r.status_code in (200, 201):
        return f"https://filebin.net/{bin_id}/{path.name}", f"HTTP {r.status_code} bin={bin_id}"
    return None, f"HTTP {r.status_code}: {r.text[:90]}"


def subir_uguu(path):
    with path.open("rb") as fh:
        r = requests.post("https://uguu.se/upload?output=text", headers=H,
                          files={"files[]": (path.name, fh, "image/png")}, timeout=(30, 900))
    txt = r.text.strip()
    return (txt if r.status_code == 200 and txt.startswith("http") else None,
            f"HTTP {r.status_code}: {txt[:90]}")


def subir_x0at(path):
    with path.open("rb") as fh:
        r = requests.post("https://x0.at", headers=H,
                          files={"file": (path.name, fh, "image/png")}, timeout=(30, 900))
    txt = r.text.strip()
    return (txt if r.status_code == 200 and txt.startswith("http") else None,
            f"HTTP {r.status_code}: {txt[:90]}")


def subir_archiveteam(path):
    with path.open("rb") as fh:
        r = requests.post("https://transfer.archivete.am", headers=H,
                          files={"file": (path.name, fh, "image/png")}, timeout=(30, 1800))
    txt = r.text.strip()
    return (txt if r.status_code == 200 and txt.startswith("http") else None,
            f"HTTP {r.status_code}: {txt[:90]}")


HOSTS = [
    ("potat.irish", subir_kappa("https://potat.irish")),
    ("kappalol.com", subir_kappa("https://kappalol.com")),
    ("kappa.gay", subir_kappa("https://kappa.gay")),
    ("kappa.soy", subir_kappa("https://kappa.soy")),
    ("gachi.gay", subir_kappa("https://gachi.gay")),
    ("potat.gay", subir_kappa("https://potat.gay")),
    ("femboy.beauty", subir_kappa("https://femboy.beauty")),
    ("agraelus.gay", subir_kappa("https://agraelus.gay")),
    ("i.spanix.team", subir_kappa("https://i.spanix.team")),
    ("0xl1r.cfd", subir_simple("https://0xl1r.cfd", ruta_link="/{id}")),
    ("noikcloud.xyz", subir_simple("https://noikcloud.xyz", ruta_link="/{id}")),
    ("img.xyli.eu", subir_simple("https://img.xyli.eu", ruta_link="/raw/{id}")),
    ("tmpfiles.org", subir_tmpfiles),
    ("fileditch.com", subir_fileditch),
    ("buzzheavier.com", subir_buzzheavier),
    ("oshi.at", subir_oshi),
    ("filebin.net", subir_filebin),
    ("uguu.se", subir_uguu),
    ("x0.at", subir_x0at),
    ("transfer.archivete.am", subir_archiveteam),
]


def verificar(url: str, sha_original: str, peso: int) -> dict:
    """Descarga el enlace y comprueba que sean los bytes crudos, no una pagina."""
    t = time.time()
    try:
        r = requests.get(url, headers=H, timeout=(30, 900), stream=True)
        if r.status_code != 200:
            return {"directo": False, "motivo": f"HTTP {r.status_code}"}
        ctype = r.headers.get("content-type", "")
        h = hashlib.sha256()
        bajado, primero = 0, b""
        for trozo in r.iter_content(1 << 20):
            if not primero:
                primero = trozo[:600]
            h.update(trozo)
            bajado += len(trozo)
        if "text/html" in ctype or primero[:15].lower().startswith(b"<!doctype") \
                or primero[:6].lower().startswith(b"<html"):
            return {"directo": False, "motivo": f"HTML/visor ({ctype})", "bajado": bajado}
        igual = h.hexdigest() == sha_original
        return {"directo": True, "identico": igual, "content_type": ctype,
                "bajado": bajado, "esperado": peso, "s": round(time.time() - t, 1),
                "motivo": ("bytes identicos" if igual
                           else f"distinto ({bajado} vs {peso})")}
    except Exception as exc:  # noqa: BLE001
        return {"directo": False, "motivo": f"{type(exc).__name__}: {str(exc)[:80]}"}


def main() -> None:
    from pathlib import Path
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "test.png")
    original = path.read_bytes()
    sha = sha256_de(original)
    print(f"archivo: {path.name}  {len(original) / 1048576:.1f} MB  sha256 {sha[:16]}\n")
    resultados = []
    for nombre, fn in HOSTS:
        t = time.time()
        print(f"== {nombre}", flush=True)
        try:
            enlace, detalle = fn(path)
        except Exception as exc:  # noqa: BLE001
            enlace, detalle = None, f"{type(exc).__name__}: {str(exc)[:90]}"
        fila = {"host": nombre, "enlace": enlace, "subida_s": round(time.time() - t, 1),
                "detalle": detalle}
        if not enlace:
            print(f"   subida NO: {detalle}")
            fila["directo"] = False
            resultados.append(fila)
            continue
        print(f"   enlace: {enlace}")
        v = verificar(enlace, sha, len(original))
        fila.update(v)
        print(f"   -> {'DIRECTO' if v.get('directo') else 'NO DIRECTO'}: {v.get('motivo')}")
        resultados.append(fila)
    print("\n=== RESUMEN ===")
    for f in resultados:
        estado = "SI" if f.get("directo") and f.get("identico") else "NO"
        print(f"{estado:<3}{f['host']:<16}{f.get('motivo', '')[:40]:<42}{f.get('enlace') or ''}")
    print("\nJSON:" + json.dumps(resultados, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
