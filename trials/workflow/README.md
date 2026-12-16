# Local scanner trial

We asked whether cached checks produce the same findings as fresh parsing, whether they save elapsed time and whether alerts help identify a real change. This was a historical replay. No humans were timed.

## What the tool actually caught

A separate [Black conversion](https://github.com/psf/black/commit/3dea6e363562050ae032c80a648bd88fc49381bc) removed docs/the_black_code_style/index.rst. The unchanged README still linked to it on line 72. Somna reused the README parse and [raised an alert](investigation.md). It remained present just before the [maintainer's fix](https://github.com/psf/black/commit/4d0a4b15a935c5363563a0e0b570c4467943abb9). The fix changed the link to an external URL, clearing the local finding. We did not verify that URL.

The four snapshots cover the conversion's parent, conversion, fix's parent and fix. We selected this incident after searching for a known broken-link fix. We checked the literal Markdown destination and path presence separately with Git. This demonstrates a real use case. It cannot estimate how often Somna finds bugs.

## Consecutive windows

The [frozen plan](https://github.com/Yash-Tripath1/Somna/commit/9bc355cca48527423e5a4e3e6828fa12c58f78a4) fixes 30 first-parent snapshots per project, the package directory, docs, README.md and pyproject.toml. The first three projects were already familiar. MkDocs added a docs-heavy history. Each snapshot was checked twice, alternating first arm with separate per-project state. Full performs all parsing while keeping prior findings for comparison. Both include discovery and atomic state writes. Excludes interpreter startup, clone and trial logging. Timings are descriptive Windows measurements on Python 3.11.9.

### Final scanner after feedback

| Project | Parses, incremental / full | Median paired time saved | Faster scans | Disagreements |
|---|---:|---:|---:|---:|
| pipx | 97 / 2,010 | 204.0 ms | 30 / 30 | 0 |
| Black | 111 / 2,190 | 115.4 ms | 30 / 30 | 0 |
| build | 40 / 420 | 35.8 ms | 23 / 30 | 0 |
| MkDocs | 129 / 3,000 | 150.0 ms | 30 / 30 | 0 |

377 parses versus 7,620. The scanner still resolved 4,179 links per arm. Total scan time was 20.32 versus 35.52 seconds. The digest covers parsed entries and findings. We also compared per-event alerts, changes, removals, baseline and counts. Both arms share the same parsers. Agreement tests the cache, leaving parser correctness an independent question.

**No confirmed new issue emerged in the four windows.** pipx lacked the selected README.md throughout, so its persistent scope warning is a configuration problem. The other three windows had no remaining findings. No new link broke solely because a target disappeared in these windows.

### What changed after the first run

The [first scanner](https://github.com/Yash-Tripath1/Somna/tree/ef79b88e4d701fb99e2998a90e6b91e3e2c9e5b2) also matched full checks on all snapshots. It flagged 36 missing paths per Black snapshot. An independent Git object lookup confirmed all 1,080 paths were absent, but every target had a unique named declaration in the six distinct documentation trees. Two apparent new alerts were the same destination moving lines. The revised scanner recognizes unique MyST-style labels in scope and compares missing links by file and destination. We retested on the same windows, so the correction needs fresh usage to assess generalization.

The first run included a 147.34-second pipx full-scan outlier of unknown cause. We retained it in [original results](initial.json). The [revised results](revised.json) use a separate complete replay. No outlier was removed. No speed comparison between software revisions is justified.

## Run locally from a source checkout

The commands assume Git and uv. Use fresh output directories. No checkout or installation of the target packages is necessary.

```sh
uv sync --locked --python 3.11.9
git clone --no-checkout --single-branch --no-tags https://github.com/pypa/pipx.git results/study-pipx
git clone --no-checkout --single-branch --no-tags https://github.com/psf/black.git results/study-black
git clone --no-checkout --single-branch --no-tags https://github.com/pypa/build.git results/external-build
git clone --no-checkout --single-branch --no-tags https://github.com/mkdocs/mkdocs.git results/study-mkdocs
uv run python trials/workflow/run.py results/fresh results/study-pipx results/study-black results/external-build results/study-mkdocs
uv run python trials/workflow/black_incident.py results/incident results/study-black
```

The pinned objects must still be accessible. Each events.jsonl contains the event IDs, differences, evidence digest and unrounded elapsed nanoseconds. For the first runner use revision ef79b88 in a separate checkout. To try the portable tool, see [the guide](../../docs/scanner.md).
