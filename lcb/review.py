"""Blind human review sheets (.xlsx). Computed gold is never written to the sheet.

python3 -m lcb.review sheet                      -> data/v2/review/V2_REVIEW_BLIND.xlsx
python3 -m lcb.review score FILE [FILE2]         -> disagreements with gold, reader agreement
python3 -m lcb.review score FILE [FILE2] --real data/real_v1  -> same for a real-record sheet
Needs openpyxl. Does not edit the manifest: approving it stays a human decision.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from . import v2

ANSWERS = ("yes", "no", "undetermined")
OUT = v2.ROOT / "data" / "v2"


def write_sheet(path, tabs, choices, guide):
    """tabs: {name: [row dict]}; choices: {column to fill: allowed values, or None for free text}."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    if path.exists():
        raise ValueError("sheet exists, may hold human answers: %s" % path)
    wb = Workbook(); g = wb.active; g.title = "Huong dan"; g.column_dimensions["A"].width = 110
    for line in guide:
        g.append([line]); g.cell(g.max_row, 1).alignment = Alignment(wrap_text=True)
    for name, rows in tabs.items():
        ws = wb.create_sheet(name); given = list(rows[0]); cols = given + list(choices)
        ws.append(cols); ws.freeze_panes = "A2"
        for r in rows:
            ws.append([r[c] for c in given])
        for n, c in enumerate(cols, 1):
            letter = get_column_letter(n)
            ws.column_dimensions[letter].width = {"rule": 60, "facts": 70, "question": 28}.get(c, 18)
            ws.cell(1, n).font = Font(bold=True)
            if c in choices:
                ws.cell(1, n).fill = PatternFill("solid", fgColor="FFF2CC")
                if choices[c]:
                    dv = DataValidation(type="list", formula1='"%s"' % ",".join(choices[c]), allow_blank=True)
                    ws.add_data_validation(dv); dv.add("%s2:%s%d" % (letter, letter, len(rows) + 1))
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
    path.parent.mkdir(parents=True, exist_ok=True); wb.save(path)


def read_sheet(path):
    """{id: row dict} over all tabs that have an id column."""
    from openpyxl import load_workbook
    rows = {}
    for ws in load_workbook(path, read_only=True, data_only=True):
        it = ws.iter_rows(values_only=True); head = next(it, None)
        if not head or "id" not in head:
            continue
        for vals in it:
            r = dict(zip(head, vals))
            if r["id"] is None:
                continue
            if r["id"] in rows:
                raise ValueError("duplicate id in sheet: %s" % r["id"])
            rows[r["id"]] = {k: v.strip() if isinstance(v, str) else v for k, v in r.items()}
    return rows


def kappa(a, b):
    n = len(a)
    if not n:
        return None
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(v) / n) * (b.count(v) / n) for v in set(a) | set(b))
    return None if pe == 1 else (po - pe) / (1 - pe)


def show(facts):
    return "\n".join("%s. %s" % tuple(f) for f in facts)


def sheet(path):
    ds, _ = v2.check(OUT)
    tabs = {s: [dict(id=i["id"][:12], schema=i["rule_id"], rule=i["rule"], question=i["question"], facts=show(i["facts"]))
                for i in ds["stimuli"] if i["split"] == s] for s in ("test", "dev")}
    write_sheet(path, tabs, {"answer": ANSWERS, "problem": None}, [
        "Phiếu duyệt V2. Làm tab 'test' trước, rồi tab 'dev'.",
        "Chỉ dùng luật (rule) và tình tiết (facts) trong dòng đó. Đây là luật giả định, không dùng luật thật.",
        "answer: yes / no / undetermined. Chọn undetermined khi tình tiết chưa đủ để kết luận. Điều không được nêu là chưa biết, không phải là sai.",
        "problem: ghi ngắn nếu câu mơ hồ, mâu thuẫn hoặc phi thực tế. Để trống nếu ổn.",
        "Đáp án máy tính được cố ý giấu đi. Đừng mở REVIEW.md hoặc dataset.json trước khi làm xong.",
        "Người kiểm thứ hai làm trên một bản sao còn trống, không xem câu trả lời của người thứ nhất."])
    print(path, {k: len(v) for k, v in tabs.items()})


def score(paths, ds):
    gold = {i["id"][:12]: (i["split"], i["rule_id"], i["gold"]) for i in ds["stimuli"]}
    readers = []
    for p in paths:
        rows = read_sheet(p)
        if set(rows) - set(gold):
            raise ValueError("unknown ids in %s" % p)
        ans = {k: r["answer"] for k, r in rows.items() if r.get("answer")}
        if set(ans.values()) - set(ANSWERS):
            raise ValueError("bad answers in %s" % p)
        readers.append(ans)
        for split in ("test", "dev"):
            ids = [k for k in gold if gold[k][0] == split]
            if not ids:
                continue
            done = [k for k in ids if k in ans]
            print("%s %s: answered %d/%d, match gold %d" % (Path(p).name, split, len(done), len(ids), sum(ans[k] == gold[k][2] for k in done)))
        for k in gold:
            if k in ans and ans[k] != gold[k][2] or rows.get(k, {}).get("problem"):
                print("  CHECK", k, gold[k][1], "reader", ans.get(k), "gold", gold[k][2], "|", rows[k].get("problem") or "")
    if len(readers) == 2:
        both = sorted(set(readers[0]) & set(readers[1])); a, b = ([r[k] for k in both] for r in readers)
        print("readers: n", len(both), "agree", sum(x == y for x, y in zip(a, b)), "kappa", kappa(a, b))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command", choices=["sheet", "score"]); ap.add_argument("files", nargs="*", type=Path)
    ap.add_argument("--real", type=Path, help="score the sheet of this real-record folder instead of V2")
    a = ap.parse_args()
    if a.command == "sheet":
        sheet(a.files[0] if a.files else OUT / "review" / "V2_REVIEW_BLIND.xlsx")
    elif 1 <= len(a.files) <= 2:
        from .real import all_items
        score(a.files, all_items(a.real) if a.real else v2.check(OUT)[0])
    else:
        ap.error("score needs 1 or 2 files")
