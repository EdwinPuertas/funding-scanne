"""Evalúa una oportunidad desde JSON: python -m rules.cli examples/aplicar-ya.json"""
from __future__ import annotations

import json
import sys
from datetime import datetime

from core import dates
from core.schema import validate
from rules.engine import RANK, build_context, evaluate


def run(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    item = doc.get("item", doc)
    errors = validate(item)
    if errors:
        raise SystemExit(f"{path}: no cumple el esquema:\n  " + "\n  ".join(errors))
    ref = datetime.strptime(doc["ref"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dates.UTC) if doc.get("ref") else None
    res = evaluate(item, ctx=build_context(item, ref=ref))
    exp = doc.get("expected") or {}
    ok = True
    if "verdict" in exp:
        ok &= res["verdict"] == exp["verdict"]
    if "verdict_at_least" in exp:
        ok &= RANK[res["verdict"]] >= RANK[exp["verdict_at_least"]]
    for fl in exp.get("flags_include", []):
        ok &= fl in res["flags"]
    res["expected"], res["matches_expected"] = exp, ok
    return res


if __name__ == "__main__":
    bad = 0
    for p in sys.argv[1:]:
        r = run(p)
        bad += not r["matches_expected"]
        print(f"{'OK ' if r['matches_expected'] else 'MAL'} {p}: {r['verdict']} ({r['score']}) flags={r['flags']}")
        for c in r["checks"]:
            print(f"     {c['check']:<18} {c['points']:>5}/{c['max']:<3} {c['detail']}")
    sys.exit(1 if bad else 0)
