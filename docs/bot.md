# Somna dependency bot

## Monitor a command

```sh
somna bot -- python main.py
somna bot --local -- python -m pytest -q
```

Use a trusted, noninteractive command in your project root. The bot runs
the exact argument list once with ordinary user permissions. The child
can change files and access the network as usual. Somna never executes
suggested repairs, retries automatically or installs anything. Existing Git
hooks do not intercept commands. The wrapper runs only when explicitly used.

Output passes through pipes, so buffering, color and TTY behavior can change.
Somna retains the last 64 KiB of each stream in memory for investigation,
sends its messages to stderr and returns the child status. Signals on Unix
map to 128 plus the signal number. Child output is displayed as supplied.
Avoid secrets on the command line and in output.

On failure Somna checks the local .venv, finds a project traceback frame,
looks for source clues and compares the file with Git HEAD and its first
parent when available. That environment can differ from the interpreter in
your command. A frame from one failure can miss other failures in a test run.
Only the existing bounded missing-API probe can wake Qwen with `--local`.

Repeat the exact command after your change. The next successful run records
observed differences between the failure and the start of the retry. A different
failure supersedes the pending symptom. A future matching symptom recalls the
latest recovery as a clue. Passing does not prove causation. Inputs outside the
tracked files, large files, environment variables and test coverage can differ.

Retry state lives in `~/.somna/retries.sqlite3`. It includes hashes of the
working directory and command together, failure fingerprints, pending relative
file paths and hashes, recovery categories and timestamps. Raw command arguments,
source and captured output are not saved. Matching is local to this checkout.

Run `uv run python trials/interception/demo.py` in the Somna checkout. Add
`--local` for optional CPU inference. The driver changes a disposable example
module between runs. The same command fails twice, passes, regresses and passes
again. Every invocation starts a new bot process. Its temporary project has a
distinct history key. These are controlled examples.

## Dependency checks

For offline investigation of missing Python module attributes, see
[on-demand Qwen and its controlled demonstration](../trials/local_llm/README.md).
Run `somna bot --log failure.log --local` with a configured CPU runtime.

From the root of your Python project, run `somna bot` for a single check.
To enable automatic checks in this clone, run `somna bot --install`.
Use `--dev` on both commands for the dev group and requirements-dev.txt.
To remove the hooks, use `somna bot --remove` with the same installation and dev flag.

### Standalone version

With Python 3.11 or newer and the standalone file stored outside your project,
you can skip the tool installation. For example, in PowerShell run these
commands from the target repository. Substitute the path where you kept the file.

```powershell
python -I -S "$HOME\somna-bot.pyz"
python -I -S "$HOME\somna-bot.pyz" --install
python -I -S "$HOME\somna-bot.pyz" --log failure.log
python -I -S "$HOME\somna-bot.pyz" --remove
```

Use a Python interpreter outside the target checkout. Remove the hooks before
moving the file or interpreter. To build the file from Somna's source, run
`uv run python tools/build_bot.py`. The output is `dist/somna-bot.pyz`.
It includes the packaging library and licenses. No server is required.

### What runs

- The bot checks static pyproject.toml project dependencies, Python compatibility,
  simple requirements.txt entries and reachable installed dependencies, including
  requested extras and environment markers. It reads .venv metadata without
  importing the project's modules or running the project's interpreter.
- Missing packages, incompatible versions and incomplete checks are printed.
  A direct check exits 0 on success, 1 for dependency problems and 2 for
  incomplete checks alone. The local post-checkout, post-merge and post-commit
  hooks report findings and exit successfully. They do not run for every edit
  or every type of pull. Custom hooks paths and linked worktrees are unsupported.
- Use a conventional local CPython virtual environment on the same platform.
  The bot does not resolve lockfiles, verify package integrity, scan vulnerabilities,
  install fixes or validate imports. Nested requirements files, dynamic dependencies,
  direct URLs and custom layouts can require manual checks. A green result covers
  only the declarations inspected.
- For a Python failure, supply a relative log path under the project root, up to
  1 MiB. The log is treated as data. Missing imports trigger a bounded search for
  a same-name module in the environment or source. A previous hit can change
  search order. Only a hashed project/module key, timestamp and location category
  are saved in `~/.somna/imports.sqlite3`. These are live hints, separate from the
  timestamped `somna investigate` replay. A candidate file does not prove importability.
- With an existing trusted llama.cpp server, try
  `somna bot --log failure.log --model somna-local --port 8080`. Only ambiguous
  test failures invoke the model. It receives predefined signal labels and
  flags over loopback, never the log or project files. Its suggestion cannot
  change the dependency verdict. See [local setup](local-model.md).
