"""Afinidad temática ligera: TF-IDF bilingüe (es/en) + coseno, sin dependencias.

Cada tema del perfil es un "documento" con sus términos. La afinidad de una
oportunidad es el máximo ponderado de coseno contra los temas; los pesos por
tema salen de config/affinity_weights.json (los ajusta el workflow Entrenar).
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

STOP = set("""
a al algo and are as at be by con de del el en es for from has in is it la las los
of on or para por que se the their this to un una y with will can may our your we you
sus su lo le les más mas como también tambien
""".split())


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def _stem(w: str) -> str:
    # recorte suave común a español e inglés
    for suf in ("aciones", "ations", "ación", "acion", "ation", "mente", "ments", "ment",
                "ings", "ing", "idades", "idad", "ities", "ity", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def tokens(text: str) -> list[str]:
    t = _strip_accents((text or "").lower())
    words = [w for w in re.findall(r"[a-z0-9]+", t) if w not in STOP and len(w) > 1]
    stems = [_stem(w) for w in words]
    bigrams = [f"{a}_{b}" for a, b in zip(stems, stems[1:])]
    return stems + bigrams


class TopicModel:
    def __init__(self, topics: dict[str, dict], weights: dict[str, float] | None = None):
        self.names = list(topics)
        docs = {n: Counter(tokens(" ".join(t["terms"]))) for n, t in topics.items()}
        df = Counter()
        for c in docs.values():
            df.update(set(c))
        n = len(docs)
        self.idf = {term: math.log((1 + n) / (1 + d)) + 1 for term, d in df.items()}
        self.vecs = {name: self._vec(c) for name, c in docs.items()}
        self.weights = {name: float((weights or {}).get(name, topics[name].get("weight", 1.0)))
                        for name in self.names}

    def _vec(self, counts: Counter) -> dict[str, float]:
        v = {t: (1 + math.log(c)) * self.idf.get(t, 0.0) for t, c in counts.items() if t in self.idf}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / norm for t, x in v.items()}

    def similarities(self, text: str) -> dict[str, float]:
        q = self._vec(Counter(tokens(text)))
        return {n: round(sum(q.get(t, 0.0) * x for t, x in vec.items()), 4) for n, vec in self.vecs.items()}

    def score(self, text: str) -> tuple[float, dict[str, float]]:
        sims = self.similarities(text)
        wsum = sum(self.weights.values()) or 1.0
        weighted = {n: sims[n] * self.weights[n] for n in self.names}
        best = max(weighted.values()) if weighted else 0.0
        mean = sum(weighted.values()) / wsum
        return round(0.7 * best + 0.3 * mean, 4), sims
