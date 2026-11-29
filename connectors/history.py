"""Conectores de historial: NSF Award Search y CORDIS.

Ojo: estas dos fuentes NO publican convocatorias abiertas. Son bases de
proyectos ya financiados. Aquí se usan para estimar el historial del
financiador con Colombia / América Latina (chequeo historial_latam).
"""
from __future__ import annotations

import json
from urllib.parse import quote

from connectors.base import Connector
from core.http import fetch, fetch_json
from core.registry import CONNECTORS

LATAM = ["Colombia", "Brazil", "Mexico", "Chile", "Argentina", "Peru"]


@CONNECTORS.register("nsf_awards", description="NSF Award Search (historial)")
class NsfAwards(Connector):
    def fetch(self, source, ctx):
        counts = {}
        for country in LATAM:
            url = (f"https://api.nsf.gov/services/v1/awards.json?keyword={quote('artificial intelligence ' + country)}"
                   f"&printFields=id,title&rpp=25")
            data = fetch_json(url, respect_robots=False)
            counts[country] = len((data.get("response") or {}).get("award", []))
        total = sum(counts.values())
        return {"national science foundation": {"score": min(1.0, 0.2 + total / 100), "evidence": f"NSF Award Search, premios IA con mención LatAm: {counts}",
                        "counts": counts}}


@CONNECTORS.register("cordis", description="CORDIS (historial)")
class Cordis(Connector):
    def fetch(self, source, ctx):
        q = "contenttype='project' AND 'artificial intelligence' AND 'Colombia'"
        url = f"https://cordis.europa.eu/search?q={quote(q)}&format=json&p=1&num=1"
        _, txt, _ = fetch(url, respect_robots=False)
        data = json.loads(txt)
        hits = None
        for path in (("result", "header", "totalHits"), ("header", "totalHits"), ("totalHits",)):
            cur = data
            for k in path:
                cur = cur.get(k) if isinstance(cur, dict) else None
            if cur is not None:
                hits = int(cur)
                break
        hits = hits or 0
        return {"comision europea": {"score": min(1.0, 0.3 + hits / 60),
                                     "evidence": f"CORDIS: {hits} proyectos de IA con participación de Colombia", "counts": {"CO": hits}}}
