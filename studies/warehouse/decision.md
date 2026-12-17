# When is this worth building?

17 December 2026 UTC. This is a project decision, added after looking at the floor repair and single-load development results. The first no-second-load checks are in progress. No second-load results have been inspected. The study measurements, forces, locations and roster were specified separately in [14](protocol-14.md) and [15](protocol-15.md). These budget thresholds are my working assumptions, without a hardware cost model or a claimed safety requirement.

## A reason to keep the problem

The primary comparison uses a second 100 N load after the turn. For each new start and each rate, first check that the robot would deliver if left alone, both with and without an earlier jolt. Ask how many of the same four commands still deliver when the second jolt arrives. Count both losses and gains. A drop from four to three costs one option. Four to zero costs four. Zero to four cancels a four-option loss in the average. Also report all losses of the last option, reversals, and how often the same start shows that loss in both rates. Check that the commands actually changed behavior.

Treat an average **half a command out of four** as the smallest loss worth pursuing here. That corresponds to one extra failure in eight choices if one picked uniformly. The choices are correlated and actual robots need not choose uniformly. For a strong positive, require at least this much loss in the eligible paired comparison under **each** handle model, a paired 95% bootstrap interval above zero in each, positive signs at both rates in each, and at least 18 of the 24 starts eligible at both rates in both models. Also report the unconditional comparison, and flag any reversal. Never count repeated simulations of one start as independent robots.

## A reason to try this fix

Only if that problem survives, consider a small prototype. Compare continued walking with tightening immediately after the first jolt versus after the second. Require at least a **10 percentage point** net gain in actual deliveries under each handle model, positive at both rates and paired 95% intervals above zero under both models. Check for harm without a second jolt and report timing effects without the first jolt. A similar benefit without a first jolt would motivate a simpler, always-on grip comparison before any history-aware controller. A trade-off in normal deliveries requires a separate cost decision.

## When to stop

If the upper bounds for the primary loss are below half a command under both models with adequate coverage, shelve this particular case. If only one model shows a loss, do not build on a contact-dependent result. If most challenges are trivial or impossible, the study has little leverage on a broader claim. If intervals still span a useful effect, or eligibility is low, state the uncertainty and hold the build. The planned stronger load and earlier location can explain the result or motivate a new independent test. They cannot replace the primary comparison. A viable problem with a weak fix is a reason to drop the fix separately. None of these outcomes establishes a general result for hardware.
