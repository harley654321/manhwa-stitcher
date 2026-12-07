#!/usr/bin/env python3
"""
extract_pages.py — saca las URLs de las paginas de un capitulo con un navegador real.

Se usa cuando al motor solo se le pasa la URL de la pagina del capitulo.
Evita el bloqueo por bot: Chromium real, UA normal, cabeceras de navegador,
scroll progresivo para disparar el lazy-load y lectura del DOM en orden.
"""
from __future__ import annotations

import asyncio
import re

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

# rutas que nunca son paginas del capitulo
JUNK = re.compile(r"/(settings|avatar|avatars|logo|logos|featured|banner|cover)/", re.I)
IMG = re.compile(r"\.(webp|jpe?g|png|avif)(\?|$)", re.I)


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
    m = re.search(r"(?:page|p)[-_ ]?0*(\d{1,4})", name, re.I) or re.search(r"0*(\d{1,4})", name)
    return int(m.group(1)) if m else fallback


async def _grab(url: str) -> list[str]:
    from playwright.async_api import async_playwright  # noqa: PLC0415

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage",
                  "--disable-blink-features=AutomationControlled"],
        )
        ctx = await browser.new_context(
            user_agent=UA, viewport={"width": 1280, "height": 1000}, locale="es-PE",
            extra_http_headers={"Accept-Language": "es-PE,es;q=0.9,en;q=0.8"},
        )
        page = await ctx.new_page()
        net: list[str] = []

        def on_resp(resp):
            u = resp.url
            if IMG.search(u.split("?")[0]) and not JUNK.search(u) and u not in net:
                net.append(u)

        page.on("response", on_resp)
        await page.goto(url, wait_until="domcontentloaded", timeout=90000)
        await page.wait_for_timeout(3500)

        # scroll hasta que la altura deje de crecer (lazy-load completo)
        last_h = 0
        for _ in range(120):
            h = await page.evaluate("() => document.body.scrollHeight")
            await page.mouse.wheel(0, 2200)
            await page.wait_for_timeout(320)
            if h == last_h and h > 0:
                await page.wait_for_timeout(900)
                h2 = await page.evaluate("() => document.body.scrollHeight")
                if h2 == h:
                    break
                h = h2
            last_h = h

        await page.wait_for_timeout(1500)

        dom = await page.evaluate("""() => Array.from(document.querySelectorAll('img'))
            .map(i => i.currentSrc || i.src || '')
            .filter(Boolean)""")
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

    def filt(seq):
        return _dedup([_clean(u) for u in seq
                       if u and IMG.search(_clean(u).split("?")[0]) and not JUNK.search(u)])

    for candidate in (filt(dom), filt(lazy), filt(net)):
        if len(candidate) >= 2:
            indexed = sorted(enumerate(candidate), key=lambda t: (_page_no(t[1], t[0] + 1), t[0]))
            return [u for _, u in indexed]
    return []


def extract(url: str) -> list[str]:
    return asyncio.run(_grab(url))


if __name__ == "__main__":
    import sys

    found = extract(sys.argv[1])
    print(f"{len(found)} paginas")
    for i, u in enumerate(found, 1):
        print(i, u)
