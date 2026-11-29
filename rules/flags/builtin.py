"""Banderas incluidas. Cada una devuelve True si se activa."""
from __future__ import annotations

from datetime import datetime

from core import dates
from core.registry import FLAGS


@FLAGS.register("NO_ELEGIBLE", description="Colombia o las universidades quedan fuera explícitamente")
def no_elegible(ctx, p):
    e = ctx["item"].get("eligibility") or {}
    if "CO" in {c.upper() for c in e.get("excluded_countries") or []}:
        return True
    if e.get("confidence") != "explicita":
        return False
    countries = {c.upper() for c in e.get("countries") or []}
    geo_out = bool(countries) and not (countries & set(ctx["profile"]["regions"]))
    types = set(e.get("institution_types") or [])
    inst_out = bool(types) and not (types & set(ctx["profile"]["accepted_institution_types"])) and types != {"ngo"}
    return geo_out or inst_out


@FLAGS.register("CONVOCATORIA_CERRADA", description="Cerrada o fecha de cierre ya pasó")
def cerrada(ctx, p):
    return ctx["item"].get("status") == "cerrada" or (ctx["days_left"] is not None and ctx["days_left"] < 0)


@FLAGS.register("SOLO_ONG", description="Solo para organizaciones sin ánimo de lucro (no universidades)")
def solo_ong(ctx, p):
    types = set((ctx["item"].get("eligibility") or {}).get("institution_types") or [])
    return types == {"ngo"}


@FLAGS.register("FUENTE_NO_VERIFICADA", description="No se confirmó en la página oficial o la verificación es vieja")
def no_verificada(ctx, p):
    v = ctx["item"].get("verification") or {}
    if v.get("status") != "verificada" or not v.get("verified_at"):
        return True
    at = datetime.strptime(v["verified_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dates.UTC)
    ref = ctx.get("ref") or dates.now_utc()
    return (ref - at).days > p.get("max_age_days", 14)


@FLAGS.register("REQUIERE_SOCIO_EXTRANJERO", description="Exige socio o consorcio fuera de Colombia")
def socio_extranjero(ctx, p):
    return (ctx["item"].get("requirements") or {}).get("partner") == "extranjero"


@FLAGS.register("CIERRA_EN_MENOS_DE_7_DIAS", description="Aviso: cierre inminente")
def cierra_pronto(ctx, p):
    d = ctx["days_left"]
    return d is not None and 0 <= d < p.get("days", 7)


@FLAGS.register("SIN_FECHA_DE_CIERRE", description="No se pudo leer la fecha de cierre: no puede ser APLICAR YA")
def sin_fecha(ctx, p):
    dl = ctx["item"].get("deadline") or {}
    return not dl.get("rolling") and not dl.get("utc")
