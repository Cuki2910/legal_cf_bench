"""Figures and offline demo from saved real-record runs: python3 -m lcb.figures --root data/real_v2 --out DIR [--v2 data/v2/run_summary.json].

Only reads run files. Mock runs are labelled MOCK in every figure. Needs matplotlib.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import real, v2
from .challenger import load

NAMES = {"cx/gpt-6.1-sol": "Sol", "cx/gpt-6-luna[1m]": "Luna", "cc/claude-haiku-4-5-20251001": "Haiku"}
WITHIN, PAST, UNSURE, WRONG = "#9ECAE1", "#FDBE85", "#E3E3E3", "#111111"
MARK = ["o", "s", "^", "D"]
COLOR = ["#1F5A99", "#B8560B", "#4A4A4A", "#7A3E9D"]
CONDITIONS = [("base_accuracy", "Original record"), ("flip", "Edit flips answer"), ("near", "Near-limit edit"), ("I1", "Irrelevant fact")]


def answers(root, which, repeat=1):
    out = {}
    for path in sorted((root / "runs").glob("*.jsonl")):
        recs = load(path)
        if recs and (recs[0]["prompt"], recs[0]["repeat"]) == (which, repeat):
            out[recs[0]["model"]] = {r["id"]: v2.parse(r["raw"]) for r in recs}
    return out


def name(m):
    return "MOCK " + m[5:] if m.startswith("mock:") else NAMES.get(m, m)


def steps(rows):
    """Step rank relative to the limit: 0 is the last satisfying value, 1 the first past it."""
    zero = [c["offset"] for c in rows].index(0)
    return [n - zero for n in range(len(rows))]


def label(schema):
    return schema.replace("sw_", "").replace("_", " ")


def boundary_map(plt, series, runs, path):
    from matplotlib.patches import Rectangle
    models, names = list(runs), sorted(series); lo = min(min(steps(r)) for r in series.values()); hi = max(max(steps(r)) for r in series.values())
    fig, axes = plt.subplots(2, len(models), figsize=(7.2, 1.9 + 0.2 * len(names)), sharex=True, squeeze=False,
                             gridspec_kw=dict(height_ratios=[0.2 * len(names), 1.1], hspace=0.12, wspace=0.08))
    for col, m in enumerate(models):
        ax, bx = axes[0][col], axes[1][col]; wrong = {}
        for y, s in enumerate(names):
            rows = series[s]; inside = rows[0]["gold"]
            for x, c in zip(steps(rows), rows):
                a = runs[m].get(c["id"]); bad = a != c["gold"]; wrong.setdefault(x, []).append(bad)
                ax.add_patch(Rectangle((x - .5, y - .5), 1, 1, fc=UNSURE if a in ("undetermined", None) else WITHIN if a == inside else PAST, ec="white", lw=1))
                if bad:
                    ax.plot(x, y, "x", color=WRONG, ms=4, mew=1.2)
        ax.axvline(.5, color="black", lw=1.5); ax.set_xlim(lo - .5, hi + .5); ax.set_ylim(len(names) - .5, -.5); ax.set_title(name(m))
        ax.tick_params(bottom=False, left=False)
        firsts = [n for n, s in enumerate(names) if not n or series[s][0]["schema"] != series[names[n - 1]][0]["schema"]]
        if col == 0:
            ends = firsts[1:] + [len(names)]
            ax.set_yticks([(a + b - 1) / 2 for a, b in zip(firsts, ends)]); ax.set_yticklabels([label(series[names[a]][0]["schema"]) for a in firsts])
        else:
            ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_visible(False)
        xs = sorted(wrong); bx.plot(xs, [100 * sum(wrong[x]) / len(wrong[x]) for x in xs], "-o", color="black", ms=3, lw=1.2)
        bx.axvline(.5, color="black", lw=1.5); bx.set_ylim(-5, 105); bx.set_yticks([0, 50, 100]); bx.set_xticks(range(lo, hi + 1, 2))
        if col:
            bx.tick_params(labelleft=False)
        else:
            bx.set_ylabel("Wrong (%)")
    fig.supxlabel("Step order from the limit (0 = last value that meets it; step size differs by row)", fontsize=8, y=-0.01)
    from matplotlib.lines import Line2D
    keys = [Rectangle((0, 0), 1, 1, fc=c) for c in (WITHIN, PAST, UNSURE)] + [Line2D([], [], marker="x", ls="", color=WRONG, ms=4), Line2D([], [], color="black", lw=1.5)]
    fig.legend(keys, ["Model: limit met", "Model: limit missed", "Undetermined or invalid", "Wrong answer", "Rule's limit"], loc="upper center", bbox_to_anchor=(.5, -0.03), ncol=5, frameon=False, handlelength=1.2, columnspacing=1.2)
    fig.savefig(path); return fig


def conditions(plt, panels, path):
    """panels: {title: {model: v2.score result}}; markers are accuracy with 95% cluster intervals."""
    fig, axes = plt.subplots(1, len(panels), figsize=(7.2, 2.7), sharey=True, squeeze=False, gridspec_kw=dict(wspace=0.08))
    for ax, (title, res) in zip(axes[0], panels.items()):
        for n, (m, s) in enumerate(res.items()):
            for y, (key, _) in enumerate(CONDITIONS):
                v = s[key] if key == "base_accuracy" else s[key]["pair_correct"]
                if v["rate"] is None:
                    continue
                yy = y + (n - (len(res) - 1) / 2) * .22
                if v["ci95_schema"]:
                    ax.plot([100 * q for q in v["ci95_schema"]], [yy, yy], color=COLOR[n], lw=1.4)
                ax.plot(100 * v["rate"], yy, MARK[n], color=COLOR[n], ms=5, label=name(m) if y == 0 else None)
        ax.set_title(title); ax.set_xlim(-4, 104); ax.set_xticks([0, 25, 50, 75, 100]); ax.set_ylim(3.6, -.6); ax.grid(axis="x", color="#E6E6E6", lw=.6); ax.set_axisbelow(True)
        ax.set_yticks(range(4)); ax.set_yticklabels([t for _, t in CONDITIONS])
    fig.supxlabel("Correct (%); edits count only if the original is also right", fontsize=8, y=-0.05)
    h, l = axes[0][0].get_legend_handles_labels(); fig.legend(h, l, loc="upper center", bbox_to_anchor=(.5, -0.06), ncol=len(l), frameon=False)
    fig.savefig(path); return fig


DEMO = """<!DOCTYPE html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Một tình tiết, một đáp án</title>
<style>body{font:17px/1.5 system-ui,sans-serif;max-width:860px;margin:32px auto;padding:0 20px;color:#1b1b1b;background:#fff}h1{font-size:28px;margin:0 0 4px}
select,input{font:inherit;width:100%}input{accent-color:#1F5A99;height:36px}.rule{border-left:4px solid #1F5A99;padding:4px 14px;margin:18px 0;background:#f5f8fb}
.changed{background:#fff2cc;font-weight:600}.row{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:18px 0}
.card{border:2px solid #ddd;border-radius:8px;padding:12px;text-align:center}.card b{display:block;font-size:22px}.ok{border-color:#1F5A99}.bad{border-color:#B8560B;background:#fdf1e7}.gold{background:#1b1b1b;color:#fff;border-color:#1b1b1b}
small{color:#595959}li{padding:2px 6px}</style>
<h1>Một tình tiết đổi, đáp án có đổi đúng chỗ?</h1><p>Kéo thanh trượt để đưa giá trị quyết định qua mốc giới hạn của quy định.</p>__MOCK__
<label>Tình huống <select id="s"></select></label><div class="rule" id="r"></div><label id="p"></label><input id="x" type="range" step="1" aria-label="Vị trí so với mốc giới hạn">
<ol id="f"></ol><p><b id="q"></b></p><div class="row" id="a" aria-live="polite"></div>
<small>Luật phỏng theo hướng dẫn cấp phép đào đường của Anh, không phải tư vấn pháp lý. Giá trị di chuyển là giả định. Câu trả lời của model đã lưu sẵn, không gọi trực tiếp. Contains public sector information licensed under the Open Government Licence v3.0.</small>
<script>const D=__DATA__;const $=i=>document.getElementById(i),el=(t,x,c)=>{const e=document.createElement(t);e.textContent=x;if(c)e.className=c;return e};
D.forEach((d,i)=>$("s").add(new Option(d.name,i)));const VI={yes:"Có",no:"Không",undetermined:"Chưa đủ dữ kiện"};
function pick(){const d=D[$("s").value];$("x").max=d.steps.length-1;$("x").value=d.steps.findIndex(s=>s.offset===0);draw()}
function draw(){const d=D[$("s").value],s=d.steps[$("x").value];$("r").textContent=d.rule;$("q").textContent=d.question;
$("p").textContent=s.offset===0?"Đúng mốc giới hạn":"Cách mốc "+Math.abs(s.offset)+" "+d.unit+(s.offset>0?", đã quá mốc":", còn trong mốc");
$("f").replaceChildren(...s.facts.map(f=>el("li",f[1],f[0]===d.moving?"changed":"")));
const card=(n,a,c)=>{const e=el("div",n,"card "+c);e.append(el("b",VI[a]||"Không hợp lệ"));return e};
$("a").replaceChildren(card("Theo quy định",s.gold,"gold"),...Object.entries(s.models).map(([m,a])=>card(m,a,a===s.gold?"ok":"bad")))}
$("s").onchange=pick;$("x").oninput=draw;pick()</script></html>"""


def demo(series, runs, path):
    data = []
    for s, rows in sorted(series.items()):
        a, b = dict(rows[0]["facts"]), dict(rows[1]["facts"])
        data.append(dict(name=label(rows[0]["schema"]).capitalize() + " · " + s.rsplit("/", 1)[-1], rule=rows[0]["rule"], question=rows[0]["question"], unit=rows[0]["unit"],
                         moving=next(k for k in a if a[k] != b[k]), steps=[dict(offset=c["offset"], facts=c["facts"], gold=c["gold"],
                         models={name(m): p.get(c["id"]) for m, p in runs.items()}) for c in rows]))
    mock = "<p><b>BẢN THỬ: câu trả lời dưới đây do model giả lập tạo ra.</b></p>" if any(m.startswith("mock:") for m in runs) else ""
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    path.write_text(DEMO.replace("__MOCK__", mock).replace("__DATA__", payload), encoding="utf8")


def main():
    ap = argparse.ArgumentParser(description=__doc__); ap.add_argument("--root", type=Path, required=True); ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--prompt", default="pA"); ap.add_argument("--v2", type=Path); a = ap.parse_args()
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9, "axes.titlesize": 9, "axes.labelsize": 8, "legend.fontsize": 7.5, "xtick.labelsize": 7.5, "ytick.labelsize": 8,
                         "axes.spines.top": False, "axes.spines.right": False, "savefig.dpi": 300, "savefig.bbox": "tight", "axes.titlelocation": "left"})
    ds, _ = real.check(a.root); runs = answers(a.root, a.prompt); a.out.mkdir(parents=True, exist_ok=True)
    if not runs:
        raise SystemExit("no runs for this prompt")
    if ds["sweep"]:
        series = real.check_sweep(ds["sweep"]); boundary_map(plt, series, runs, a.out / "fig1_boundary.png"); demo(series, runs, a.out / "demo.html")
    panels = {"Real records": {m: v2.score(ds, p, "test") for m, p in runs.items()}}
    if a.v2 and a.v2.exists():
        saved = json.loads(a.v2.read_text())["runs"]; ctl = {k.split(" / ")[1]: s for k, s in saved.items() if k.split(" / ")[0] == "test" and k.split(" / ")[2:] == [a.prompt, "1"]}
        if ctl:
            panels["Invented rules (V2 control)"] = {m: ctl[m] for m in runs if m in ctl}
    conditions(plt, panels, a.out / "fig2_conditions.png"); print("wrote", sorted(p.name for p in a.out.iterdir()))


if __name__ == "__main__":
    main()
