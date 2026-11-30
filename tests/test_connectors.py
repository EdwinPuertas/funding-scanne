"""Conectores con respuestas grabadas (sin red)."""
import json
import os
import unittest
from unittest import mock

import connectors.eu_sedia as sedia
import connectors.grants_gov as gg
import connectors.minciencias as mc
import connectors.official_page as op
from core.schema import validate
from rules.engine import load_profile

FIX = os.path.join(os.path.dirname(__file__), "fixtures")
CTX = {"profile": load_profile()}


def fix(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


class TestConnectors(unittest.TestCase):
    def test_grants_gov(self):
        resp = {"data": {"oppHits": [
            {"id": "123", "number": "NSF-27-001", "title": "AI Institutes", "agencyCode": "NSF",
             "agencyName": "National Science Foundation", "openDate": "11/01/2026", "closeDate": "02/10/2027",
             "oppStatus": "posted", "alnist": ["47.070"]}]}}
        with mock.patch.object(gg, "post_json", return_value=resp):
            items = gg.GrantsGov().fetch({"id": "grants_gov", "connector": "grants_gov", "group": "apis",
                                          "funder": "Grants.gov", "url": gg.URL}, CTX)
        self.assertEqual(len(items), 1)  # mismo id en todas las palabras clave → 1
        it = items[0]
        self.assertEqual(validate(it), [])
        self.assertEqual(it["deadline"]["tz"], "America/New_York")
        self.assertEqual(it["deadline"]["gmt"], "2027-02-11 04:59 GMT")
        self.assertEqual(it["url"], "https://www.grants.gov/search-results-detail/123")

    def test_eu_sedia(self):
        body = {"results": [{"summary": "Language technologies for low-resource languages", "metadata": {
            "identifier": ["HORIZON-CL4-2027-HUMAN-01-05"], "title": ["Multilingual NLP"], "callIdentifier": ["HORIZON-CL4-2027-HUMAN-01"],
            "deadlineDate": ["2027-03-18T00:00:00.000+0000"], "status": ["31094502"]}},
            {"summary": "Old call", "metadata": {"identifier": ["DIGITAL-2021-SKILLS-01"], "title": ["Old"],
             "deadlineDate": ["2022-02-22T17:00:00.000+0100"], "status": ["31094502"]}}]}
        with mock.patch.object(sedia, "fetch", return_value=(200, json.dumps(body), {})):
            items = sedia.EuSedia().fetch({"id": "eu_sedia", "connector": "eu_sedia", "group": "apis",
                                           "funder": "Comisión Europea", "url": sedia.BASE}, CTX)
        it = items[0]
        self.assertEqual(validate(it), [])
        self.assertEqual(it["status"], "abierta")
        self.assertEqual(it["deadline"]["local"], "2027-03-18T17:00")
        self.assertEqual(items[1]["status"], "cerrada")  # la API la marcaba abierta, la fecha manda
        self.assertEqual(it["requirements"]["partner"], "extranjero")
        self.assertIn("horizon-cl4-2027-human-01-05", it["url"])

    def test_minciencias_and_sgr_split(self):
        def fake(url, **kw):
            if url.endswith("/todas"):
                return 200, fix("minciencias_list.html"), {}
            return 200, fix("minciencias_detail_cerrada.html" if "sgr" in url else "minciencias_detail.html"), {}
        base = {"connector": "minciencias", "group": "colombia", "url": "https://minciencias.gov.co/convocatorias/todas"}
        with mock.patch.object(mc, "fetch", side_effect=fake):
            mi = mc.Minciencias().fetch({**base, "id": "minciencias", "funder": "Minciencias", "mode": "minciencias"}, CTX)
            sg = mc.Minciencias().fetch({**base, "id": "sgr", "funder": "SGR – Asignación CTeI", "mode": "sgr"}, CTX)
        self.assertEqual([i["program"] for i in mi], ["Convocatoria 990"])
        self.assertEqual([i["program"] for i in sg], ["Convocatoria 55"])
        it = mi[0]
        self.assertEqual(validate(it), [])
        self.assertEqual(it["deadline"]["local"], "2027-01-15T16:00")
        self.assertEqual(it["eligibility"]["institution_types"], ["higher_education"])
        self.assertTrue(it["requirements"]["cofunding"])
        self.assertEqual(it["amount"]["currency"], "COP")
        self.assertEqual(it["status"], "abierta")
        # SGR: fecha de cierre pasada + estado 'evaluacion' → cerrada (no se pierde la fecha)
        self.assertEqual(sg[0]["status"], "cerrada")
        self.assertEqual(sg[0]["deadline"]["local"], "2026-11-13T16:00")

    def test_official_page_verified_and_deadline(self):
        src = {"id": "schmidt_ai2050", "connector": "official_page", "group": "fundaciones", "funder": "Schmidt Sciences",
               "program": "AI2050", "type": "beca", "urls": ["https://www.schmidtsciences.org/ai2050/"], "must_contain": ["AI2050"]}
        with mock.patch.object(op, "fetch", return_value=(200, fix("official.html"), {})):
            it = op.OfficialPage().fetch(src, CTX)[0]
        self.assertEqual(validate(it), [])
        self.assertEqual(it["verification"]["status"], "verificada")
        self.assertEqual(it["deadline"]["local"], "2027-02-20T17:00")

    def test_official_page_unverified_when_text_missing(self):
        src = {"id": "x", "connector": "official_page", "group": "fundaciones", "funder": "X", "program": "Y",
               "urls": ["https://example.org/"], "must_contain": ["NoAparece"]}
        with mock.patch.object(op, "fetch", return_value=(200, fix("official.html"), {})):
            it = op.OfficialPage().fetch(src, CTX)[0]
        self.assertEqual(it["verification"]["status"], "no_verificada")


if __name__ == "__main__":
    unittest.main()
