# A local check before handing off work

Somna reads a committed snapshot or working files, reports what changed since its previous scan and saves parsed results outside the checked repository by default. No model, account or network is required for scanning. The portable edition includes check, watch, plan and run. The full CLI also supports [user-recorded evidence](local_evidence.md) and history replay.

Use Python 3.11+ and Git with a local SHA-1 repository. From a source checkout run `python tools/portable.py somna.pyz` once. From the folder containing the portable file, try the following with your own repository path.

```sh
python somna.pyz check --repo PATH --packet first-review.md
python somna.pyz check --repo PATH --json
python somna.pyz watch --repo PATH --interval 10
```

Run check again after committing. A second scan at the same revision compares that revision with itself. Request a packet on the first scan of a change to preserve the transition. Use a fresh packet filename. Watch runs in the foreground, checks the initial HEAD and rescans when the polled commit changes. Stop with Ctrl+C. It can skip intermediate commits and it never stages, commits or repairs files.

## Controls

- The optional [Rust reader](../tools/native/README.md) handles working files with an explicitly supplied executable. The default Python reader needs no Rust installation. A read failure aborts the scan. Watch reports the error and retries. A failing task plan is surfaced separately from static checks.

- Add --worktree to check or watch for on-disk edits, including staged files as currently saved, deletions and nonignored untracked files. This has its own cache. A staged version superseded by an unstaged edit is invisible. Use a repository with at least one commit. Do not combine with --rev.
- Worktree watch polls periodically, hashes selected files each time and prints changes. It retries transient scan errors. A poll can miss short-lived edits, and a filesystem scan is not atomic. Named [responsibilities](responsibilities.md) appear automatically when the repository has somna.toml. Watch never launches a test. Scanning a narrow scope still checks the project-wide plan.

- Omit --repo to scan the Git repository containing the current directory. Paths in the report and --scope are relative to the repository root. Use the same directory and scope to continue a session.
- Repeat --scope for a literal file or directory, for example `--scope src --scope docs --scope pyproject.toml`. Selecting nothing scans the whole committed tree. An explicitly selected path without supported files triggers a scope warning.
- Use --rev with a full commit ID for a historical check. Use a separate --state-dir for historical sessions to keep the everyday comparison point. State tracks the last scan per absolute directory and scope, including branch switches. Avoid concurrent writers to one session.
- Use --full to force fresh parsing, including recovery from checksum errors. The cache is trusted local data protected against accidental corruption. It lives in somna under LOCALAPPDATA or ~/.cache by default. JSON output includes the exact state path, file lists and evidence digest.
- Exit 0 means no findings in scope, 2 means review needed or a command usage error, and 1 means processing failed. Watch continues on review findings.

## Idle monitoring

For a slower idle poll, use `somna watch --worktree --interval 2 --max-interval 15`. After unchanged observations the delay doubles up to 15 seconds. Changes or errors restore the initial delay. Without the maximum, polling stays fixed. Idle detection can take a full delay plus scan time. A change reversed between polls can be missed.

A working-tree poll asks Git for the root and commit together, then lists paths once. The planner shares that inventory and eligible file hashes with the scanner for this poll only. Each new poll reads file contents again, even for unchanged sizes and timestamps. This reduces repeated reads within a poll. Concurrent edits can still produce a mixed observation. Explicit runs take fresh snapshots before and after execution.

## Script permissions on Windows

For working files on Windows, both readers record regular files as 100644. Python can infer execute bits from a filename such as make.bat even when the open file handle reports none. Somna ignores these Windows execute bits while checking identity, type, other mode bits, size and timestamps. On POSIX systems owner execute permission still distinguishes 100755 from 100644. Committed snapshots use Git modes.

## What each result covers

Python .py files are compiled in memory with the running Python version. TOML files are parsed as UTF-8. Neither check establishes runtime correctness. Different project Python versions can cause syntax alerts. No test discovery, virtual environment inspection, imports of project code or shell commands from the target.

Markdown .md files contribute simple inline relative links. A path can point outside the selected scope if present in the same commit. If it is absent, a unique matching MyST-style declaration such as `(labels/policy)=` in the scanned Markdown also counts. This heuristic can miss a real problem if a coincidental label matches. Limit scope carefully. The scanner does not render documentation, verify URL destinations, follow symlinks or validate section anchors. It skips images, reference-style links, fenced code and many complex Markdown forms. Templates, redirects and generated pages require manual review.

The scanner compares path, mode, blob identity, engine revision and Python version. It checks cached links against the current tree and selected labels every time. Missing link alerts track file and destination across line movements. A disappeared alert can reflect deletion or a scope change. Read the packet before drawing conclusions. Review sensitive filenames and internal destinations before sharing. No source bodies are included.

Regular files up to 1 MiB are parsed. Nonregular or oversized candidates produce review items. New payloads are limited to 64 MiB per scan and cached state to 32 MiB. Use narrower scopes on large projects. Each scan still reads the Git tree. Use trusted local repositories and cache directories.
