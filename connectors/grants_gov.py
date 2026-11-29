"""Grants.gov search2 (POST, sin autenticación).

Doc: https://www.grants.gov/api/common/search2
Grants.gov no trae elegibilidad por país en la búsqueda: casi todas las
oportunidades exigen entidad de EE. UU., así que se marcan como 'inferida'
(baja la elegibilidad geográfica sin forzar NO_ELEGIBLE) y el detalle se verifica
en la ficha oficial.
"""
from __future__ import annotations

from datetime import datetime

from connectors.base import Connector, new_item, status_from_deadline
from core import dates
from core.http import post_json
from core.registry import CONNECTORS

URL = "https://api.grants.gov/v1/api/search2"
DETAIL = "https://www.grants.gov/search-results-detail/{id}"


def _deadline(close: str | None) -> dict | None:
    if not close:
        return None
    try:
        d = datetime.strptime(close, "%m/%d/%Y").date()
    except ValueError:
        return None
    # Grants.gov cierra a las 11:59:59 p. m. hora del Este salvo que el aviso diga otra cosa
    return dates.build_deadline(f"{d.isoformat()}T23:59", "America/New_York", time_assumed=True)


@CONNECTORS.register("grants_gov", description="Grants.gov search2 API")
class GrantsGov(Connector):
    def fetch(self, source, ctx):
        items, seen = [], set()
        for kw in ctx["profile"]["search_keywords"]["en"]:
            data = post_json(URL, {"keyword": kw, "rows": 50, "oppStatuses": "forecasted|posted"})
            for h in (data.get("data") or {}).get("oppHits", []):
                if h["id"] in seen:
                    continue
                seen.add(h["id"])
                dl = _deadline(h.get("closeDate"))
                st = "proxima" if h.get("oppStatus") == "forecasted" else status_from_deadline(dl)
                items.append(new_item(
                    source, funder=f"{h.get('agencyName') or h.get('agencyCode')} (EE. UU.)",
                    program=h.get("number") or h["title"], title=h.get("title"),
                    url=DETAIL.format(id=h["id"]), type_="grant", status=st,
                    cycle=(h.get("closeDate") or "")[-4:] or None, deadline=dl, source_id=str(h["id"]),
                    description=f"{h.get('title')} · {h.get('agencyName')} · ALN {', '.join(h.get('alnist') or [])}",
                    eligibility={"countries": ["US"], "excluded_countries": [], "institution_types": [],
                                 "stage": [], "confidence": "inferida",
                                 "notes": "Grants.gov: la mayoría exige entidad de EE. UU.; revisar 'Eligible Applicants' en la ficha."},
                    requirements={"partner": "extranjero", "cofunding": None, "cofunding_pct": None, "languages": ["en"]},
                    raw_text=h.get("title"),
                ))
        return items
