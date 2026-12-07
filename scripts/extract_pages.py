#!/usr/bin/env python3
"""
extract_pages.py — saca las URLs de las paginas de un capitulo con un navegador real.

Se usa cuando al motor solo se le pasa la URL de la pagina del capitulo.
Evita el bloqueo por bot: Chromium real, UA normal, cabeceras de navegador,
scroll progresivo para disparar el lazy-load y lectura del DOM en orden.

Regla clave: se descarta todo lo que no pueda ser una pagina (iconos, emoticonos,
avatares, logos) y se prefiere el grupo de URLs con nombre "page-NNNN".
"""
from __future__ import annotations

import asyncio
import re
from urllib.parse import urlsplit

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

JUNK = re.compile(r"/(settings|avatar|avatars|logo|logos|featured|banner|cover|emote|"
                  r"emotes|icon|icons|favicon)/", re.I)
IMG = re.compile(r"\.(webp|jpe?g|png|avif)(\?|$)", re.I)
PAGE_NO = re.compile(r"(?:page|p)[-_ ]?0*(\d{1,4})", re.I)
MIN_SIDE = 400          # ninguna pagina real de manhwa baja de aqui
MAX_PAGES = 600         # tope de seguridad


def _clean(u: str) -> str:
    return (u or "").split(" ")[0].strip()


def _dedup(seq):
    out = []
    for u in seq:
        if u and u not in out:
            out.append(u)
    return out


def _page_no(url: str, fallback: int) -> int:
    name = url.split("?")[0].rsplit("/", 1)[-1]
    m = PAGE_NO.search(name) or re.search(r"0*(\d{1,4})", name)
    return int(m.group(1)) if m else fallback


def _ok(u: str) -> bool:
    u = _clean(u)
    return bool(u) and bool(IMG.search(u.split("?")[0])) and not JUNK.search(u)


def _expected_total(text: str) -> int | None:
    """Lee el contador del propio lector ("1/18") para saber cuantas paginas hay."""
    for m in re.finditer(r"\b(\d{1,4})\s*/\s*(\d{1,4})\b", text):
        a, b = int(m.group(1)), int(m.group(2))
        if 1 <= a <= b <= MAX_PAGES:
            return b
    return None


def _parse_cookies(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for parte in (raw or "").split(";"):
        if "=" in parte:
            k, v = parte.split("=", 1)
            out[k.strip()] = v.strip()
    return out


async def _grab(url: str, cookies: str = "", headers: dict | None = None) -> tuple[list[str], int | None]:
    from playwright.async_api import async_playwright  # noqa: PLC0415

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage",
                  "--disable-blink-features=AutomationControlled"],
        )
        extra = {"Accept-Language": "es-PE,es;q=0.9,en;q=0.8"}
        extra.update(headers or {})
        ctx = await browser.new_context(
            user_agent=UA, viewport={"width": 1280, "height": 1000}, locale="es-PE",
            extra_http_headers=extra,
        )
        galletas = _parse_cookies(cookies)
        if galletas:                      # sitios que exigen sesion iniciada
            host = urlsplit(url).hostname or ""
            await ctx.add_cookies([{"name": k, "value": v, "domain": host, "path": "/"}
                                   for k, v in galletas.items()])
        page = await ctx.new_page()
        net: list[str] = []

        def on_resp(resp):
            u = resp.url
            if _ok(u) and u not in net:
                net.append(u)

        page.on("response", on_resp)
        await page.goto(url, wait_until="domcontentloaded", timeout=90000)
        await page.wait_for_timeout(3500)

        body = await page.inner_text("body")
        expected = _expected_total(body)

        def contador(seq) -> int:
            return len([u for u in seq if PAGE_NO.search(_clean(u).split("?")[0])])

        # scroll hasta que la altura deje de crecer y aparezcan todas las paginas
        last_h, stable = 0, 0
        for _ in range(200):
            h = await page.evaluate("() => document.body.scrollHeight")
            await page.mouse.wheel(0, 2400)
            await page.wait_for_timeout(300)
            if expected and contador(net) >= expected:
                break
            if h == last_h:
                stable += 1
                if stable >= 3:
                    break
            else:
                stable = 0
            last_h = h

        await page.wait_for_timeout(1500)

        dom = await page.evaluate("""() => Array.from(document.querySelectorAll('img'))
            .map(i => ({src: i.currentSrc || i.src || '',
                        w: i.naturalWidth || 0, h: i.naturalHeight || 0}))
            .filter(o => o.src)""")
        lazy = await page.evaluate("""() => {
            const out = [];
            document.querySelectorAll('img,source,div,section').forEach(el => {
                if (!el.getAttribute) return;
                ['data-src','data-lazy','data-original','data-url','srcset','data-srcset']
                  .forEach(a => { const v = el.getAttribute(a); if (v) out.push(v); });
            });
            return out;
        }""")
        await browser.close()

    # del DOM se descarta lo que tenga dimensiones conocidas y sea demasiado pequeño
    dom_ok = [_clean(o["src"]) for o in dom
              if _ok(o["src"])
              and (o.get("w", 0) == 0 or o["w"] >= MIN_SIDE)
              and (o.get("h", 0) == 0 or o["h"] >= MIN_SIDE)]

    candidatos = [_dedup(dom_ok), _dedup([_clean(u) for u in lazy if _ok(u)]),
                  _dedup(net)]
    for cand in candidatos:
        if len(cand) < 2:
            continue
        con_numero = [u for u in cand if PAGE_NO.search(u.split("?")[0].rsplit("/", 1)[-1])]
        elegido = con_numero if len(con_numero) >= 2 else cand
        indexed = sorted(enumerate(elegido), key=lambda t: (_page_no(t[1], t[0] + 1), t[0]))
        return [u for _, u in indexed], expected
    return [], expected


def extract(url: str, cookies: str = "", headers: dict | None = None) -> list[str]:
    found, expected = asyncio.run(_grab(url, cookies, headers))
    if expected and len(found) != expected:
        print(f"AVISO: el lector dice {expected} paginas, se encontraron {len(found)}")
    return found


if __name__ == "__main__":
    import sys

    urls = extract(sys.argv[1])
    print(f"{len(urls)} paginas")
    for i, u in enumerate(urls, 1):
        print(i, u)
