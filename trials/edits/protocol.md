# Working tree replay protocol

Use the two largest histories by tip path count among the four existing workflow trial clones. Both projects are familiar. Choose consecutive first-parent snapshots ending at each local tip, without screening the changes or dropping quiet steps.

| Project | End commit | Paths at tip | Package | Test target |
|---|---|---:|---|---|
| [Black](https://github.com/psf/black) | 6afc958c2591bde57e9ff1c10896e8e2ff5b0dd1 | 598 | src/black | tests |
| [MkDocs](https://github.com/mkdocs/mkdocs) | 2862536793b3c67d9d83c33e0dd6d50a791928f8 | 280 | mkdocs | mkdocs/tests |

Start with one baseline and replay 12 changes per project in disposable checkouts. Inspect all visible working files after each checkout. Add a constant local somna.toml declaring three tasks. Package covers the package and pyproject.toml. Suite covers the test target and depends on package. Docs covers docs and README.md. MkDocs includes tests under the package, so direct inputs can overlap.

Compare observed changes to task fingerprints with the union of declared paths and transitive prerequisites intersected with Git's changed paths between adjacent trees. Count disagreements and report every step. No test execution or fabricated passes. A stable key is only a reuse opportunity if the previous task passed. This checks propagation under an explicit configuration. It cannot prove the configuration complete.

Rotate three arms across snapshots using separate state directories. Compare incremental Python and incremental Rust collection with a full Python parse. Require the same evidence, findings, changes, task fingerprints and statuses. Report cold observations separately. Measure in-process inspection including planning and state writes, excluding checkout, serialization and startup. Record JSON size separately. Report medians, pair wins and total parses. Timing is descriptive for this machine.

A commit-sized edit is a proxy for a developer save. This excludes intermediate broken states, editor timing, human response and time saved by skipping actual project tests. Preserve failures and unusual results.
