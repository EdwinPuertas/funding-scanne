# Reglas: puntaje, banderas y veredictos

Todo está en `rules/config.json`. El puntaje se normaliza solo:

`puntaje = 100 × Σ(fracción × peso) / Σ(pesos activos)`

## Chequeos (suman puntos)

| Chequeo | Peso | Qué mide | Fracción |
|---|---|---|---|
| `elegibilidad_geo` | 20 | ¿Colombia puede aplicar? | CO = 1 · LATAM/Sur Global/global = 0.9 · no indicado = 0.5 · otro país inferido = 0 · otro país explícito = 0 |
| `elegibilidad_inst` | 15 | ¿Una universidad puede aplicar? | admite educación superior = 1 · no indicado = 0.5 · otro tipo = 0.1 |
| `afinidad` | 25 | TF-IDF bilingüe contra los temas del perfil | lineal entre 0.03 (0) y 0.30 (1); pesos por tema en `config/affinity_weights.json` |
| `monto_esfuerzo` | 10 | Monto en USD frente al esfuerzo de aplicar | log10(USD)/log10(250 000) × 0.8 ÷ esfuerzo del tipo; créditos de nube sin monto = 0.7 |
| `tiempo_cierre` | 10 | Días al cierre | < 7 = 0.2 · 7–21 = 0.6 · 21–120 = 1 · > 120 = 0.7 · permanente = 0.8 · sin fecha = 0.4 |
| `historial_latam` | 10 | Historial del financiador en ALC | `config/funder_history.json` (manual con evidencia + NSF/CORDIS automático); sin datos = 0.5 |
| `idioma` | 5 | Idioma de postulación | es/en = 1 · otro = 0.3 |
| `socio` | 5 | Necesidad de socio | ninguno 1 · local 0.8 · cualquiera 0.7 · extranjero 0.4 |

## Banderas

| Bandera | Acción | Cuándo |
|---|---|---|
| `NO_ELEGIBLE` | force **DESCARTAR** | Colombia excluida, o países/instituciones explícitos que no incluyen al perfil |
| `CONVOCATORIA_CERRADA` | force **DESCARTAR** | estado cerrado o fecha de cierre pasada |
| `SOLO_ONG` | force **DESCARTAR** | solo organizaciones sin ánimo de lucro |
| `FUENTE_NO_VERIFICADA` | cap **VIGILAR** | no se confirmó en la página oficial o la verificación tiene más de 14 días |
| `REQUIERE_SOCIO_EXTRANJERO` | cap **PREPARAR** | exige socio o consorcio fuera de Colombia |
| `SIN_FECHA_DE_CIERRE` | cap **PREPARAR** | la fuente no publica una fecha de cierre legible (sin fecha no hay «aplicar ya») |
| `CIERRA_EN_MENOS_DE_7_DIAS` | aviso | cierra en menos de 7 días (no cambia el veredicto) |

`force` fija el veredicto, `cap` lo limita como máximo, `warn` solo avisa. Un `force` a DESCARTAR siempre gana.

## Veredictos

| Puntaje | Veredicto |
|---|---|
| ≥ 75 | APLICAR YA |
| 60–74 | PREPARAR |
| 45–59 | VIGILAR |
| < 45 | DESCARTAR |

## Entrenamiento (humano en el bucle)

En el panel marcas cada oportunidad como **aplicaré**, **no aplica** o **datos incorrectos**. El workflow *Entrenar* ajusta solo los pesos de afinidad por tema (0.2 a 2.0). Solo guarda pesos nuevos si:

1. hay ≥ 8 marcas útiles y ≥ 3 por clase;
2. el AUC en validación cruzada de 4 pliegues supera al AUC de los pesos actuales en ≥ 0.02.

«Datos incorrectos» no entrena: se lista en el informe para revisar la fuente.

## Ejemplos

`examples/*.json` trae 10 casos con el veredicto esperado; CI falla si alguno cambia:

```bash
python -m rules.cli examples/*.json
```
