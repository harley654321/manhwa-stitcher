# manhwa-stitcher

Entorno de descarga y union vertical de capitulos en **GitHub Actions**.
Entra una URL (o varias) y sale **un enlace por capitulo** a **una sola imagen
vertical**, con los pixeles exactos del original. Nada mas.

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
6. **Publica** el PNG lossless como asset de un GitHub Release (permanente, hasta 2 GB,
   CDN rapido) y un espejo en gofile.
7. **Entrega** un enlace por capitulo en `results/latest.json`, en el resumen del run y en el log.

---

## Por que la imagen pesa mas que las paginas sueltas

Las 18 paginas del capitulo 1 suman **39 MB en WebP** y la imagen unica pesa **138 MB en PNG**.
No se duplico nada: son los mismos pixeles, con otro envase.

| Formato | Peso | Pixeles |
|---|---|---|
| 18 WebP (lossy, calidad ~80) | 39 MB | comprime ~15x |
| 1 PNG lossless (800 x 248993 = 199 M pixeles) | 138 MB | comprime ~4x |

Un PNG guarda la imagen sin perdida; el WebP del sitio ya venia con perdida. Para pasar de
39 MB a 138 MB no se anadio informacion: el PNG tiene que describir 199 millones de pixeles
sin tirar ninguno. **Un unico archivo lossless de 249 000 px de alto solo puede ser PNG**
(WebP y AVIF topan en 16 383 px de alto). Si algun dia se prefiere un archivo de ~40 MB,
habria que aceptar recompresion con perdida (WebP/JPEG), cosa que hoy esta prohibida.

---

## Donde se alojan los archivos (sonda real desde Actions)

| Host | Desde Actions | Limite | Caducidad |
|---|---|---|---|
| **GitHub Releases** | **SI** (primario) | 2 GB por asset | permanente |
| gofile.io | **SI** (espejo) | grande | se borra por inactividad |
| tmpfiles.org | SI | 100 MB | 1 h |
| litterbox.catbox.moe | **NO** · `412 Invalid uploader` | 1 GB | 1h/12h/24h/72h |
| catbox.moe | **NO** · `412 Invalid uploader` | 200 MB | permanente |
| pixeldrain | NO · 401 (exige cuenta) | - | - |
| temp.sh | NO · 500 | - | - |
| 0x0.st | NO · 503 (subidas desactivadas) | - | - |
| uguu.se · bashupload · envs.sh | NO · conexion bloqueada | - | - |

catbox y litterbox bloquean las IPs de datacenter. Por eso el motor deja el archivo en el
Release y **el agente lo re-sube a litterbox desde su propia IP** (`dispatch.py` lo hace
solo). Ese enlace de litterbox es el que se entrega; el del Release queda como respaldo
permanente. Coste del salto extra: 60-90 s.

---

## Como se dispara

```bash
export GITHUB_TOKEN=ghp_xxx          # scopes: repo, workflow

# un capitulo (Actions extrae las imagenes)
python3 tools/dispatch.py --url "https://vortexscans.org/series/<obra>/chapter-1"

# lote: un enlace por capitulo, nunca una imagen con varios
python3 tools/dispatch.py --url "https://.../chapter-1" --url "https://.../chapter-2"
python3 tools/dispatch.py --file capitulos.txt --kind chapters

# camino rapido: el agente ya extrajo las URLs de las imagenes
python3 tools/dispatch.py --images urls.txt --kind images --title Mi_Cap

# sitio con sesion o token
python3 tools/dispatch.py --url "https://sitio/leer/1" \
  --cookies "cf_clearance=abc; sid=xyz" --headers '{"Referer":"https://sitio/"}'
```

Opciones: `--kind`, `--expiry`, `--no-litterbox` (entrega el enlace del Release),
`--no-wait`, `--timeout`.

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

## Tiempos medidos (2026-12-06, ubuntu-latest)

| Escenario | Reloj total | Motor |
|---|---|---|
| 1 capitulo, imagenes ya extraidas | 148 s | 43.5 s |
| 2 capitulos en lote, con extraccion | 204 s | 84.0 s |
| + salto a litterbox desde el agente | +60-90 s | - |

Del reloj total, ~60-90 s son arranque del runner y cola de GitHub, que no se puede quitar.
Lo que si se quito: `setup-python` (el runner ya trae 3.12), el paso de artefacto y el ZIP.
El paso caro que queda es Playwright (~90 s): por eso conviene pasarle las URLs ya extraidas.

---

## Contrato de salida

`results/latest.json` (publico, sin token). Un capitulo:

```json
{
  "status": "ok", "tag": "req-abc123", "title": "obra__chapter-1",
  "pages": 18, "width": 800, "height": 248993, "mb": 138.2,
  "format": "png", "lossless": true,
  "page_numbers_complete": true, "missing_pages": [], "excluded_non_pages": [],
  "link": "https://github.com/.../FULL.png",
  "mirror": "https://gofile.io/d/...",
  "timing": { "extract_s": 7.7, "download_s": 1.7, "stitch_s": 35.3,
              "upload_s": 12.0, "total_s": 56.6 },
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
| Sitios con sesion | `cookies` y `headers` se aplican al navegador y a cada descarga |

---

## Limites reales

- Un PNG de 250 000 px de alto se ve mal en visores normales; el archivo es correcto.
- 2 GB por asset de Release. Un capitulo normal pesa 100-160 MB.
- Los assets de los Releases cuentan para el almacenamiento del repo; conviene borrar
  los capitulos viejos desde la pagina de Releases.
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
scripts/probe_hosts.py         prueba que alojadores aceptan subidas desde Actions
tools/dispatch.py              dispara desde el agente, espera y entrega el enlace
results/                       resultados de cada run (publico)
```

Regla del proyecto: **maximo 500 lineas por archivo**; si algo no cabe, se parte en
otro archivo en vez de compactar.
