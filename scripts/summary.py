#!/usr/bin/env python3
"""summary.py — resumen del run en Markdown (para $GITHUB_STEP_SUMMARY)."""
from __future__ import annotations

import json
import pathlib


def bloque(r: dict) -> list[str]:
    if r.get("status") != "ok":
        return [f"### Fallo: `{r.get('title', '?')}`",
                f"- Motivo: {r.get('error') or r.get('status')}", ""]
    lineas = [
        f"### `{r['title']}`",
        f"- Paginas: **{r['pages']}**" + ("" if r.get("page_numbers_complete", True)
                                          else f" · **faltan {r.get('missing_pages')}**"),
        f"- Medidas: **{r['width']} x {r['height']} px** · **{r['mb']} MB** PNG lossless",
        f"- Enlace: {r['link']}",
    ]
    if r.get("mirror"):
        lineas.append(f"- Espejo: {r['mirror']}")
    t = r.get("timing", {})
    lineas.append(f"- Tiempo: {t.get('total_s')} s (extraccion {t.get('extract_s')} s, "
                  f"descarga {t.get('download_s')} s, union {t.get('stitch_s')} s, "
                  f"subida {t.get('upload_s')} s)")
    lineas.append("")
    return lineas


def main() -> None:
    p = pathlib.Path("out/result.json")
    print("## Resultado\n")
    if not p.is_file():
        print("Sin resultado: revisa el log del paso Motor.")
        return
    r = json.loads(p.read_text())
    if "chapters" in r:
        print(f"**{r.get('ok')}/{r.get('total')} capitulos correctos** · "
              f"motor {r.get('engine_total_s')} s\n")
        for cap in r["chapters"]:
            print("\n".join(bloque(cap)))
    else:
        print("\n".join(bloque(r)))


if __name__ == "__main__":
    main()
