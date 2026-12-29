# What if the server changes but the code does not?

Run `python trials/network/replay.py` from a Somna development environment with loopback HTTP permitted. Four temporary repositories use the same unittest and a temporary server bound to 127.0.0.1. Each initial response is `ok`. The next response is `changed` without any file edit. Compare normal selection with an unconditional run.

| Configuration | Second check on Windows | Forced reference |
| --- | --- | --- |
| Default, no tracing | **False pass**, reused | Failed |
| File tracing | Ran and failed | Failed |
| Network detection | Ran and failed | Failed |
| Declared live | Ran and failed | Failed |

In 0.16 the file-tracing case also reused a false pass. This is a controlled regression example, not a miss-rate estimate. It measures a direct Python HTTP request and does not establish coverage of native networking, arbitrary subprocesses or changing remote branches. Use [explicit live checks](../../docs/responsibilities.md#checks-that-depend-on-live-services) when the dependency is known.
