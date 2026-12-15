# Batch 03 · When is past evidence still valid?

Prospective internal protocol, 2026-12-15. No public preregistration. Prior evidence includes the synthetic Batch 01 and 02 outcomes. See [selection record](../experiments/batch_03/selection.md) and [ordered manifest](../experiments/batch_03/source.json). First candidate pypa/build qualified on its first inspection. MIT license, non-shallow clone, recent maintenance, supported current declaration and parseable target module. No backups examined. Only tip feasibility and commit identifiers inspected before freeze. No reserved seeds.

## Fixed observation

Use every commit in the manifest, oldest first. No replacements. The target is pyproject-build in pyproject.toml under project.scripts. Resolve the exact dotted module reference under src as either a .py file or package __init__.py. Check for a direct top-level def or async def with the declared name in that unique file. Decorators do not matter. This is a static declaration test. No import, installation, runtime validation or parent-package inference.

Missing manifest, project, scripts table or selected script is not applicable unless scripts are declared dynamic. Dynamic, ambiguous, malformed or unsupported data, unsupported file types and over-limit inputs are unknown. Accept simple ASCII dotted identifiers and one attribute, no extras or whitespace normalization. Missing module or missing top-level declaration fails. No callable or outcome test in the key. Source bytes go directly to CPython ast.parse and the manifest to tomllib. Freeze CPython 3.11.9 for the recorded run. Different patch versions require separate identities. Regular blobs up to 512 KiB and Git trees up to 4 MiB. No shallow repositories or downloaded code execution.

## Contrasts

Always checks without a key. Compare last paid state, pass LRU 16 and unbounded pass set on the exact same input history. Use Batch 02 quota, refresh and conservative retry semantics with unlimited budget. One private session per arm and round. A missing or unsupported observation requests work. After failure only an unchanged last key skips. Unknown and not applicable never authorize reuse. Each memory arm writes one atomic JSON checkpoint per event without fsync. Always is stateless.

* K0 hashes complete relevant bytes of pyproject.toml and the resolved Python source. Bind byte sequences to paths, modes, resolution alternatives and task identity.
* K1 projects the successfully parsed TOML to the selected static declaration and keeps the Python input exact. Changes elsewhere in the manifest cannot change the predicate once the declaration is supported.
* K1-AST additionally drops Python formatting, comments and source positions via a position-free AST dump. Retain syntax, statement order, names and literal values. Identical trees have identical direct declaration names. Time parsing even on a skip. Reuse an event's parsed object for checking if available. Never compare the required name during key generation.
* Only on the separate hand-labeled challenge, try a lossy declaration-only key that ignores the module contents. Expect a hidden failure. Keep this diagnostic inaccessible to ordinary replay.

Compute independent exhaustive outcomes from original objects. For each key report known pass/fail conflicts even without a reuse. For skips compare the supporting paid outcome with the current reference and distinguish false passes, stale failures, retained failures and unassessable cases. Log source ordinal, commit, result, version, target and age. Attribution reconstructed outside the timed loop does not enlarge checkpoints. Any conflict or invalid reuse disqualifies that representation. Preserve the witness. Verify observed responses, parent order, quota, source attribution, keys, summary and checkpoint contents by replay from Git.

Report adjacent equality, nonadjacent returns, actual history hits, checks versus always and last, and K1 versus K0 at fixed policy. A failure episode is a maximal fail run bounded by passes. Window edges and unknown or inapplicable neighbors censor it. Only a paid confirmation counts. Show misses, conditional first delay in commits and recall by +1. Undefined rates are NA. Retain all selected events. Hand-check ordinals 1, 75 and 150. Secondary capacity analysis only when there are reusable historical passes.

## Costs and decision

Two independent runs, each with three deterministically shuffled rounds of ten arms. Measure end-to-end wall and Python process CPU including fresh pinned discovery, Git object reads, parsing, key generation, routing, verification, memory and checkpoint writes. No cross-event decoded cache or cross-arm decisions. Git subprocess CPU excluded. No cache flushing. Separate acquisition, fixture construction, reference, validation and reporting from operational totals. Retain per-round values and medians with ranges. No paid inference or artificial delays.

For each paired round compare A to B using total measured times and the additional cost x per invocation. Crossing is (T_B − T_A)/(N_A − N_B). A positive denominator favors B above that value. A negative threshold with positive denominator favors B at every nonnegative x. Equal counts cannot change the time difference. Reverse the inequality for a negative denominator.

Expect a narrow declaration to remain unchanged often. History needs actual nonadjacent reusable returns and lower measured cost to justify recommending it here. A representation can save checks yet lose on time. No episode implies no real recall evidence. No significance claims. One feasibility case cannot establish generality. Never move the window or tune against outcomes.

## Amendments

None at freeze.
