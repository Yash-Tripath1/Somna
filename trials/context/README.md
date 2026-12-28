# Reusing a path after replacing a checkout

This is a regression case, not an estimate of how often users see false passes.
I ran the portable CLI on Windows with Git and Python 3.11. Each row started with a fresh state directory outside the checkout.

| Build | Change after a passing run | Next ordinary run | Forced run |
| --- | --- | --- | --- |
| 0.13.0 | New repository at the old path | Reused pass, exit 0 | Failed, exit 2 |
| 0.14.0 | New repository at the old path | Ran and failed, exit 2 | Failed, exit 2 |
| 0.14.0 | Declared environment variable changed | Ran and failed, exit 2 | Failed, exit 2 |

## Replay

1. In a temporary Git repository, configure a `unit` responsibility with runner `unittest` and targets `["tests"]`. In `tests/test_demo.py` have a unittest assert that `Path("local.txt").read_text() == "1"`. Write `1` without a newline to that file at the repository root. Deliberately leave it out of the inputs.
2. Run `somna run unit --json --state-dir ../state`. Move the repository aside. Initialize a different Git repository at its former path with identical configuration and test code. Write `2` to the new data file.
3. Repeat the command in the new repository, then append `--force`. Compare `ran` and `status`. For the automated regression run `python -m pytest tests/test_tasks.py -k replacement_checkout` from Somna.
4. For the environment case use one checkout throughout. Read `os.environ["SOMNA_CASE"]` in place of the file and declare `env_inputs = ["SOMNA_CASE"]` on the task. Change the value from `1` to `2` between runs.

The checkout check does **not** protect against changing undeclared data in place. In real use, include `local.txt` in `inputs`. See [limitations](../../docs/responsibilities.md#checkout-and-environment-changes).
