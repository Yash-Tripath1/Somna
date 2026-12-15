"""Portable reports. Plot only quantities that exist for the selected run."""

from html import escape

from .core import save

INK = "#122845"
TEAL = "#006d68"
RUST = "#ac4c2c"
PAPER = "#fffcf5"


def fmt(x):
    return "NA" if x is None else str(x)


def pct(x):
    return "NA" if x is None else f"{x:.1%}"


def plots(root, summary, spans, decisions, refs):
    import matplotlib as mpl
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.ticker import MaxNLocator, PercentFormatter

    def canvas(title):
        fig = Figure(figsize=(9, 4.6), layout="constrained", facecolor=PAPER)
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        ax.set_title(title, loc="left", pad=14, fontweight="bold", fontsize=14)
        ax.set_axisbelow(True)
        ax.grid(axis="x", color="#e1e3dd", lw=0.7)
        ax.xaxis.set_major_locator(MaxNLocator(integer=True))
        return fig, ax

    figures = []

    def finish(fig, name, caption):
        for ext in ("png", "svg", "pdf"):
            fig.savefig(root / f"figures/{name}.{ext}", dpi=150)
        svg = (root / f"figures/{name}.svg").read_text(encoding="utf8")
        svg = svg[svg.index("<svg") :]
        # Namespace the document-local clip paths, markers and glyphs.
        svg = (
            svg.replace('id="', f'id="{name}-')
            .replace('href="#', f'href="#{name}-')
            .replace("url(#", f"url(#{name}-")
        )
        figures.append(
            f'<figure role="img" aria-label="{caption}">{svg}<figcaption>{caption}</figcaption></figure>'
        )

    with mpl.rc_context(
        {
            "axes.facecolor": PAPER,
            "text.color": INK,
            "axes.labelcolor": INK,
            "xtick.color": INK,
            "ytick.color": INK,
            "axes.edgecolor": "#ccd5d3",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "svg.fonttype": "none",
            "font.size": 10,
        }
    ):
        names = [s["policy"] for s in summary]
        fig, ax = canvas("Activation fraction")
        bars = ax.barh(names, [s["activation"] for s in summary], color=TEAL, height=0.58)
        ax.bar_label(bars, labels=[pct(s["activation"]) for s in summary], padding=5)
        ax.set(xlim=(0, 1.16), xlabel="Share of snapshots routed to run")
        ax.set_xticks([0, 0.25, 0.5, 0.75, 1])
        ax.xaxis.set_major_formatter(PercentFormatter(1))
        ax.invert_yaxis()
        finish(
            fig,
            "comparison",
            "Run decisions across all traces. Decision-only runs incur zero checks.",
        )

        trace = decisions[0]["trace"]
        fig, ax = canvas(f"Activation timeline  /  {trace}")
        for r in refs:
            if r["trace"] == trace and r["outcome"]["result"] != "pass":
                x = r["ordinal"]
                ax.axvspan(
                    x - 0.5,
                    x + 0.5,
                    color="#f3d8cb" if r["outcome"]["result"] == "fail" else "#d0d6df",
                    lw=0,
                )
        for key, color, marker in (
            ("run", TEAL, "|"),
            ("skip", "#808a95", "."),
            ("defer", RUST, "x"),
        ):
            rows = [r for r in decisions if r["trace"] == trace and r["action"] == key]
            ax.scatter(
                [r["ordinal"] for r in rows],
                [names.index(r["policy"]) for r in rows],
                marker=marker,
                color=color,
                s=125 if key == "run" else 16,
                label=key,
            )
        ax.set_yticks(range(len(names)), names)
        ax.set_xlabel("Commit ordinal")
        ax.invert_yaxis()
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.18), ncols=3, frameon=False)
        finish(
            fig,
            "timeline",
            "First trace only. Peach bands mark failures and gray bands mark unknown reference outcomes."
            if refs
            else "Decision-only replay. No reference labels.",
        )

        fig, ax = canvas("Verification cost and episode recall")
        if summary[0]["recall"] is None:
            ax.text(0.5, 0.5, "No eligible episodes to score", ha="center", transform=ax.transAxes)
        else:
            points = {}
            for s in summary:
                points.setdefault((s["checks"], s["recall"]), []).append(s["policy"])
            frontier = sorted({(s["checks"], s["recall"]) for s in summary if s["frontier"]})
            ax.plot(*zip(*frontier, strict=True), color=TEAL, lw=1.5, alpha=0.55, zorder=0)
            for i, ((x, y), policies) in enumerate(points.items(), 1):
                ax.scatter(x, y, s=240, color=INK, label=f"{i}   " + ", ".join(policies))
                ax.text(x, y, str(i), va="center", ha="center", color="white", fontsize=8)
            ax.legend(loc="center left", bbox_to_anchor=(1, 0.5), frameon=False, markerscale=0.45)
        ax.set(xlabel="Paid checks", ylabel="Eligible episode recall", ylim=(-0.08, 1.08))
        ax.yaxis.set_major_formatter(PercentFormatter(1))
        finish(
            fig,
            "frontier",
            "The line connects non-dominated check and recall pairs. See the table for delay.",
        )

        fig, ax = canvas("Time to first confirmation")
        left = [0] * len(names)
        if summary[0]["recall"] is None:
            ax.text(0.5, 0.5, "No eligible episodes to score", ha="center", transform=ax.transAxes)
        else:
            for bucket, (label, color) in enumerate(
                [("Same commit", TEAL), ("1 later", "#6aaea7"), ("2+ later", INK), ("Missed", RUST)]
            ):
                counts = [
                    sum(
                        (3 if e["delay"] is None else min(2, e["delay"])) == bucket
                        for e in spans
                        if e["eligible"] and e["policy"] == name
                    )
                    for name in names
                ]
                ax.barh(names, counts, left=left, color=color, label=label, height=0.58)
                left = [a + b for a, b in zip(left, counts, strict=True)]
            ax.invert_yaxis()
            ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.18), ncols=4, frameon=False)
        ax.set_xlabel("Eligible episodes")
        finish(fig, "delay", "Missed episodes stay visible alongside conditional detection delays.")
    return figures


STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f4f2e9;color:#122845;font:16px/1.55 system-ui,sans-serif}
main,header>div{max-width:1080px;margin:auto;padding:28px 4%}header{background:#122845;color:#fffcf5}
h1{font:normal clamp(32px,5vw,56px)/1.15 Georgia,serif;margin:24px 0 16px}
h2{font:normal 30px Georgia,serif;margin:32px 0 14px}header small{color:#82e3cf;letter-spacing:.15em;font-weight:bold}
p{max-width:76ch}section,figure,details{background:#fffcf5;border:1px solid #d5dcd6;border-radius:10px;margin:15px 0;overflow:auto}
figure,details{padding:18px}svg{width:100%;height:auto}figcaption,footer{font-size:14px;color:#435467}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;white-space:nowrap;font-size:14px}
th,td{text-align:right;padding:11px;border-bottom:1px solid #e3e6e1}th:first-child,td:first-child{text-align:left}
button,summary{cursor:pointer;color:#006460;font:inherit;font-weight:650}button{background:none;padding:0;border:0}
tr:hover{background:#eaf5f0}code{overflow-wrap:anywhere}footer{margin:34px 0}
@media print{figure{break-inside:avoid}main{padding:0}th,td{padding:4px}}
"""
SORT = """
document.querySelectorAll('button').forEach((b,i)=>b.onclick=()=>{
const t=b.closest('table').tBodies[0], d=b.dataset.dir==='up'?-1:1;
b.dataset.dir=d===1?'up':'down';
const val=r=>r.cells[i].textContent.replace('%','');
[...t.rows].sort((a,b)=>{let x=val(a),y=val(b);return x==='NA'||y==='NA'?(x==='NA')-(y==='NA'):
d*(i?Number(x)-Number(y):x.localeCompare(y))}).forEach(r=>t.append(r));
});
"""


def render(root, cfg, m, events, decisions, refs, metrics, spans, summary):
    figures = plots(root, summary, spans, decisions, refs)
    label = "Synthetic pilot" if cfg["source"] == "synthetic_git" else "Local Git replay"
    note = (
        "Contract consistency only. No repository code executed. Censored episodes are excluded from recall."
        if refs
        else "Decision only. No checks executed. Outcomes, recall and detection delays are unavailable."
    )
    columns = [
        "Policy",
        "Runs",
        "Checks",
        "Detected",
        "Eligible",
        "Recall",
        "By +1",
        "Missed",
        "Median lag",
        "Wall ms",
    ]
    table = "".join(f"<th><button>{h}</button></th>" for h in columns)
    rows = []
    tex = [r"\begin{tabular}{lrrr}", r"Policy & Checks & Detected & Eligible \\"]
    for s in summary:
        values = [
            s["policy"],
            s["runs"],
            s["checks"],
            s["detected"],
            s["eligible"],
            pct(s["recall"]),
            pct(s["by_one"]),
            s["missed"],
            s["delay"],
            s["wall_ms"],
        ]
        rows.append("<tr>" + "".join(f"<td>{escape(fmt(v))}</td>" for v in values) + "</tr>")
        tex.append(
            " & ".join(fmt(v).replace("_", r"\_") for v in (values[0], *values[2:5])) + r" \\"
        )
    (root / "tables/comparison.tex").write_text(
        "\n".join([*tex, r"\end{tabular}"]) + "\n", encoding="utf8"
    )
    details = []
    for scope in m["scopes"]:
        for name in cfg["policies"]:
            trace = scope["trace"]
            details.append(
                f"<details><summary>{trace} · {escape(name)}</summary><table><tr><th>Commit</th><th>Action</th><th>Reason</th><th>Paid result</th><th>Case</th></tr>"
            )
            for r in decisions:
                if (r["trace"], r["policy"]) == (trace, name):
                    result = (r["outcome"] or {}).get("result", "—")
                    details.append(
                        "<tr>"
                        + "".join(
                            f"<td>{escape(fmt(v))}</td>"
                            for v in [r["ordinal"], r["action"], r["reason"], result, r["case"]]
                        )
                        + "</tr>"
                    )
            details.append("</table></details>")
    ref_ms = m["reference_wall_ns"] / 1e6
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Somna · {label}</title><style>{STYLE}</style><header><div><small>SOMNA &nbsp; / &nbsp; {label.upper()}</small>
<h1>When should an agent wake up?</h1><p>{len(events)} snapshots · {len(m["scopes"])} histories · {len(summary)} policies</p>
<p>{note}</p></div></header><main><h2>Policy comparison</h2>
<p>Sort by any column. By +1 includes detection at onset or one commit later. Median lag counts commits among detections only. NA means undefined.</p>
<section><table><thead><tr>{table}</tr></thead><tbody>{"".join(rows)}</tbody></table></section>
<p>Each paid check costs one logical unit. Measured wall time includes observation, routing, memory and checks.
Exhaustive reference time was {ref_ms:.3f} ms, accounted separately. No monetary estimates.</p>
<p>{summary[0]["excluded"] if refs else "NA"} censored episodes per policy. Counts pool traces for description only.</p>
{figures[2]}{figures[3]}{figures[0]}{figures[1]}<h2>Decision log</h2>
<p>A dash means no new evidence was acquired.</p>{"".join(details)}
<footer>Logical SHA-256 &nbsp; <code>{m["logical_hash"]}</code></footer></main><script>{SORT}</script></html>"""
    (root / "report.html").write_text(html, encoding="utf8")
    command = (
        "somna experiment run configuration.yaml --out ../repeat"
        if cfg["source"] == "synthetic_git"
        else (
            f"somna replay --repo PATH --policy {cfg['policies'][0]} --limit {cfg['commits']} --out ../repeat"
            + (" --checker contract_consistency" if refs else "")
            + (f" --budget {cfg['budget']['limit']}" if cfg["budget"]["limit"] is not None else "")
        )
    )
    (root / "reproduction.md").write_text(
        f"""# Reproduce this run

Install the matching Somna revision with the repository lockfile. From this directory run
`{command}`. For local replay use a full repository at the head in manifest.json.
Run `somna validate ../repeat` and compare the logical hash with `{m["logical_hash"]}`.
Timing, environment and rendered files can differ. CSV and JSONL files supply the figure data.
""",
        encoding="utf8",
    )
    save(
        root / "schema.json",
        {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "One Somna JSONL log entry",
            "type": "object",
            "oneOf": [
                {"required": ["event", "observation", "timing"]},
                {
                    "required": [
                        "trace",
                        "policy",
                        "ordinal",
                        "action",
                        "reason",
                        "settled",
                        "reserved",
                        "outcome",
                    ]
                },
                {"required": ["trace", "ordinal", "outcome", "timing"]},
            ],
            "properties": {
                "ordinal": {"type": "integer", "minimum": 1},
                "action": {"enum": ["run", "skip", "defer"]},
                "settled": {"enum": [0, 1]},
                "reserved": {"enum": [0, 1]},
                "outcome": {"type": ["object", "null"]},
            },
        },
    )
