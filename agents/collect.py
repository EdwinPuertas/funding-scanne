"""Agente recolector de UN grupo de fuentes (un job de la matriz de GitHub Actions).

python -m agents.collect --group apis --out out/
Dentro del grupo, cada fuente se descarga en paralelo (hilos). Cada ítem se
valida contra el esquema; los inválidos se descartan y se cuentan.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import connectors  # noqa: F401
from core import dates
from core.registry import CONNECTORS, autodiscover
from core.schema import validate
from rules.engine import load_profile

autodiscover("connectors")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_sources() -> tuple[list[dict], dict | None]:
    with open(os.path.join(ROOT, "config", "sources.json"), encoding="utf-8") as f:
        sources = json.load(f)["sources"]
    status_path = os.path.join(ROOT, "config", "source_status.json")
    status = None
    if os.path.exists(status_path):
        with open(status_path, encoding="utf-8") as f:
            status = json.load(f)
    return sources, status


def run_source(src: dict, ctx: dict, status: dict | None, force: bool) -> dict:
    t0 = time.time()
    rep = {"id": src["id"], "group": src["group"], "connector": src["connector"], "role": src.get("role", "items"),
           "status": "ok", "records": 0, "invalid": 0, "seconds": 0.0, "detail": "", "items": [], "history": {}}
    st = ((status or {}).get("sources") or {}).get(src["id"])
    if status is not None and not force and not (st and st.get("ok")):
        rep.update(status="omitida", detail=f"no respondió en 'Probar fuentes': {(st or {}).get('detail', 'sin probar')}")
        return rep
    try:
        out = CONNECTORS.get(src["connector"])().fetch(src, ctx)
        if src.get("role") == "historial":
            rep["history"] = out
            rep["records"] = len(out)
        else:
            for it in out:
                errs = validate(it)
                if errs:
                    rep["invalid"] += 1
                    rep["detail"] = f"inválido: {errs[0]}"
                else:
                    rep["items"].append(it)
            rep["records"] = len(rep["items"])
            if not rep["records"]:
                rep["status"] = "vacía"
                rep["detail"] = rep["detail"] or "la fuente respondió sin oportunidades"
    except Exception as e:
        rep.update(status="error", detail=f"{type(e).__name__}: {str(e)[:240]}")
    rep["seconds"] = round(time.time() - t0, 2)
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", required=True)
    ap.add_argument("--out", default="out")
    ap.add_argument("--force", action="store_true", help="ignorar config/source_status.json")
    a = ap.parse_args(argv)
    sources, status = load_sources()
    mine = [s for s in sources if s["group"] == a.group]
    ctx = {"profile": load_profile()}
    with ThreadPoolExecutor(max_workers=6) as ex:
        reports = list(ex.map(lambda s: run_source(s, ctx, status, a.force), mine))
    items = [it for r in reports for it in r.pop("items")]
    history = {}
    for r in reports:
        history.update(r.pop("history"))
    os.makedirs(a.out, exist_ok=True)
    doc = {"group": a.group, "collected_at": dates.now_utc().strftime("%Y-%m-%dT%H:%M:%SZ"),
           "items": items, "history": history, "agents": reports}
    with open(os.path.join(a.out, f"raw_{a.group}.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)
    for r in reports:
        print(f"[{a.group}] {r['id']:<18} {r['status']:<8} {r['records']:>4} ítems  {r['seconds']:>6}s  {r['detail']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
