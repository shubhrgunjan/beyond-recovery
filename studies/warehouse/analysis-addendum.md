# Additional diagnostics for the warehouse study

16 Dec 2026 UTC. This adds exploratory diagnostics to protocols 01 through 04 without changing the planned comparisons. Pilot outcomes have been inspected. The 20-start run is underway. The prediction and selection rules below were set before inspecting any disturbed replication results. No data-dependent change to the 20 test seeds. Replication estimates only apply to this regime.

## Can the robot use its options?

For each material and near-marker state, score the ordinary controller, all fixed responses, and a rule selecting the response with the most successful deliveries in the seven-time development sweep, pooling both rates equally. Resolve ties by the order in protocol 01. Also try splitting that training table by the sign of pre-push world X pelvis speed (< 0 or >= 0), pooling across the two rates within a bin. Fall back to the unsplit rule for an empty bin. The split uses pre-push speed and known material. Both rules assume the push direction and strength are known once detected. Compare with hindsight success of at least one action. No rate feature or test-set tuning. Estimate for each start before averaging, as in protocol 04.

As a separate question before any push, predict the number of successful responses from the corresponding mean K in each development bin. Compare absolute errors of the velocity split and material-only predictions. Show each rate separately. Test whether a few commands cover almost all successes and if the same action remains useful at both rates. A favorable answer about a response after impact does not establish a preventive choice.

## Cargo and contact

The existing first-resumption rule is a one-sample proxy for progress. Also require 1.00 s continuously above the same thresholds, after the response has ended, in carry, for a stricter diagnostic. This can reject valid walking when a hand unloads briefly. Report both errors against completed placement. Separately flag at least 0.50 s of horizontal crate-pelvis separation over 0.55 m with neither hand above 1 N while still in carry. An empty arrival additionally requires a failed placement, final pelvis within 0.40 m of the planned final waypoint and final horizontal separation above 1 m. Use recorded kinematics and contact loads and retain original outcomes.

For matched dry/low near-marker actions, check equality of recorded movement before the first tile contact and agreement of the first loaded body, contact time and location. Measure the first loaded ankle body's world X displacement over the first 0.20 s from the nearest sampled onset, in both worlds, irrespective of whether it lifts. This is motion of the foot, not necessarily slip. Check whether this motion differs while there is still support on the tiles. Report all missing pairs. Inspect unusually large forces and their timing relative to the first fall threshold. Avoid inferring realistic peak forces or safety from uncalibrated contact models.
