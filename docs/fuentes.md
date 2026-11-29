# Fuentes

Todas están en `config/sources.json`. El workflow **Probar fuentes** las pide desde GitHub Actions y escribe `config/source_status.json`; **Escanear** solo conecta las que respondieron (✅). Con *force* puedes usarlas todas.

## APIs públicas (grupo `apis`)

| Fuente | Qué devuelve | Notas |
|---|---|---|
| Grants.gov `search2` | Oportunidades publicadas y previstas | POST sin autenticación. La búsqueda no trae elegibilidad por país: casi todas exigen entidad de EE. UU., así que se marcan «inferida» (baja el puntaje geográfico sin forzar NO_ELEGIBLE). Cierre asumido 23:59 hora del Este. |
| Grants.gov RSS | Nuevas oportunidades | Filtro por términos de IA/lenguaje/educación. |
| EU Funding & Tenders (SEDIA) | Temas de convocatorias abiertas y próximas | API pública del portal (`apiKey=SEDIA`). Hora de cierre asumida 17:00 Bruselas. Colombia: revisar el Anexo General B de Horizon Europe y si el tema exige consorcio europeo (REQUIERE_SOCIO_EXTRANJERO). |
| NSF Award Search | **Proyectos ya financiados** | No publica convocatorias. Se usa para el chequeo `historial_latam`. |
| CORDIS | **Proyectos ya financiados** | No publica convocatorias. Se usa para el chequeo `historial_latam` (proyectos de IA con Colombia). |

## Colombia (grupo `colombia`)

| Fuente | Cómo se lee |
|---|---|
| Minciencias | Tabla de `minciencias.gov.co/convocatorias/todas` + página de detalle para el cierre en el cronograma. |
| SGR – Asignación CTeI | Mismas convocatorias de Minciencias que mencionan SGR, regalías u OCAD. |
| iNNpulsa | Enlaces a `convocatorias.innpulsacolombia.com` publicados en su página oficial. Quedan «no verificadas» hasta que el LLM o tú revisen la ficha; la mayoría son para mipymes y emprendedores. |

## Fundaciones y corporativos (grupos `fundaciones` y `corporativos`)

Un ítem por programa, leído de su página oficial: Schmidt Sciences (AI2050), Google.org, Patrick J. McGovern Foundation, Mozilla Foundation, Gates Foundation (Grand Challenges), Coefficient Giving (antes Open Philanthropy), Wellcome, IDRC, Fundación Botín, Fundación BBVA, CAF, IDB Lab, AWS Cloud Credit for Research, Google Cloud research credits, Microsoft AFMR y NVIDIA Academic Grant Program.

- **Verificada** solo si la página respondió 200 y contiene el texto esperado (`must_contain`).
- **Fecha de cierre** solo si aparece escrita junto a una palabra de cierre (deadline, closes, cierre, fecha límite…); si dice *rolling basis* o *postulación permanente*, queda permanente.
- Si una URL se mueve, *Probar fuentes* lo marca («no aparece … ¿página movida?»): actualiza `urls` en `config/sources.json`.

## Extracción respetuosa

`core/http.py`: respeta `robots.txt` (las APIs oficiales hechas para consumo automático no pasan por él), caché en disco con ETag/Last-Modified (20 h), mínimo 3 s entre pedidos al mismo host, reintentos con espera ante 429/5xx y un User-Agent que identifica el proyecto.

## Agregar una fuente

1. Si es una página: agrega una entrada `official_page` en `config/sources.json` (`id`, `group`, `funder`, `program`, `type`, `urls`, `must_contain`).
2. Si tiene API: crea `connectors/mi_fuente.py` (ver `docs/plugins.md`).
3. Corre *Probar fuentes*.
