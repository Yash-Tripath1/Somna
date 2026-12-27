# Risk scheduling comparison

Use every first-parent commit through the existing local tips, including commits with no document edits. The earlier Black incident is known. Do not filter histories for failures.

| Project | Pinned tip |
|---|---|
| psf/black | 6afc958c2591bde57e9ff1c10896e8e2ff5b0dd1 |
| mkdocs/mkdocs | 2862536793b3c67d9d83c33e0dd6d50a791928f8 |
| pypa/pipx | 0f97fb7f36a351e9bd755dc04046b2aacd15e4ff |
| pypa/build | acd4701f6321b91023ed912f3719124413e0c376 |

Replay one check per regular Markdown file with at least one simple local link. Use Somna's link parser and require each destination to exist as a path or directory, allowing a unique matching label. Cache by document path and blob alone, deliberately omitting target state. New and edited documents and prior failures always require checks. Remove absent tasks. A separate exhaustive evaluation at each commit supplies the reference. Each simulated policy learns only from its own executions. No future observations or reference-only results enter the scheduler.

Primary budget is one optional check per commit. Repeat with three. All costs are one unit to isolate ranking. Compare 0.12 oldest-pass-first with recent failures per estimated cost, ties resolved by the older policy. Use the last 16 completed checks and divide failures by sample count plus four before dividing by estimated seconds. Always start empty. No parameter tuning on the replay.

Primary outcome is the number of document/commit pairs where a reused pass hides a current failure. Report each project separately with total audits and how often the selections differ. Also count immediate catches on transitions from passing to failing with unchanged document content. Include zero-event histories. Validate reconstructed inventories against Git. This is a simulation of incomplete verification tasks, not timing or a claim about confirmed website bugs. Somna's built-in scanner already rechecks links every scan.
