# Shadow verification pilot

Freeze two comparisons before running the new command. Use Python on Windows with the existing Somna task cache and native reader enabled for native integration tests. Leave a separate Somna watcher running during development.

1. On Somna itself, compare a normal all-task run with a forced all-task run after implementing the feature and tests. Repeat after adding the pilot harness under trials. Keep all failures and signed time differences. Avoid changing measured inputs during each pair. Report the separate suite's pytest runtime too. Scanner tests overlap the suite.
2. In disposable Git directories use a real unittest checking a small module. Compare two configurations, one declaring the module and one intentionally omitting it. In each, run baseline, unrelated edit, source regression, repair, failing test edit, test repair. Run the same sequence in both. This is a diagnostic control, not an estimate of how often real dependencies are missed.

Always run selective first, then force each task regardless of cached success. Normal dependency gates and file safety checks remain in effect. Treat an unexecuted reference, unstable snapshot, timeout or unconfirmed result as incomplete. A reused pass contradicted by a failed reference is a potential missed failure. A task actually executed with differing outcomes is a disagreement. Compare task outcomes, not individual test identities.

Measure elapsed wall time in each arm including discovery, planning, execution and evidence writes. Exclude interpreter startup, background watch costs, fixture edits and audit reporting. Report forced minus selective time as a counterfactual saving. Shadow itself pays both costs. Forced results refresh future evidence. Order effects, overlapping tests, shared working files and unobserved environment changes limit interpretation.
