"""Workflow 'Entrenar': ajusta los pesos de afinidad por tema con tus marcas del panel.

Etiquetas: "aplicare" = 1, "no_aplica" = 0. "datos_incorrectos" no entrena (es un
error de la fuente, no una preferencia) y se lista en el informe.
Ajuste: búsqueda por coordenadas de un peso por tema (0.2 a 2.0) que maximiza el AUC.
Quality gate: ≥ 8 marcas, ≥ 3 por clase, y el AUC en validación cruzada debe
superar al de los pesos actuales en al menos 0.02. Si no, no se cambia nada.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
from datetime import datetime

from core import dates
from core.textsim import TopicModel
from rules.engine import WEIGHTS_PATH, item_text, load_profile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARKS = os.path.join(ROOT, "site", "data", "marks.json")
OPPS = os.path.join(ROOT, "site", "data", "opportunities.json")
LOG = os.path.join(ROOT, "site", "data", "training.json")
GRID = [0.2, 0.4, 0.6, 0.8, 1.0, 1.25, 1.5, 2.0]
MIN_N, MIN_CLASS, MIN_GAIN = 8, 3, 0.02


def auc(scores: list[float], labels: list[int]) -> float:
    pos = [s for s, y in zip(scores, labels) if y == 1]
    neg = [s for s, y in zip(scores, labels) if y == 0]
    if not pos or not neg:
        return 0.5
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def score_with(sims: list[dict], weights: dict) -> list[float]:
    out = []
    wsum = sum(weights.values()) or 1
    for s in sims:
        w = {k: s[k] * weights[k] for k in weights}
        out.append(0.7 * max(w.values()) + 0.3 * sum(w.values()) / wsum)
    return out


def fit(sims, labels, start: dict, rounds: int = 3) -> dict:
    w = dict(start)
    for _ in range(rounds):
        for k in w:
            best = (auc(score_with(sims, w), labels), w[k])
            for g in GRID:
                cand = {**w, k: g}
                a = auc(score_with(sims, cand), labels)
                if a > best[0] + 1e-9:
                    best = (a, g)
            w[k] = best[1]
    return w


def cv_auc(sims, labels, start, k: int = 4, seed: int = 7) -> float:
    idx = list(range(len(labels)))
    random.Random(seed).shuffle(idx)
    folds = [idx[i::k] for i in range(k)]
    preds = [0.0] * len(labels)
    for f in folds:
        tr = [i for i in idx if i not in f]
        w = fit([sims[i] for i in tr], [labels[i] for i in tr], start)
        for i, s in zip(f, score_with([sims[i] for i in f], w)):
            preds[i] = s
    return auc(preds, labels)


def marks_until(marks: list[dict], until: str | None) -> list[dict]:
    """Marcas hechas antes de la medianoche (hora de Colombia) del día `until` (AAAA-MM-DD)."""
    if not until:
        return marks
    out = []
    for m in marks:
        at = datetime.fromisoformat(m["at"].replace("Z", "+00:00")).astimezone(dates.CO).date().isoformat()
        if at < until:
            out.append(m)
    return out


def load_labeled(until: str | None = None) -> tuple[list[str], list[int], list[str], list[str]]:
    marks = (json.load(open(MARKS, encoding="utf-8")) if os.path.exists(MARKS) else {}).get("marks", [])
    marks = marks_until(marks, until)
    opps = {it["id"]: it for it in json.load(open(OPPS, encoding="utf-8"))["items"]} if os.path.exists(OPPS) else {}
    latest = {}
    for m in marks:  # la última marca de cada ítem manda
        latest[m["id"]] = m
    texts, labels, ids, wrong = [], [], [], []
    for i, m in latest.items():
        if m["mark"] == "datos_incorrectos":
            wrong.append(i)
            continue
        if m["mark"] not in ("aplicare", "no_aplica"):
            continue
        text = item_text(opps[i]) if i in opps else (m.get("snapshot") or {}).get("text")
        if not text:
            continue
        texts.append(text)
        labels.append(1 if m["mark"] == "aplicare" else 0)
        ids.append(i)
    return texts, labels, ids, wrong


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--previous-day", action="store_true",
                    help="usar solo las marcas hechas hasta el final de ayer (hora de Colombia)")
    a = ap.parse_args(argv)
    until = dates.now_utc().astimezone(dates.CO).date().isoformat() if a.previous_day else None
    profile = load_profile()
    current = (json.load(open(WEIGHTS_PATH, encoding="utf-8")) if os.path.exists(WEIGHTS_PATH) else {}).get("weights") \
        or {k: t.get("weight", 1.0) for k, t in profile["topics"].items()}
    texts, labels, ids, wrong = load_labeled(until)
    model = TopicModel(profile["topics"])
    sims = [model.similarities(t) for t in texts]
    n, npos = len(labels), sum(labels)
    lines = ["## Entrenar pesos de afinidad" + (f" (marcas hasta el {until}, exclusive)" if until else ""), "", f"- Marcas útiles: **{n}** (aplicaré {npos}, no aplica {n - npos})",
             f"- Reportadas como datos incorrectos (no entrenan): {len(wrong)}"]
    accepted = False
    result = {"at": dates.now_utc().strftime("%Y-%m-%dT%H:%M:%SZ"), "until": until, "n": n, "positives": npos,
              "wrong_data": len(wrong), "auc_before": None, "auc_cv": None, "accepted": False, "reason": None}
    if n < MIN_N or npos < MIN_CLASS or n - npos < MIN_CLASS:
        lines.append(f"- ❌ Quality gate: hacen falta ≥ {MIN_N} marcas y ≥ {MIN_CLASS} por clase. No se cambia nada.")
        result["reason"] = "pocas marcas"
    else:
        base = auc(score_with(sims, current), labels)
        cv = cv_auc(sims, labels, current)
        result.update(auc_before=round(base, 4), auc_cv=round(cv, 4))
        lines += [f"- AUC con pesos actuales: **{base:.3f}**", f"- AUC en validación cruzada (4 pliegues) con pesos nuevos: **{cv:.3f}**"]
        if cv >= base + MIN_GAIN:
            new = fit(sims, labels, current)
            json.dump({"updated_at": dates.now_utc().strftime("%Y-%m-%dT%H:%M:%SZ"), "n_labels": n,
                       "auc_before": round(base, 4), "auc_cv": round(cv, 4), "weights": new},
                      open(WEIGHTS_PATH, "w", encoding="utf-8"), indent=2)
            accepted = True
            result.update(accepted=True, reason="mejora el AUC", weights=new)
            lines += ["- ✅ Quality gate superado: se guardan los pesos nuevos.", "", "| Tema | Antes | Después |", "|---|---|---|"]
            lines += [f"| {k} | {current.get(k, 1.0)} | {new[k]} |" for k in new]
        else:
            lines.append(f"- ❌ Quality gate: la mejora ({cv - base:+.3f}) no llega a +{MIN_GAIN}. No se cambia nada.")
            result["reason"] = f"mejora insuficiente ({cv - base:+.3f})"
    log = json.load(open(LOG, encoding="utf-8")) if os.path.exists(LOG) else []
    json.dump((log + [result])[-120:], open(LOG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    md = "\n".join(lines) + "\n"
    print(md)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(md)
    if os.environ.get("GITHUB_OUTPUT"):
        open(os.environ["GITHUB_OUTPUT"], "a").write(f"accepted={'true' if accepted else 'false'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
