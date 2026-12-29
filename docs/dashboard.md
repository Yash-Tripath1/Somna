# Somna terminal dashboard

Monitor a local Git checkout with at least one commit. The Rust interface runs alongside the existing Python scanner. Start in a trusted Somna source tree with Git, Python 3.11+ and rustc (tested with 1.85.1). Building uses the standard library and runs Rust tests before replacing the binary.

```powershell
python tools/native/build.py --dashboard
python tools/portable.py dist/somna.pyz
$ui = (Resolve-Path dist/somna-ui.exe).Path
python dist/somna.pyz dashboard --ui $ui --repo PATH
```

On Linux use `--ui "$PWD/dist/somna-ui"` instead. The installed `somna dashboard` command accepts the same options. Use an absolute path to a trusted binary. The UI is distributed separately from the Python wheel. For the Windows bundle, extract it outside the repository, open a terminal in your checkout and run `C:\path\to\dashboard.cmd`. The launcher also accepts `--repo PATH`.

## What just happened?

Say you edit a comment in `tests/test_workspace.py` in Somna. The dashboard can change before a single test runs.

1. **Scanner and lint become stale.** Both checks cover the edited file. Their last results apply to its previous contents. Even a comment changes the file.
2. **Suite becomes blocked.** Somna's configuration requires the scanner to pass before the full test suite can run.
3. **Choose what to do.** Inspect the changed paths. In a trusted checkout with runs enabled, press **a** and confirm with **y** to run pending checks. Press **3** to see the results. A failed check means the runner reported a problem.
4. **If you undo the edit instead**, Somna can reuse the old passes when all tracked inputs match again and the old evidence is still available.

The same file can affect several checks. Somna compares the inputs each check tracks. It cannot tell whether a change to the code matters just by reading its filename.

## Using the dashboard

When checks need work, the top [agent recommendation](agent.md) appears in that check's details. The dashboard's **a** key still uses the original dependency order. Use the agent command to run in weighted order.

The default view polls working files every three seconds and updates local scanner evidence. It never starts project checks automatically. Use `--interval 10` for slower polling, `--state-dir PATH` for separate local evidence or `--reader ABSOLUTE_PATH` for the optional Rust file reader. Use a UTF-8 terminal with at least 47 columns and 14 rows. Set `NO_COLOR=1` for a plain theme.

| Key | Action |
| --- | --- |
| ? | Open or close the quick guide. Run keys are inactive while the guide is open |
| Tab or 1, 2, 3 | Switch between checks, scanner findings and the session run log |
| Up / Down or k / j | Select a row and inspect the details below |
| n | Jump to the next check without a current pass |
| [ or ] | Scroll details, including changed paths and runner output |
| g | Request a fresh scan |
| r | Recheck the selected task, running prerequisites as needed |
| a | Run outstanding checks in dependency order and reuse matching passes |
| y | Confirm the proposed run. Any other key cancels |
| q | Leave the dashboard. Already confirmed work finishes before exit |

Add **`--allow-run` only for trusted projects**. Tests can run arbitrary code. Review the command, the [responsibilities](responsibilities.md) and the checkout before confirming. The UI pauses polling for confirmation and the worker compares the plan again before starting. Code can still change during a run. One worker handles scans and runs serially. The check table reflects the last completed scan until the run finishes. Results arrive in the run log as each task completes.

A project without `somna.toml` still has scanner findings. A missing or invalid plan cannot start checks. Findings cover Python compilation, TOML parsing and simple local Markdown links. A current pass is conditional on tracked inputs. The reusable time is the sum of available estimates for current passes. It can omit tasks without timing samples and include overlapping checks. It does not measure elapsed time saved.

The dashboard shows up to 200 findings, 20 changed paths per task and 32 session results. The output view uses the last 40 lines of the runner's 4 KiB tail. Individual fields are shortened after 1,024 characters. Control and non-ASCII characters from projects are escaped. Treat output as potentially sensitive.

For a plain snapshot, use `--once`. It opens Findings first when scanner issues exist. Exit code 2 indicates scanner issues or a scan or plan error. A stale or failed task alone does not change that exit status. Use `somna check --worktree --json` and `somna plan --json` for complete reports.

## Failure hints

The run log shows an inspection hint above failed runner output. A model is optional and only enabled by an explicit command-line alias. See [local failure triage](local-model.md). A live network pass can appear as passed in the log and stale in Checks. The log records what happened. Checks describes what the next batch requires.

## Local development

Set `SOMNA_TEST_UI` to the absolute path of your built dashboard and run `python -m pytest tests/test_dashboard.py` to include the native integration tests. The Rust tests run with the build command above. The live keyboard path has been exercised on Windows. Unix terminal support needs separate validation.
