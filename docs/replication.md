# Replication guide

Use the checkout root of this candidate and fresh result directories. Code at [a074604](https://github.com/Yash-Tripath1/Somna/tree/a0746045391363672f760e983ab41f59fc27b0a9) implements the [frozen design](comparison_protocol.md). The subsequent documentation commit adds compact measurements. The replication ZIP also contains original logs in results/compare-pipx and results/compare-black. Clones and environments are excluded.

## Rebuild

```sh
uv sync --locked --python 3.11.9
uv run pytest -q -W error
uv run ruff check src tests experiments/comparison
uv run ruff format --check src tests experiments/comparison
git clone --no-checkout --single-branch --no-tags https://github.com/pypa/pipx.git results/study-pipx
git clone --no-checkout --single-branch --no-tags https://github.com/psf/black.git results/study-black
uv run somna compare pipx --repo results/study-pipx --out results/fresh-pipx
uv run somna compare black --repo results/study-black --out results/fresh-black
uv run somna validate results/fresh-pipx --repo results/study-pipx
uv run somna validate results/fresh-black --repo results/study-black
uv run python experiments/comparison/crosscheck.py pipx results/study-pipx
uv run python experiments/comparison/crosscheck.py black results/study-black
```

The full SHA-1 repositories must contain the [pinned commits](../experiments/comparison/plan.json). Git must support cat-file --batch-command. The program checks the first-parent chain including the excluded parent. A later default branch tip does not change the window. If a rewrite makes those objects unavailable, obtain an archive containing the specified IDs. Never substitute another window for a reproduction. The target projects need no installation. Once the environment and objects exist, use `uv run --offline --locked` for offline execution.

For original logs in the ZIP, substitute results/compare-pipx and results/compare-black as the two validate directory arguments. Do not use them as fresh destinations.

## Expected logical SHA-256

| Case | SHA-256 |
|---|---|
| pipx | `ad1edbd7084a3414fd55c46c0daa9da1f864dee17c769af1d3585187312af3a7` |
| Black | `f047a6779b2f0a557daaceee36a69e2b5577f599995a5a0ad50ee5730bfc9260` |
| Batch 01 | `76bc992bae2c7b6d1a00dab45875f092e05961449f41105862ecc68a40719e52` |
| Batch 02 | `a55dbd276ac6af33b70cce3e7f927b3145a4d5be24f6c44dfe5eaed6e36ccae1` |
| Batch 03 build | `e98a53066fdb13d9a29472836c96fad95dc6e21b17fd6a8971e59eb9bbd12849` |
| Batch 03 challenge | `fb76cf4c2622e8de88e36dd53c2de6f3123b062d80c70efb7d47e972f8c03308` |

See the [README](../README.md) for the earlier study commands. Archived artifacts require their corresponding source revisions. Use [18e5c80](https://github.com/Yash-Tripath1/Somna/tree/18e5c808ccabccc21ad6a5527ca43f942eb7d1e6) for original 0.3.0 artifacts.

## Inspect the data

- comparison.json contains an eager reference, deterministic events by arm, seed-derived orders, wall nanoseconds and environment. Each event records a commit, decision key, reason, source ordinal, outcome and number of blob reads. Source ordinals are one-based. A null outcome denotes reuse. Every round must agree with the first event log before export.
- summary.json includes denominators, checks, skips, historical hits, elapsed medians and paired differences. The three values in delta_ms are minimum, median and maximum. Zero eligible onsets means recall is undefined. A mismatch aborts auditing instead of issuing a passing summary.
- Validation reads the pinned objects again, reconstructs events, checks byte-key partitions and source attribution, and recomputes summary statistics. The logical digest covers the full plan, project identifier, reference and events. Python patch version enters the keys. The study code fingerprint is checked separately.
- The compact [pipx](../experiments/comparison/pipx.json) and [Black](../experiments/comparison/black.json) files include original logs' physical SHA-256 values. Timing cannot be authenticated by re-execution. Check file hashes against these records when inspecting archived measurements. Fresh wall times and physical hashes will vary.
- The independent text cross-check is specific to these pinned observations. It reports 100 matches, three manifests and one module for pipx and 100 matches, four manifests and 15 modules for Black. It supplies no runtime labels.
