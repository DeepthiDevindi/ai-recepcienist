# Evaluation gates

These are future engineering targets. No performance measurements have been made.

- Clean English speech WER: target at or below 5%.
- Representative Sri Lankan English telephone speech WER: target at or below 10%.
- Intent recognition accuracy: target at least 98%.
- Grounded factual answer accuracy: target at least 99%.
- Unsupported prices or stock claims: zero in the acceptance dataset.
- Median end-of-speech to first-response latency: target at or below 1.5 seconds.
- Critical customer information must be confirmed when required.
- Unauthorized database writes: zero.
- Cross-tenant data exposure: zero.

Freeze a versioned, held-out corpus with consented or synthetic audio and independently reviewed reference text. Separate speakers across splits. Stratify Sri Lankan English by accent, line noise, codec, speaking rate and interruptions. Include codes, amounts, negatives, conflicting matches, stale data, denied requests and cross-tenant probes.

Predeclare normalization, retaining significant digits and units. Compute pooled JiWER substitutions, deletions and insertions divided by reference words per speech cohort. Score exact intent labels over all labeled turns. Count factual turns correct only when every claim matches the timestamped source or required abstention. Record median time from last voiced input frame to first audible answer at the client, reporting timeouts separately.

Publish sample counts, cohort breakdowns, failures, model versions and confidence intervals. Any missed threshold, unconfirmed required field, unauthorized action or leak blocks release. Missing evidence leaves the gate open.
