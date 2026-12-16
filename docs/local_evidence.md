# Local verification receipts

Use a receipt when you already have a result for a committed snapshot and want to see whether its declared inputs or outputs change. A receipt records **your** verdict. Somna reads tree metadata, never runs a command from the receipt, and never contacts a model.

## Five-minute example

Start from a Somna Git checkout after `uv sync --locked`. This example checks a simple property by hand. Open pyproject.toml and confirm that the console script names somna.cli:main. Confirm that the committed src/somna/cli.py declares main. Use a pass only if you actually confirmed it. Keep the receipt outside the checkout.

```sh
uv run somna record --repo . --task "CLI wiring" --input pyproject.toml --input src/somna/cli.py --verdict pass --out ../wiring.json
uv run somna status --repo . ../wiring.json
uv run somna stale --repo . ../wiring.json
uv run somna explain --repo . ../wiring.json
uv run somna prepare --repo . ../wiring.json --out ../investigation.md
```

To see a change without editing the checkout, compare with the earlier Somna revision using `uv run somna explain --repo . --rev 18e5c808ccabccc21ad6a5527ca43f942eb7d1e6 ../wiring.json`. The direction of comparison is from the receipt to the requested commit. Use a new receipt after you perform the next check. Existing destinations are protected against overwrites.

## Interpretation

| Status | Meaning | Action |
|---|---|---|
| matching-pass | The declared objects and modes match a recorded pass | Check scope and environment before relying on it |
| matching-fail | The same paths match a previous failure | Investigate the failure |
| stale | At least one declared file changed or disappeared | Review changed inputs and outputs, then revalidate |
| unknown | An unsupported tree entry prevents comparison | Inspect manually |

Pass multiple receipt paths to status or stale. Both use one comparison commit for the list. Status prints every receipt. Stale lists all items requiring attention, including matching failures and unknowns. Exit 0 means all matched passes, 2 means attention is needed and 1 means a processing error. Argparse also uses 2 for malformed commands. Explain and prepare succeed when they can produce the packet, regardless of verdict.

## Trust boundary

- Supply HEAD or a full SHA-1 commit ID. Only committed files count. Staged, untracked and working tree changes are invisible. Confirm you tested the intended commit.
- Use repeatable `--input` and optional `--output` for regular committed files. Paths are literal repository-relative names with forward slashes. Up to 128 files, 256 characters each, restricted ASCII. No globs, directories, symlink traversal or submodule traversal. Tree reads are capped at 4 MiB. The baseline must remain accessible.
- Somna reconstructs the recorded file list from Git and checks a SHA-256 checksum. This catches accidental edits. Anyone who can change the receipt can recompute the checksum. Trust the author and repository separately.
- An unchanged file list cannot detect undeclared dependencies, newly added files outside the list, toolchain drift or nondeterminism. There is no time-based expiration or automatic approval. Supply all material inputs and review those limits manually.
- The Markdown packet includes task and file names, modes, object IDs and the recorded verdict. It excludes file contents. Inspect names and metadata before sharing. A human chooses whether to use a coding assistant. There is no daemon, network integration or autonomous execution.
