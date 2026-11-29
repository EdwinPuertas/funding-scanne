"""Validador JSON Schema mínimo (subconjunto de draft 2020-12). Solo librería estándar.

Cubre lo que usa schema/opportunity.schema.json: type (simple o lista), enum,
required, properties, additionalProperties=false, items, minLength, minimum, pattern.
"""
from __future__ import annotations

import json
import os
import re
from functools import lru_cache

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA_PATH = os.path.join(ROOT, "schema", "opportunity.schema.json")

_TYPES = {
    "string": str, "object": dict, "array": list, "boolean": bool,
    "null": type(None), "integer": int, "number": (int, float),
}


def _is_type(value, t: str) -> bool:
    if t in ("integer", "number") and isinstance(value, bool):
        return False
    return isinstance(value, _TYPES[t])


def _validate(value, schema: dict, path: str, errors: list[str]):
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} no está en {schema['enum']}")
        return
    t = schema.get("type")
    if t:
        types = t if isinstance(t, list) else [t]
        if not any(_is_type(value, x) for x in types):
            errors.append(f"{path}: se esperaba {types}, llegó {type(value).__name__}")
            return
    if value is None:
        return
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            errors.append(f"{path}: texto demasiado corto")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append(f"{path}: {value!r} no cumple {schema['pattern']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: {value} < {schema['minimum']}")
    if isinstance(value, dict):
        for req in schema.get("required", []):
            if req not in value:
                errors.append(f"{path}.{req}: obligatorio")
        props = schema.get("properties", {})
        for k, v in value.items():
            if k in props:
                _validate(v, props[k], f"{path}.{k}", errors)
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}.{k}: campo no permitido")
    if isinstance(value, list) and "items" in schema:
        for i, v in enumerate(value):
            _validate(v, schema["items"], f"{path}[{i}]", errors)


@lru_cache(maxsize=4)
def load_schema(path: str = SCHEMA_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def validate(obj, schema: dict | None = None) -> list[str]:
    """Devuelve la lista de errores (vacía si es válido)."""
    errors: list[str] = []
    _validate(obj, schema or load_schema(), "$", errors)
    return errors


def subschema(*names: str) -> dict:
    """Esquema reducido con solo algunas propiedades (lo usa el agente LLM)."""
    full = load_schema()
    return {"type": "object", "additionalProperties": False,
            "properties": {n: full["properties"][n] for n in names}}
