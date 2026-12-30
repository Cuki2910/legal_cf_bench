"""V2.1 control set: V2 with two false-condition sentences closed. python3 -m lcb.rules_v2_1 builds data/v2_1.

Found by blind review of archive_access 32bde671a9e5 (reader: undetermined, computed: no). The old sentence said that
one letter was signed by the lawyer, but did not exclude another letter signed by the donor. A search for the same gap
found one more sentence, in grant_eligibility. V2 files and data stay as they were; no model had run on V2.
"""
import copy
import hashlib

from . import v2
from .rules_v2 import RULES as _V2

FIXES = {
    ("archive_access", "A2", "F", 1): "R's only written permission to access the file was a letter signed by the donor's lawyer and not by the donor.",
    ("grant_eligibility", "A3", "F", 1): "The application names no co-applicant; it mentions Northfield University only as the author of a letter of support.",
}
RULES = copy.deepcopy(_V2)
for (_id, _atom, _v, _n), _text in FIXES.items():
    next(r for r in RULES if r["id"] == _id)["atoms"][_atom][_v][_n] = _text


def build(out=v2.ROOT / "data" / "v2_1"):
    ds = v2.generate(RULES)
    code = {n: hashlib.sha256((v2.ROOT / "lcb" / n).read_bytes()).hexdigest() for n in ("v2.py", "rules_v2.py", "logic.py", "rules_v2_1.py")}
    v2.save(out / "dataset.json", ds)
    v2.save(out / "manifest.json", dict(dataset_sha256=v2.digest(ds), code=code, human_item_review="pending", second_reviewer="unverified",
                                        allow_api=False, note="V2 with two sentences repaired; see lcb/rules_v2_1.py."))
    return ds


if __name__ == "__main__":
    import json
    old = {i["id"] for i in json.loads((v2.ROOT / "data" / "v2" / "dataset.json").read_text())["stimuli"]}
    new = build()
    for i in new["stimuli"]:
        if i["id"] not in old:
            print(i["id"][:12], i["split"], i["rule_id"], i["gold"], [f[1] for f in i["facts"]])
    print(len(new["stimuli"]), len(new["edges"]), "kept", len(old & {i["id"] for i in new["stimuli"]}))
