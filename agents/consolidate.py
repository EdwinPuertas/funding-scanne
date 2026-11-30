"""Job final: une los grupos, deduplica, normaliza monedas, (opcional) LLM, reglas y publica.

python -m agents.consolidate --in out/ --site site/data
- Deduplica por financiador + programa + ciclo.
- Si una fuente falló hoy, conserva sus ítems de la corrida anterior (su
  verificación envejece y FUENTE_NO_VERIFICADA los limita a VIGILAR).
- Escribe opportunities.json, status.json, runs.json y weekly.md para el panel.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from agents import llm
from agents.weekly import weekly_markdown
from connectors.base import status_from_deadline
from core import dates, dedup, fx
from core.http import fetch_json
from rules.engine import HISTORY_PATH, build_context, evaluate, load_config, load_profile, topic_model, validate_config

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LLM_MAX = int(os.environ.get("LLM_MAX_ITEMS", "40"))
TOPIC_MIN = 0.08


def _read(path, default):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def funder_hq(funder: str, hq_cfg: dict) -> dict | None:
    """Sede del financiador para el mapa (config/funder_hq.json)."""
    n = dedup.norm(funder)
    for r in hq_cfg.get("rules", []):
        if re.search(rf"\b{re.escape(r['match'])}\b", n):
            return {k: r[k] for k in ("city", "country", "lat", "lng")}
    return None


def refresh_status(it: dict) -> str:
    """Recalcula el estado con la fecha de hoy (una convocatoria abierta ayer puede haber cerrado)."""
    if not it.get("deadline"):
        return it["status"]
    st = status_from_deadline(it["deadline"])
    return "proxima" if st == "abierta" and it["status"] == "proxima" else st


def profile_brief(p: dict) -> str:
    a = p["applicant"]
    return (f"{a['name']}, {a['role']}, {a['institution']} ({a['city']}, Colombia; universidad, Sur Global). "
            f"Unidades: {'; '.join(a['units'])}. Temas: {', '.join(p['topics'])}. "
            f"Puede sumar socios internacionales. Idiomas: es, en.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", default="out")
    ap.add_argument("--site", default=os.path.join(ROOT, "site", "data"))
    a = ap.parse_args(argv)
    t0 = time.time()
    cfg = load_config()
    errs = validate_config(cfg)
    if errs:
        raise SystemExit("rules/config.json inválido: " + "; ".join(errs))
    profile = load_profile()

    raws = [_read(p, {}) for p in sorted(glob.glob(os.path.join(a.inp, "raw_*.json")))]
    agents = [r for raw in raws for r in raw.get("agents", [])]
    items = [it for raw in raws for it in raw.get("items", [])]

    # fuentes caídas hoy: conservar sus ítems anteriores
    prev = _read(os.path.join(a.site, "opportunities.json"), {"items": []})["items"]
    failed = {r["id"] for r in agents if r["status"] in ("error", "omitida")}
    carried = [dict(it, carried_over=True) for it in prev
               if (it.get("source") or {}).get("cfg_id") in failed]
    for it in carried:
        it.pop("evaluation", None)
    items += carried

    unique, n_dups = dedup.merge(items)

    # historial automático (NSF, CORDIS)
    history = _read(HISTORY_PATH, {"manual": {}, "auto": {}})
    for raw in raws:
        history.setdefault("auto", {}).update(raw.get("history") or {})
    _write(HISTORY_PATH, history)

    # monedas
    rates = fx.load_rates(fetch=lambda u: fetch_json(u, respect_robots=False, ttl=6 * 3600))
    for it in unique:
        it["amount"] = fx.normalize_amount(it.get("amount"), rates)
        it["status"] = refresh_status(it)

    # agente LLM opcional (no decide nada)
    llm_rep = {"id": "llm_extractor", "group": "consolidar", "connector": "anthropic", "role": "enriquecer",
               "status": "omitida", "records": 0, "invalid": 0, "seconds": 0.0,
               "detail": "sin ANTHROPIC_API_KEY: se usan solo datos de la fuente"}
    if llm.enabled():
        t1 = time.time()
        todo = sorted(unique, key=lambda it: (it["verification"]["status"] != "verificada",
                                              bool(it.get("deadline")) + bool(it.get("amount")) + bool(it.get("eligibility"))))
        todo = [it for it in todo if it.get("raw_text")][:LLM_MAX]
        brief = profile_brief(profile)

        def work(it):
            try:
                it["llm"] = llm.enrich(it, brief, dates.build_deadline)
                return 1, 0
            except Exception as e:
                it["llm"] = {"error": str(e)[:200]}
                return 0, 1
        with ThreadPoolExecutor(max_workers=4) as ex:
            res = list(ex.map(work, todo))
        ok, bad = sum(r[0] for r in res), sum(r[1] for r in res)
        llm_rep.update(status="ok" if not bad else ("error" if not ok else "parcial"), records=ok, invalid=bad,
                       seconds=round(time.time() - t1, 1), detail=f"{ok} ítems enriquecidos con {llm.MODEL}, {bad} fallaron")
        for it in unique:  # el LLM pudo traer fecha o moneda nuevas
            it["amount"] = fx.normalize_amount(it.get("amount"), rates)
            it["status"] = refresh_status(it)
    agents.append(llm_rep)

    # temas y reglas
    model = topic_model()
    hq_cfg = _read(os.path.join(ROOT, "config", "funder_hq.json"), {})
    for it in unique:
        it["funder_hq"] = funder_hq(it["funder"], hq_cfg)
        ctx = build_context(it, profile=profile, history=history, model=model)
        it["topics"] = sorted(set(it.get("topics") or []) | {k for k, v in ctx["sims"].items() if v >= TOPIC_MIN})
        h_score, h_ev = ctx["history"], ctx["history_evidence"]
        it["funder_history"] = {"score": h_score, "evidence": h_ev} if h_score is not None else None
        it["evaluation"] = evaluate(it, cfg, ctx)

    order = {"APLICAR YA": 0, "PREPARAR": 1, "VIGILAR": 2, "DESCARTAR": 3}
    unique.sort(key=lambda it: (order[it["evaluation"]["verdict"]], -it["evaluation"]["score"]))
    public = [{k: v for k, v in it.items() if k != "raw_text"} for it in unique]
    now = dates.now_utc().strftime("%Y-%m-%dT%H:%M:%SZ")
    _write(os.path.join(a.site, "opportunities.json"), {"generated_at": now, "items": public})

    counts = {v: sum(1 for it in unique if it["evaluation"]["verdict"] == v) for v in order}
    alerts = [{"level": "error" if r["status"] == "error" else "warn", "source": r["id"],
               "message": f"{r['id']}: {r['status']} – {r['detail']}"}
              for r in agents if r["status"] in ("error", "vacía", "omitida", "parcial") and r["id"] != "llm_extractor"]
    alerts += [{"level": "info", "source": it["id"], "message": f"Cierra pronto: {it['funder']} – {it['program']} ({it['deadline']['colombia']})"}
               for it in unique if "CIERRA_EN_MENOS_DE_7_DIAS" in it["evaluation"]["flags"]]
    status = {"generated_at": now, "seconds": round(time.time() - t0, 1), "rules_version": cfg["version"],
              "kpis": {"total": len(unique), "duplicates_removed": n_dups, "carried_over": len(carried), **counts},
              "fx": {"source": rates["source"], "date": rates["date"], "COP": rates["rates"].get("COP"),
                     "EUR": rates["rates"].get("EUR")},
              "llm": {"enabled": llm.enabled(), "model": llm.MODEL if llm.enabled() else None},
              "home": hq_cfg.get("home"), "agents": agents, "alerts": alerts}
    _write(os.path.join(a.site, "status.json"), status)
    runs = _read(os.path.join(a.site, "runs.json"), [])
    runs = (runs + [{"at": now, **status["kpis"], "errors": sum(r["status"] == "error" for r in agents)}])[-90:]
    _write(os.path.join(a.site, "runs.json"), runs)

    md = weekly_markdown(public, status)
    with open(os.path.join(a.site, "weekly.md"), "w", encoding="utf-8") as f:
        f.write(md)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(md + "\n")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
