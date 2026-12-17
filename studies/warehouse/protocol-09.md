# Can the robot predict and preserve its own response options?

Local prospective test written 16 December 2026 UTC during protocol 04 and the development portion of 06. We have seen some individual results, the timing survey and the delayed loss. No seed from 300 to 323 has been run. Protocol 06 and its fixed alternative selection are unchanged. This analysis reuses its outcomes, with no extra disturbed starts. It is separate from the simple velocity-sign rule trained on the single-start survey.

## Development and fixed model

Use all complete low-traction near states of 04 at both 800 and 1,600 Hz. Expect 40 rows with 20 distinct starting perturbations. Require all 40 to train. The outcomes are five binary labels indicating successful original placement per row, in the original response order. No new outcome search, no rate feature, no tuning on 06. Use a ridge regression with an unpenalized intercept and penalty 10 on the sum of squared errors for the standardized features. Fit one column per command by the same matrix solve. Standardize each feature with its training population mean and standard deviation. Replace a scale below 0.000001 with 1. Bound each fitted output to [0,1]. Sum the five scores for estimated K. These are least-squares estimates, with no claim of probability calibration. Use the training mean K and the best fixed command by the 40 training rows as baselines.

The following eight features are known from the instantaneous state before the pulse. Compute world-frame body positions using forward kinematics on separate data to avoid changing the actual policy. X points toward the tiles and Y along the aisle.

1. Pelvis X relative to the aisle target of −1.30 m.
2. Pelvis velocity X.
3. Pelvis velocity Y.
4. Pelvis X relative to the mean X of both ankle-roll link origins.
5. Right ankle Y minus left ankle Y.
6. Right ankle Z minus left ankle Z.
7. World X component of the pelvis local vertical axis.
8. World X component of its local forward axis.

These are simulator states. They omit the finger setting and actual contact force, so generalization to grip changes is uncertain. The regression is linear in these eight features before clipping. All responses share one state and receive equal weight in fitting. A tie between actions uses the original order.

## Choosing the approach before the incident

Start from the full approach state near y = 13.80 m, before any modifications. Predict the unpushed motion with the actual simulator and frozen controller for each of two possible approaches. One is ordinary and one is locked by the six development starts in 06. For each approach forecast to all six possible trigger positions in the protocol, up to y = 14.34 m. Record the first policy boundary at or beyond each threshold. End the approach modification at the same 14.25 m boundary as in 06. The nominal predictor assumes known dynamics and environment. Its compute is offline.

Average each approach's predicted K equally across those six possible exposures. Choose the higher scoring approach with ties within 1e-9 going to ordinary. This choice cannot use the assigned exposure, its timing, actual later placement or the subsequent disturbance outcome. Also record a choice of response for every possible threshold, by maximizing the fitted action score there. Do not use the realized pulse location to choose a route. At response time assume a detected +36 N s push and access to the immediately preceding state, and apply the responding action only when the pulse ends. A prediction at a given onset is evaluable only if its full-state digest matches the realized state for that route. This tests a conditional decision in simulation. It does not demonstrate real-time rollout capability.

First qualify the initial 48 test parents with the existing protocol 06 code after the alternative is locked. Before starting any 06 pushed holdout trials, produce immutable model, forecast and choice records with hashes from these nominal simulations. The feature script records all six thresholds for each approach. The scoring script may not read the holdout outcomes or use the seed, rate or target position as a regressor. Use complete controls and record any technical or physical ineligibility as in 06. If preparation fails before the threshold it receives a zero option score for that approach. No physical rejections are replaced.

## Evaluation and decision

The two main tests are the mean absolute error reduction on the ordinary route (training mean K error minus state-model error) and the realized K of the forecast-chosen approach minus the always-selected alternative. Report the comparison to always ordinary alongside it. The alternative is a genuine baseline chosen without the test outcomes. A practical gain requires a positive change against both fixed approaches and a benefit in delivered tasks under an executable response rule. Report how often the chooser changes its mind, completion of ordinary continuation, the preselected stop and the learned response versus the best fixed training response. Count paired gains and losses. Show the ceiling of choosing the better route with hindsight and whether the two approaches actually offer different best commands. Include the full response scores so action correlations and extrapolation can be inspected.

The primary pulse is +36 N s. The weaker and reverse pulses in 06 provide a sensitivity check for the same **route** choices. Do not refit or infer a policy for unseen disturbances. Use complete matched seeds, average both rates within each start and provide separate rate results. Use NumPy default_rng 20261216 and 20,000 paired bootstrap resamples over starts with the descriptive sign test from 04. Allow ±5 per missing seed in a count or absolute error contrast and ±1 in binary differences. Report the other comparisons as diagnostics. Shared test outcomes do not add independent evidence.
