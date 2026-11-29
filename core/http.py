"""Cliente HTTP respetuoso: robots.txt, caché en disco, frecuencia baja por host.

Solo librería estándar. La caché vive en .cache/http (GitHub Actions la conserva
entre corridas con actions/cache). Las APIs oficiales no pasan por robots.txt
porque están hechas para consumo automático; las páginas sí.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
import urllib.robotparser
from urllib.parse import urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.environ.get("HTTP_CACHE_DIR", os.path.join(ROOT, ".cache", "http"))
USER_AGENT = os.environ.get(
    "SCANNER_UA",
    "ai-funding-scanner/0.1 (+https://github.com/EdwinPuertas/ai-funding-scanner; investigación académica UTB)")
MIN_INTERVAL = float(os.environ.get("HTTP_MIN_INTERVAL", "3"))   # segundos entre pedidos al mismo host
DEFAULT_TTL = int(os.environ.get("HTTP_CACHE_TTL", str(20 * 3600)))

_lock = threading.Lock()
_last_hit: dict[str, float] = {}
_host_locks: dict[str, threading.Lock] = {}
_robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}


class BlockedByRobots(Exception):
    pass


class HttpError(Exception):
    def __init__(self, status, url, detail=""):
        super().__init__(f"HTTP {status} en {url} {detail}".strip())
        self.status = status


def _host_lock(host: str) -> threading.Lock:
    with _lock:
        return _host_locks.setdefault(host, threading.Lock())


def _throttle(host: str):
    with _host_lock(host):
        wait = MIN_INTERVAL - (time.time() - _last_hit.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        _last_hit[host] = time.time()


def robots_allows(url: str) -> bool:
    parts = urlsplit(url)
    base = f"{parts.scheme}://{parts.netloc}"
    if base not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            req = urllib.request.Request(base + "/robots.txt", headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=15) as r:
                rp.parse(r.read().decode("utf-8", "replace").splitlines())
        except urllib.error.HTTPError as e:
            # 4xx = no hay robots.txt (todo permitido); 5xx = no sabemos, no rastrear
            rp = rp if 400 <= e.code < 500 else None
            if rp is not None:
                rp.parse([])
        except Exception:
            rp = None
        _robots[base] = rp
    rp = _robots[base]
    return bool(rp and rp.can_fetch(USER_AGENT, url))


def _cache_path(key: str) -> str:
    return os.path.join(CACHE_DIR, hashlib.sha1(key.encode()).hexdigest() + ".json")


def fetch(url: str, *, method: str = "GET", data: bytes | None = None, headers: dict | None = None,
          respect_robots: bool = True, ttl: int = DEFAULT_TTL, timeout: int = 30,
          retries: int = 2) -> tuple[int, str, dict]:
    """Devuelve (status, texto, meta). Usa caché con ETag/Last-Modified."""
    if respect_robots and not robots_allows(url):
        raise BlockedByRobots(url)
    key = f"{method} {url} {hashlib.sha1(data or b'').hexdigest()}"
    path = _cache_path(key)
    cached = None
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            cached = json.load(f)
        if time.time() - cached["at"] < ttl:
            return cached["status"], cached["body"], {"cache": "hit", "url": url}
    h = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip", **(headers or {})}
    if cached and method == "GET":
        if cached.get("etag"):
            h["If-None-Match"] = cached["etag"]
        if cached.get("last_modified"):
            h["If-Modified-Since"] = cached["last_modified"]
    host = urlsplit(url).netloc
    last_err = None
    for attempt in range(retries + 1):
        _throttle(host)
        try:
            req = urllib.request.Request(url, data=data, headers=h, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                charset = r.headers.get_content_charset() or "utf-8"
                body = raw.decode(charset, "replace")
                entry = {"at": time.time(), "status": r.status, "body": body,
                         "etag": r.headers.get("ETag"), "last_modified": r.headers.get("Last-Modified")}
                os.makedirs(CACHE_DIR, exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(entry, f)
                return r.status, body, {"cache": "miss", "url": url}
        except urllib.error.HTTPError as e:
            if e.code == 304 and cached:
                cached["at"] = time.time()
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(cached, f)
                return cached["status"], cached["body"], {"cache": "revalidated", "url": url}
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(5 * (attempt + 1))
                last_err = e
                continue
            raise HttpError(e.code, url) from None
        except Exception as e:  # timeouts, DNS, TLS
            last_err = e
            if attempt < retries:
                time.sleep(3 * (attempt + 1))
                continue
    raise HttpError("sin respuesta", url, str(last_err))


def fetch_json(url: str, **kw):
    status, body, _ = fetch(url, **kw)
    return json.loads(body)


def post_json(url: str, payload: dict, **kw):
    status, body, _ = fetch(url, method="POST", data=json.dumps(payload).encode(),
                            headers={"Content-Type": "application/json", "Accept": "application/json"},
                            respect_robots=False, **kw)
    return json.loads(body)
