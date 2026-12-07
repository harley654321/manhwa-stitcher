# manhwa-stitcher

Entorno de descarga y union vertical de capitulos en **GitHub Actions**.
Entra una URL (o varias) y sale **un enlace crudo de descarga directa por capitulo**,
a **una sola imagen vertical**, con los pixeles exactos del original.

Repo publico = minutos de Actions ilimitados. Sin PC, sin servidor, sin VPS.

---

## Que hace, en orden

1. **Extrae** las URLs de las paginas con Chromium real (Playwright): UA de navegador,
   scroll progresivo para disparar el lazy-load, lectura del DOM en orden y lectura del
   contador del propio lector (`1/18`) para saber cuantas paginas debe encontrar.
   Si el agente ya le pasa las URLs de las imagenes, este paso se salta (mucho mas rapido).
2. **Descarga** el archivo original de cada pagina, sin recomprimir ni redimensionar.
   Tres variantes de cabeceras por imagen (cross-site, same-origin, sin referer) para
   sobrevivir a los 403 de los CDN.
3. **Ordena** por el numero de pagina del nombre del archivo (`page-0001`, `page-0002`...).
   Avisa si la numeracion tiene huecos (`missing_pages`).
4. **Descarta** lo que no es pagina (iconos, emoticonos, avatares): cualquier imagen por
   debajo de 400 px de lado se queda fuera y se reporta en `excluded_non_pages`.
5. **Une** verticalmente en un lienzo unico del ancho original: sin gaps, sin solapamiento,
   sin escalado, sin filtros. Verificado pixel a pixel contra las paginas originales.
6. **Publica** el PNG lossless en un alojador de **enlace crudo** (0xl1r.cfd, con pomf de
   respaldo) y ademas deja una copia permanente como asset de un GitHub Release.
7. **Entrega** un enlace por capitulo en `results/latest.json`, en el resumen del run y en el log.

---

## Como se usa

```bash
export GITHUB_TOKEN=ghp_xxx          # scopes: repo, workflow

# un capitulo (Actions extrae las imagenes de la pagina)
python3 tools/dispatch.py --url "https://vortexscans.org/series/<obra>/chapter-1"

# lote: un enlace por capitulo, nunca una imagen con varios
python3 tools/dispatch.py --url "https://.../chapter-1" --url "https://.../chapter-2"
python3 tools/dispatch.py --file capitulos.txt --kind chapters

# camino rapido: el agente ya extrajo las URLs de las imagenes (sin navegador)
python3 tools/dispatch.py --images urls.txt --kind images --title Mi_Cap

# sitio con sesion o token
python3 tools/dispatch.py --url "https://sitio/leer/1" \
  --cookies "cf_clearance=abc; sid=xyz" --headers '{"Referer":"https://sitio/"}'

# forzar alojador (para probar respaldos)
python3 tools/dispatch.py --images urls.txt --host pomf
```

| Opcion | Para que |
|---|---|
| `--url` / `--file` / `--images` | fuente: pagina de capitulo, lista de capitulos o lista de imagenes |
| `--kind auto\|chapter\|chapters\|images` | desambigua que es un capitulo y que son partes de una imagen |
| `--title` | nombre del archivo (vacio = automatico desde la URL) |
| `--cookies`, `--headers` | sitios con sesion iniciada o con token |
| `--host auto\|0xl1r\|pomf` | alojador de enlace directo (auto prueba en orden) |
| `--litterbox` | ademas re-sube a litterbox desde esta IP y entrega ese enlace |
| `--expiry` | vida del enlace si se usa litterbox (1h/12h/24h/72h) |
| `--no-wait` | dispara y no espera el resultado |

Tambien se puede lanzar a mano: Actions -> **stitch** -> *Run workflow*.

---

## Como decide que es un capitulo y que son partes de una imagen

`kind` manda; `auto` aplica esta regla y la registra en el log:

| Entrada | kind=auto hace | Resultado |
|---|---|---|
| Varias URLs de imagen (`.webp/.jpg/.png`) | 1 capitulo | 1 imagen, 1 enlace |
| Una URL de pagina de capitulo | 1 capitulo | 1 imagen, 1 enlace |
| Varias URLs de pagina | N capitulos | N imagenes, N enlaces |
| Mezcla de imagenes y paginas | 1 capitulo con las imagenes | 1 imagen, 1 enlace |

Regla dura: **un capitulo = una imagen = un enlace**. En lote se procesan uno detras de
otro y jamas se juntan dos capitulos en el mismo archivo.

---

## Por que la imagen pesa mas que las paginas sueltas

Las 18 paginas del capitulo 1 suman **39 MB en WebP** y la imagen unica pesa **144 MB en PNG**.
No se duplico nada: son los mismos pixeles con otro envase.

| Formato | Peso | Pixeles | Compresion |
|---|---|---|---|
| 18 WebP del sitio (con perdida, calidad ~80) | 39 MB | 199 M | ~15x |
| 1 PNG lossless unido | 138-144 MB | 199 M | ~4x |

El PNG guarda la imagen sin perdida; el WebP del sitio ya venia con perdida. Un unico archivo
lossless de 249 000 px de alto **solo puede ser PNG** (WebP y AVIF topan en 16 383 px de alto).
Por eso no se puede bajar de 100 MB sin recompresion con perdida, y eso esta prohibido aqui.
Consecuencia practica: los alojadores de 100 MB no sirven para este archivo, y el motor usa
los que aceptan mas (0xl1r.cfd y pomf).

---

## Alojadores probados con el archivo real de 144 MB

Sonda: `scripts/probe_direct.py`. Solo cuenta como bueno si la descarga es HTTP 200,
`content-type` de archivo y el sha256 coincide byte a byte con el original.

| Alojador | Resultado |
|---|---|
| **0xl1r.cfd** | **SI** · subida 12 s · bytes identicos · verificado tambien desde Actions |
| **pomf.lain.la** | **SI** · bytes identicos · verificado tambien desde Actions |
| **GitHub Releases** | **SI** · permanente, CDN, bytes identicos (respaldo) |
| litterbox.catbox.moe | SI desde IP del agente (1 GB, 72 h) · **412 desde Actions** |
| potat.irish + 8 espejos kappa | NO · `413 file too large` (limite 100 MiB) |
| noikcloud.xyz · img.xyli.eu · tmpfiles.org | NO · `413` (limite 100 MB) |
| fileditch.com | NO · `413` |
| buzzheavier.com | NO · sube, pero la descarga da 403 (exige navegador) |
| filebin.net | NO · devuelve HTML, no bytes |
| catbox.moe | NO · 412 desde Actions; el archivo de 144 MB no entra |
| pixeldrain | NO · 401, exige cuenta |
| 0x0.st | NO · 503, subidas desactivadas |
| oshi.at · x0.at · transfer.archivete.am | NO · SSL / timeout / 403 |
| temp.sh · uguu.se · bashupload · envs.sh | NO · 500 / bloqueado |
| workupload.com | NO · captcha |
| gofile.io | **prohibido** (no da enlace directo) |

---

## Tiempos medidos (ubuntu-latest, 2026-12-06)

| Escenario | Reloj total | Motor |
|---|---|---|
| 1 capitulo, imagenes ya extraidas | **77 s** | 34.6 s |
| 1 capitulo forzando pomf | - | 27.3 s |
| 3 capitulos en lote, con extraccion | **138 s** | 88.4 s |
| Coste de cada capitulo adicional en lote | - | ~29 s |

Al principio del proyecto una corrida costaba 249 s; ahora 77 s. Lo que se quito:
`setup-python`, el paso de artefacto, el ZIP, la escritura PNG lenta (nivel 6 -> 3) y las
subidas en serie (ahora en paralelo). Lo que queda y no depende de nosotros: ~45-55 s de
arranque y cola de GitHub, y ~90 s de Playwright si Actions tiene que extraer las imagenes
(por eso conviene pasarle las URLs ya extraidas).

---

## Contrato de salida

`results/latest.json` (publico, sin token). Un capitulo:

```json
{
  "status": "ok", "tag": "req-abc123", "title": "obra__chapter-1",
  "pages": 18, "width": 800, "height": 248993, "mb": 144.4,
  "format": "png", "lossless": true,
  "page_numbers_complete": true, "missing_pages": [], "excluded_non_pages": [],
  "link": "https://0xl1r.cfd/xxxxx",
  "mirror": "https://github.com/.../FULL.png",
  "timing": { "extract_s": 0, "download_s": 1.7, "stitch_s": 8.8,
              "upload_s": 15.0, "total_s": 27.3 },
  "pages_detail": [ { "page": 1, "url": "...", "width": 800, "height": 14215,
                      "bytes": 2210628, "sha256": "..." } ]
}
```

Varios capitulos: mismo objeto con `chapters: [...]`, `ok`, `total` y `engine_total_s`.

---

## Garantias verificadas

| Requisito | Como se cumple |
|---|---|
| No falta ninguna pagina | Contador del lector (`1/18`) + numeracion `page-NNNN` contigua; huecos en `missing_pages` |
| Orden perfecto | Orden por numero de pagina del nombre del archivo |
| Calidad intacta | Bytes del CDN tal cual + PNG lossless (18/18 paginas identicas pixel a pixel) |
| Union imperceptible | Alto total = suma de altos; ancho = ancho original |
| Anchos distintos | Nunca se escala: se centra en un lienzo del ancho mayor (se reporta) |
| Enlace directo | `content-type: image/png`, magic `89504e47`, sin HTML ni visor |
| Sitios con sesion | `cookies` y `headers` se aplican al navegador y a cada descarga |

---

## Limites reales

- Un PNG de 250 000 px de alto se ve mal en visores normales; el archivo es correcto.
- 2 GB por asset de Release. Un capitulo normal pesa 110-145 MB.
- Los assets de los Releases cuentan para el almacenamiento del repo; conviene borrar
  los capitulos viejos desde la pagina de Releases.
- La retencion de 0xl1r y pomf no esta garantizada: por eso siempre se deja el respaldo
  permanente en el Release.
- `concurrency: stitch-engine` serializa las corridas: dos pedidos a la vez se encolan.

---

## Estructura

```
.github/workflows/stitch.yml   disparo, dependencias, resumen, guardado del resultado
.github/workflows/probe.yml    sonda manual de alojadores desde Actions
scripts/prepare_input.py       normaliza workflow_dispatch / repository_dispatch -> input.json
scripts/extract_pages.py       navegador real: URLs ordenadas de las paginas
scripts/stitch.py              descarga + orden + union + publicacion + result.json
scripts/summary.py             resumen legible del run
scripts/save_result.py         deja el resultado en results/ con el tag del pedido
scripts/probe_direct.py        verifica que un alojador devuelva bytes crudos
scripts/probe_hosts.py         sonda rapida de alojadores con archivo pequeno
tools/dispatch.py              dispara desde el agente, espera y entrega el enlace
results/                       resultados de cada run (publico)
```

Regla del proyecto: **maximo 500 lineas por archivo**; si algo no cabe, se parte en
otro archivo en vez de compactar.
