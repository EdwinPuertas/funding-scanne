"""Probar fuentes: pide cada URL de config/sources.json y anota si respondió.

python -m agents.probe  → escribe config/source_status.json y un resumen Markdown
(en $GITHUB_STEP_SUMMARY si existe). El escaneo solo conecta las fuentes con ok=true.
"""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from connectors.eu_sedia import multipart
from core import dates
from core.http import BlockedByRobots, HttpError, fetch, robots_allows

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCES = os.path.join(ROOT, "config", "sources.json")
STATUS = os.path.join(ROOT, "config", "source_status.json")


def probe_one(src: dict) -> dict:
    t0 = time.time()
    p = src.get("probe") or {}
    urls = src.get("urls") or [src["url"]]
    res = {"id": src["id"], "group": src.get("group", "infra"), "url": urls[0], "ok": False,
           "http_status": None, "bytes": 0, "robots": None, "detail": ""}
    try:
        if p.get("method") == "POST":
            status, body, _ = fetch(src["url"], method="POST", data=json.dumps(p["json"]).encode(),
                                    headers={"Content-Type": "application/json"}, respect_robots=False, ttl=0, retries=0)
        elif p.get("method") == "POST_MULTIPART":
            data, ctype = multipart({"query": json.dumps({"bool": {"must": [{"terms": {"status": ["31094502"]}}]}})})
            status, body, _ = fetch(f"{src['url']}?{p['query']}", method="POST", data=data,
                                    headers={"Content-Type": ctype}, respect_robots=False, ttl=0, retries=0)
        elif p.get("method") == "GET":
            status, body, _ = fetch(f"{src['url']}?{p['query']}", respect_robots=False, ttl=0, retries=0)
        else:  # páginas: robots.txt manda
            last = None
            for u in urls:
                res["url"] = u
                res["robots"] = robots_allows(u)
                if not res["robots"]:
                    last = "robots.txt no lo permite"
                    continue
                try:
                    status, body, _ = fetch(u, ttl=0, retries=0)
                    break
                except HttpError as e:
                    last = str(e)
            else:
                raise RuntimeError(last or "sin URL")
        res.update(http_status=status, bytes=len(body), ok=200 <= status < 300 and len(body) > 200)
        res["detail"] = "responde" if res["ok"] else "respuesta vacía"
        must = src.get("must_contain")
        if res["ok"] and must and not all(m.lower() in body.lower() for m in must):
            res["detail"] = f"responde, pero no aparece {must} (¿página movida?)"
    except BlockedByRobots:
        res["detail"] = "robots.txt no lo permite"
    except Exception as e:
        res["detail"] = str(e)[:200]
    res["seconds"] = round(time.time() - t0, 2)
    return res


def main() -> int:
    with open(SOURCES, encoding="utf-8") as f:
        cfg = json.load(f)
    targets = cfg["sources"] + [{**cfg["fx"], "probe": {"method": "GET", "query": ""}},
                                {**cfg["llm"], "probe": {"method": "GET", "query": ""}}]
    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(probe_one, targets))
    # la API de Anthropic responde 4xx sin clave: basta con que conteste
    for r in results:
        if r["id"] == "anthropic":
            r["ok"] = r["http_status"] is not None or "HTTP 40" in r["detail"]
            r["detail"] = "alcanzable" if r["ok"] else r["detail"]
    out = {"probed_at": dates.now_utc().strftime("%Y-%m-%dT%H:%M:%SZ"),
           "sources": {r["id"]: r for r in results}}
    with open(STATUS, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    lines = [f"### Probar fuentes · {out['probed_at']}", "",
             "| Fuente | Grupo | OK | HTTP | Bytes | s | Detalle |", "|---|---|---|---|---|---|---|"]
    for r in sorted(results, key=lambda r: (r["group"], r["id"])):
        lines.append(f"| {r['id']} | {r['group']} | {'✅' if r['ok'] else '❌'} | {r['http_status'] or ''} | "
                     f"{r['bytes']} | {r['seconds']} | {r['detail']} |")
    ok = sum(r["ok"] for r in results)
    lines += ["", f"**{ok}/{len(results)} fuentes responden.** El escaneo usará solo las ✅."]
    md = "\n".join(lines)
    print(md)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(md + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
