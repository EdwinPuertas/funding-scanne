"""Motor de reglas enchufable (misma arquitectura que nba-scanner).

Lee rules/config.json, carga los chequeos y banderas registrados
(rules/checks/*, rules/flags/*) y evalúa una oportunidad.
Puntaje = 100 × Σ(fracción × peso) / Σ(pesos activos).
Banderas: force fija el veredicto, cap lo limita, warn solo avisa.
Un force a DESCARTAR siempre gana. Solo librería estándar.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache

from core import dates
from core.dedup import norm
from core.registry import CHECKS, FLAGS, autodiscover
from core.textsim import TopicModel

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(ROOT, "rules", "config.json")
PROFILE_PATH = os.path.join(ROOT, "config", "profile.json")
WEIGHTS_PATH = os.path.join(ROOT, "config", "affinity_weights.json")
HISTORY_PATH = os.path.join(ROOT, "config", "funder_history.json")
RANK = {"DESCARTAR": 0, "VIGILAR": 1, "PREPARAR": 2, "APLICAR YA": 3}

autodiscover("rules.checks")
autodiscover("rules.flags")


def _read(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_config(path: str | None = None) -> dict:
    return _read(path or os.environ.get("RULES_CONFIG", CONFIG_PATH))


def load_profile() -> dict:
    return _read(PROFILE_PATH)


@lru_cache(maxsize=4)
def topic_model(weights_path: str = WEIGHTS_PATH) -> TopicModel:
    w = (_read(weights_path, {}) or {}).get("weights")
    return TopicModel(load_profile()["topics"], w)


def validate_config(cfg: dict) -> list[str]:
    errors = []
    for name in cfg.get("checks", {}):
        if name not in CHECKS:
            errors.append(f"chequeo '{name}' en config pero no registrado")
    for name, f in cfg.get("flags", {}).items():
        if name not in FLAGS:
            errors.append(f"bandera '{name}' en config pero no registrada")
        if f.get("action") not in ("force", "cap", "warn"):
            errors.append(f"bandera '{name}': acción inválida")
        if f.get("action") != "warn" and f.get("verdict") not in RANK:
            errors.append(f"bandera '{name}': veredicto inválido")
    if not any(c.get("enabled") for c in cfg.get("checks", {}).values()):
        errors.append("no hay chequeos activos")
    return errors


def history_for(funder: str, history: dict) -> tuple[float | None, str | None]:
    n = norm(funder)
    for bucket in ("manual", "auto"):
        for k, v in (history.get(bucket) or {}).items():
            if k and (k == n or k in n):
                return float(v["score"]), v.get("evidence")
    return None, None


def item_text(item: dict) -> str:
    return " ".join(filter(None, [item.get("title"), item.get("program"), item.get("description"),
                                  " ".join(item.get("topics") or []), (item.get("raw_text") or "")[:3000]]))


def build_context(item: dict, profile: dict | None = None, history: dict | None = None,
                  model: TopicModel | None = None, ref=None) -> dict:
    profile = profile or load_profile()
    history = history if history is not None else _read(HISTORY_PATH, {})
    model = model or topic_model()
    aff, sims = model.score(item_text(item))
    h_score, h_ev = history_for(item["funder"], history)
    return {"item": item, "profile": profile, "days_left": dates.days_left(item.get("deadline"), ref),
            "affinity": aff, "sims": sims, "history": h_score, "history_evidence": h_ev, "ref": ref}


def evaluate(item: dict, cfg: dict | None = None, ctx: dict | None = None) -> dict:
    cfg = cfg or load_config()
    ctx = ctx or build_context(item)

    checks, total_w, total_pts = [], 0.0, 0.0
    for name, c in cfg["checks"].items():
        if not c.get("enabled"):
            continue
        frac, detail = CHECKS.get(name)(ctx, c.get("params", {}))
        frac = max(0.0, min(1.0, float(frac)))
        w = float(c["weight"])
        total_w += w
        total_pts += frac * w
        checks.append({"check": name, "points": round(frac * w, 1), "max": w, "detail": detail})
    score = round(100 * total_pts / total_w) if total_w else 0

    verdict = next(v for t, v in cfg["verdicts"] if score >= t)
    flags, warnings = [], []
    for name, f in cfg["flags"].items():
        if not f.get("enabled"):
            continue
        hit = FLAGS.get(name)(ctx, f.get("params", {}))
        if not hit:
            continue
        flags.append(name)
        if f["action"] == "warn":
            warnings.append(name)
        elif f["action"] == "force":
            verdict = f["verdict"]
        elif f["action"] == "cap" and RANK[verdict] > RANK[f["verdict"]]:
            verdict = f["verdict"]
    forced = [cfg["flags"][n]["verdict"] for n in flags if cfg["flags"][n]["action"] == "force"]
    if forced:
        verdict = min(forced + [verdict], key=RANK.get)

    top = sorted(ctx["sims"].items(), key=lambda kv: -kv[1])
    return {"id": item["id"], "score": score, "verdict": verdict, "flags": flags, "warnings": warnings,
            "checks": checks, "affinity": ctx["affinity"],
            "topic_sims": dict(top), "days_left": None if ctx["days_left"] is None else round(ctx["days_left"], 1),
            "rules_version": cfg.get("version")}
