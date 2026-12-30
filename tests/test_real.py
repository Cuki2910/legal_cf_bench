"""Offline checks on toy cases; the real cases are local only."""
import contextlib
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lcb import challenger as ch, real


def case(n, kind, gold, facts):
    return dict(id=n, base="r/1", schema="r", kind=kind, split="test", rule="R", question="Q?", facts=facts, gold=gold, editable=["F2"])


CASES = [case("b", "base", "yes", [["F1", "x"], ["F2", "a"]]), case("f", "flip", "no", [["F1", "x"], ["F2", "b"]]),
         case("n", "near", "yes", [["F1", "x"], ["F2", "c"]]), case("i", "irrelevant", "yes", [["F1", "x"], ["F2", "a"], ["I", "z"]])]


class Real(unittest.TestCase):
    def test_validation(self):
        self.assertEqual(len(real.to_dataset(CASES)["edges"]), 3)
        for idx, field, value in [(1, "gold", "yes"), (2, "facts", [["F1", "y"], ["F2", "c"]]), (3, "facts", [["F1", "x"], ["F2", "q"]]), (0, "split", "dev")]:
            bad = copy.deepcopy(CASES); bad[idx][field] = value
            with self.assertRaises(ValueError):
                real.to_dataset(bad)

    def test_gate_hash_and_mock_run(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            out = Path(d); (out / "cases.json").write_text(json.dumps(CASES)); real.freeze(out)
            with self.assertRaisesRegex(ValueError, "API blocked"):
                real.run(out, "cx/some-model", "pA", 1)
            real.run(out, "mock:oracle", "pA", 1); real.run(out, "mock:oracle", "pA", 1)
            r = real.report(out)["mock:oracle / pA / 1"]
            self.assertEqual((r["missing"], r["flip"]["pair_correct"]["rate"], r["I1"]["pair_correct"]["n"]), (0, 1, 1))
            changed = copy.deepcopy(CASES); changed[0]["question"] = changed[1]["question"] = changed[2]["question"] = changed[3]["question"] = "New?"
            (out / "cases.json").write_text(json.dumps(changed))
            with self.assertRaisesRegex(ValueError, "changed after freeze"):
                real.check(out)


class Sweep(unittest.TestCase):
    def rows(self):
        return [dict(case("s%d" % o, "sweep", "yes" if o <= 0 else "no", [["F1", "x"], ["F2", str(o)]]), base="r/s", offset=o, unit="day") for o in (-2, -1, 0, 1, 3)]

    def test_boundary(self):
        for i, f, v in [(1, "gold", "no"), (2, "offset", 5), (0, "facts", [["F1", "y"], ["F2", "-2"]])]:
            bad = self.rows(); bad[i][f] = v
            with self.assertRaises(ValueError):
                real.check_sweep(bad)
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            out = Path(d); (out / "cases.json").write_text(json.dumps(CASES)); (out / "sweep.json").write_text(json.dumps(self.rows()))
            real.freeze(out)
            for m in ("mock:oracle", "mock:late"):
                real.run(out, m, "pA", 1)
            r = real.report(out)
            self.assertTrue(r["mock:oracle / pA / 1"]["boundary"]["r/s"]["exact"])
            late = r["mock:late / pA / 1"]["boundary"]["r/s"]
            self.assertEqual((late["answers"], late["switches"], late["exact"]), (["yes"] * 4 + ["no"], 1, False))
            self.assertEqual(r["mock:late / pA / 1"]["missing"], 0)
            ch.generate(out, out / "ch", "mock:good", "test", 1)
            self.assertEqual([c["rejected"] for c in ch.flatten(out / "ch")], [None] * 3)


if __name__ == "__main__":
    unittest.main()
