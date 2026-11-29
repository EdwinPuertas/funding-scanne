import copy
import glob
import json
import unittest
from datetime import date

from core import dates, dedup, fx
from core.schema import validate
from core.textsim import TopicModel
from rules.engine import load_profile


class TestDates(unittest.TestCase):
    def test_colombia_to_gmt_next_day(self):
        d = dates.build_deadline("2026-12-10T23:59", "America/Bogota")
        self.assertEqual(d["gmt"], "2026-12-11 04:59 GMT")
        self.assertEqual(d["utc"], "2026-12-11T04:59:00Z")
        self.assertTrue(d["colombia"].startswith("2026-12-10 23:59"))

    def test_brussels_keeps_original_tz(self):
        d = dates.build_deadline("2027-04-15T17:00", "Europe/Brussels")
        self.assertEqual(d["tz"], "Europe/Brussels")
        self.assertEqual(d["gmt"], "2027-04-15 15:00 GMT")
        self.assertTrue(d["colombia"].startswith("2027-04-15 10:00"))

    def test_parse_spanish_and_english(self):
        self.assertEqual(dates.parse_date_text("hasta el 13 de noviembre de 2026"), date(2026, 11, 13))
        self.assertEqual(dates.parse_date_text("closes on February 20, 2027"), date(2027, 2, 20))
        self.assertEqual(dates.parse_date_text("20 Feb 2027"), date(2027, 2, 20))
        self.assertEqual(dates.parse_date_text("10/10/2026"), date(2026, 10, 10))

    def test_find_deadline_with_time(self):
        txt = "Cierre de la convocatoria: 15 de enero de 2027 a las 4:00 p. m."
        d, ev = dates.find_deadline(txt, "America/Bogota", ref=date(2026, 12, 1))
        self.assertEqual(d["local"], "2027-01-15T16:00")
        self.assertFalse(d["time_assumed"])
        self.assertIn("enero", ev)

    def test_find_deadline_ignores_past_and_detects_rolling(self):
        d, _ = dates.find_deadline("Deadline: January 5, 2020", "UTC", ref=date(2026, 12, 1))
        self.assertIsNone(d)
        d, _ = dates.find_deadline("Applications are accepted on a rolling basis.", "UTC")
        self.assertTrue(d["rolling"])


class TestSchema(unittest.TestCase):
    def test_examples_valid(self):
        for p in glob.glob("examples/*.json"):
            with open(p, encoding="utf-8") as f:
                self.assertEqual(validate(json.load(f)["item"]), [], p)

    def test_rejects_bad_items(self):
        with open("examples/aplicar-ya.json", encoding="utf-8") as f:
            it = json.load(f)["item"]
        bad = copy.deepcopy(it); bad["url"] = "http://inseguro.org"
        self.assertTrue(validate(bad))
        bad = copy.deepcopy(it); bad["type"] = "loteria"
        self.assertTrue(validate(bad))
        bad = copy.deepcopy(it); del bad["verification"]
        self.assertTrue(validate(bad))
        bad = copy.deepcopy(it); bad["inventado"] = 1
        self.assertTrue(validate(bad))


class TestFxDedupText(unittest.TestCase):
    def test_fx(self):
        rates = fx.load_rates()  # respaldo
        a = fx.normalize_amount({"min": None, "max": 92000, "currency": "EUR"}, rates)
        self.assertAlmostEqual(a["usd_max"], 100000, delta=1)
        self.assertEqual(a["cop_max"], round(100000 * rates["rates"]["COP"]))
        self.assertIn("respaldo", a["fx_source"])

    def test_dedup_same_cycle(self):
        with open("examples/aplicar-ya.json", encoding="utf-8") as f:
            a = json.load(f)["item"]
        b = copy.deepcopy(a); b["id"] = "otro"; b["amount"] = None; b["topics"] = ["nlp"]
        c = copy.deepcopy(a); c["id"] = "otro-ciclo"; c["cycle"] = "2028"
        out, dups = dedup.merge([b, a, c])
        self.assertEqual((len(out), dups), (2, 1))
        merged = next(x for x in out if x["cycle"] == "2027")
        self.assertIsNotNone(merged["amount"])
        self.assertIn("nlp", merged["topics"])

    def test_aliases(self):
        self.assertEqual(dedup.norm("Open Philanthropy"), dedup.norm("Coefficient Giving"))

    def test_topic_model_bilingual(self):
        m = TopicModel(load_profile()["topics"])
        s_es = m.similarities("análisis de sentimiento y reconocimiento de emociones")
        s_en = m.similarities("sentiment analysis and emotion recognition")
        self.assertEqual(max(s_es, key=s_es.get), "computacion_afectiva")
        self.assertEqual(max(s_en, key=s_en.get), "computacion_afectiva")


if __name__ == "__main__":
    unittest.main()
