# Why the old warehouse runs could not answer the question

**Beyond Recovery · archive audit · 17 December 2026 IST**

The old controller was very good at the particular tests in the main archive. Repeating those tests would have produced a large table with almost no information about losing the ability to finish.

## What the original count means

The [22 November archive](../cargo-recovery/report-data.json) had 405 reference runs, comprising 45 undisturbed controls and 360 pushed continuations. All 45 controls delivered. All 360 pushed cases met the early resumption criterion. **357 of 360 delivered**. The only final placement criterion still false for the other three was the requirement that all eight corners lie within the table footprint with a 1 cm inset. The criterion is legitimate. These three endpoints provide little evidence of losing the ability to carry the crate.

The 360 disturbed continuations came from **nine** distinct saved states. Across the 72 combinations of state, push magnitude and direction, 69 had five successful responses. The remaining three had four. None had zero. The [manifest audit](evidence/archive.json) keeps these results separate from later, deliberately harder material studies.

One separate two-start test gave zero successes out of five at friction 0.20 versus four out of five at 1.00 on each start. A separate low-traction check at a nominal 36 N s gave counts of 2, 0 and 1 at 400, 800 and 1,600 Hz. These small examples suggested that surface and timing deserved a controlled comparison.

## Two implementation problems

**The clocks depended on the starting point.** The old floating-point elapsed-time comparison sometimes waited one extra 20 ms policy cycle. In the 288 pushed trials with a commanded response, 96 responses were inferred to start at 200 ms and 192 at 220 ms. Recorded command phases at 220 and 260 ms agree with that reconstruction. The early starting point gave the shorter delay. The other two gave the longer delay. A location comparison was therefore also a response-delay comparison. The old surface check at 1,600 Hz additionally implied 321 force steps instead of 320. The reconstructed impulse there is 36.1125 N s. [Per-run clock evidence](evidence/clock.json) · [Clock reconstruction](../../studies/warehouse/audit_clocks.py)

**Restoring a state could change the floor.** I checked two archived refined missions. Each had two coincident, loaded floor surfaces. Restoring the checkpoint disabled the second surface even though the saved state digest matched. At 800 Hz the two contact totals were each about 174 N before restore. The single active surface was about 341 N afterward. Restoring the original collision masks allowed exact replay through the remaining checkpoints to placement. This finding concerns those two archived parents. It does not establish the same fault for the 405 reference runs. [800 Hz diagnosis](evidence/parity-800-near_hazard.json) · [1,600 Hz diagnosis](evidence/parity-1600-near_hazard.json)

## What changed

1. Start each new parent at pickup with one active flat floor. Check the compiled model, masks, policy, controller, task state and native simulation state through replay. A missing technical result stays separate from a physical failure.
2. Fix a world-frame push and verify it at every physics step. Count the ten policy cycles explicitly. Apply all five response commands in the original body frame.
3. Match full pre-push histories across surfaces and verify the no-push terminal state. Score a released, stable delivery within the existing 900 s mission. Record early walking, drops, falls, placement and timeouts separately.
4. Use new randomized starts as the analysis unit. Pair the two numerical rates inside each start. Evaluate any selected action on data held apart from its development examples.

The settings differ from November. A change in the headline success rate cannot be attributed solely to these repairs. The [first controlled timings](TIMING.md) and [protocols](../../studies/warehouse/) define the newer tests. The [historical status](../../docs/RESEARCH_FORMULATION.md) is still useful background on ordinary steering errors and why success at walking alone is insufficient.
