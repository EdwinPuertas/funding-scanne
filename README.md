# AI Funding Scanner · CIIAA UTB

Scanner de oportunidades de financiación para investigación e innovación en IA, con el perfil de Edwin Puertas (UTB, CIIAA y VerbaNex AI Lab). Usa la arquitectura de [nba-scanner](https://github.com/EdwinPuertas/nba-scanner): plugins, reglas transparentes, agentes en paralelo, GitHub Actions + Vercel y un panel de monitoreo.

Cada oportunidad recibe un **puntaje de 0 a 100** y un **veredicto**: **APLICAR YA · PREPARAR · VIGILAR · DESCARTAR**.

> Nunca se inventa una convocatoria: cada ítem sale de la respuesta real de su fuente oficial, enlaza a ella y guarda la fecha en que se verificó. Si la página no publica un dato (monto, cierre, elegibilidad), el campo queda vacío y las reglas lo tratan como desconocido.

## Arquitectura

```
  Probar fuentes (probe.yml) ──► config/source_status.json   (solo se conectan las que responden)

  Escanear (scan.yml) · matriz de jobs en paralelo
  ┌──────────── apis ────────────┐ ┌─────── colombia ───────┐ ┌──── fundaciones ────┐ ┌── corporativos ──┐
  │ grants_gov · eu_sedia · rss  │ │ minciencias · sgr      │ │ 12 páginas oficiales│ │ AWS · GCP ·      │
  │ nsf_awards · cordis (hist.)  │ │ innpulsa               │ │ (robots + caché)    │ │ Microsoft · NVIDIA│
  └──────────────┬───────────────┘ └───────────┬────────────┘ └──────────┬──────────┘ └────────┬─────────┘
                 └──── out/raw_<grupo>.json (ítems validados contra schema/opportunity.schema.json) ┘
                                                 ▼
  consolidar: deduplica (financiador + programa + ciclo) → USD/COP → agente LLM opcional → reglas
                                                 ▼
                          site/data/*.json ──► site/index.html (Vercel) ◄──► api/feedback.js
                                                                              (tus marcas → repo)
  Entrenar (train.yml): marks.json → pesos de afinidad, con quality gate
```

- **Reglas transparentes** (`rules/config.json`): 8 chequeos con peso y 7 banderas. Ver [docs/reglas.md](docs/reglas.md).
- **Plugins**: un chequeo, una bandera o una fuente nueva = un archivo + una línea de configuración. Ver [docs/plugins.md](docs/plugins.md).
- **Fuentes**: qué es cada una y qué limitaciones tiene en [docs/fuentes.md](docs/fuentes.md).
- **Fechas**: el cierre se guarda con su zona horaria original y se muestra en Colombia (UTC-5) y en GMT. 23:59 en Colombia = 04:59 GMT del día siguiente.
- **Agente LLM (opcional)**: con `ANTHROPIC_API_KEY` extrae campos del texto oficial (JSON validado con el esquema) y resume en 3 líneas por qué encaja o no. Nunca decide el veredicto.

## Puesta en marcha

1. **Vercel**: Add New → Project → Import `EdwinPuertas/funding-scanne`. Framework Preset: **Other**. `vercel.json` ya fija `site/` como salida y publica la función `api/feedback.js`.
2. **Vercel → Settings → Environment Variables** (para guardar marcas desde el panel):
   - `GITHUB_TOKEN`: token *fine-grained* con **Contents: Read and write** solo sobre este repositorio.
   - `GITHUB_REPO`: `EdwinPuertas/funding-scanne`
   - `PANEL_TOKEN`: una clave que inventas; el panel te la pide la primera vez que marcas algo.
3. **GitHub → Settings → Secrets and variables → Actions** (opcional):
   - Secreto `ANTHROPIC_API_KEY` para el agente LLM.
   - Variables `ANTHROPIC_MODEL` (por defecto `claude-haiku-5-5`) y `LLM_MAX_ITEMS` (por defecto 40).
4. **Actions → Probar fuentes → Run workflow**. Revisa la tabla del Step Summary: solo las ✅ se usarán.
5. **Actions → Escanear → Run workflow** para la primera corrida. Cada commit redespliega Vercel.
6. **Diario 4:00 a. m.** (`daily.yml`) corre solo todos los días a las 04:00 hora de Colombia: guarda el historial del día anterior (`site/data/history/`), reentrena con tus marcas hasta ayer (quality gate: ≥ 8 marcas, ≥ 3 por clase y +0.02 de AUC) y vuelve a escanear con los pesos resultantes. **Actions → Entrenar** queda para entrenar a mano.

## Uso local

```bash
python -m unittest discover -s tests -t .          # pruebas (solo librería estándar)
python -m rules.cli examples/*.json                # ejemplos con el veredicto esperado
python -m agents.probe                             # probar fuentes
python -m agents.collect --group colombia --out out
python -m agents.consolidate --in out --site site/data
cd site && python -m http.server 8000              # http://localhost:8000
```

No hay dependencias: Python 3.11 con librería estándar (el panel es HTML + JS y la API es Node 18 de Vercel).

## Estructura

```
agents/      probe, collect (por grupo), consolidate, llm, train, weekly
connectors/  grants_gov, eu_sedia, history (NSF, CORDIS), minciencias (+SGR), official_page, innpulsa, rss
core/        registro de plugins, esquema, fechas/zonas, monedas, HTTP con robots.txt y caché, TF-IDF, deduplicación
rules/       motor, config.json, checks/, flags/, cli
config/      profile.json, sources.json, source_status.json, funder_history.json, affinity_weights.json, fx.json
schema/      opportunity.schema.json
site/        panel (index.html) y data/
api/         feedback.js (marcas y seguimiento → commit en el repo)
examples/    10 oportunidades de ejemplo con el veredicto esperado
tests/       pruebas sin red (respuestas grabadas)
```

## Privacidad

El repositorio y el panel de Vercel son públicos por defecto: tus marcas y el tablero de aplicaciones (`site/data/marks.json`, `applications.json`) se pueden ver. Si no quieres eso, haz el repositorio privado (Vercel funciona igual) y activa la protección del despliegue en Vercel.

## Licencia

MIT
