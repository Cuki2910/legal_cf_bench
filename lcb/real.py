"""Real-record cases (Street Manager), separate from V2: python3 -m lcb.real {freeze,check,run,report}.

Cases come from another workflow as data/real_v1/cases.json (git-ignored: the repository is public).
Rules are adapted from UK guidance, not quoted law. Exploratory: 4 rules, reported apart from V2.
Only these cases may be sent to an API, and only after human review and an approved manifest.
"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
import threading
from datetime import datetime, timezone
from pathlib import Path

from . import v2
from .challenger import append, ask, gate, load

OUT = v2.ROOT / "data" / "real_v1"
KIND = {"flip": "F", "near": "N", "irrelevant": "I1"}


def to_dataset(cases):
    """Validate pairs and return the {stimuli, bases, edges} shape that v2.score reads."""
    items, bases, edges = {}, {}, []
    for c in cases:
        if c["id"] in items or c["gold"] not in ("yes", "no", "undetermined") or c["kind"] not in ("base", *KIND) or c["split"] != "test":
            raise ValueError("bad or duplicate case: " + c["id"])
        if len(dict(c["facts"])) != len(c["facts"]):
            raise ValueError("duplicate fact ids: " + c["id"])
        items[c["id"]] = dict(id=c["id"], series=c["base"], editable=c["editable"], rule_id=c["schema"], rule=c["rule"], question=c["question"],
                              facts=c["facts"], gold=c["gold"], split=c["split"])
        if c["kind"] == "base":
            if c["base"] in bases:
                raise ValueError("two bases: " + c["base"])
            bases[c["base"]] = c
    for c in cases:
        if c["kind"] == "base":
            continue
        b = bases[c["base"]]; fa, fb = dict(b["facts"]), dict(c["facts"])
        changed = {k for k in fa.keys() | fb.keys() if fa.get(k) != fb.get(k)}
        if len(changed) != 1 or (b["gold"] != c["gold"]) != (c["kind"] == "flip") or any(b[k] != c[k] for k in ("schema", "rule", "question")):
            raise ValueError("not a one-fact pair or wrong direction: " + c["id"])
        if (c["kind"] == "irrelevant") != (changed == {"I"}):
            raise ValueError("wrong edited fact: " + c["id"])
        edges.append(dict(id=c["base"] + "/" + c["kind"], source=b["id"], target=c["id"], kind=KIND[c["kind"]],
                          rule_id=c["schema"], split=c["split"]))
    return dict(stimuli=list(items.values()), bases=[dict(stimulus=b["id"]) for b in bases.values()], edges=edges)


def check_sweep(sweep):
    """One deciding value moves across the limit; offset 0 is the last value that satisfies the condition."""
    series = {}
    for c in sweep:
        series.setdefault(c["base"], []).append(c)
    if len({c["id"] for c in sweep}) != len(sweep) or any(c["kind"] != "sweep" for c in sweep):
        raise ValueError("bad or duplicate sweep case")
    for name, rows in series.items():
        rows.sort(key=lambda c: c["offset"]); offs = [c["offset"] for c in rows]
        differs = {k for r in rows for k, t in r["facts"] if dict(rows[0]["facts"]).get(k) != t}
        same = all([k for k, _ in r["facts"]] == [k for k, _ in rows[0]["facts"]] and all(r[f] == rows[0][f] for f in ("schema", "rule", "question", "unit")) for r in rows)
        sides = {side: {r["gold"] for r in rows if (r["offset"] > 0) == side} for side in (False, True)}
        if len(set(offs)) != len(offs) or 0 not in offs or len(differs) != 1 or not same or any(len(v) != 1 for v in sides.values()) or sides[False] == sides[True]:
            raise ValueError("bad sweep series: " + name)
    return series


def read(out):
    cases = json.loads((out / "cases.json").read_text(encoding="utf8")); ds = to_dataset(cases); p = out / "sweep.json"
    ds["sweep"] = json.loads(p.read_text(encoding="utf8")) if p.exists() else []
    for rows in check_sweep(ds["sweep"]).values():
        past = min(c["offset"] for c in rows if c["offset"] > 0)
        ds["sweep"] = [dict(c, first_past=past) if c["base"] == rows[0]["base"] else c for c in ds["sweep"]]
    if {c["id"] for c in ds["sweep"]} & {i["id"] for i in ds["stimuli"]}:
        raise ValueError("sweep and case ids overlap")
    return cases, ds


def hashes(cases, ds):
    sweep = [{k: v for k, v in c.items() if k != "first_past"} for c in ds["sweep"]]
    h = dict(cases_sha256=v2.digest(cases), prompts_sha256=v2.digest(v2.PROMPTS))
    return dict(h, sweep_sha256=v2.digest(sweep)) if sweep else h


def hashes_of(manifest):
    return {k: v for k, v in manifest.items() if k.endswith("_sha256")}


def mock_answer(model, i):
    """mock:oracle is always right; mock:late misplaces each limit by one sweep step. Pipeline checks only."""
    if model == "mock:late" and i.get("offset") is not None and 0 < i["offset"] <= i["first_past"]:
        return {"yes": "no", "no": "yes"}[i["gold"]]
    return i["gold"]


def freeze(out):
    cases, ds = read(out)
    v2.save(out / "manifest.json", dict(version=out.name if out.name.startswith("real") else "real", **hashes(cases, ds),
                                        human_item_review="pending", second_reviewer="unverified", allow_api=False))
    print(len(ds["stimuli"]), "cases", len(ds["bases"]), "bases", len(ds["edges"]), "pairs", len(ds["sweep"]), "sweep steps; API blocked")


def check(out):
    cases, ds = read(out); manifest = json.loads((out / "manifest.json").read_text(encoding="utf8"))
    if {k: v for k, v in manifest.items() if k.endswith("_sha256")} != hashes(cases, ds):
        raise ValueError("cases or prompts changed after freeze")
    return ds, manifest


def all_items(out):
    """Real cases, sweep steps and V2 in one list, for scoring the combined review sheet."""
    ds, _ = check(out); control, _ = v2.check(v2.ROOT / "data" / "v2")
    return dict(stimuli=ds["stimuli"] + [dict(c, rule_id=c["schema"]) for c in ds["sweep"]] + control["stimuli"])


def run(out, model, which, repeat, workers=4):
    ds, manifest = check(out); gate(manifest, model); sha = v2.digest(hashes_of(manifest))
    path = out / "runs" / (v2.digest([sha, model, which, repeat])[:20] + ".jsonl"); done = {r["id"] for r in load(path)}
    lock = threading.Lock()

    def one(i):
        body, envelope, raw = ((None, None, json.dumps(dict(answer=mock_answer(model, i)))) if model.startswith("mock:") else ask(model, v2.prompt(i, which)))
        with lock:
            append(path, dict(id=i["id"], cases=sha, model=model, prompt=which, repeat=repeat, request=body, response=envelope,
                              raw=raw, completed_at=datetime.now(timezone.utc).isoformat()))

    todo = [i for i in ds["stimuli"] + ds["sweep"] if i["id"] not in done]
    with ThreadPoolExecutor(workers) as pool:
        jobs = [pool.submit(one, i) for i in todo]
        try:
            for j in jobs:
                j.result()
        except BaseException:  # stop on the first failure; finished answers are kept and a rerun resumes
            pool.shutdown(wait=True, cancel_futures=True)
            raise
    print(path)


def boundary(sweep, preds):
    """Per series: the model's answers in offset order, and whether they switch exactly once at the rule's limit."""
    out = {}
    for name, rows in check_sweep(sweep).items():
        ans = [preds.get(c["id"]) for c in rows]; switches = sum(a != b for a, b in zip(ans, ans[1:]))
        out[name] = dict(offsets=[c["offset"] for c in rows], gold=[c["gold"] for c in rows], answers=ans, switches=switches,
                         exact=ans == [c["gold"] for c in rows])
    return out


def report(out):
    ds, manifest = check(out); result = {}
    for path in sorted((out / "runs").glob("*.jsonl")):
        recs = load(path); r = recs[0]
        if any(x["cases"] != v2.digest(hashes_of(manifest)) for x in recs) or len({x["id"] for x in recs}) != len(recs):
            raise ValueError("run belongs to other cases or has duplicates: %s" % path)
        s = v2.score(ds, {x["id"]: v2.parse(x["raw"]) for x in recs}, "test"); s.pop("I2")  # one irrelevant edit per base
        preds = {x["id"]: v2.parse(x["raw"]) for x in recs}
        s["missing"] += sum(c["id"] not in preds for c in ds["sweep"]); s["invalid"] += sum(preds.get(c["id"], 0) is None for c in ds["sweep"])
        if ds["sweep"]:
            s["sweep_accuracy"] = v2.bootstrap([(c["schema"], preds.get(c["id"]) == c["gold"]) for c in ds["sweep"]])
            s["boundary"] = boundary(ds["sweep"], preds)
        result["%s / %s / %s" % (r["model"], r["prompt"], r["repeat"])] = s
    (out / "run_summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    print(json.dumps(result, indent=2)); return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command", choices=["freeze", "check", "run", "report"]); ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--model"); ap.add_argument("--prompt", choices=list(v2.PROMPTS), default="pA")
    ap.add_argument("--repeat", type=int, choices=[1, 2], default=1); a = ap.parse_args()
    if a.command == "run" and not a.model:
        ap.error("--model required")
    if a.command == "check":
        print("verified", check(a.out)[1])
    else:
        {"freeze": lambda: freeze(a.out), "run": lambda: run(a.out, a.model, a.prompt, a.repeat), "report": lambda: report(a.out)}[a.command]()
