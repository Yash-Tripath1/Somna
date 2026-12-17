# What happened to the Rust pilot speedup?

On Somna's own Windows checkout, the earlier gap disappeared after changing how the Python reader requests bytes and hardening file checks. Keep Python as the default. The [Rust helper](../../tools/native/README.md) is opt-in.

## Measurements on 17 December 2026

The [measured tree](https://github.com/Yash-Tripath1/Somna/tree/6d04ee8c62a709e38babb41cfc2605ed198c5e0c) was clean. Windows x64, CPython 3.11.9, GNU rustc 1.85.1, release optimization. The watcher was stopped during timing. [Raw observations](probe.json) contain six alternating pairs following one warm-up per arm. The CLI runs had separate warm state directories. All comparisons matched the reference.

| Work | Python median | Rust helper median | Faster with Rust |
|---|---:|---:|---:|
| Collect and fingerprint 41 scanner inputs (467,440 bytes) | 49.416 ms | 55.143 ms | 0 of 6 |
| Launch check --worktree, scan 70 files and 64 links, plan 3 tasks | 548.509 ms | 548.445 ms | 2 of 6 |

A small difference between the two marginal CLI medians does not establish a speed advantage. These observations cover a single checkout and machine. The Python implementation checks identity before and after reading. Windows Rust additionally restricts sharing while each path is pinned. The cost of that protection, IPC and process startup is included.

## Follow-up on the read request

The previous task reader requested the 64 MiB safety cap plus one byte from each file, including tiny files. The updated implementation requests the observed file length plus one byte within the same cap. Neither reader should accept a growing file. A large read request does not imply that 64 MiB was read from disk.

After seeing the first comparison, we instrumented the same Python snapshot function and varied just the requested size. Both arms used the same wrapper, Git discovery, guards and hashing. The [six additional pairs](read-size.json) yielded 686.633 ms for the cap-based request and 53.477 ms for the size-based request. All file mappings agreed. This reproduces a large difference within Python. The old prototype used a different snapshot and weaker guards, so the contribution of each change to that original result remains uncertain.

## Use during development

The native watcher emitted 11 reports while the tool and guide were changing. Its reports contained no static findings. With the release helper, Somna executed its own scanner checks, lint and full suite. The scanner subset passed 29 tests, included in the 128 passing suite tests. Five separate Rust tests passed. Both native and Python repeat runs reused the three matching task passes. This tests compatibility. It cannot quantify developer time saved or exclude transient changes between reads. Linux was not tested here.

## Repeat

Use a clean checkout of the measured revision. Follow the [build steps](../../tools/native/README.md) and run the two commands below with the watcher stopped. Copy read_size.py from this directory outside the measured checkout first. It was added after measurement. Run from the measured checkout root.

```powershell
uv run python tools/native/probe.py (Resolve-Path dist/somna-reader.exe).Path
uv run python ../read_size.py
```

The next performance question is how much time the repeated Git discovery and separate scan and plan passes consume. Measure those costs before moving more of the CLI to Rust.
