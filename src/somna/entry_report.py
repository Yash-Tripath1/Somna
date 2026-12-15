"""Static report, run sealing and independent validation of Batch 03."""

import csv
import io
import json
from html import escape

from .core import save
from .engine import clock, elapsed
from .entry_audit import audit
from .external import FOLDER, measure
from .report import STYLE
from .study import hashes, require, source_hash

MEASUREMENT_REVISION = "838260eb5a95e00ed7886e44c7ad0790905ef3bd"


def table(head, rows):
    def fmt(value):
        if value is None:
            return "NA"
        return f"{value:.2f}" if isinstance(value, float) else escape(str(value))

    body = "".join("<tr>" + "".join(f"<td>{fmt(x)}</td>" for x in row) + "</tr>" for row in rows)
    return (
        "<section><table><thead><tr>"
        + "".join(f"<th>{v}</th>" for v in head)
        + "</tr></thead><tbody>"
        + body
        + "</tbody></table></section>"
    )


def timeline(runs, labels):
    colors = {
        "pass": "#006d68",
        "fail": "#ac4c2c",
        "unknown": "#635287",
        "na": "#777",
        "skip": "#d1deda",
        "return": "#efb645",
    }
    width = 900 / len(labels)
    svg = [
        f'<svg role="img" aria-label="Paid checks and repeated keys by ordinal" viewBox="0 0 1150 {32 + len(runs) * 27}">'
    ]
    for i, (arm, rows) in enumerate(runs.items()):
        y = 26 + i * 27
        svg.append(f'<text x="2" y="{y + 13}" font-size="14">{escape(arm)}</text>')
        keys = set()
        previous = None
        for j, (r, result) in enumerate(zip(rows, labels, strict=True)):
            x = 240 + j * width
            if i == 0 and (j == 0 or (j + 1) % max(1, len(labels) // 6) == 0):
                svg.append(
                    f'<text x="{x}" y="15" text-anchor="middle" font-size="12">{j + 1}</text>'
                )
            key = r["key"]
            color = colors[result if r["outcome"] else "skip"]
            text = f"{j + 1} · {r['action']} · {r['reason']} · reference {result}"
            svg.append(
                f'<rect x="{x}" y="{y}" width="{width - 0.4}" height="16" fill="{color}"><title>{escape(text)}</title></rect>'
            )
            if key and key != previous and key in keys:
                svg.append(
                    f'<rect x="{x}" y="{y + 17}" width="{width}" height="4" fill="#b67400"/>'
                )
            keys.add(key)
            previous = key
    return "".join(svg) + "</svg>"


def render(root, summary, runs, labels, tables, meta):
    spec = json.loads((root / "source.json").read_text())
    heading = "Controlled challenge" if meta["fixture"] else "External feasibility"
    primary = []
    costs = []
    keys = []
    for n, r in summary.items():
        primary.append(
            [
                n,
                r["applicable"],
                f"{r['known']} / {r['unresolved']}",
                r["checks"],
                r["vs_last"],
                r["vs_K0"],
                f"{r['invalid']} / {r['assessable']}",
                f"{r['detected']} / {r['eligible']}",
                r["delay_median"],
                r["total_wall_ms"],
                r["state_bytes"],
            ]
        )
        costs.append(
            [
                n,
                *[
                    r[k + "_wall_ms"]
                    for k in (
                        "discovery",
                        "inputs",
                        "key",
                        "route",
                        "check",
                        "update",
                        "write",
                        "other",
                    )
                ],
                r["low_ms"],
                r["high_ms"],
                r["total_cpu_ms"],
            ]
        )
        keys.append(
            [
                n,
                r["adjacent"],
                r["returns"],
                r["hits"],
                r["conflicts"],
                r["false_pass"],
                r["stale_fail"],
                r["retained_fail"],
                r["unassessable"],
                r["missed"],
                r["excluded"],
            ]
        )
    a = table(
        [
            "Key / policy",
            "Applicable",
            "Known / ?",
            "Checks",
            "Δ last",
            "Δ K0",
            "Invalid / scored",
            "Found / eligible",
            "Lag",
            "Wall ms",
            "State B",
        ],
        primary,
    )
    b = table(
        [
            "Arm",
            "Discover",
            "Input",
            "Key",
            "Route",
            "Check",
            "Update",
            "Write",
            "Other",
            "Low",
            "High",
            "CPU",
        ],
        costs,
    )
    c = table(
        [
            "Arm",
            "Adjacent",
            "Returns",
            "Hits",
            "Conflicts",
            "False pass",
            "Stale fail",
            "Held fail",
            "Unscored",
            "Missed",
            "Censored",
        ],
        keys,
    )
    comparisons = list(csv.DictReader(io.StringIO(tables["contrasts.csv"])))
    d = table(
        ["A", "B", "Saved", "B − A ms", "Extra ms", "Low", "High", "B favored"],
        [
            [
                r[k]
                for k in (
                    "baseline",
                    "alternative",
                    "saved",
                    "delta_ms",
                    "extra_ms",
                    "extra_min_ms",
                    "extra_max_ms",
                    "favors_alternative",
                )
            ]
            for r in comparisons
        ],
    )
    fails = [n for n, r in summary.items() if not r["qualified"]]
    verdict = (
        "Disqualified for reuse: " + ", ".join(fails)
        if fails
        else "No observed key conflict or incorrect reuse."
    )
    if not summary["always"]["eligible"]:
        verdict += " No eligible episodes. Recall and detection delay are undefined."
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Somna · {heading}</title><style>{STYLE}main,header>div{{max-width:1370px}}td,th{{padding:9px 7px;font-size:13px}}svg{{min-width:875px}}</style>
<header><div><small>SOMNA &nbsp; / &nbsp; BATCH 03 &nbsp; / &nbsp; {heading.upper()}</small>
<h1>When is past evidence still valid?</h1><p>{escape(spec.get("url", "Offline synthetic fixture"))} · {escape(spec["target"])} · {len(labels)} snapshots</p>
<p>{escape(verdict)}</p></div></header><main>
<h2>Paired results</h2>{a}
<p>Positive Δ means checks avoided versus last state under the same key, or versus K0 under the same policy. ? denotes unknown. {labels.count("na")} inapplicable snapshots remain in the trace. Lag is median commits among detected episodes. NA is undefined.</p>
<p>K0 keeps the complete relevant bytes. K1 keeps the chosen declaration and exact Python source. K1-AST additionally removes positions and formatting. The bounded cache holds 16 passing keys.</p>
<h2>Paid decisions in commit order</h2><figure>{timeline(runs, labels)}<figcaption>Teal denotes a pass, rust a failure, purple unknown and dark gray inapplicable. Pale gray marks skips. Gold underlines mark nonadjacent returns. Hover for details.</figcaption></figure>
<h2>Recurrence and evidence</h2>{c}<p>Returns compare nonadjacent keys. Hits count skips using an older pass. Only paid failures detect episodes. A retained failure is prior evidence.</p>
<h2>Measured cost in milliseconds</h2>{b}<p>Component medians need not sum to the total median. Low and high bound three paired wall-time rounds. Input includes Git reads and TOML resolution. CPU covers Python only. Costs exclude acquisition, reference, audit and report generation. Filesystem caches were not flushed.</p>
<details><summary>Modeled additional cost per check</summary>{d}<p>Thresholds use paired differences divided by checks saved. Negative crossings favor B at all nonnegative prices when B saves checks. Equal counts leave the difference unchanged. No model or dollar costs were measured.</p></details>
<footer>Head <code>{spec["head"]}</code><br>Logical SHA-256 <code>{meta["logical_hash"]}</code></footer></main></html>"""
    (root / "report.html").write_text(html, encoding="utf8")


def seal(root, repo):
    start = clock()
    summary, runs, labels, tables = audit(root, repo)
    auditing = elapsed(start)
    meta = json.loads((root / "measurement.json").read_text())
    start = clock()
    for name, content in tables.items():
        (root / name).write_bytes(content.encode())
    render(root, summary, runs, labels, tables, meta)
    extra = (FOLDER / "amendments.md").read_bytes()
    (root / "amendments.md").write_bytes(extra)
    save(
        root / "manifest.json",
        dict(
            **meta,
            measurement_revision=MEASUREMENT_REVISION,
            source_hash=source_hash(),
            audit_cost=auditing,
            report_cost=elapsed(start),
            disqualified=[n for n, r in summary.items() if not r["qualified"]],
            hashes=hashes(root),
        ),
    )
    return meta


def validate_entry(root, repo):
    manifest = json.loads((root / "manifest.json").read_text())
    meta = json.loads((root / "measurement.json").read_text())
    require(
        hashes(root) == manifest["hashes"]
        and source_hash() == manifest["source_hash"]
        and all(manifest[k] == v for k, v in meta.items()),
        "manifest mismatch",
    )
    summary, _, _, tables = audit(root, repo)
    require(
        [n for n, r in summary.items() if not r["qualified"]] == manifest["disqualified"],
        "qualification mismatch",
    )
    for name, data in tables.items():
        require((root / name).read_bytes() == data.encode(), "recomputed table mismatch")
    return meta


def run_entry(repo, root):
    measure(repo, root)
    return seal(root, repo)
