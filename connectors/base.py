"""Interfaz común de conectores. Solo librería estándar.

Para agregar una fuente nueva, crea connectors/mi_fuente.py:

    from connectors.base import Connector, new_item
    from core.registry import CONNECTORS

    @CONNECTORS.register("mi_fuente", description="...")
    class MiFuente(Connector):
        def fetch(self, source, ctx):
            ...  # devuelve una lista de ítems hechos con new_item(...)

y agrega la fuente en config/sources.json (id, group, connector, url).
Un conector con role="historial" devuelve un dict {financiador: {...}} en vez de ítems.
"""
from __future__ import annotations

from core import dates
from core.dedup import make_id


class Connector:
    requires_env: list[str] = []

    def fetch(self, source: dict, ctx: dict) -> list[dict] | dict:
        raise NotImplementedError


def new_item(source: dict, *, program: str, url: str, title: str | None = None,
             funder: str | None = None, type_: str | None = None, status: str = "desconocido",
             cycle: str | None = None, description: str | None = None, deadline: dict | None = None,
             amount: dict | None = None, eligibility: dict | None = None, requirements: dict | None = None,
             topics: list[str] | None = None, source_id: str | None = None, verified: bool = True,
             method: str = "api", http_status: int | None = 200, raw_text: str | None = None) -> dict:
    funder = funder or source["funder"]
    defaults = source.get("defaults", {})
    item = {
        "id": make_id(funder, program, cycle, source_id or url),
        "funder": funder,
        "program": program,
        "title": title,
        "cycle": cycle,
        "type": type_ or source.get("type", "grant"),
        "status": status,
        "description": (description or "")[:1500] or None,
        "topics": topics or [],
        "amount": amount,
        "deadline": deadline,
        "eligibility": eligibility or defaults.get("eligibility"),
        "requirements": requirements or defaults.get("requirements"),
        "url": url,
        "source": {"connector": source["connector"], "cfg_id": source.get("id"), "group": source["group"],
                   "source_id": source_id, "fetched_url": source.get("url")},
        "verification": {
            "status": "verificada" if verified else "no_verificada",
            "verified_at": dates.now_utc().strftime("%Y-%m-%dT%H:%M:%SZ") if verified else None,
            "method": method, "http_status": http_status,
        },
        "raw_text": (raw_text or "")[:6000] or None,
    }
    return item


def status_from_deadline(deadline: dict | None, opened: bool = True) -> str:
    if deadline and deadline.get("rolling"):
        return "permanente"
    dl = dates.days_left(deadline)
    if dl is None:
        return "desconocido"
    if dl < 0:
        return "cerrada"
    return "abierta" if opened else "proxima"
