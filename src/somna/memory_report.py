"""Render and seal audited Batch 02 tables and a standalone HTML report."""

import base64
import csv
import io
import json
from html import escape
from pathlib import Path

from .audit import audit
from .benchmark import load_plan, measure
from .core import save
from .report import INK, PAPER, RUST, STYLE, TEAL
from .study import hashes, require, source_hash
from .traces import freeze


def charts(root, summary, results, pairs):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    out = []

    def panel():
        fig = Figure(figsize=(10, 3.7), layout="constrained", facecolor=PAPER)
        FigureCanvasAgg(fig)
        axes = fig.subplots(1, 2)
        for ax in axes:
            ax.set_facecolor(PAPER)
            ax.spines[["top", "right"]].set_visible(False)
            ax.set_axisbelow(True)
            ax.grid(axis="y", color="#e6e6df")
            ax.tick_params(labelsize=9)
        return fig, axes

    def finish(fig, key, caption):
        path = root / (key + ".png")
        fig.savefig(path, dpi=145)
        payload = base64.b64encode(path.read_bytes()).decode()
        out.append(
            f'<figure><img style="width:100%" alt="{caption}" src="data:image/png;base64,{payload}"><figcaption>{caption}</figcaption></figure>'
        )

    groups = list(dict.fromkeys(r["variant"] for r in summary if r["variant"] != "legacy"))
    fig, (a, b) = panel()
    for ax, controls in [(a, True), (b, False)]:
        keys = (
            [
                ("investigation", "historical_cache"),
                ("stateful", "case_last_only"),
                ("stateful", "lru_0"),
            ]
            if controls
            else [("stateful", n) for n in ("lru_1", "lru_4", "lru_16", "historical_cache")]
        )
        for i, (base, name) in enumerate(keys):
            data = [
                r
                for r in pairs
                if r["baseline"] == base
                and r["policy"] == name
                and (controls or not r["trace"].startswith("legacy-"))
            ]
            n = sum(int(r["action_diff"]) for r in data)
            total = sum(int(r["events"]) for r in data)
            ax.barh(i, n / total, color=TEAL)
            ax.text(n / total + 0.01, i, f"{n} / {total}", va="center", fontsize=9)
        ax.set_yticks(range(len(keys)), [k[1].replace("_", " ") for k in keys])
        ax.set(xlim=(0, 0.47), xlabel="Share of actions differing")
        ax.set_title(
            "Exact controls · all traces" if controls else "Versus last state · fresh traces",
            color=INK,
            fontsize=11,
        )
    finish(
        fig,
        "actions",
        "Exact controls compare the historical cache with investigation, and case-last and LRU 0 with last state.",
    )

    fig, (a, b) = panel()
    for g, color in zip(groups, [INK, TEAL, RUST], strict=True):
        runs = [r for r in results if r["variant"] == g and r["policy"] == "historical_cache"]
        a.scatter(
            [r["returns"] for r in runs],
            [r["saved"] for r in runs],
            label=g,
            color=color,
            s=50,
            alpha=0.8,
        )
        row = next(r for r in summary if r["variant"] == g and r["policy"] == "historical_cache")
        b.bar([g], [row["historical_hits"]], color=color, alpha=0.35)
        b.bar([g], [row["saved"]], color=color, width=0.42)
    a.set(xlabel="Non-adjacent key returns", ylabel="Checks avoided per history")
    a.legend(frameon=False, fontsize=9)
    b.set(ylabel="Count across four seeds", title="Historical hits and net savings")
    finish(
        fig,
        "recurrence",
        "Every point is a paired history. Overlapping zeros coincide. Pale bars count historical hits and solid bars show net checks saved.",
    )

    fig, (a, b) = panel()
    for g, color in zip(groups, [INK, TEAL, RUST], strict=True):
        data = [
            r
            for r in summary
            if r["variant"] == g
            and (r["policy"].startswith("lru_") or r["policy"] == "historical_cache")
        ]
        data.sort(
            key=lambda r: (
                float("inf") if r["policy"] == "historical_cache" else int(r["policy"][4:])
            )
        )
        for ax, field in [(a, "checks"), (b, "state_bytes")]:
            ax.plot(
                [r["policy"].replace("lru_", "").replace("historical_cache", "all") for r in data],
                [r[field] for r in data],
                marker="o",
                color=color,
                label=g,
            )
            ax.set_xlabel("Passing keys retained")
    a.set_ylabel("Checks")
    b.set_ylabel("Final JSON bytes, summed")
    a.legend(frameon=False, fontsize=9)
    finish(
        fig,
        "capacity",
        "LRU capacity excludes the last evidence. All retains every passing key. Bytes include the checkpoint envelope.",
    )

    fig, (a, b) = panel()
    data = [
        r
        for r in summary
        if r["variant"] == "canonical"
        and r["policy"] in ("stateful", "historical_cache", "investigation", "case_last_only")
    ]
    for r, color in zip(data, [INK, "#827245", TEAL, RUST], strict=True):
        label = (
            r["policy"].replace("historical_cache", "cache").replace("case_last_only", "case last")
        )
        m = r["overhead_ms"]
        a.bar(
            label,
            m,
            color=color,
            yerr=[[m - r["overhead_ms_min"]], [r["overhead_ms_max"] - m]],
            capsize=3,
        )
        b.plot([0, 5], [m, m + r["checks"] * 5], label=label, color=color)
    a.tick_params(axis="x", rotation=18)
    a.set(ylabel="Non-check overhead (ms)", title="Measured · canonical")
    b.set(
        xlabel="Assumed cost per check (ms)",
        ylabel="Modeled total (ms)",
        title="Modeled · canonical",
    )
    b.legend(frameon=False, fontsize=8)
    finish(
        fig,
        "cost",
        "Measured medians with observed ranges. The model adds checks × assumed cost to median overhead. Equal check counts give parallel lines.",
    )
    return out


def render(root, summary, results, tables, meta):
    pairs = list(csv.DictReader(io.StringIO(tables["pairs.csv"])))
    charts_html = charts(root, summary, results, pairs)
    selected = [
        r for r in summary if r["policy"] == "historical_cache" and r["variant"] != "legacy"
    ]
    count = sum(r["events"] for r in summary if r["policy"] == "investigation")

    def table(rows, cols):
        head = "".join(f"<th>{escape(label)}</th>" for label, _ in cols)

        def cell(v):
            return "NA" if v is None else f"{v:.2f}" if type(v) is float else escape(str(v))

        body = "".join(
            "<tr>" + "".join(f"<td>{cell(r[k])}</td>" for _, k in cols) + "</tr>" for r in rows
        )
        return (
            f"<section><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></section>"
        )

    details = []
    for variant in dict.fromkeys(r["variant"] for r in summary):
        rows = [r for r in summary if r["variant"] == variant]
        details.append(
            f"<h2>{escape(variant.title())}</h2>"
            + table(
                rows,
                [
                    ("Policy", "policy"),
                    ("Checks", "checks"),
                    ("Detected", "detected"),
                    ("Missed", "missed"),
                    ("Excluded", "excluded"),
                    ("Lag", "delay"),
                    ("By +1", "by_one"),
                    ("Wall ms", "total_ms"),
                    ("State B", "state_bytes"),
                ],
            )
        )
        details.append(
            "<details><summary>Overhead and modeled break-even</summary>"
            + table(
                rows,
                [
                    ("Policy", "policy"),
                    ("Median ms", "overhead_ms"),
                    ("Low", "overhead_ms_min"),
                    ("High", "overhead_ms_max"),
                    ("Threshold µs", "threshold_us"),
                    ("Low", "threshold_us_min"),
                    ("High", "threshold_us_max"),
                ],
            )
            + "</details>"
        )
        details.append(
            "<details><summary>Individual histories</summary>"
            + table(
                [r for r in results if r["variant"] == variant],
                [
                    ("Policy", "policy"),
                    ("Seed", "seed"),
                    ("Checks", "checks"),
                    ("Saved", "saved"),
                    ("Different actions", "action_diff"),
                    ("Detected", "detected"),
                    ("Eligible", "eligible"),
                    ("Recoveries", "recoveries"),
                ],
            )
            + "</details>"
        )
    overview = table(
        selected,
        [
            ("Serialization", "variant"),
            ("Snapshots", "events"),
            ("Returns", "returns"),
            ("Reusable", "reusable_returns"),
            ("Hits", "historical_hits"),
            ("Checks", "checks"),
            ("Saved", "saved"),
        ],
    )
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Somna · Memory study</title><style>{STYLE}main{{max-width:1170px}}h2{{text-transform:none}}</style>
<header><div><small>SOMNA &nbsp; / &nbsp; BATCH 02 &nbsp; / &nbsp; SYNTHETIC PILOT</small>
<h1>Which memories change a decision?</h1>
<p>A set of passing fingerprints matched investigation on all {count:,} snapshots. Preserving a case trail adds attribution. It did not change a single action here.</p></div></header>
<main><h2>What changed when the bytes repeated?</h2><p>Four independent seeds, each replayed with three serializations. The same edits produced identical paths and checker labels across each triplet. Savings are relative to last-state JSON.</p>
{overview}<p>Returns exclude adjacent repeats. Reusable counts returns eligible under the cache’s last paid evidence. Hits include repeated skips. An unchanged last key can also save work.</p>
{charts_html[1]}<h2>Does the representation matter?</h2>{charts_html[0]}{charts_html[2]}
<h2>Time and persistence</h2>{charts_html[3]}<p>Each policy receives frozen files. Git construction, loading and exhaustive evaluation are separate. These timings include JSON writes for persistent policies. A threshold is the paired overhead difference divided by checks saved versus stateful. NA means equal check counts. A negative crossing favors the alternative at every nonnegative check price when checks are saved.</p>
<h2>Trace comparisons</h2><p>Lag is median commits to detection among detected eligible episodes. By +1 is the fraction of eligible episodes detected by the following commit. Wall time is the median summed policy time. State bytes sum final checkpoints. Legacy is the known Batch 01 comparison.</p>
{"".join(details)}<footer>Logical SHA-256 <code>{meta["logical_hash"]}</code></footer></main></html>"""
    (root / "report.html").write_text(html, encoding="utf8")


def seal(root):
    tables, summary, results = audit(root)
    for name, content in tables.items():
        (root / name).write_bytes(content.encode())
    meta = json.loads((root / "measurement.json").read_text())
    render(root, summary, results, tables, meta)
    (root / "reproduce.md").write_text(
        "From the matching checkout run \x60uv sync --locked\x60 then \x60uv run somna memory --inputs PATH/inputs.jsonl --out results/new\x60 and \x60uv run somna validate results/new\x60. Omit --inputs to regenerate the Git histories. Compare logical_hash in both manifests. Time measurements will differ.\n",
        encoding="utf8",
    )
    save(
        root / "manifest.json",
        dict(
            **meta, schema_version=2, source_hash=source_hash(), audit="passed", hashes=hashes(root)
        ),
    )
    return meta


def validate_memory(root):
    m = json.loads((root / "manifest.json").read_text())
    require(
        m["hashes"] == hashes(root) and m["source_hash"] == source_hash(), "changed files or source"
    )
    meta = json.loads((root / "measurement.json").read_text())
    require(
        all(m[k] == v for k, v in meta.items()) and m["audit"] == "passed", "measurement mismatch"
    )
    tables, _, _ = audit(root)
    for name, content in tables.items():
        require((root / name).read_bytes() == content.encode(), "table mismatch: " + name)
    return m


def run_memory(folder, inputs, root):
    from tempfile import TemporaryDirectory

    plan = folder / "pilot.json"
    require(not root.exists(), "choose a new run directory")
    with TemporaryDirectory() as tmp:
        if not inputs:
            inputs = Path(tmp) / "inputs.jsonl"
            freeze(load_plan(plan), inputs)
        measure(plan, folder.parent.parent / "docs/batch_02_protocol.md", inputs, root)
    return seal(root)
