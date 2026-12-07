# manhwa-stitcher

Entorno de descarga y union vertical de capitulos, corriendo en **GitHub Actions**.
El agente solo manda una URL (o la lista de imagenes) y recibe un enlace de descarga
directa a **una sola imagen vertical**, con los pixeles exactos del original.

Repo publico = minutos de Actions ilimitados. No hace falta PC, ni servidor, ni VPS.

---

## Que hace, en orden

1. **Extrae** las URLs de las paginas con Chromium real (Playwright): UA de navegador,
   scroll progresivo para disparar el lazy-load y lectura del DOM en orden.
   Si ya le pasas las URLs de las imagenes, se salta este paso.
2. **Descarga** cada pagina pidiendo el archivo original del CDN, sin recompresion
   ni redimensionado. Reintentos con backoff y verificacion de que cada byte sea una
   imagen decodificable.
3. **Ordena** por el numero de pagina del propio nombre del archivo
   (`page-0001`, `page-0002`, ...), no por el orden en que llegaron.
4. **Une** verticalmente en un lienzo unico del ancho original. Sin gaps, sin
   solapamiento, sin escalado, sin filtros.
5. **Publica** el PNG lossless en catbox (permanente) y litterbox (temporal, hasta 1 GB).
   Opcionalmente tambien un ZIP con las paginas originales intactas.
6. **Devuelve** el enlace en `results/latest.json`, en el resumen del run y en el log.

---

## Como se dispara

### A. Desde el agente (lo normal)

```bash
export GITHUB_TOKEN=ghp_xxx          # scopes: repo, workflow
python3 tools/dispatch.py --url "https://vortexscans.org/series/<obra>/chapter-1"
```

Espera y devuelve el enlace. Opciones: `--title`, `--expiry 24h`, `--no-zip`,
`--no-wait`, `--timeout`.

### B. Con curl, sin scripts

```bash
curl -X POST \
  -H "Authorization: Bearer $GITHUB_TOKEN" \
  -H "Accept: application/vnd.github+json" \
  https://api.github.com/repos/harley654321/manhwa-stitcher/actions/workflows/stitch.yml/dispatches \
  -d '{"ref":"main","inputs":{"urls":"https://vortexscans.org/series/<obra>/chapter-1","title":"Mi_Cap","expiry":"72h","include_zip":"1","tag":"req-1"}}'
```

### C. A mano

Actions → **stitch** → *Run workflow*.

---

## Contrato de salida

`results/latest.json` (publico, sin token):

```json
{
  "status": "ok",
  "tag": "req-abc123",
  "title": "i-became-the-master...__chapter-1",
  "pages": 18,
  "width": 800,
  "height": 248993,
  "mb": 138.0,
  "format": "png",
  "lossless": true,
  "downloads": { "primary": "https://...", "mirrors": ["https://..."] },
  "zip_originals": "https://...",
  "timing": { "extract_s": 22.1, "download_s": 44.8, "stitch_s": 14.9,
              "upload_s": 61.2, "total_s": 145.0 },
  "pages_detail": [ { "page": 1, "url": "...", "width": 800, "height": 13110,
                      "bytes": 2143112, "sha256": "..." } ]
}
```

Cada run queda guardado tambien como `results/<run_id>.json`.

---

## Garantias

| Requisito | Como se cumple |
|---|---|
| No falta ninguna pagina | Se compara lo extraido con el contador de la propia pagina (`1/18`) y con las respuestas de red; si algo falla, el run falla en vez de entregar un archivo incompleto |
| Orden perfecto | Orden por numero de pagina del nombre del archivo, estable ante desorden de la red |
| Calidad intacta | Bytes del CDN tal cual + PNG lossless: los pixeles son los mismos que en la web |
| Union imperceptible | Concatenacion exacta, alto total = suma de altos, ancho = ancho original |
| Anchos distintos | Nunca se escala: se centra en un lienzo del ancho mayor (se reporta en el resultado) |

---

## Limites reales

- **litterbox**: 1 GB por archivo, el enlace caduca (1h / 12h / 24h / 72h).
- **catbox**: permanente, pero 200 MB. Por encima de eso solo va a litterbox.
- Un PNG de 250 000 px de alto se ve mal en visores normales; es normal, el archivo es correcto.
- Si el PNG pasara de 1 GB (capitulos gigantes), habria que partirlo: pide `--expiry` y
  avisa, o pide versiones por tramos.

---

## Estructura

```
.github/workflows/stitch.yml   workflow: disparo, deps, resumen, guardado del resultado
scripts/prepare_input.py       normaliza workflow_dispatch / repository_dispatch -> input.json
scripts/extract_pages.py       navegador real: URLs ordenadas de las paginas
scripts/stitch.py              descarga + orden + union + subida + result.json
tools/dispatch.py              dispara desde el agente y espera el enlace
results/                       resultados de cada run (publico)
```

Regla del proyecto: **maximo 500 lineas por archivo**; si algo no cabe, se parte en
otro archivo en vez de compactar.
