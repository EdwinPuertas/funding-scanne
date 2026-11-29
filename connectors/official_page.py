"""Monitor de páginas oficiales (fundaciones, BID, CAF, créditos de nube, iNNpulsa).

Por cada fuente descarga su página oficial (robots.txt + caché + frecuencia baja)
y crea UN ítem del programa con lo que la página dice HOY:
- verificada solo si la página respondió 200 y contiene el texto esperado (must_contain);
- fecha de cierre solo si aparece escrita junto a una palabra de cierre;
- 'permanente' si la página habla de postulación continua.
Nada se rellena a mano: si la página no lo dice, el campo queda vacío (el agente
LLM opcional puede extraerlo del mismo texto, y las reglas lo tratan como desconocido).
"""
from __future__ import annotations

from connectors.base import Connector, new_item, status_from_deadline
from core import dates, htmltext
from core.http import BlockedByRobots, HttpError, fetch
from core.registry import CONNECTORS


def read_official(source: dict) -> tuple[str, dict, int | None, str | None]:
    """Prueba las URLs en orden. Devuelve (url, parsed, http_status, error)."""
    err = None
    for url in source.get("urls") or [source["url"]]:
        try:
            status, page, _ = fetch(url)
            return url, htmltext.parse(page, url), status, None
        except BlockedByRobots:
            err = f"robots.txt no permite {url}"
        except HttpError as e:
            err = str(e)
    return (source.get("urls") or [source["url"]])[0], {"title": "", "text": "", "links": []}, None, err


@CONNECTORS.register("official_page", description="Página oficial del programa")
class OfficialPage(Connector):
    def fetch(self, source, ctx):
        url, parsed, http_status, err = read_official(source)
        if err:
            raise RuntimeError(err)
        text = parsed["text"]
        must = source.get("must_contain") or []
        verified = http_status == 200 and all(m.lower() in text.lower() or m.lower() in parsed["title"].lower() for m in must)
        tz = source.get("tz", "America/New_York")
        dl, evidence = dates.find_deadline(text, tz)
        desc = htmltext.snippet_around(text, ["apply", "eligib", "postula", "convocatoria", "grant", "funding", "credits"], 900)
        if evidence:
            desc = f"{desc}\n· Evidencia de cierre en la página: «{evidence}»"
        return [new_item(
            source, program=source["program"], title=parsed["title"] or source["program"], url=url,
            type_=source.get("type"), status=status_from_deadline(dl), deadline=dl,
            cycle=((dl or {}).get("local") or "")[:4] or None, source_id=source["id"],
            description=desc, verified=verified, method="pagina_oficial", http_status=http_status,
            raw_text=text,
        )]


@CONNECTORS.register("innpulsa", description="iNNpulsa: enlaces a convocatorias en su página oficial")
class Innpulsa(Connector):
    def fetch(self, source, ctx):
        url, parsed, http_status, err = read_official(source)
        if err:
            raise RuntimeError(err)
        items, seen = [], set()
        for href, label in parsed["links"]:
            if "convocatorias.innpulsacolombia.com/convocatoria/" not in href or href in seen or not label:
                continue
            seen.add(href)
            items.append(new_item(
                source, program=label[:120], title=label, url=href, type_="convocatoria_publica",
                status="desconocido", source_id=href.rsplit("/", 1)[-1],
                description=f"Enlace publicado por iNNpulsa en {url}. Abre la ficha para fechas y términos.",
                verified=False, method="enlace_en_pagina_oficial", http_status=http_status, raw_text=label,
            ))
        return items


@CONNECTORS.register("rss", description="Feed RSS/Atom oficial")
class Rss(Connector):
    def fetch(self, source, ctx):
        import xml.etree.ElementTree as ET
        status, body, _ = fetch(source["url"])
        root = ET.fromstring(body.encode("utf-8", "replace"))
        terms = [t.lower() for t in source.get("filter_terms", [])]
        items = []
        for it in root.iter():
            if not it.tag.endswith("item") and not it.tag.endswith("entry"):
                continue
            get = lambda name: next((c.text or "" for c in it if c.tag.endswith(name)), "")
            title, link, desc = get("title"), get("link"), get("description") or get("summary")
            if not link:
                link = next((c.attrib.get("href", "") for c in it if c.tag.endswith("link")), "")
            blob = f"{title} {desc}".lower()
            if terms and not any(t in blob for t in terms):
                continue
            if not link.startswith("https://"):
                continue
            items.append(new_item(
                source, program=title[:120], title=title, url=link, type_=source.get("type", "grant"),
                status="desconocido", source_id=link, description=htmltext.parse(desc)["text"][:800],
                method="rss", http_status=status, raw_text=f"{title} {desc}"[:3000],
                eligibility={"countries": ["US"], "excluded_countries": [], "institution_types": [], "stage": [],
                             "confidence": "inferida", "notes": "Feed de Grants.gov: revisar elegibilidad en la ficha."},
            ))
        return items
