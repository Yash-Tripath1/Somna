# Set up a Python project

Run `somna init --dry-run` from anywhere in a Git checkout. Check the proposed
targets and inputs, then use the same options without `--dry-run` to create
`somna.toml`. Only the Git root receives a file. No test, package installer,
project import or model request is part of discovery.

If Somna is in a different environment, build the portable CLI from Somna's
source directory. Choose a new output file outside the project being checked.
Use the target project's Python 3.11+ interpreter for all subsequent commands.

```sh
python tools/portable.py /path/to/somna.pyz
python /path/to/somna.pyz init --repo /path/to/project --dry-run
python /path/to/somna.pyz init --repo /path/to/project
python /path/to/somna.pyz plan --repo /path/to/project
```

An existing config is validated and left alone. With `--dry-run` you can compare
a fresh proposal against it. There is no overwrite flag. A directory, link,
invalid config or missing tracked config stops creation. Add `--json` to return
the path, status, check names and guidance. A preview or newly created result
also contains the proposed TOML.

## What gets picked up

- The default runner is pytest. Literal `testpaths` in pyproject.toml take
  precedence. Otherwise Somna looks for `test_*.py` or `*_test.py` at the
  root or under directories named test or tests. Use `--tests qa` to specify
  a directory. Globs in configured paths require a literal override.
- Use `somna init --runner unittest --tests tests` for standard-library
  discovery. The runner uses a single directory and the default `test*.py`
  pattern. Custom discovery commands and build scripts are never copied.
- A Ruff table in pyproject.toml, ruff.toml or .ruff.toml enables lint.
  Use `--ruff` to request default Ruff settings. Lint alone does not test
  application behavior. With no supported checks, Somna writes nothing.
- Inputs start broad. The proposal includes Git-visible top-level roots
  containing Python files and common configuration and dependency files.
  Review fixtures, vendored code and generated directories. A large or
  unsupported input can block planning. Add data files and non-secret
  environment variables that affect results. Inspect `somna plan --json`
  before narrowing any inputs.
- Generated test checks turn on Python file tracing and network detection.
  Native calls and external state can escape detection. Mark known service
  checks `network = "live"`. See [responsibilities](responsibilities.md).

## Check the result

Only in a trusted checkout, use `somna agent --apply` to run pending checks.
Run it again without editing anything. A reusable pass should remain current.
A detected socket or subprocess can require another run. Edit an input and use
`somna plan` to inspect the change. A plan exits 2 when work is outstanding.
For a deeper audit, `somna shadow` can execute checks twice.

## Discovery trial

On Windows we generated configurations and planned checks on local copies
of the Git trees below. All proposed tasks had status `new` in Somna's
development environment. We did not execute third-party tests or verify their
dependencies. A plan alone cannot establish test coverage.

| Source tree | Checks proposed |
| --- | --- |
| [build](https://github.com/pypa/build/tree/acd4701f6321b91023ed912f3719124413e0c376) | pytest and Ruff |
| [Black](https://github.com/psf/black/tree/6afc958c2591bde57e9ff1c10896e8e2ff5b0dd1) | pytest |
| [pipx](https://github.com/pypa/pipx/tree/0f97fb7f36a351e9bd755dc04046b2aacd15e4ff) | pytest and Ruff |
| [MkDocs](https://github.com/mkdocs/mkdocs/tree/2862536793b3c67d9d83c33e0dd6d50a791928f8) | Ruff only. Its custom unittest pattern `*tests.py` is outside the supported defaults. |

Run `somna init --dry-run --json` in a checkout of each revision to inspect
the proposal without creating files. Somna's own three-check configuration
is hand-tuned. A preview there suggests only pytest and Ruff.
