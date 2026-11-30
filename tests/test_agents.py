"""LLM (sin red), entrenamiento y corrida completa recolectar → consolidar."""
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import agents.collect as collect
import agents.consolidate as consolidate
from agents import llm, train
from core import dates
from core.textsim import TopicModel
from rules.engine import load_profile


class TestLLM(unittest.TestCase):
    def test_valid_reply_fills_only_empty_fields(self):
        reply = json.dumps({"amount": {"min": None, "max": 50000, "currency": "USD"},
                            "deadline_text": "Deadline: March 1, 2027, 17:00 GMT", "deadline_local": "2027-03-01T17:00",
                            "deadline_tz": "Etc/GMT", "type": "grant", "fit_summary": "a\nb\nc\nd"})
        with open("examples/baja-afinidad.json", encoding="utf-8") as f:
            it = json.load(f)["item"]
        it["raw_text"] = "x" * 200
        with mock.patch.object(llm, "_call", return_value="Aquí está: " + reply), \
             mock.patch.object(llm, "CACHE", tempfile.mkdtemp()):
            out = llm.enrich(it, "perfil", dates.build_deadline)
        self.assertEqual(sorted(out["filled"]), ["amount", "deadline"])
        self.assertEqual(it["deadline"]["gmt"], "2027-03-01 17:00 GMT")
        self.assertEqual(out["summary"].count("\n"), 2)  # 3 líneas máximo
        self.assertNotIn("verdict", out)

    def test_invalid_reply_rejected_by_schema(self):
        fields, errors = llm.to_fields({"type": "loteria", "eligibility": {"countries": "CO"}}, dates.build_deadline)
        self.assertEqual(fields, {})
        self.assertTrue(errors)


class TestTrain(unittest.TestCase):
    def test_auc(self):
        self.assertEqual(train.auc([0.9, 0.8, 0.1], [1, 1, 0]), 1.0)
        self.assertEqual(train.auc([0.1, 0.9], [1, 0]), 0.0)

    def test_fit_improves_on_separable_labels(self):
        m = TopicModel(load_profile()["topics"])
        pos = ["emotion recognition affective computing"] * 4 + ["análisis de sentimiento emociones"] * 2
        neg = ["industry 4.0 predictive maintenance manufacturing energy"] * 4 + ["shipbuilding naval maritime"] * 2
        sims = [m.similarities(t) for t in pos + neg]
        labels = [1] * 6 + [0] * 6
        start = {k: 1.0 for k in sims[0]}
        w = train.fit(sims, labels, start)
        self.assertGreaterEqual(train.auc(train.score_with(sims, w), labels), train.auc(train.score_with(sims, start), labels))


class TestPipeline(unittest.TestCase):
    def test_collect_then_consolidate(self):
        tmp = tempfile.mkdtemp()
        out, site = os.path.join(tmp, "out"), os.path.join(tmp, "site")
        with open("examples/aplicar-ya.json", encoding="utf-8") as f:
            ex = json.load(f)["item"]
        ex["source"]["cfg_id"] = "fake_ok"

        class FakeOk:
            def fetch(self, s, c):
                return [dict(ex), dict(ex, id="dup")]

        class FakeBoom:
            def fetch(self, s, c):
                raise RuntimeError("503")

        sources = [{"id": "fake_ok", "group": "g", "connector": "fake_ok", "funder": "F", "url": "https://x.org"},
                   {"id": "fake_boom", "group": "g", "connector": "fake_boom", "funder": "F", "url": "https://y.org"},
                   {"id": "fake_off", "group": "g", "connector": "fake_ok", "funder": "F", "url": "https://z.org"}]
        status = {"sources": {"fake_ok": {"ok": True}, "fake_boom": {"ok": True}, "fake_off": {"ok": False, "detail": "403"}}}
        reg = {"fake_ok": FakeOk, "fake_boom": FakeBoom}
        with mock.patch.object(collect, "load_sources", return_value=(sources, status)), \
             mock.patch.object(collect.CONNECTORS, "get", side_effect=reg.__getitem__):
            collect.main(["--group", "g", "--out", out])
        raw = json.load(open(os.path.join(out, "raw_g.json"), encoding="utf-8"))
        st = {a["id"]: a["status"] for a in raw["agents"]}
        self.assertEqual(st, {"fake_ok": "ok", "fake_boom": "error", "fake_off": "omitida"})

        hist = os.path.join(tmp, "history.json")
        shutil.copy(consolidate.HISTORY_PATH, hist)
        with mock.patch.object(consolidate, "fetch_json", side_effect=RuntimeError("sin red")), \
             mock.patch.object(consolidate, "HISTORY_PATH", hist), \
             mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": ""}):
            consolidate.main(["--in", out, "--site", site])
        opp = json.load(open(os.path.join(site, "opportunities.json"), encoding="utf-8"))
        s = json.load(open(os.path.join(site, "status.json"), encoding="utf-8"))
        self.assertEqual(len(opp["items"]), 1)
        self.assertEqual(s["kpis"]["duplicates_removed"], 1)
        self.assertIn("evaluation", opp["items"][0])
        self.assertNotIn("raw_text", opp["items"][0])
        self.assertTrue(any(a["source"] == "fake_boom" for a in s["alerts"]))
        self.assertIn("respaldo", s["fx"]["source"])
        self.assertTrue(os.path.exists(os.path.join(site, "weekly.md")))


if __name__ == "__main__":
    unittest.main()


class TestHistory(unittest.TestCase):
    def test_diff_and_marks_until(self):
        from agents import history
        it = lambda i, v, st="abierta": {"id": i, "funder": "F", "program": i, "url": "https://x.org", "verdict": v,
                                         "score": 50, "status": st, "deadline_utc": None}
        prev = {"date": "2026-11-29", "items": [it("a", "VIGILAR"), it("b", "PREPARAR"), it("c", "PREPARAR")]}
        cur = {"date": "2026-11-30", "items": [it("a", "PREPARAR"), it("b", "PREPARAR", "cerrada"), it("d", "VIGILAR")]}
        d = history.diff(prev, cur)
        self.assertEqual([x["id"] for x in d["new"]], ["d"])
        self.assertEqual([x["id"] for x in d["removed"]], ["c"])
        self.assertEqual([(x["id"], x["direction"]) for x in d["verdict_changes"]], [("a", "sube")])
        self.assertEqual([x["id"] for x in d["closed"]], ["b"])
        marks = [{"id": "a", "mark": "aplicare", "at": "2026-11-30T04:00:00Z"},   # 23:00 del 29 en Colombia
                 {"id": "b", "mark": "no_aplica", "at": "2026-11-30T06:00:00Z"}]  # 01:00 del 30 en Colombia
        self.assertEqual([m["id"] for m in train.marks_until(marks, "2026-11-30")], ["a"])
