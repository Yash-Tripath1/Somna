# Execution log

2026-12-15 · A01 before repeating measurements

At 676231c the first operational attempt completed round one, then failed in round two with Windows error 5 replacing K1-stateful.tmp with K1-stateful.json. The reason for the file lock is unknown. No complete timing table was produced. The partial checkpoints were retained locally and excluded. The preliminary synthetic negative control found four incorrect reuses and two missed episodes. No repository, window, predicate, policies, thresholds or contrasts changed.

Retry only Windows replace errors 5, 32 and 33 up to six times after the initial attempt, backing off from 5 to 160 ms. Include the wait in both write and total times and log retry counts for each arm. Abort if still blocked. Restart the fixture and both real runs in new directories. The frozen protocol and source manifest remain unchanged.
