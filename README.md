# manhwa-stitcher

Entorno de descarga y union vertical de capitulos, corriendo en **GitHub Actions**.
El agente manda una URL (o varias) y recibe enlaces de descarga directa a **una sola
imagen vertical** por capitulo, con los pixeles exactos del original.

Repo publico = minutos de Actions ilimitados. No hace falta PC, ni servidor, ni VPS.

---

## Que hace, en orden

1. **Extrae** las URLs de las paginas con Chromium real (Playwright): UA de navegador,
   scroll progresivo para disparar el lazy-load y lectura del DOM en orden. Lee el
   contador del propio lector (`1/18`) para saber cuantas paginas debe encontrar.
2. **Descarga** el archivo original de cada pagina, sin recomprimir ni redimensionar.
   Reintentos con backoff y verificacion de que cada respuesta sea una imagen.
3. **Ordena** por el numero de pagina del nombre del archivo (`page-0001`, `page-0002`...),
   no por el orden en que llegaron. Avisa si la numeracion tiene huecos.
4. **Descarta** lo que no es pagina (iconos, emoticonos, avatares): cualquier imagen por
   debajo de 400 px de lado se queda fuera y se reporta en `excluded_non_pages`.
5. **Une** verticalmente en un lienzo unico del ancho original: sin gaps, sin solapamiento,
   sin escalado, sin filtros. Verificado pixel a pixel contra las paginas originales.
6. **Publica**: PNG lossless como asset de un GitHub Release (permanente, hasta 2 GB,
   CDN rapido) + espejo en gofile + ZIP con las paginas originales intactas.
7. **Devuelve** los enlaces en `results/latest.json`, en el resumen del run y en el log.

---

## Como se dispara

### A. Desde el agente (lo normal)

```bash
export GITHUB_TOKEN=ghp_xxx          # scopes: repo, workflow

# un capitulo
python3 tools/dispatch.py --url "https://vortexscans.org/series/<obra>/chapter-1"

# varios capitulos en una sola corrida (lote)
python3 tools/dispatch.py --url "https://.../chapter-1" --url "https://.../chapter-2"

# lista larga desde archivo
python3 tools/dispatch.py --file capitulos.txt
```

Opciones: `--title`, `--expiry 24h`, `--no-zip`, `--no-wait`, `--timeout`.

### B. Con curl, sin scripts

```bash
curl -X POST \
  -H "Authorization: Bearer $GITHUB_TOKEN" \
  -H "Accept: application/vnd.github+json" \
  https://api.github.com/repos/harley654321/manhwa-stitcher/actions/workflows/stitch.yml/dispatches \
  -d '{"ref":"main","inputs":{"urls":"https://vortexscans.org/series/<obra>/chapter-1","title":"","expiry":"72h","include_zip":"1","tag":"req-1"}}'
```

### C. A mano

Actions → **stitch** → *Run workflow*.

---

## Contrato de salida

`results/latest.json` (publico, sin token). Un capitulo:

```json
{
  "status": "ok",
  "tag": "req-abc123",
  "title": "obra__chapter-1",
  "pages": 18,
  "width": 800,
  "height": 248993,
  "mb": 138.2,
  "format": "png",
  "lossless": true,
  "page_numbers_complete": true,
  "missing_pages": [],
  "excluded_non_pages": [],
  "downloads": { "primary": "https://github.com/.../FULL.png", "mirrors": ["https://gofile.io/d/..."] },
  "zip_originals": "https://github.com/.../pages.zip",
  "timing": { "extract_s": 7.7, "download_s": 1.7, "stitch_s": 35.3,
              "upload_s": 12.0, "total_s": 56.6 },
  "pages_detail": [ { "page": 1, "url": "...", "width": 800, "height": 14215,
                      "bytes": 2210628, "sha256": "..." } ]
}
```

Varios capitulos: el mismo objeto con `chapters: [...]`, `ok`, `total` y `engine_total_s`.
Cada run queda tambien como `results/<run_id>.json`.

---

## Donde se alojan los archivos

| Host | Estado | Limite | Caducidad |
|---|---|---|---|
| **GitHub Releases** | primario, verificado | 2 GB por asset | permanente |
| gofile.io | espejo automatico | grande | se borra por inactividad |
| catbox.moe | **no sirve desde Actions** | 200 MB | permanente |
| litterbox.catbox.moe | **no sirve desde Actions** | 1 GB | 1h / 12h / 24h / 72h |

catbox y litterbox responden `412 Invalid uploader` a las IPs de datacenter de GitHub,
asi que el primario paso a ser el Release del repo (mejor: no caduca y va por CDN).
Los dos hosts de catbox siguen en el codigo como respaldo para cuando el motor corra
desde una IP residencial.

---

## Garantias verificadas

| Requisito | Como se cumple |
|---|---|
| No falta ninguna pagina | Contador del lector (`1/18`) + numeracion `page-NNNN` contigua; si hay hueco se reporta en `missing_pages` |
| Orden perfecto | Orden por numero de pagina del nombre del archivo |
| Calidad intacta | Bytes del CDN tal cual + PNG lossless (18/18 paginas identicas pixel a pixel) |
| Union imperceptible | Concatenacion exacta: alto total = suma de altos, ancho = ancho original |
| Anchos distintos | Nunca se escala: se centra en un lienzo del ancho mayor (se reporta) |

---

## Limites reales

- Un PNG de 250 000 px de alto se ve mal en visores normales; el archivo es correcto.
- GitHub: 2 GB por asset. Un capitulo normal pesa 100-160 MB.
- Los assets de los Releases cuentan para el almacenamiento del repo; conviene borrar
  los capitulos viejos desde la pagina de Releases.
- `concurrency: stitch-engine` serializa las corridas: dos pedidos a la vez se encolan.

---

## Estructura

```
.github/workflows/stitch.yml   disparo, dependencias, resumen, guardado del resultado
scripts/prepare_input.py       normaliza workflow_dispatch / repository_dispatch -> input.json
scripts/extract_pages.py       navegador real: URLs ordenadas de las paginas
scripts/stitch.py              descarga + orden + union + publicacion + result.json
scripts/summary.py             resumen legible del run
scripts/save_result.py         deja el resultado en results/ con el tag del pedido
tools/dispatch.py              dispara desde el agente y espera los enlaces
results/                       resultados de cada run (publico)
```

Regla del proyecto: **maximo 500 lineas por archivo**; si algo no cabe, se parte en
otro archivo en vez de compactar.
