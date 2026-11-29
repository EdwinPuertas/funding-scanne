# Plugins

Tres tipos, cada uno con su registro en `core/registry.py`. Cualquier archivo nuevo en estas carpetas se carga solo (`autodiscover`); no hay que tocar el motor.

| Tipo | Carpeta | Registro | Se activa en |
|---|---|---|---|
| Chequeo (suma puntos) | `rules/checks/` | `@CHECKS.register("nombre")` | `rules/config.json → checks` |
| Bandera (fuerza, limita o avisa) | `rules/flags/` | `@FLAGS.register("NOMBRE")` | `rules/config.json → flags` |
| Conector (fuente) | `connectors/` | `@CONNECTORS.register("nombre")` | `config/sources.json` |

## Chequeo

`rules/checks/contrapartida.py`:

```python
from core.registry import CHECKS


@CHECKS.register("contrapartida", description="¿Podemos cubrir la contrapartida?")
def contrapartida(ctx, params):
    rq = ctx["item"].get("requirements") or {}
    pct = rq.get("cofunding_pct")
    if not rq.get("cofunding"):
        return 1.0, "sin contrapartida"
    if pct is None:
        return 0.5, "contrapartida sin porcentaje"
    cap = ctx["profile"]["cofunding_capacity_pct"]
    return (1.0 if pct <= cap else 0.2), f"contrapartida {pct} % (capacidad {cap} %)"
```

```json
"contrapartida": {"enabled": true, "weight": 5, "params": {}}
```

### Qué trae `ctx`

| Clave | Contenido |
|---|---|
| `item` | La oportunidad completa (ver `schema/opportunity.schema.json`) |
| `profile` | `config/profile.json` |
| `days_left` | Días al cierre (o `None`) |
| `affinity`, `sims` | Afinidad total y similitud por tema |
| `history`, `history_evidence` | Historial del financiador en ALC (o `None`) |

## Bandera

```python
from core.registry import FLAGS


@FLAGS.register("MONTO_MUY_BAJO", description="Menos de USD 5.000")
def monto_bajo(ctx, params):
    usd = (ctx["item"].get("amount") or {}).get("usd_max")
    return usd is not None and usd < params["min_usd"]
```

```json
"MONTO_MUY_BAJO": {"enabled": true, "action": "cap", "verdict": "VIGILAR", "params": {"min_usd": 5000}}
```

## Conector

```python
from connectors.base import Connector, new_item
from core.http import fetch_json
from core.registry import CONNECTORS


@CONNECTORS.register("mi_api")
class MiApi(Connector):
    def fetch(self, source, ctx):
        data = fetch_json(source["url"], respect_robots=False)
        return [new_item(source, program=r["name"], url=r["link"], title=r["title"]) for r in data["results"]]
```

`new_item` arma un ítem válido para el esquema con la fecha de verificación. Cada ítem se valida antes de entrar; los inválidos se cuentan en el panel.

## Validar

```bash
python -c "from rules.engine import load_config, validate_config; print(validate_config(load_config()) or 'ok')"
python -m unittest discover -s tests -t .
```
