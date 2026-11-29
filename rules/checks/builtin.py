"""Chequeos incluidos. Cada uno devuelve (fracción 0..1, detalle legible)."""
from __future__ import annotations

import math

from core.registry import CHECKS

LATAM_TAGS = {"LATAM", "GLOBAL_SOUTH", "LMIC", "GLOBAL", "ANY"}


def _elig(ctx):
    return ctx["item"].get("eligibility") or {}


@CHECKS.register("elegibilidad_geo", description="¿Colombia puede aplicar?")
def elegibilidad_geo(ctx, p):
    e = _elig(ctx)
    countries = {c.upper() for c in e.get("countries") or []}
    if "CO" in {c.upper() for c in e.get("excluded_countries") or []}:
        return 0.0, "Colombia excluida explícitamente"
    if not countries:
        return p["unknown"], "países no indicados"
    if "CO" in countries:
        return 1.0, "Colombia elegible"
    if countries & LATAM_TAGS:
        return 0.9, f"región elegible: {', '.join(sorted(countries & LATAM_TAGS))}"
    if e.get("confidence") == "explicita":
        return 0.0, f"solo {', '.join(sorted(countries))}"
    return p["inferred_other"], f"probablemente solo {', '.join(sorted(countries))} (inferido)"


@CHECKS.register("elegibilidad_inst", description="¿Una universidad puede aplicar?")
def elegibilidad_inst(ctx, p):
    types = set(_elig(ctx).get("institution_types") or [])
    ok = set(ctx["profile"]["accepted_institution_types"])
    if not types:
        return p["unknown"], "tipo de institución no indicado"
    if types & ok:
        return 1.0, f"admite {', '.join(sorted(types & ok))}"
    return 0.1, f"dirigida a {', '.join(sorted(types))}"


@CHECKS.register("afinidad", description="Afinidad temática TF-IDF contra los temas del perfil")
def afinidad(ctx, p):
    a = ctx["affinity"]
    frac = (a - p["zero"]) / (p["full"] - p["zero"])
    top = sorted(ctx["sims"].items(), key=lambda kv: -kv[1])[:2]
    return frac, f"afinidad {a:.2f} · " + ", ".join(f"{k} {v:.2f}" for k, v in top)


@CHECKS.register("monto_esfuerzo", description="Monto en USD frente al esfuerzo de aplicar")
def monto_esfuerzo(ctx, p):
    it = ctx["item"]
    amt = it.get("amount") or {}
    usd = amt.get("usd_max") or amt.get("usd_min")
    effort = p["effort"].get(it.get("type"), 1.0)
    if not usd:
        if it.get("type") == "creditos_nube":
            return 0.7, "créditos de nube: monto no publicado, esfuerzo bajo"
        return p["unknown"], "monto no publicado"
    frac = math.log10(max(usd, 1)) / math.log10(p["full_usd"]) / max(effort, 0.1) * 0.8
    return frac, f"hasta USD {usd:,.0f} · esfuerzo ×{effort}"


@CHECKS.register("tiempo_cierre", description="Días hasta el cierre")
def tiempo_cierre(ctx, p):
    dl = ctx["item"].get("deadline") or {}
    if dl.get("rolling"):
        return p["rolling"], "postulación permanente"
    d = ctx["days_left"]
    if d is None:
        return p["unknown"], "sin fecha de cierre publicada"
    if d < 0:
        return 0.0, "cerrada"
    if d < p["too_tight"]:
        return 0.2, f"cierra en {d:.0f} días: muy justo"
    if d < p["tight"]:
        return 0.6, f"cierra en {d:.0f} días"
    if d <= p["ideal_max"]:
        return 1.0, f"cierra en {d:.0f} días: tiempo suficiente"
    return 0.7, f"cierra en {d:.0f} días: vigilar"


@CHECKS.register("historial_latam", description="Historial del financiador en América Latina")
def historial_latam(ctx, p):
    if ctx["history"] is None:
        return p["unknown"], "sin datos de historial"
    return ctx["history"], ctx["history_evidence"] or "historial registrado"


@CHECKS.register("idioma", description="Idioma de postulación")
def idioma(ctx, p):
    langs = set((ctx["item"].get("requirements") or {}).get("languages") or [])
    if not langs:
        return 0.8, "idioma no indicado"
    if langs & set(ctx["profile"]["languages"]):
        return 1.0, f"idiomas: {', '.join(sorted(langs))}"
    return p["other"], f"solo idiomas: {', '.join(sorted(langs))}"


@CHECKS.register("socio", description="Necesidad de socio")
def socio(ctx, p):
    partner = (ctx["item"].get("requirements") or {}).get("partner") or "desconocido"
    return p.get(partner, p["desconocido"]), f"socio: {partner}"
