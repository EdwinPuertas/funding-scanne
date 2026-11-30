"""Minciencias – listado de convocatorias (minciencias.gov.co/convocatorias/todas).

La tabla trae número, título, descripción, total de recursos y fecha de apertura.
Para las convocatorias recientes se abre la página de detalle y se busca la
fecha de cierre en el cronograma. mode='sgr' deja solo las de la Asignación
CTeI del Sistema General de Regalías; mode='minciencias' deja el resto.
Respeta robots.txt, caché y frecuencia baja (core.http).
"""
from __future__ import annotations

import re
from datetime import timedelta

from connectors.base import Connector, new_item, status_from_deadline
from core import dates, htmltext
from core.http import fetch
from core.registry import CONNECTORS

SGR_RE = re.compile(r"\b(sgr|regal[ií]as|asignaci[oó]n\s+(para\s+la\s+)?ctei|ocad)\b", re.I)
MAX_DETAIL = 25
RECENT_DAYS = 150


def _amount(txt: str) -> dict | None:
    m = re.search(r"\$\s?([\d.]{5,})", txt or "")
    if not m:
        return None
    val = float(m.group(1).replace(".", ""))
    return {"min": None, "max": val, "currency": "COP"} if val > 0 else None


def parse_list(page: str, base: str) -> list[dict]:
    rows = []
    for r in htmltext.parse(page, base)["rows"]:
        if len(r) < 4 or not r[1]["text"] or r[0]["text"].lower().startswith("número"):
            continue
        rows.append({"number": r[0]["text"], "title": r[1]["text"], "href": r[1]["href"],
                     "description": r[2]["text"] if len(r) > 2 else "",
                     "resources": r[3]["text"] if len(r) > 3 else "",
                     "opened": dates.parse_date_text(r[4]["text"]) if len(r) > 4 else None})
    return rows


ESTADO_RE = re.compile(r"estado-convocatoria-([a-z_-]+)\.(?:png|jpg|svg)", re.I)
CIERRE_ROW = re.compile(r"^\s*(cierre|fecha\s+de\s+cierre|cierre\s+de\s+la\s+convocatoria|radicaci[oó]n)", re.I)


def cronograma_cierre(rows: list[list[dict]]) -> tuple[dict | None, str | None]:
    """Lee la fila 'Cierre' de la tabla de cronograma (aunque la fecha ya haya pasado)."""
    for row in rows:
        if len(row) >= 2 and CIERRE_ROW.match(row[0]["text"]):
            d = dates.parse_date_text(row[1]["text"])
            if d:
                hm = dates._time_from_text(row[1]["text"])
                h, mi = hm if hm else (23, 59)
                return (dates.build_deadline(f"{d.isoformat()}T{h:02d}:{mi:02d}", "America/Bogota", time_assumed=hm is None),
                        f"{row[0]['text']}: {row[1]['text']}")
    return None, None


def estado_oficial(page: str) -> str | None:
    """Minciencias muestra el estado con una imagen: estado-convocatoria-<abierta|evaluacion|cerrada|...>.png"""
    m = ESTADO_RE.search(page or "")
    return m.group(1).lower() if m else None


def resolve_status(estado: str | None, dl: dict | None) -> str:
    by_date = status_from_deadline(dl) if dl else None
    if by_date == "cerrada":
        return "cerrada"
    if estado:
        if estado.startswith("abierta"):
            return by_date or "abierta"
        if estado.startswith(("proxima", "próxima", "por-abrir")):
            return "proxima"
        return "cerrada"  # evaluacion, cerrada, resultados, publicada…
    return by_date or "desconocido"


@CONNECTORS.register("minciencias", description="Minciencias / SGR (sitio oficial)")
class Minciencias(Connector):
    def fetch(self, source, ctx):
        status, page, _ = fetch(source["url"])
        rows = parse_list(page, source["url"])
        today = dates.now_utc().date()
        want_sgr = source.get("mode") == "sgr"
        items = []
        recent = [r for r in rows if r["opened"] is None or r["opened"] >= today - timedelta(days=RECENT_DAYS)]
        for r in recent[:MAX_DETAIL]:
            is_sgr = bool(SGR_RE.search(f"{r['title']} {r['description']}"))
            if is_sgr != want_sgr or not r["href"] or not r["href"].startswith("https://"):
                continue
            detail_text, dpage, rows_d, http_status = "", "", [], status
            try:
                http_status, dpage, _ = fetch(r["href"])
                parsed = htmltext.parse(dpage, r["href"])
                detail_text, rows_d = parsed["text"], parsed["rows"]
            except Exception:
                pass
            dl, evidence = cronograma_cierre(rows_d)
            if not dl:
                dl, evidence = dates.find_deadline(detail_text, "America/Bogota")
            estado = estado_oficial(dpage)
            text = f"{r['title']}. {r['description']} {htmltext.snippet_around(detail_text, ['dirigida', 'objetivo', 'alcance'], 900)}"
            inst = ["higher_education"] if re.search(r"instituciones de educaci[oó]n superior|\bies\b|universidad", detail_text, re.I) else []
            items.append(new_item(
                source, program=f"Convocatoria {r['number']}".strip() if r["number"] else r["title"][:80],
                title=r["title"], url=r["href"], type_="convocatoria_publica",
                status=resolve_status(estado, dl),
                cycle=str((r["opened"] or today).year), deadline=dl, source_id=r["number"] or r["href"],
                description=(r["description"] or r["title"])
                    + (f" · Estado publicado por Minciencias: {estado}." if estado else "")
                    + (f" · Evidencia de cierre: «{evidence}»" if evidence else
                    f" · Sin fecha de cierre legible en la página (revisar términos de referencia). Fragmento: «{htmltext.snippet_around(detail_text, ['cierre', 'cronograma'], 300)}»"),
                amount=_amount(r["resources"]),
                eligibility={"countries": ["CO"], "excluded_countries": [], "institution_types": inst, "stage": [],
                             "confidence": "explicita" if inst else "inferida", "notes": None},
                requirements={"partner": "local" if re.search(r"alianza", detail_text, re.I) else "desconocido",
                              "cofunding": True if re.search(r"contrapartida", detail_text, re.I) else None,
                              "cofunding_pct": None, "languages": ["es"]},
                method="scrape", http_status=http_status,
                raw_text=text + "\n" + htmltext.snippet_around(detail_text, ["cronograma", "cierre de la convocatoria"], 4000),
            ))
        return items
