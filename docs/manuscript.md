# When does historical evidence earn its keep?

*Working manuscript · Somna 0.4.0 candidate · December 2026*

## Abstract

We study selective verification as a sequence of decisions to pay for a deterministic check or reuse a previous result. We derive a sufficient state and a worst-case information lower bound for one historical reuse rule. On controlled histories, changing serialization alone changed the number of checks saved by pass history from zero to 131 across four seeds. In three external Python histories, history saved no checks beyond the most recent result at the same representation. On two prospectively pinned windows, exact Git invalidation reduced 200 checks to 20 and a task-specific representation reduced 20 to 16. The latter change failed to produce a consistent time improvement. One project imported its entry function, violating the checker's direct-definition assumption throughout. Neither window contained an observable transition from pass to failure. The results support measuring recurrence and input discovery costs before allocating memory. They leave the effect on runtime failures and autonomous agents open.

## Question

A persistent software agent can retain a responsibility without revisiting every previous investigation. Which part of the apparent benefit of remembering past work comes from tracking the right inputs, and which part requires a longer history?

We separate three interventions. The first reuses the most recent paid answer on equal inputs. The second changes what equality means for one deterministic predicate. The third makes older passing inputs available. A reduction in checker calls does not by itself establish an economic benefit. Monitoring can exceed the price of the work avoided.

## Evidence before the final comparison

[Batch 01](protocol.md) established an instrument for comparing decisions, paid checks and exhaustive labels. On 180 synthetic Git snapshots, investigation checked 92 and detected all 21 eligible contract failures at onset. Two episodes were censored. Its first charged run took 19.89 seconds versus 19.46 for exhaustive checking. Much of the cost was common Git observation.

[Batch 02](batch_02_findings.md) held synthetic changes and labels fixed while varying byte recurrence. Four fresh seeds each supplied 80 events per encoding. The last-state rule made 230 calls per encoding. The historical set made 230, 171 and 99 under unique, mixed and canonical formatting. Treat the three presentations as paired views of the same changes. Across all 1,140 pilot snapshots, the historical set and the richer investigation ledger made identical decisions. A [constructive reduction](policy_reduction.md) explains why. The synthetic checker traverses a declared dependency contract. The later external checker asks a different, narrower question.

[Batch 03](batch_03_findings.md) examined 150 first-parent snapshots of pypa/build. Replacing full manifest bytes with the relevant declaration reduced checks from 47 to 25. Pass history saved zero further checks. Every snapshot passed. A controlled lossy key missed two of three eligible episodes. The real trace alone could never reveal that defect.

## Decision state and its limits

Let a paid check be an invocation, including one returning unknown. Assume a single fixed target and checker, complete pass keys, a deterministic outcome for each supported key, identical external observations and no budget limit. Reuse on an exact match to the last known paid result. Permit reuse of older passes only if the last paid result passed. Retry on incomplete observations or after an unknown. A skip does not replace the last paid evidence.

**Sufficient action state.** Keep the set P of all paid passing keys and one of three modes. In retry mode run. In pass mode skip precisely on membership in P. In fail(k) mode skip precisely at k. In every mode run on incomplete input. Initialize in retry, switch to retry on unknown, to fail(k) on failure and to pass after inserting a passing key. Induction on the prefix proves agreement with the rule. In particular, the last passing key is already a member of P. This projection discards distinctions between reasons for skipping. Attribution, quotas and evidence auditing require additional state.

**Worst-case lower bound.** Fix m distinct passing keys and two other passing anchors a and b. Assume all the following prefixes and queries are possible. Begin at a. At slot i present key i if i belongs to a chosen subset S and a otherwise. End at b. All prefixes have equal length, the same final paid key at the same ordinal and the same current outcome. A single next query for key j elicits skip exactly when j belongs to S. Any two different subsets are distinguishable by a query in their symmetric difference. Consequently an exact deterministic online implementation needs at least 2^m distinguishable states, or m bits of available historical information in the worst case. This includes any external lookup or retrievable transcript that can distinguish prefixes. The bound concerns information, independent of storage location. It assumes no extra history oracle and makes no claim about bytes per key, approximate reuse or the frequency of such histories in practice. A [finite witness](../tests/test_comparison.py) exercises all 64 subsets for m = 6.

**When can history first help?** Until the first action difference, last and history have identical last paid evidence. A difference requires a previously paid passing key distinct from the last paid key and a current pass mode. Nonadjacent recurrence is therefore necessary, and recurrence alone does not suffice. A return following failure requires a paid confirmation. Later call differences can propagate through different last states, so historical hits and net checks saved are distinct quantities.

## Final comparison

The earlier baseline read inputs eagerly. Its operational cost includes work that Git identities could avoid. We [froze the design and ordered IDs](https://github.com/Yash-Tripath1/Somna/commit/9b072c4a4ad6b4ca178cee13d0c0060038ea5ac5) before historical scoring. We chose two familiar Python CLIs by expected compatibility, checked tip declarations and retained 100 first-parent snapshots each. The [protocol](comparison_protocol.md) fixes target, cost boundaries and stopping rule. Every check asks whether a binding in pyproject.toml points to a source module containing a direct top-level function or async function of that name. No target was installed, imported or executed.

Exhaustive reads both inputs and invokes the checker on every event. Git last caches the latest parsed manifest resolution, walks the two possible source paths and keys on the manifest and source object identities, including modes and absence. Projected last replaces manifest identity with the selected binding. History adds paid passing keys and their source ordinals. The selective arms share the same discovery path and fetch source bytes on activation. The key argument assumes intact Git objects, stable parser semantics and collision resistance. For this predicate, once a binding is supported, other manifest fields do not enter the answer. Unsupported observations cannot justify reuse.

We independently recomputed the two equivalence partitions with eager byte hashes, derived expected decisions from paid ordinals and compared every skip with exhaustive execution. This checks the implementation against the predicate. It shares the parser and predicate with the measured implementation. A separate [post hoc cross-check](../experiments/comparison/crosscheck.py) used Git revision paths and fixed text patterns to investigate constant outcomes.

### Results

Each row covers 100 snapshots. Times are milliseconds per complete history. The paired delta is arm minus preceding arm within the same project and round. Negative favors the new arm. Wins count strictly faster rounds out of five. The table gives medians and the full observed range of paired differences.

| Project | Arm | Checks | Blob reads | Median ms | Paired median [min, max] ms | Wins |
|---|---|---:|---:|---:|---:|---:|
| pipx | Exhaustive | 100 | 200 | 505.4 | — | — |
| pipx | Git last | 3 | 6 | 236.0 | −252.2 [−794.8, 21.3] | 4 |
| pipx | Projected last | 1 | 4 | 240.3 | +5.9 [−335.2, 26.8] | 1 |
| pipx | History | 1 | 4 | 237.0 | −5.8 [−24.4, 279.3] | 3 |
| Black | Exhaustive | 100 | 200 | 3393.4 | — | — |
| Black | Git last | 17 | 21 | 820.2 | −2607.4 [−3867.6, −2257.4] | 5 |
| Black | Projected last | 15 | 19 | 849.8 | +14.8 [−69.9, 577.0] | 2 |
| Black | History | 15 | 19 | 753.9 | +37.8 [−228.5, 62.7] | 2 |

Git last avoided 180 calls. Projection avoided four more, at pipx ordinals 91 and 96 and Black ordinals 39 and 58. Both projected keys stayed unchanged across these manifest edits. For Black, the smaller marginal median for history coexists with a positive paired median difference because the order statistics select different rounds. The per-round observations are in [pipx.json](../experiments/comparison/pipx.json) and [black.json](../experiments/comparison/black.json).

Across the three selective arms there were zero disagreements on 548 skips over the two windows, counting each deterministic trace once. Of those skips, 295 repeated a failing predicate on pipx and 253 repeated a passing one on Black. Repeated timings do not add independent evidence. Neither project had any unknowns, inapplicable events or nonadjacent key returns. No history lookup produced an additional skip. The absence of variation within a project means that a constant per-project answer could also match every label.

### What failed on pipx?

All 100 [pipx snapshots](https://github.com/pypa/pipx/blob/0f97fb7f36a351e9bd755dc04046b2aacd15e4ff/src/pipx/__main__.py) use one module blob and three distinct manifests. The module imports cli from pipx.main. The checker reports “callable absent” because it only recognizes direct definitions. That string must be read as “direct declaration absent.” The observation concerns a coding pattern. It supplies no evidence of an unusable command. The entire window forms one left-censored run. The history arm never entered pass mode here.

All 100 [Black snapshots](https://github.com/psf/black/blob/6afc958c2591bde57e9ff1c10896e8e2ff5b0dd1/src/black/__init__.py) had a direct patched_main definition across 15 module blobs and four manifests. No observed failure began following a known pass in either project. Empirical onset recall and detection delay remain undefined. The new protocol counts known onsets even when the end is censored. In the controlled challenge, ordinal 15 qualifies under this rule, giving four visible onsets versus Batch 03's three fully bounded episodes. We keep each study's original denominator.

### Economic interpretation

For an additional uniform cost c milliseconds per invocation, a paired difference becomes Δwall − c × calls saved. Projection saved two calls per window. Its median crossing relative to Git last was approximately 2.93 ms per call on pipx and 7.41 ms on Black. Both observed ranges cross zero. These are sensitivity calculations on top of already measured checker costs. Changing the check itself can invalidate the key. Since history saved zero calls, a uniform surcharge cannot make it preferable on call count. A general speedup claim would require separate evidence.

## Prior work and scope

[Mokhov, Mitchell and Peyton Jones](https://www.microsoft.com/en-us/research/publication/build-systems-a-la-carte/) provide a framework for reasoning about build systems. [Gradle's input normalization](https://docs.gradle.org/current/userguide/build_cache_concepts.html) illustrates how the choice of relevant input differences affects reuse. [Shi, Zhao and Marinov](https://mir.cs.illinois.edu/~marinov/publications/ShiETAL19RTSinCI.pdf) compare regression selection at different granularities in CI. We use [Git's object model](https://git-scm.com/docs/gitdatamodel) for a cheap exact identity test. The contribution here is a controlled comparison separating representation, retention and monitoring cost for a specified rule, with replayable negative results. We claim no priority for caching, selective testing or normalization.

## Limitations and decision

The sample favors established Python packaging and tip-compatible commands. Each project supplies one correlated history. First-parent snapshots omit intermediate branch work. The checker ignores imports, decorators, installation and environment changes. Timing used Windows, CPython 3.11.9 and Git 2.53.0.windows.2. Five shuffled rounds include discovery and reader teardown. Filesystem caches were uncontrolled and arm positions unbalanced. Clone, export and audit were excluded. The in-memory comparison gives no estimate of checkpoint costs, separate CI processes, inference expense or human attention. Earlier batches used different accounting. The synthetic policy result does not establish safe reuse under nondeterminism.

Use Git last as the engineering default for this workload. Add projection when its soundness is defensible and measured cost justifies it. Retain history for explanation where useful. Require evidence of eligible returns to justify it for routing. Stop expanding this benchmark. The next decision is whether a human finds a dependency-scoped receipt useful in real review. The [local workflow](local_evidence.md) is a prototype for that question. Any future evaluation should measure missing dependencies, false reassurance and time to investigate before introducing autonomous execution.

See the [replication guide](replication.md) for commands, hashes, file formats and audit limits.
