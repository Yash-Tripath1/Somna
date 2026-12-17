# Native working file collection

Somna 0.7.0 has an optional Rust helper. Python still selects Git-visible names, computes SHA-256, checks links, compares evidence and launches runners. The helper receives a bounded list of relative names through stdin and sends file data through a local pipe. It has no package dependencies. Nothing is installed globally.

## Try it in a trusted checkout

The tested combination is Windows x64, Rust 1.85.1 with the GNU toolchain, Git and Python 3.11.9. A Linux x86-64 implementation requires /proc/self/fd and needs separate validation. Other systems can use the default Python reader. From the root of Somna run in PowerShell

```powershell
uv sync --locked
python tools/native/build.py
$reader = (Resolve-Path dist/somna-reader.exe).Path
uv run somna check --worktree --reader $reader
uv run somna plan --reader $reader
uv run somna watch --worktree --reader $reader
```

Stop watch with Ctrl+C. To test the native code and exercise Somna's own responsibilities, run

```powershell
$env:SOMNA_TEST_READER = $reader
uv run somna run --all --force --reader $reader
uv run python tools/native/probe.py $reader
```

The build script compiles and runs standalone Rust tests before replacing the binary in dist. On Linux use dist/somna-reader. The portable Python file also accepts --reader. The helper must be supplied separately. The test environment variable is for integration tests only. The CLI never selects a binary from project configuration, an environment variable or PATH. A reader is executable code. Use only an absolute path to your trusted build. Only run project tests on projects you trust.

## File and evidence rules

- Git determines the tracked and nonignored untracked names. A missing path before inspection is absent. Unsupported file types, links and oversize selected files are flagged. A metadata-only path can count for link existence without fetching a body.
- Windows opens each component without traversing reparse points and keeps read handles with read-only sharing through the individual read. File identity includes the volume and 128-bit [file identifier](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_id_info). The Linux implementation uses pinned directory descriptors, no-follow opens and device, inode and change time.
- The reader compares initial, opened and post-read metadata, including size, modification time and executable mode. A final lookup repeats resolution from the root. Both Python and Rust reject a detected replacement. These checks reduce accidental races. No per-file reader makes a whole checkout atomic or safe against malicious concurrent modification.
- Protocol SOMNA1 echoes each operation and path in order. UTF-8 request bytes are capped at 8 MiB. Payloads are capped at 64 MiB per batch and 1 MiB per parser file. A partial result, wrong frame or helper failure cannot be accepted as a snapshot. The helper runs with a 30-second timeout. A failure requires a successful retry, or a new invocation without --reader. Committed reads continue to use Git.
- A matching input fingerprint can be reused across readers. A task whose inputs changed during execution cannot establish a pass. Changes outside declared inputs, ignored files and changes that revert between reads can still escape detection.

## Measuring the effect

The probe runs one warm-up per arm followed by six alternating pairs on a quiet checkout. First it compares the complete scanner responsibility input map, including names, modes, lengths and SHA-256. Then it starts a new Python CLI for each check with separate warm state directories. It compares evidence digests, findings, counts, commit and all task fingerprints. A mismatch stops the comparison. Do not edit inputs or run another timing trial concurrently. Check output times include interpreter startup, Git, native process startup where applicable, cache lookup, parsing work, planning and JSON handling. The probe does not time project tests or measure human effort.

The [initial prototype](https://github.com/Yash-Tripath1/Somna/tree/3efe5ef4f97c10a4e35fc91962f3dc1a9ae249c1/tools/native) used a different protocol, weaker checks and a smaller input set. Its numbers are historical and its binary is incompatible.
