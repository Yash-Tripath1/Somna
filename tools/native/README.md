# Rust file reader pilot

This experiment is isolated from the shipping CLI. Python discovers the scanner responsibility's files through Git and hashes each file with SHA-256. A short-lived Rust helper reads the files and returns binary frames in input order. The comparator uses Somna's existing workspace.snapshot. Neither arm runs tests.

From a trusted, stationary Somna checkout with Rust and the Python project environment available, run from the repository root on Windows

```sh
rustc --edition=2021 -O -D warnings tools/native/read.rs -o results/read.exe
uv run python tools/native/probe.py results/read.exe
```

Create results first if absent. The helper needs no Cargo dependencies. One warm-up per arm establishes a reference. Each run then alternates arm order over six pairs. Timings include Git discovery, file I/O, Python hashing and the hybrid process and pipe overhead. The probe stops on any mismatch with the initial path, mode, length and digest mapping.

## First local measurements

Windows, GNU Rust 1.85.1, Python 3.11.9, Somna f5ae554. Both runs covered 33 identical files totaling 432,262 bytes. The new pilot files are outside the scanner responsibility's inputs.

| Run | Python median ms | Hybrid median ms | Faster pairs | Mismatches |
|---|---:|---:|---:|---:|
| A | 577.76 | 57.97 | 6/6 | 0 |
| B | 469.37 | 53.58 | 6/6 | 0 |

These measurements cover input collection alone. Python performs extra file identity checks. The helper checks length and modification time but lacks equivalent protection against concurrent replacement. It rejects links, nonregular files, missing paths and non-UTF-8 names. Use only on a quiet trusted checkout. The pipe carries file contents in memory and has a 64 MiB aggregate payload limit. Do not use this pilot to authorize skipping tests.

Before integration, match file identity safeguards, test edits during reads and compare against an optimized Python reader on more than one machine.
