"""HTML → texto plano, enlaces y tablas. Solo librería estándar."""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from urllib.parse import urljoin

SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form"}
BLOCK = {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "br", "section", "article", "td", "th", "table"}


class _Parser(HTMLParser):
    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.parts: list[str] = []
        self.links: list[tuple[str, str]] = []
        self.title = ""
        self._skip = 0
        self._a: list | None = None
        self._in_title = False
        self.rows: list[list[dict]] = []
        self._row: list[dict] | None = None
        self._cell: dict | None = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in SKIP:
            self._skip += 1
        if tag == "title":
            self._in_title = True
        if tag in BLOCK:
            self.parts.append("\n")
        if tag == "a" and a.get("href"):
            self._a = [urljoin(self.base, a["href"]), ""]
        if tag == "tr":
            self._row = []
        if tag in ("td", "th") and self._row is not None:
            self._cell = {"text": "", "href": None}

    def handle_endtag(self, tag):
        if tag in SKIP and self._skip:
            self._skip -= 1
        if tag == "title":
            self._in_title = False
        if tag == "a" and self._a:
            self.links.append((self._a[0], " ".join(self._a[1].split())))
            if self._cell is not None and not self._cell["href"]:
                self._cell["href"] = self._a[0]
            self._a = None
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._cell["text"] = " ".join(self._cell["text"].split())
            self._row.append(self._cell)
            self._cell = None
        if tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._skip:
            return
        self.parts.append(data)
        if self._a is not None:
            self._a[1] += data
        if self._cell is not None:
            self._cell["text"] += data


def parse(page: str, base: str = "") -> dict:
    p = _Parser(base)
    p.feed(page)
    text = html.unescape("".join(p.parts))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    return {"title": " ".join(p.title.split()), "text": text, "links": p.links, "rows": p.rows}


def snippet_around(text: str, terms: list[str], size: int = 700) -> str:
    low = text.lower()
    for t in terms:
        i = low.find(t.lower())
        if i >= 0:
            start = max(0, i - size // 4)
            return text[start:start + size].strip()
    return text[:size].strip()
