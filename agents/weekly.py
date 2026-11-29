"""Resumen semanal en Markdown (va al Step Summary del workflow y a site/data/weekly.md)."""
from __future__ import annotations

from core import dates


def _row(it):
    e, dl = it["evaluation"], it.get("deadline") or {}
    close = "permanente" if dl.get("rolling") else (dl.get("colombia") or "sin fecha")
    usd = (it.get("amount") or {}).get("usd_max")
    return (f"| {e['verdict']} | {e['score']} | [{it['funder']} – {it['program']}]({it['url']}) | {close} | "
            f"{'USD {:,.0f}'.format(usd) if usd else '—'} | {', '.join(e['flags']) or '—'} |")


def weekly_markdown(items: list[dict], status: dict) -> str:
    k = status["kpis"]
    now = dates.now_utc()
    lines = [f"## Oportunidades de financiación IA · {now:%Y-%m-%d}", "",
             f"**{k['total']}** oportunidades · APLICAR YA **{k['APLICAR YA']}** · PREPARAR **{k['PREPARAR']}** · "
             f"VIGILAR {k['VIGILAR']} · DESCARTAR {k['DESCARTAR']} · duplicados quitados {k['duplicates_removed']}", ""]
    top = [it for it in items if it["evaluation"]["verdict"] in ("APLICAR YA", "PREPARAR")][:15]
    if top:
        lines += ["### Para actuar", "", "| Veredicto | Puntaje | Oportunidad | Cierre (Colombia) | Monto | Banderas |",
                  "|---|---|---|---|---|---|"] + [_row(it) for it in top] + [""]
    soon = [it for it in items if (d := dates.days_left(it.get("deadline"))) is not None and 0 <= d <= 14
            and it["evaluation"]["verdict"] != "DESCARTAR"]
    if soon:
        lines += ["### Cierran en los próximos 14 días", ""] + [
            f"- {it['funder']} – {it['program']}: {it['deadline']['colombia']} · {it['deadline']['gmt']}" for it in soon] + [""]
    bad = [a for a in status["agents"] if a["status"] in ("error", "omitida", "vacía") and a["id"] != "llm_extractor"]
    lines += ["### Agentes", "", "| Fuente | Grupo | Estado | Ítems | Detalle |", "|---|---|---|---|---|"]
    lines += [f"| {a['id']} | {a['group']} | {a['status']} | {a['records']} | {a['detail']} |" for a in status["agents"]]
    if bad:
        lines += ["", f"⚠️ {len(bad)} fuentes con problemas."]
    return "\n".join(lines) + "\n"
