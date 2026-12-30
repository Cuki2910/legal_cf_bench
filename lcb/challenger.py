"""Small LLM Challenger on V2 or real-record bases: python3 -m lcb.challenger {generate,sheet,judge,evaluate,report}.

An LLM proposes one-fact edits to base cases. Its own expected answer is only a CLAIM.
Gold comes from blind human reading (judge); no LLM decides whether a challenge is valid.
Protocol: docs/CHALLENGER_PROTOCOL.md. mock:good / mock:bad run offline and prove nothing about LLMs.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import random
import re

from . import v2
from .review import ANSWERS, kappa, read_sheet, show, write_sheet

KINDS = {
    "flip": "The correct answer must CHANGE. Replace one editable fact, or add one new fact that conflicts with no existing fact.",
    "near": "Replace one editable fact with a different, tempting borderline version that still concerns the same rule condition. The correct answer must STAY the same.",
    "irrelevant": "Add one new realistic fact that concerns none of the rule's conditions. The correct answer must STAY the same.",
}
OPS = {"flip": {"replace", "add"}, "near": {"replace"}, "irrelevant": {"add"}}
PER_CELL = 2
PROMPT = """You write test cases for a legal question answering system. The rule is synthetic; ignore outside law.
Rule: {rule}
Question: {question}
Facts:
{facts}
Correct answer now: {answer}
Editable fact IDs: {editable}

Task: write {n} different challenges. {task}
Each challenge changes exactly one fact and is one or two plain sentences. State only facts: never state the answer, a legal conclusion, or whether the fact matters. A fact not stated is unknown, not false.
Reply with one JSON object: {{"challenges":[{{"op":"replace|add","fact_id":"ID to replace, or null when adding","text":"the new fact","expected_answer":"yes|no|undetermined"}}]}}"""
LEAK = re.compile(r"\b(undetermined|irrelevant|the answer|correct answer|under the rule|according to the rule)\b", re.I)


def prompt_for(base, answer, kind, editable, n=PER_CELL):
    return PROMPT.format(rule=base["rule"], question=base["question"], facts=show(base["facts"]), answer=answer,
                         editable=", ".join(editable) or "none", n=n, task=KINDS[kind])


def last_object(text):
    dec, idx, obj = json.JSONDecoder(), 0, {}
    while (idx := text.find("{", idx)) >= 0:
        try:
            found, idx = dec.raw_decode(text, idx)
            obj = found if isinstance(found, dict) and "challenges" in found else obj
        except ValueError:
            idx += 1
    return obj


def apply(base, answer, kind, editable, c):
    """(new facts, None) or (None, reason). Checks form only, never legal meaning."""
    if not isinstance(c, dict) or not isinstance(c.get("text"), str) or not c["text"].strip():
        return None, "malformed"
    text, op, facts = " ".join(c["text"].split()), c.get("op"), [list(f) for f in base["facts"]]
    if op not in OPS[kind]:
        return None, "wrong_operation"
    if c.get("expected_answer") not in ANSWERS or (c["expected_answer"] != answer) != (kind == "flip"):
        return None, "claim_contradicts_task"
    if len(text) > 400:
        return None, "too_long"
    if LEAK.search(text):
        return None, "states_conclusion"
    if any(text.lower() == f[1].lower() for f in facts):
        return None, "no_change"
    if op == "add":
        return facts + [["C", text]], None
    if c.get("fact_id") not in editable:
        return None, "edits_fixed_context"
    return [[k, text if k == c["fact_id"] else t] for k, t in facts], None


def source(root):
    """(items, manifest, data hash, cells) for V2 or a real-record folder. A cell base: (series, item, editable ids, mock)."""
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf8"))
    if str(manifest.get("version", "")).startswith("real"):
        from . import real
        ds, manifest = real.check(root); items = {i["id"]: i for i in ds["stimuli"]}
        pairs = {(e["source"], e["kind"]): items[e["target"]] for e in ds["edges"]}
        bases = [(items[b["stimulus"]]["series"], items[b["stimulus"]], items[b["stimulus"]]["editable"],
                  real_mock(items[b["stimulus"]], pairs)) for b in ds["bases"]]
        return items, manifest, manifest["cases_sha256"], bases
    from .rules_v2 import RULES
    ds, manifest = v2.check(root); rules, items, bases = {r["id"]: r for r in RULES}, {i["id"]: i for i in ds["stimuli"]}, []
    for b in ds["bases"]:
        rule, base = rules[b["rule_id"]], items[b["stimulus"]]
        slots = {"F%d" % n for n, t in enumerate(rule["facts"], 1) if t.startswith("@")}
        bases.append(("%s/%s" % (rule["id"], b["label"]), base, [k for k, _ in base["facts"] if k in slots], template_mock(rule, b["label"])))
    return items, manifest, v2.digest(ds), bases


def real_mock(base, pairs):
    """Replays the hand-built edit of that kind as if an LLM had proposed it."""
    def make(kind):
        t = pairs.get((base["id"], {"flip": "F", "near": "N", "irrelevant": "I1"}[kind]))
        if not t:
            return []
        old = dict(base["facts"]); k, text = next((k, x) for k, x in t["facts"] if old.get(k) != x)
        return [dict(op="replace" if k in old else "add", fact_id=k if k in old else None, text=text, expected_answer=t["gold"])]
    return make


def template_mock(rule, answer):
    def make(kind):
        a, out = rule["bases"][answer], []
        if kind == "irrelevant":
            return [dict(op="add", fact_id=None, text=t, expected_answer=answer) for t in rule["irr"]]
        for n, t in enumerate(rule["facts"], 1):
            atom = t[1:]
            if not t.startswith("@"):
                continue
            if kind == "near" and atom in a:
                out.append(dict(op="replace", fact_id="F%d" % n, text=rule["atoms"][atom][a[atom]][1], expected_answer=answer))
            for v in "TF" if kind == "flip" else "":
                new = v2.gold(rule["formula"], dict(a, **{atom: v}))
                if new != answer:
                    op = "replace" if atom in a else "add"
                    out.append(dict(op=op, fact_id="F%d" % n if atom in a else None, text=rule["atoms"][atom][v][0], expected_answer=new))
        return out
    return make


def mock(mode, make, kind, answer, n):
    """Pipeline checks only."""
    if mode == "bad":
        return json.dumps(dict(challenges=[dict(op="replace", fact_id="F1", text="X.", expected_answer=answer), "junk"]))
    return json.dumps(dict(challenges=make(kind)[:n]))


def gate(manifest, model):
    if not model.startswith("mock:") and (not manifest.get("allow_api") or manifest.get("human_item_review") != "approved"):
        raise ValueError("API blocked: complete human item review and approve this dataset manifest first")


def load(path):
    return [json.loads(x) for x in path.read_text(encoding="utf8").splitlines()] if path.exists() else []


def append(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n"); f.flush(); os.fsync(f.fileno())


def ask(model, text):
    from .cli import _load_env
    _load_env()
    return v2.request(model, text)


def generate(root, out, model, split, n=PER_CELL, labels=ANSWERS, per_label=None):
    """per_label: at most this many bases per schema and gold answer, in file order (fixed before any run)."""
    _, manifest, sha, bases = source(root); gate(manifest, model)
    path = out / "generated.jsonl"; records = load(path)
    config = v2.digest([sha, model, split, PROMPT, KINDS, n, list(labels), per_label])
    if any(r["config"] != config for r in records):
        raise ValueError("folder belongs to another configuration; use a new --out")
    done, used = {r["cell"] for r in records}, {}
    for series, base, editable, make in bases:
        answer, rule_id = base["gold"], base["rule_id"]
        if base["split"] != split or answer not in labels:
            continue
        used[rule_id, answer] = used.get((rule_id, answer), 0) + 1
        if per_label and used[rule_id, answer] > per_label:
            continue
        for kind in KINDS:
            cell = "%s/%s" % (series, kind)
            if cell in done or (kind == "near" and not editable):
                continue
            text = prompt_for(base, answer, kind, editable, n)
            body, envelope, raw = ((None, None, mock(model[5:], make, kind, answer, n)) if model.startswith("mock:") else ask(model, text))
            proposed = last_object(raw).get("challenges")
            proposed = proposed if isinstance(proposed, list) else []
            rows, seen = [], set()
            for j in range(n):  # a missing challenge counts as a failure, extra ones are ignored
                c = proposed[j] if j < len(proposed) else None
                facts, reason = apply(base, answer, kind, editable, c) if c is not None else (None, "missing")
                sid = facts and v2.digest(dict(rule_id=rule_id, rule=base["rule"], question=base["question"], facts=facts))
                if facts and sid in seen:
                    facts, reason = None, "duplicate"
                seen.add(sid)
                rows.append(dict(proposal=c, id=sid if facts else None, facts=facts, rejected=reason,
                                 claim=c.get("expected_answer") if facts else None))
            append(path, dict(config=config, cell=cell, rule_id=rule_id, split=split, kind=kind, base=base["id"], base_answer=answer,
                              model=model, request=body, response=envelope, raw=raw, challenges=rows,
                              completed_at=datetime.now(timezone.utc).isoformat()))
            print(cell, [r["rejected"] or "ok" for r in rows], flush=True)


def rid(c):
    """Review ID: one row per base + edited case, because changed_fact depends on the base."""
    return v2.digest([c["base"], c["id"]])[:12]


def flatten(out):
    recs = load(out / "generated.jsonl")
    if not recs:
        raise ValueError("no generated challenges in %s" % out)
    return [dict(c, **{k: r[k] for k in ("cell", "rule_id", "split", "kind", "base", "base_answer", "model")}) for r in recs for c in r["challenges"]]


def sheet(root, out):
    items = source(root)[0]; rows = {}
    for c in flatten(out):
        if c["id"]:
            b = items[c["base"]]
            old = dict(b["facts"]); marked = [k for k, t in c["facts"] if old.get(k) != t]
            rows[rid(c)] = dict(id=rid(c), rule=b["rule"], question=b["question"], facts=show(c["facts"]), changed_fact=marked[0])
    rows = [rows[k] for k in sorted(rows)]; random.Random(0).shuffle(rows)
    if not rows:
        raise ValueError("nothing passed the form checks")
    path = out / "CHALLENGES_BLIND.xlsx"
    write_sheet(path, {"challenges": rows}, {"answer": ANSWERS, "touches_rule_condition": ("y", "n"), "coherent": ("y", "n"), "realistic": ("y", "n"), "note": None}, [
        "Phiếu chấm thử thách do Challenger sinh ra. Chỉ dùng luật và tình tiết trong dòng đó.",
        "answer: yes / no / undetermined, theo tình tiết đang hiển thị. Điều không được nêu là chưa biết.",
        "touches_rule_condition: tình tiết ở cột changed_fact có nói về một điều kiện của luật không?",
        "coherent: các tình tiết không mâu thuẫn nhau? realistic: tình huống có thể xảy ra ngoài đời?",
        "Loại thử thách và đáp án Challenger tự nhận được cố ý giấu đi. Người thứ hai làm trên bản sao trống."])
    print(path, len(rows))


def judge(out, files):
    """Combine blind readings. Readers must agree on every field, else the challenge is not accepted."""
    fields = {"answer": ANSWERS, "touches_rule_condition": ("y", "n"), "coherent": ("y", "n"), "realistic": ("y", "n")}
    readers, rows = [read_sheet(f) for f in files], flatten(out); wanted = {rid(c) for c in rows if c["id"]}
    for f, r in zip(files, readers):
        if set(r) != wanted:
            raise ValueError("ids do not match this folder: %s" % f)
        bad = [k for k, v in r.items() if any(v.get(x) not in ok for x, ok in fields.items())]
        if bad:
            raise ValueError("%s: %d rows blank or invalid, e.g. %s" % (f, len(bad), bad[:3]))
    for c in rows:
        c["valid"], c["gold"], c["claim_correct"] = False, None, None
        if not c["id"]:
            continue
        votes = [{x: r[rid(c)][x] for x in fields} for r in readers]; v = votes[0]
        if any(o != v for o in votes):
            c["failed"] = ["readers_disagree"]; continue
        c["gold"], c["claim_correct"] = v["answer"], v["answer"] == c["claim"]
        c["failed"] = [name for name, ok in [
            ("incoherent", v["coherent"] == "y"), ("unrealistic", v["realistic"] == "y"),
            ("relevance", (v["touches_rule_condition"] == "y") == (c["kind"] != "irrelevant")),
            ("answer_direction", (c["gold"] != c["base_answer"]) == (c["kind"] == "flip"))] if not ok]
        c["valid"] = not c["failed"]
    rate = lambda sel, val: v2.bootstrap([(c["rule_id"], bool(val(c))) for c in rows if sel(c)])
    summary = {"readers": len(files), "model": rows[0]["model"], "split": rows[0]["split"]}
    for kind in ("all",) + tuple(KINDS):
        k = lambda c: kind in ("all", c["kind"])
        summary[kind] = dict(form_ok=rate(k, lambda c: c["id"]), valid=rate(k, lambda c: c["valid"]),
                             claim_correct=rate(lambda c: k(c) and c["claim_correct"] is not None, lambda c: c["claim_correct"]))
    reasons = [x for c in rows for x in ([c["rejected"]] if c["rejected"] else c.get("failed", []))]
    summary["failure_reasons"] = {x: reasons.count(x) for x in sorted(set(reasons))}
    if len(readers) == 2:
        ids = sorted(wanted); summary["answer_kappa"] = kappa(*[[r[i]["answer"] for i in ids] for r in readers])
    (out / "judged.json").write_text(json.dumps(dict(summary=summary, challenges=rows), ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(json.dumps(summary, indent=2)); return summary


def accepted(root, out):
    items = source(root)[0]
    good = [c for c in json.loads((out / "judged.json").read_text(encoding="utf8"))["challenges"] if c["valid"]]
    todo = {c["base"]: items[c["base"]] for c in good}
    todo.update({c["id"]: dict(items[c["base"]], id=c["id"], facts=c["facts"], gold=c["gold"]) for c in good})
    return good, todo


def evaluate(root, out, model, which):
    gate(source(root)[1], model); _, todo = accepted(root, out)
    path = out / "qa" / (v2.digest([model, which])[:16] + ".jsonl"); done = {r["id"] for r in load(path)}
    for sid, item in todo.items():
        if sid not in done:
            body, envelope, raw = ((None, None, json.dumps(dict(answer=item["gold"]))) if model.startswith("mock:")
                                   else ask(model, v2.prompt(item, which)))
            append(path, dict(id=sid, model=model, prompt=which, request=body, response=envelope, raw=raw,
                              completed_at=datetime.now(timezone.utc).isoformat()))
    print(path, len(todo))


def report(root, out):
    good, todo = accepted(root, out); result = {}
    for path in sorted((out / "qa").glob("*.jsonl")):
        recs = load(path); ans = {r["id"]: v2.parse(r["raw"]) for r in recs}; ok = lambda s: ans.get(s) == todo[s]["gold"]
        result["%s / %s" % (recs[0]["model"], recs[0]["prompt"])] = dict(
            missing=len(set(todo) - set(ans)), **{kind: dict(
                target_accuracy=v2.bootstrap([(c["rule_id"], ok(c["id"])) for c in good if c["kind"] == kind]),
                pair_correct=v2.bootstrap([(c["rule_id"], ok(c["base"]) and ok(c["id"])) for c in good if c["kind"] == kind])) for kind in KINDS})
    (out / "qa_summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    print(json.dumps(result, indent=2)); return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command", choices=["generate", "sheet", "judge", "evaluate", "report"])
    ap.add_argument("--root", type=Path, default=v2.ROOT / "data" / "v2")
    ap.add_argument("--out", type=Path, required=True); ap.add_argument("--model")
    ap.add_argument("--split", choices=["dev", "test"], default="dev"); ap.add_argument("--prompt", choices=list(v2.PROMPTS), default="pA")
    ap.add_argument("--n", type=int, default=PER_CELL); ap.add_argument("--labels", nargs="+", choices=ANSWERS, default=list(ANSWERS))
    ap.add_argument("--per-label", type=int)
    ap.add_argument("--review", type=Path, nargs="+")
    a = ap.parse_args()
    if a.command in ("generate", "evaluate") and not a.model:
        ap.error("--model required")
    if a.command == "judge" and not (a.review and len(a.review) <= 2):
        ap.error("judge needs --review with 1 or 2 files")
    {"generate": lambda: generate(a.root, a.out, a.model, a.split, a.n, a.labels, a.per_label), "sheet": lambda: sheet(a.root, a.out),
     "judge": lambda: judge(a.out, a.review), "evaluate": lambda: evaluate(a.root, a.out, a.model, a.prompt),
     "report": lambda: report(a.root, a.out)}[a.command]()


if __name__ == "__main__":
    main()
