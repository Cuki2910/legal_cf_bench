"""Exploratory, added after seeing pA results: pA with the two JSON fields swapped, so the explanation comes first.
python3 -m lcb.explain_first MODEL   Resumable. Writes data/real_v2/explain_first/. Nothing else in the prompt changes."""
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from . import real, v2
from .challenger import append, ask, gate, load

OUT = v2.ROOT / "data" / "real_v2"
OLD = '{{"answer":"yes|no|undetermined","explanation":"one sentence"}}'
NEW = '{{"explanation":"one sentence","answer":"yes|no|undetermined"}}'
assert v2.PROMPTS["pA"].count(OLD) == 1
PROMPT = v2.PROMPTS["pA"].replace(OLD, NEW)


def text(i):
    return PROMPT.format(rule=i["rule"], question=i["question"], facts="\n".join("%s. %s" % tuple(f) for f in i["facts"]))


def run(model):
    ds, manifest = real.check(OUT)
    gate(manifest, model)
    sha = v2.digest(real.hashes_of(manifest))
    path = OUT / "explain_first" / (v2.digest([sha, model, PROMPT])[:20] + ".jsonl")
    done, lock = {r["id"] for r in load(path)}, threading.Lock()

    def one(i):
        body, envelope, raw = ask(model, text(i))
        with lock:
            append(path, dict(id=i["id"], cases=sha, model=model, prompt="pA_explain_first", repeat=1, request=body,
                              response=envelope, raw=raw, completed_at=datetime.now(timezone.utc).isoformat()))

    with ThreadPoolExecutor(4) as pool:
        jobs = [pool.submit(one, i) for i in ds["stimuli"] + ds["sweep"] if i["id"] not in done]
        try:
            for j in jobs:
                j.result()
        except BaseException:
            pool.shutdown(wait=True, cancel_futures=True)
            raise
    print(path, len(load(path)))


if __name__ == "__main__":
    run(sys.argv[1])
