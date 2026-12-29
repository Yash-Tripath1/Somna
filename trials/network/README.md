# What if the server changes but the code does not?

For a regression check, run `python trials/network/replay.py --verify`. The
three opt-in modes must rerun and fail on the changed response. The default
case is an observation only, so improving the default will also pass.

Run `python trials/network/replay.py` from a Somna development environment with loopback HTTP permitted. Four temporary repositories use the same unittest and a temporary server bound to 127.0.0.1. Each initial response is `ok`. The next response is `changed` without any file edit. Compare normal selection with an unconditional run.

| Configuration | Second check on Windows | Forced reference |
| --- | --- | --- |
| Default, no tracing | **False pass**, reused | Failed |
| File tracing | Ran and failed | Failed |
| Network detection | Ran and failed | Failed |
| Declared live | Ran and failed | Failed |

In 0.16 the file-tracing case also reused a false pass. In a separate agent watch trial, the service went from healthy to broken and back with all checkout files unchanged. With a one-second poll interval, five-second refresh delay and two extra batches, the results were pass at 1.83s, fail at 7.70s and pass at 13.56s. There was no fourth request during seven more seconds of observation. A deterministic clock regression in `tests/test_network.py` also covers the cap and an unrelated failure.

This is a controlled regression example, not a miss-rate estimate. It measures a direct Python HTTP request and does not establish coverage of native networking, arbitrary subprocesses or changing remote branches. Use [explicit live checks](../../docs/responsibilities.md#checks-that-depend-on-live-services) when the dependency is known.
