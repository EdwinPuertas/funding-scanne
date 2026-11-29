"""Fechas de cierre: se guardan con su zona original y se muestran en Colombia y GMT.

Ejemplo: 23:59 en Colombia (UTC-5) = 04:59 GMT del día siguiente.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

CO = ZoneInfo("America/Bogota")
UTC = timezone.utc

MESES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
    "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
}
MONTHS = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"])}
MONTHS.update({m[:3]: i for m, i in list(MONTHS.items())})
MONTHS["sept"] = 9
MONTHS.update({m[:3]: i for m, i in MESES.items()})


def now_utc() -> datetime:
    return datetime.now(UTC)


def build_deadline(local: str | None, tz: str | None, *, time_assumed: bool = False,
                   rolling: bool = False) -> dict | None:
    """local = 'YYYY-MM-DDTHH:MM' en la zona tz. Devuelve el bloque deadline del esquema."""
    if rolling and not local:
        return {"local": None, "tz": None, "utc": None, "colombia": None, "gmt": None,
                "time_assumed": False, "rolling": True}
    if not local:
        return None
    tzname = tz or "America/Bogota"
    dt = datetime.fromisoformat(local).replace(tzinfo=ZoneInfo(tzname))
    u = dt.astimezone(UTC)
    return {
        "local": dt.strftime("%Y-%m-%dT%H:%M"),
        "tz": tzname,
        "utc": u.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "colombia": dt.astimezone(CO).strftime("%Y-%m-%d %H:%M (COT, UTC-5)"),
        "gmt": u.strftime("%Y-%m-%d %H:%M GMT"),
        "time_assumed": time_assumed,
        "rolling": rolling,
    }


def deadline_utc(deadline: dict | None) -> datetime | None:
    if not deadline or not deadline.get("utc"):
        return None
    return datetime.strptime(deadline["utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def days_left(deadline: dict | None, ref: datetime | None = None) -> float | None:
    d = deadline_utc(deadline)
    if d is None:
        return None
    return (d - (ref or now_utc())).total_seconds() / 86400


def _time_from_text(s: str) -> tuple[int, int] | None:
    m = re.search(r"(\d{1,2})[:.](\d{2})\s*(a\.?\s?m\.?|p\.?\s?m\.?)?", s, re.I)
    if not m:
        m2 = re.search(r"(\d{1,2})\s*(a\.?\s?m\.?|p\.?\s?m\.?)", s, re.I)
        if not m2:
            return None
        h, mi, ap = int(m2.group(1)), 0, m2.group(2)
    else:
        h, mi, ap = int(m.group(1)), int(m.group(2)), m.group(3)
    if ap and ap.lower().startswith("p") and h < 12:
        h += 12
    if ap and ap.lower().startswith("a") and h == 12:
        h = 0
    if 0 <= h < 24 and 0 <= mi < 60:
        return h, mi
    return None


def parse_date_text(s: str) -> date | None:
    """Reconoce '13 de noviembre de 2026', 'November 13, 2026', '13 Nov 2026', '2026-11-13', '13/11/2026'."""
    s = s.strip().lower()
    m = re.search(r"(\d{1,2})\s+de\s+([a-záéíóú]+)\s+(?:de|del)\s+(\d{4})", s)
    if m and m.group(2) in MESES:
        return _safe(int(m.group(3)), MESES[m.group(2)], int(m.group(1)))
    m = re.search(r"([a-z]{3,10})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", s)
    if m and _month(m.group(1)):
        return _safe(int(m.group(3)), _month(m.group(1)), int(m.group(2)))
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]{3,10})\.?,?\s+(\d{4})", s)
    if m and _month(m.group(2)):
        return _safe(int(m.group(3)), _month(m.group(2)), int(m.group(1)))
    m = re.search(r"([a-záéíóú]{3,10})\s+(\d{1,2})\s+de\s+(\d{4})", s)
    if m and _month(m.group(1)):
        return _safe(int(m.group(3)), _month(m.group(1)), int(m.group(2)))
    m = re.search(r"(\d{1,2})[-/ ]([a-z]{3})[a-z]*\.?[-/ ](\d{4})", s)
    if m and _month(m.group(2)):
        return _safe(int(m.group(3)), _month(m.group(2)), int(m.group(1)))
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return _safe(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:  # formato latino dd/mm/aaaa
        return _safe(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    return None


def _month(name: str) -> int | None:
    return MONTHS.get(name) or MESES.get(name)


def _safe(y, mo, d):
    try:
        return date(y, mo, d)
    except ValueError:
        return None


DEADLINE_CUES = re.compile(
    r"(radicaci[oó]n\s+de\s+(los\s+)?proyectos|cierre\s+de\s+(la\s+)?(recepci[oó]n|inscripci[oó]n|postulaci[oó]n)|fecha\s+(de\s+)?cierre|cierre\s+de\s+(la\s+)?convocatoria|cierra|cierre|fecha\s+l[ií]mite|"
    r"hasta\s+el|deadline|closes?|closing\s+date|due\s+date|applications?\s+due|submit\s+by)", re.I)
ROLLING_CUES = re.compile(
    r"(rolling basis|on a rolling|accepted year[- ]round|open year[- ]round|ongoing|"
    r"convocatoria permanente|ventanilla abierta|postulaci[oó]n permanente|any time|anytime)", re.I)


def find_deadline(text: str, tz: str, ref: date | None = None) -> tuple[dict | None, str | None]:
    """Busca una fecha de cierre futura cerca de palabras clave. Devuelve (deadline, evidencia)."""
    ref = ref or now_utc().date()
    best = None
    for m in DEADLINE_CUES.finditer(text):
        window = text[m.start(): m.start() + 160]
        d = parse_date_text(window)
        if d and d >= ref - timedelta(days=1):
            hm = _time_from_text(window[window.lower().find(str(d.year)):][:40]) if str(d.year) in window else None
            if best is None or d < best[0]:
                best = (d, hm, window.strip().replace("\n", " ")[:160])
    if best:
        d, hm, ev = best
        h, mi = hm if hm else (23, 59)
        return build_deadline(f"{d.isoformat()}T{h:02d}:{mi:02d}", tz, time_assumed=hm is None), ev
    if ROLLING_CUES.search(text):
        return build_deadline(None, None, rolling=True), ROLLING_CUES.search(text).group(0)
    return None, None
