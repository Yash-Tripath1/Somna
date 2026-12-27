# Verification budget pilot

Revisit the [known Black link incident](../workflow/black_incident.py) at its four existing pinned commits. Use the actual README and the presence of the exact repository target. Execute a local unittest of the link contract in disposable Git directories. Do not run Black or its own tests. The broken snapshot leaves the README unchanged while removing its target. The case was selected for that known failure.

Run four arms with independent caches. The first three track the README and deliberately omit the target. Compare ordinary reuse with 0.01 and 2 seconds of optional rechecks per call. The fourth tracks the containing docs directory with no optional spending. Use a stable marker so an empty directory is still a declared input. For each step, run the selected policy then force verification with shadow. Report actual decisions, elapsed times, reference outcomes, incomplete checks and missed failures. No reselection when a budget is too small. The reference refreshes evidence in each arm.

On Somna use a 5-second optional budget after adding trial files to a previously passing checkout. Report which tasks ran for input changes, which optional rechecks fit, and which checks were reused. Include actual forced outcomes. Time differences between arms are descriptive. No claim of average savings, guaranteed deadlines or real-world failure rates.
