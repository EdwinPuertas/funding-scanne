"""Historial diario: guarda una foto compacta de la corrida del día anterior y la compara.

python -m agents.history  → site/data/history/AAAA-MM-DD.json + index.json + changes.json
La fecha es la del día (hora de Colombia) en que se generaron los datos publicados.
Se conservan 180 días.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta

from core import dates

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "site", "data")
HIST = os.path.join(SITE, "history")
KEEP_DAYS = 180


def _read(path, default):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


def snapshot(opp: dict, status: dict) -> dict:
    gen = opp.get("generated_at")
    day = (datetime.strptime(gen, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dates.UTC).astimezone(dates.CO).date()
           if gen else dates.now_utc().astimezone(dates.CO).date())
    items = [{"id": it["id"], "funder": it["funder"], "program": it["program"], "url": it["url"],
              "verdict": it["evaluation"]["verdict"], "score": it["evaluation"]["score"], "status": it["status"],
              "deadline_utc": (it.get("deadline") or {}).get("utc")} for it in opp.get("items", [])]
    return {"date": day.isoformat(), "generated_at": gen, "kpis": status.get("kpis", {}),
            "rules_version": status.get("rules_version"), "items": items}


def diff(prev: dict | None, cur: dict) -> dict:
    if not prev:
        return {"date": cur["date"], "previous": None, "new": [], "removed": [], "verdict_changes": [], "closed": []}
    p = {i["id"]: i for i in prev["items"]}
    c = {i["id"]: i for i in cur["items"]}
    brief = lambda i: {k: i[k] for k in ("id", "funder", "program", "url", "verdict", "score")}
    rank = {"DESCARTAR": 0, "VIGILAR": 1, "PREPARAR": 2, "APLICAR YA": 3}
    changes = [{**brief(c[k]), "from": p[k]["verdict"], "to": c[k]["verdict"],
                "direction": "sube" if rank[c[k]["verdict"]] > rank[p[k]["verdict"]] else "baja"}
               for k in c.keys() & p.keys() if c[k]["verdict"] != p[k]["verdict"]]
    return {"date": cur["date"], "previous": prev["date"],
            "new": [brief(c[k]) for k in c.keys() - p.keys() if c[k]["verdict"] != "DESCARTAR"],
            "removed": [brief(p[k]) for k in p.keys() - c.keys() if p[k]["verdict"] != "DESCARTAR"],
            "verdict_changes": sorted(changes, key=lambda x: -rank[x["to"]]),
            "closed": [brief(c[k]) for k in c.keys() & p.keys()
                       if c[k]["status"] == "cerrada" and p[k]["status"] != "cerrada"]}


def main() -> int:
    opp = _read(os.path.join(SITE, "opportunities.json"), {"items": []})
    if not opp.get("items"):
        print("Sin datos publicados: no hay historial que guardar.")
        return 0
    cur = snapshot(opp, _read(os.path.join(SITE, "status.json"), {}))
    index = _read(os.path.join(HIST, "index.json"), {"days": []})
    days = [d for d in index["days"] if d["date"] != cur["date"]]
    prev_day = max((d["date"] for d in days if d["date"] < cur["date"]), default=None)
    prev = _read(os.path.join(HIST, f"{prev_day}.json"), None) if prev_day else None
    _write(os.path.join(HIST, f"{cur['date']}.json"), cur)
    ch = diff(prev, cur)
    _write(os.path.join(SITE, "changes.json"), ch)

    days.append({"date": cur["date"], "generated_at": cur["generated_at"], **cur["kpis"],
                 "new": len(ch["new"]), "verdict_changes": len(ch["verdict_changes"]), "closed": len(ch["closed"])})
    limit = (datetime.strptime(cur["date"], "%Y-%m-%d") - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    for d in [d for d in days if d["date"] < limit]:
        try:
            os.remove(os.path.join(HIST, f"{d['date']}.json"))
        except FileNotFoundError:
            pass
    days = sorted([d for d in days if d["date"] >= limit], key=lambda d: d["date"])
    _write(os.path.join(HIST, "index.json"), {"days": days})

    md = [f"## Historial del {cur['date']}" + (f" (comparado con {prev_day})" if prev_day else " (primer día guardado)"), "",
          f"- Nuevas (no DESCARTAR): **{len(ch['new'])}** · Cambios de veredicto: **{len(ch['verdict_changes'])}** · "
          f"Cerraron: **{len(ch['closed'])}** · Desaparecieron de las fuentes: {len(ch['removed'])}"]
    for x in ch["verdict_changes"][:10]:
        md.append(f"- {x['from']} → **{x['to']}**: [{x['funder']} – {x['program']}]({x['url']})")
    text = "\n".join(md) + "\n"
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
