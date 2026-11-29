"""Normalización de montos a USD y COP.

Tasas en vivo de open.er-api.com (sin API key); si falla, config/fx.json
(tasas de respaldo con su fecha, que el panel muestra).
"""
from __future__ import annotations

import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FALLBACK = os.path.join(ROOT, "config", "fx.json")
LIVE_URL = "https://open.er-api.com/v6/latest/USD"


def load_rates(fetch=None) -> dict:
    """Devuelve {'base': 'USD', 'rates': {...}, 'date': ..., 'source': ...}."""
    if fetch is not None:
        try:
            data = fetch(LIVE_URL)
            if data.get("result") == "success" and "COP" in data.get("rates", {}):
                return {"base": "USD", "rates": data["rates"],
                        "date": data.get("time_last_update_utc"), "source": "open.er-api.com"}
        except Exception:
            pass
    with open(FALLBACK, encoding="utf-8") as f:
        fb = json.load(f)
    return {"base": "USD", "rates": fb["rates"], "date": fb["date"], "source": "respaldo config/fx.json"}


def to_usd(value: float | None, currency: str | None, fx: dict) -> float | None:
    if value is None or not currency:
        return None
    rate = fx["rates"].get(currency.upper())
    if not rate:
        return None
    return round(value / rate, 2)


def normalize_amount(amount: dict | None, fx: dict) -> dict | None:
    if not amount:
        return amount
    cur = amount.get("currency")
    out = dict(amount)
    cop = fx["rates"].get("COP")
    for k in ("min", "max"):
        usd = to_usd(amount.get(k), cur, fx)
        out[f"usd_{k}"] = usd
        out[f"cop_{k}"] = round(usd * cop) if usd is not None and cop else None
    out["fx_date"] = fx.get("date")
    out["fx_source"] = fx.get("source")
    return out
