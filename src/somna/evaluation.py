"""Score one trace at a time. Unknowns and window boundaries censor episodes."""

from statistics import median


def ratio(n, d):
    return n / d if d else None


def episodes(labels):
    i = 0
    while i < len(labels):
        if labels[i] != "fail":
            i += 1
            continue
        start = i
        while i < len(labels) and labels[i] == "fail":
            i += 1
        left = start == 0 or labels[start - 1] == "unknown"
        right = i == len(labels) or labels[i] == "unknown"
        yield dict(
            start=start + 1,
            end=i,
            left_censored=left,
            right_censored=right,
            eligible=not (left or right),
        )


def score(trace, name, rows, labels, observations):
    """labels=None means no exhaustive pass, even if the policy requested work."""
    actual = [r["outcome"]["result"] if r["outcome"] else None for r in rows]
    hits = {i for i, r in enumerate(actual, 1) if r == "fail"}
    known = actual.count("pass") + len(hits)
    waits = []
    spans = []
    for episode in episodes(labels or []):
        a, b = episode["start"], episode["end"]
        first = next((i for i in range(a, b + 1) if i in hits), None)
        delay = first - a if first else None
        spans.append(dict(trace=trace, policy=name, **episode, first=first, delay=delay))
        if first and episode["eligible"]:
            waits.append(delay)
    count = sum(e["eligible"] for e in spans)
    checks = sum(r["settled"] for r in rows)
    seen_failure = False
    recoveries = 0
    for outcome in actual:
        if outcome == "pass":
            recoveries += int(seen_failure)
            seen_failure = False
        if outcome == "fail":
            seen_failure = True
    times = {}
    for key in ("wall_ns", "cpu_ns") if observations is not None else ():
        times["observe_" + key] = sum(t[key] for t in observations)
        for step in ("route", "check", "memory"):
            times[step + "_" + key] = sum(r[step][key] for r in rows)
        times["total_" + key] = sum(
            times[s + "_" + key] for s in ("observe", "route", "memory", "check")
        )
    detections = sum(s["first"] is not None for s in spans)
    runs = sum(r["action"] == "run" for r in rows)
    metrics = dict(
        trace=trace,
        policy=name,
        events=len(rows),
        runs=runs,
        activation=ratio(runs, len(rows)),
        checks=checks,
        deferred=sum(r["action"] == "defer" for r in rows),
        eligible=count,
        excluded=len(spans) - count,
        detected=len(waits),
        missed=count - len(waits),
        recall=ratio(len(waits), count),
        delay_median=median(waits) if waits else None,
        by_one=ratio(sum(w <= 1 for w in waits), count),
        failing_events=labels.count("fail") if labels is not None else None,
        confirmed=len(hits),
        event_recall=ratio(len(hits), labels.count("fail")) if labels else None,
        precision=ratio(len(hits), known),
        new_detections=detections,
        repeat_failures=len(hits) - detections,
        recoveries=recoveries,
        unknown=actual.count("unknown"),
        unknown_reference=labels.count("unknown") if labels else None,
        **times,
    )
    if labels is None:
        for k in (
            "eligible",
            "excluded",
            "detected",
            "missed",
            "confirmed",
            "new_detections",
            "repeat_failures",
            "recoveries",
            "unknown",
        ):
            metrics[k] = None
    return metrics, spans


def summarize(metrics, spans):
    """Pooled descriptive counts; no independent-commit inference."""
    summary = []
    for name in dict.fromkeys(m["policy"] for m in metrics):
        group = [m for m in metrics if m["policy"] == name]
        waits = [
            e["delay"]
            for e in spans
            if e["policy"] == name and e["eligible"] and e["delay"] is not None
        ]

        def total(k, group=group):
            return sum(m[k] for m in group) if all(m[k] is not None for m in group) else None

        summary.append(
            dict(
                policy=name,
                events=total("events"),
                runs=total("runs"),
                checks=total("checks"),
                eligible=total("eligible"),
                detected=total("detected"),
                missed=total("missed"),
                excluded=total("excluded"),
                recall=ratio(total("detected"), total("eligible")),
                delay=median(waits) if waits else None,
                by_one=ratio(sum(w <= 1 for w in waits), total("eligible")),
                activation=ratio(total("runs"), total("events")),
                wall_ms=round(total("total_wall_ns") / 1e6, 3),
            )
        )
    base = next((s for s in summary if s["policy"] == "always"), {})
    for s in summary:
        s["relative_checks"] = ratio(s["checks"], base.get("checks"))
        s["relative_wall"] = ratio(s["wall_ms"], base.get("wall_ms"))
        s["frontier"] = (
            None
            if s["recall"] is None
            else not any(
                t["checks"] <= s["checks"]
                and t["recall"] >= s["recall"]
                and (t["checks"] < s["checks"] or t["recall"] > s["recall"])
                for t in summary
            )
        )
    return summary
