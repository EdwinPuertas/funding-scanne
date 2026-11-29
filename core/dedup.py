"""Deduplicación: mismo financiador + programa + ciclo."""
from __future__ import annotations

import hashlib
import re
import unicodedata

ALIASES = {
    "open philanthropy": "coefficient giving",
    "bid lab": "idb lab",
    "banco interamericano de desarrollo": "idb",
    "ministerio de ciencia tecnologia e innovacion": "minciencias",
    "european commission": "comision europea",
    "eu funding & tenders": "comision europea",
}


def norm(s: str | None) -> str:
    s = "".join(c for c in unicodedata.normalize("NFD", (s or "").lower()) if unicodedata.category(c) != "Mn")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = " ".join(s.split())
    return ALIASES.get(s, s)


def cycle_of(item: dict) -> str:
    if item.get("cycle"):
        return str(item["cycle"])
    dl = item.get("deadline") or {}
    if dl.get("local"):
        return dl["local"][:4]
    return "sin-ciclo"


def key(item: dict) -> str:
    return f"{norm(item['funder'])}|{norm(item.get('program'))}|{cycle_of(item)}"


def make_id(funder: str, program: str, cycle: str | None = None, extra: str = "") -> str:
    base = f"{norm(funder)}|{norm(program)}|{cycle or ''}|{extra}"
    slug = re.sub(r"[^a-z0-9]+", "-", norm(funder))[:24].strip("-")
    return f"{slug}-{hashlib.sha1(base.encode()).hexdigest()[:10]}"


def _quality(it: dict) -> tuple:
    return (it["verification"]["status"] == "verificada",
            sum(1 for k in ("deadline", "amount", "eligibility", "requirements") if it.get(k)),
            len(it.get("description") or ""))


def merge(items: list[dict]) -> tuple[list[dict], int]:
    """Devuelve (únicos, n_duplicados). Conserva el más completo y rellena huecos con los demás."""
    groups: dict[str, list[dict]] = {}
    for it in items:
        groups.setdefault(key(it), []).append(it)
    out, dups = [], 0
    for g in groups.values():
        g.sort(key=_quality, reverse=True)
        best = dict(g[0])
        for other in g[1:]:
            dups += 1
            for k, v in other.items():
                if best.get(k) in (None, "", [], {}) and v not in (None, "", [], {}):
                    best[k] = v
            best["topics"] = sorted(set(best.get("topics") or []) | set(other.get("topics") or []))
        out.append(best)
    return out, dups
