"""EU Funding & Tenders Portal – búsqueda SEDIA (API pública del portal).

POST multipart a https://api.tech.ec.europa.eu/search-api/prod/rest/search?apiKey=SEDIA
con un campo 'query' (JSON). Estados: 31094501 = próxima, 31094502 = abierta.
Para Colombia, Horizon Europe suele exigir consorcio con socios europeos y la
financiación depende del Anexo General B (países de ingreso bajo/medio): se
marca 'inferida' y REQUIERE_SOCIO_EXTRANJERO.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from urllib.parse import quote

from connectors.base import Connector, new_item, status_from_deadline
from core import dates
from core.http import fetch
from core.registry import CONNECTORS

BASE = "https://api.tech.ec.europa.eu/search-api/prod/rest/search"
TOPIC = "https://ec.europa.eu/info/funding-tenders/opportunities/portal/screen/opportunities/topic-details/{id}"
STATUS = {"31094501": "proxima", "31094502": "abierta", "31094503": "cerrada"}


def multipart(fields: dict[str, str]) -> tuple[bytes, str]:
    b = uuid.uuid4().hex
    parts = []
    for name, value in fields.items():
        parts.append(f"--{b}\r\nContent-Disposition: form-data; name=\"{name}\"; filename=\"blob\"\r\n"
                     f"Content-Type: application/json\r\n\r\n{value}\r\n")
    parts.append(f"--{b}--\r\n")
    return "".join(parts).encode(), f"multipart/form-data; boundary={b}"


def _first(meta: dict, k: str):
    v = meta.get(k)
    return v[0] if isinstance(v, list) and v else v


def _deadline(raw) -> dict | None:
    """deadlineDate puede venir como lista (convocatorias en dos etapas): se toma la próxima fecha
    futura; si todas pasaron, la última (y la convocatoria queda cerrada)."""
    vals = raw if isinstance(raw, list) else [raw]
    ds = []
    for v in vals:
        try:
            ds.append(datetime.strptime(str(v)[:10], "%Y-%m-%d").date())
        except ValueError:
            continue
    if not ds:
        return None
    today = dates.now_utc().date()
    future = sorted(d for d in ds if d >= today)
    d = future[0] if future else max(ds)
    # El portal publica la fecha; la hora oficial de cierre suele ser 17:00 hora de Bruselas
    return dates.build_deadline(f"{d.isoformat()}T17:00", "Europe/Brussels", time_assumed=True)


@CONNECTORS.register("eu_sedia", description="EU Funding & Tenders (SEDIA)")
class EuSedia(Connector):
    def fetch(self, source, ctx):
        query = {"bool": {"must": [{"terms": {"type": ["1", "2", "8"]}},
                                   {"terms": {"status": ["31094501", "31094502"]}}]}}
        body, ctype = multipart({"query": json.dumps(query), "languages": json.dumps(["en"])})
        items, seen = [], set()
        for kw in ctx["profile"]["search_keywords"]["en"]:
            url = f"{BASE}?apiKey=SEDIA&text={quote(kw)}&pageSize=50&pageNumber=1"
            _, txt, _ = fetch(url, method="POST", data=body, headers={"Content-Type": ctype},
                              respect_robots=False)
            for r in json.loads(txt).get("results", []):
                meta = r.get("metadata", {})
                ident = _first(meta, "identifier") or r.get("reference")
                if not ident or ident in seen:
                    continue
                seen.add(ident)
                title = _first(meta, "title") or r.get("summary") or ident
                dl = _deadline(meta.get("deadlineDate"))
                st = status_from_deadline(dl) if dl else STATUS.get(str(_first(meta, "status")), "desconocido")
                if st == "abierta" and STATUS.get(str(_first(meta, "status"))) == "proxima":
                    st = "proxima"
                desc = " ".join(filter(None, [r.get("summary"), _first(meta, "descriptionByte")]))[:1500]
                items.append(new_item(
                    source, program=_first(meta, "callIdentifier") or ident, title=title,
                    url=TOPIC.format(id=ident.lower()), type_="grant", status=st, deadline=dl,
                    cycle=((dl or {}).get("local") or "")[:4] or None, source_id=ident, description=desc or title,
                    eligibility={"countries": ["EU", "ASSOCIATED"], "excluded_countries": [], "institution_types": ["any"],
                                 "stage": [], "confidence": "inferida",
                                 "notes": "Colombia: revisar Anexo General B (países con financiación automática) y si el tema exige consorcio europeo."},
                    requirements={"partner": "extranjero", "cofunding": None, "cofunding_pct": None, "languages": ["en"]},
                    raw_text=desc,
                ))
        return items
