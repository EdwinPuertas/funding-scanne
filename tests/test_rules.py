import glob
import unittest

from core.registry import CHECKS, FLAGS
from rules.cli import run
from rules.engine import load_config, validate_config


class TestRules(unittest.TestCase):
    def test_config_valid(self):
        self.assertEqual(validate_config(load_config()), [])

    def test_examples_match_expected_verdict(self):
        paths = sorted(glob.glob("examples/*.json"))
        self.assertGreaterEqual(len(paths), 10)
        for p in paths:
            r = run(p)
            self.assertTrue(r["matches_expected"], f"{p}: {r['verdict']} {r['flags']} esperado {r['expected']}")

    def test_force_descartar_beats_cap(self):
        r = run("examples/cerrada.json")
        self.assertEqual(r["verdict"], "DESCARTAR")
        self.assertGreater(r["score"], 75)  # puntaje alto, pero la bandera manda

    def test_breakdown_present(self):
        r = run("examples/aplicar-ya.json")
        self.assertEqual(sum(c["max"] for c in r["checks"]), 100)
        self.assertTrue(all(c["detail"] for c in r["checks"]))

    def test_plugins_registered(self):
        cfg = load_config()
        self.assertTrue(set(cfg["checks"]) <= set(CHECKS.names()))
        self.assertTrue(set(cfg["flags"]) <= set(FLAGS.names()))


if __name__ == "__main__":
    unittest.main()
