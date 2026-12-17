# Does the finding depend on numerical integration?

Local follow-up, 16 December 2026 UTC. The 20-start study is running. We have seen some individual outcomes, the one-start rate transfer in protocol 02, and the selected delayed loss. This follow-up covers **every** available matched near-marker state in protocol 04 at both originating rates, including successes. It adds no independent starts. It tests sensitivity of a continuation to the numerical integration step. It cannot establish convergence or physical accuracy.

## Cross every near-marker state

For each of the 20 starts, retain the two distinct native histories produced by 800 and 1,600 Hz. At each history the dry and low-traction trials must already have matched robot, controller and task states. Continue both surfaces at the other rate as well. Copy the native integration vector including time, model friction, controller, policy, task and histories exactly. Change only the physics timestep and the integer tick needed to keep simulation time and control phase aligned. Compare the compiled model at the original rate to its original binary hash, and at the destination rate to the matched reference. Keep the original task metadata for provenance. Policy and motor feedback remain at 50 and 200 Hz.

Qualify each transferred state by ordinary continuation to completion with no push and the same 900 s budget. If a control fails, keep its outcome and skip the pushed actions in that cell. No replacements. Execute the usual five responses with the identical +36 N s world X push at each qualifying state. At most 80 zero controls and 400 new disturbed branches. Reuse the original 400 near-marker responses at the original rate. Confirm delivered impulses, shared starts, paired post-push equality and recorded response clocks.

## Contrasts

1. For each source history, compute dry K minus low K at each continuation rate. Record zero, nonzero and the sign of each difference. Strong loss requires at least one dry delivery and five physical failures on low traction. Count how often the event is present at both continuation rates for the **same** starting state, and across both source histories of the **same** seed. Report the reverse direction too.
2. Separately count how often a matched action changes delivery status when switching surface at a fixed integration rate, and when switching integration at a fixed surface. Report both directions. Compare fractions within a seed. Count how many actions deliver at both integration rates for each history and surface. Give the union and intersection, and tabulate which actions survive.
3. Compute the average dry-minus-low difference over both originating histories and both continuation rates within each seed. Compare with the average numerical shift in K (1,600 minus 800 Hz) and the interaction, the change in the material contrast when switching the continuation rate from 800 to 1,600. Estimate uncertainty across 20 individual starts with the same seed bootstrap as protocol 04. Missing cells leave an incomplete seed. Report bounds of ±5 for K contrasts, ±10 for the interaction and ±1 for differences in fractions. Report qualified comparisons separately.

## Transfer the delayed example

Also check the six protocol 05 follow-up states at 800 Hz, preserving their full native states from 1,600 Hz. Repeat all ten actions per state, with no additional push and the same 0.20 s delay. These are 60 continuations of a single already selected case. A different terminal digest from 1,600 Hz is expected. Retain outcomes, differences in elapsed time to drop and all positive controls. This changes how a given displaced grasp evolves. It does not test whether both integration rates reach that grasp at the same frequency.
