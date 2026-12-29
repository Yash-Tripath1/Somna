"""Factorial sensitivity check for the model's choice of an investigation clue.

No runner output, model prose, project files or credentials are used. This probe
intentionally bypasses the normal recommendation budget to run all 32 cells.
"""

import argparse
import http.client
import itertools
import json
import random
from pathlib import Path
from time import monotonic

from somna.models import local

# First four pairs were used in client development. Last four are additional probes.
CASES = [
    ("http", "json_decode"),
    ("fixture", "key_error"),
    ("type_error", "empty_or_null"),
    ("numeric_difference", "value_error"),
    ("index_error", "length_mismatch"),
    ("mock", "unexpected_exception"),
    ("attribute_error", "empty_or_null"),
    ("fixture", "ordering"),
]


def query(model, port, index, reverse_prompt, reverse_schema):
    labels = CASES[index]
    facts = local.Evidence("pytest", labels, "http" in labels, True)
    request = local.payload(model, facts, reverse=reverse_prompt)
    if reverse_schema:
        request["response_format"]["json_schema"]["schema"]["properties"]["focus"]["enum"].reverse()
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=local.TIMEOUT)
    start = monotonic()
    try:
        connection.request(
            "POST",
            "/v1/chat/completions",
            json.dumps(request).encode(),
            {"Content-Type": "application/json"},
        )
        with connection.getresponse() as response:
            if response.status != 200:
                raise RuntimeError(f"HTTP {response.status}")
            result = local.decode(response.read(local.MAX_REPLY + 1), labels)
            return dict(
                case=index,
                reverse_prompt=reverse_prompt,
                reverse_schema=reverse_schema,
                seconds=round(monotonic() - start, 3),
                **result,
            )
    finally:
        connection.close()


def summarize(rows):
    cells = {(r["case"], r["reverse_prompt"], r["reverse_schema"]): r["focus"] for r in rows}
    if len(rows) != len(CASES) * 4 or len(cells) != len(rows):
        raise ValueError("need exactly one complete factorial run")
    flips = {"prompt": 0, "schema": 0}
    stable = 0
    for case in range(len(CASES)):
        for other in (False, True):
            flips["prompt"] += cells[case, False, other] != cells[case, True, other]
            flips["schema"] += cells[case, other, False] != cells[case, other, True]
        stable += (
            len({cells[case, p, s] for p, s in itertools.product((False, True), repeat=2)}) == 1
        )
    return dict(
        stable_cases=stable,
        case_count=len(CASES),
        flips=flips,
        comparisons_per_factor=2 * len(CASES),
        request_seconds=round(sum(r["seconds"] for r in rows), 3),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--model")
    mode.add_argument("--verify", action="store_true")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    if args.verify:
        lines = (
            Path(__file__).with_name("observations.jsonl").read_text(encoding="utf8").splitlines()
        )
        *rows, reference = map(json.loads, lines)
        if summarize(rows) != reference:
            raise ValueError("summary mismatch")
        first_count = sum(
            r["focus"] == sorted(CASES[r["case"]], reverse=r["reverse_prompt"])[0] for r in rows
        )
        print(json.dumps(dict(reference, first_label_count=first_count), sort_keys=True))
        return
    local.validate(args.model, args.port)
    order = list(itertools.product(range(len(CASES)), (False, True), (False, True)))
    random.Random(17).shuffle(order)
    rows = []
    for case, prompt, schema in order:
        row = query(args.model, args.port, case, prompt, schema)
        rows.append(row)
        print(json.dumps(row, sort_keys=True), flush=True)
    print(json.dumps(summarize(rows), sort_keys=True))


if __name__ == "__main__":
    main()
