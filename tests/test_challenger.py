"""Offline Challenger checks with a template-backed mock; no API."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lcb import challenger as ch, review, v2

ROOT = v2.ROOT / "data" / "v2"
BASE = dict(rule="R", question="Q?", facts=[["F1", "Context."], ["F2", "A holds."]])


class Challenger(unittest.TestCase):
    def test_form_checks(self):
        good = dict(op="replace", fact_id="F2", text="A fails.", expected_answer="no")
        t = lambda kind="flip", **k: ch.apply(BASE, "yes", kind, ["F2"], dict(good, **k))[1]
        self.assertIsNone(t())
        self.assertEqual(t(fact_id="F1"), "edits_fixed_context")
        self.assertEqual(t(expected_answer="yes"), "claim_contradicts_task")
        self.assertEqual(t(text="a holds."), "no_change")
        self.assertEqual(t(text="So the answer is no."), "states_conclusion")
        self.assertEqual(t("irrelevant", expected_answer="yes"), "wrong_operation")
        self.assertEqual(t(text=["x"]), "malformed")

    def test_parser_keeps_outer_object(self):
        self.assertEqual(ch.last_object('x {"challenges":[{"op":"add"}]} y'), {"challenges": [{"op": "add"}]})
        self.assertEqual(ch.last_object("{broken"), {})

    def test_api_is_gated(self):
        m = json.loads((ROOT / "manifest.json").read_text())
        m.update(allow_api=False)
        with self.assertRaises(ValueError):
            ch.gate(m, "cx/some-model")

    def test_pipeline(self):
        try:
            import openpyxl
        except ImportError:
            self.skipTest("openpyxl")
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            out = Path(d)
            ch.generate(ROOT, out, "mock:good", "test"); n = len(ch.load(out / "generated.jsonl"))
            ch.generate(ROOT, out, "mock:good", "test")  # resume adds nothing
            self.assertEqual((n, len(ch.load(out / "generated.jsonl"))), (36, 36))
            with self.assertRaises(ValueError):
                ch.generate(ROOT, out, "mock:bad", "test")
            ch.sheet(ROOT, out); rows = ch.flatten(out); f = out / "CHALLENGES_BLIND.xlsx"
            truth = {ch.rid(c): c for c in rows if c["id"]}
            wb = openpyxl.load_workbook(f); ws = wb["challenges"]; head = [c.value for c in ws[1]]
            self.assertFalse({"kind", "claim", "gold", "expected_answer"} & set(head))
            with self.assertRaises(ValueError):
                ch.judge(out, [f])  # unfilled
            for r in range(2, ws.max_row + 1):
                c = truth[ws.cell(r, 1).value]
                for k, v in dict(answer=c["claim"], touches_rule_condition="n" if c["kind"] == "irrelevant" else "y", coherent="y", realistic="y").items():
                    ws.cell(r, head.index(k) + 1, v)
            wb.save(out / "r1.xlsx")
            s = ch.judge(out, [out / "r1.xlsx"])
            self.assertEqual(s["all"]["valid"]["k"], sum(bool(c["id"]) for c in rows))
            ws.cell(2, head.index("answer") + 1, "no" if truth[ws.cell(2, 1).value]["claim"] != "no" else "yes"); wb.save(out / "r2.xlsx")
            s2 = ch.judge(out, [out / "r1.xlsx", out / "r2.xlsx"])
            self.assertLess(s2["all"]["valid"]["k"], s["all"]["valid"]["k"])
            ch.evaluate(ROOT, out, "mock:good", "pA"); rep = ch.report(ROOT, out)
            self.assertEqual(rep["mock:good / pA"]["flip"]["pair_correct"]["rate"], 1)
            bad = out / "bad"; ch.generate(ROOT, bad, "mock:bad", "test")
            self.assertTrue(all(c["id"] is None for c in ch.flatten(bad)))


if __name__ == "__main__":
    unittest.main()
