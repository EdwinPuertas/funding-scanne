"""Agente LLM opcional (ANTHROPIC_API_KEY en GitHub Secrets).

Hace dos cosas y nada más:
1. Extrae campos estructurados del texto oficial de la convocatoria (JSON que se
   valida contra el esquema). Solo rellena campos vacíos; nunca pisa datos de la API.
2. Escribe un resumen de 3 líneas: por qué encaja o no con el perfil.
Nunca decide el veredicto: eso lo hacen las reglas (rules/engine.py).
Sin la clave, el agente se omite y el panel lo muestra.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.request

from core.schema import subschema, validate

API = "https://api.anthropic.com/v1/messages"
MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, ".cache", "llm")
FIELDS = ("amount", "deadline", "eligibility", "requirements", "type")

PROMPT = """Eres un extractor de datos de convocatorias de financiación. Lee SOLO el texto oficial de abajo.
Devuelve un único objeto JSON, sin texto adicional, con estas claves:
- "amount": {{"min": número|null, "max": número|null, "currency": "USD"|"EUR"|"COP"|...|null}} o null
- "deadline_text": la frase EXACTA del texto con la fecha y hora de cierre, o null
- "deadline_local": "YYYY-MM-DDTHH:MM" o null, "deadline_tz": zona IANA (p. ej. "Europe/London") o null
- "eligibility": {{"countries": [ISO-2 o "GLOBAL"/"LATAM"/"GLOBAL_SOUTH"], "excluded_countries": [], "institution_types": ["higher_education"|"ngo"|"company"|"government"|"individual"|"any"], "stage": [], "confidence": "explicita", "notes": texto corto}} o null
- "requirements": {{"partner": "ninguno"|"local"|"extranjero"|"cualquiera"|"desconocido", "cofunding": true|false|null, "cofunding_pct": número|null, "languages": ["es","en",...]}} o null
- "type": "grant"|"premio"|"beca"|"creditos_nube"|"fondo_semilla"|"convocatoria_publica"|"otro"
- "fit_summary": exactamente 3 líneas (separadas por \\n) en español sobre por qué encaja o no con el perfil.
Reglas: si un dato no está escrito en el texto, pon null. No inventes fechas, montos ni países. No des un veredicto.

PERFIL: {profile}

TEXTO OFICIAL ({url}):
{text}
"""


def enabled() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def _call(prompt: str) -> str:
    body = json.dumps({"model": MODEL, "max_tokens": 900,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request(API, data=body, method="POST", headers={
        "x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01",
        "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read())
    return "".join(b.get("text", "") for b in data.get("content", []))


def parse_reply(reply: str) -> dict:
    m = re.search(r"\{.*\}", reply, re.S)
    if not m:
        raise ValueError("respuesta sin JSON")
    return json.loads(m.group(0))


def to_fields(out: dict, build_deadline) -> tuple[dict, list[str]]:
    """Convierte la respuesta en campos del esquema y los valida. Devuelve (campos, errores)."""
    fields = {}
    if out.get("amount") and (out["amount"].get("min") or out["amount"].get("max")):
        fields["amount"] = {k: out["amount"].get(k) for k in ("min", "max", "currency")}
    if out.get("deadline_local"):
        try:
            fields["deadline"] = build_deadline(out["deadline_local"], out.get("deadline_tz") or "UTC",
                                                time_assumed=not out.get("deadline_text"))
        except Exception:
            pass
    for k in ("eligibility", "requirements", "type"):
        if out.get(k):
            fields[k] = out[k]
    errors = validate(fields, subschema(*FIELDS))
    return ({} if errors else fields), errors


def enrich(item: dict, profile_brief: str, build_deadline) -> dict:
    """Devuelve el bloque llm {summary, filled, model, errors}. Rellena huecos del ítem in situ."""
    text = item.get("raw_text") or item.get("description") or ""
    if len(text) < 80:
        return {"skipped": "texto insuficiente"}
    h = hashlib.sha1(f"{MODEL}|{item['url']}|{text}".encode()).hexdigest()
    path = os.path.join(CACHE, h + ".json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            out = json.load(f)
    else:
        out = parse_reply(_call(PROMPT.format(profile=profile_brief, url=item["url"], text=text[:6000])))
        os.makedirs(CACHE, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False)
    fields, errors = to_fields(out, build_deadline)
    filled = []
    for k, v in fields.items():
        if item.get(k) in (None, {}, []) or (k == "type" and item.get("type") == "otro"):
            item[k] = v
            filled.append(k)
    summary = "\n".join((out.get("fit_summary") or "").strip().splitlines()[:3]) or None
    return {"summary": summary, "filled": filled, "model": MODEL, "errors": errors[:5],
            "deadline_evidence": out.get("deadline_text")}
