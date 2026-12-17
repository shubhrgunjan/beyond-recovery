# Warehouse research record

> **Contact warning.** A [physics audit](../../reports/warehouse/CONTACT.md) found that a foot could penetrate a thin tile and be squeezed between its underside and the floor. These original replays describe that simulator. The tile results cannot establish how a real change in traction affects recovery.

These protocols test whether a humanoid can still **finish the same delivery** after a disturbance. The paired treatment is a change in tile friction or an approach taken before impact. The measured response set is a small number of velocity requests to one controller. All studies are local computational experiments. The dated protocols and hashes allow changes to be detected. They are not third-party registrations.

Start with the [archive audit](../../reports/warehouse/AUDIT.md) and [timing example](../../reports/warehouse/TIMING.md). The [literature notes](../../reports/warehouse/RELATED.md) distinguish the question from prior work on balance recovery, regrasping and planning. No automatic deployment or modification of TwinBench is required.

## Quick verification without the simulator

Use Python 3.12 with NumPy. The [environment record](../../reports/warehouse/evidence/environment.json) lists the versions on the analysis machine, the compiled model fingerprints, the engine source hashes and the policy checkpoint hashes. The study uses a different environment from the repository's older AMP baseline.

```bash
python studies/warehouse/verify_release.py
PYTHONPATH=src python -m pytest -q
```

The current default verifies the completed work through the firm floor repair, prediction lock and first load calibration. Policy paths in the two portable parity records are relative to the engine directory. The first command reads the portable CSVs, checks case identities, recomputes the outcome tables, differences, bootstrap intervals, choice and success counts, and checks the replay files. It runs without the multi-gigabyte simulation archive. The second runs the full repository suite with the project's test dependencies. The GPU-specific scene test requires Thor. Use `--through timing`, `--through delayed` or `--through replication` for earlier complete checkpoints.

## Design and dependencies

| Protocol | Input | Planned comparison |
| --- | --- | --- |
| [01](protocol-01.md) | Seed 1, dry or low traction, two integration rates | Nominal, shifted, before and past. 60 disturbed continuations |
| [02](protocol-02.md) | Two low-traction center states from 01 | Cross timestep on the identical state. Two controls, ten new pushes |
| [03](protocol-03.md) | The same four parents | Seven times over 480 ms. Reuses the 20 near-center outcomes from 01 |
| [04](protocol-04.md) | Starts 100–119 | 80 pickup runs, 80 replay checks, 800 pushed responses. One offset per start |
| [05](protocol-05.md) | One selected pair from 03 | Three matching progress points, ten second decisions, two histories. No new push |
| [06](protocol-06.md) | Starts 200–205 for development, 300–323 for the locked test | Select one approach before the push, then compare on independent starts and three impulses |
| [07](protocol-07.md) | Same case as 05 | Earlier decisions, then deliberate arm corrections. 205 new continuations and five reused outcomes |
| [08](protocol-08.md) | All matched near states from 04 and the six checkpoints from 05 | Vary the continuation timestep from an identical saved state. No additional independent starts |
| [09](protocol-09.md) | Fit to 04, forecast on 06 | Choose an approach by simulating both unpushed alternatives before the unknown exposure, then compare with fixed approaches |
| [10](protocol-10.md) | The same near states, timing survey and later grasp histories | Repair the tile undersides with two different choices for contact stiffness |
| [11](protocol-11.md) | One damaged grasp | Compare precise times to tighten with five movement commands |
| [12](protocol-12.md) | Held-out approach choices from 06 | Repeat the forward push on corrected support |
| [13](protocol-13.md) | Starts 200–205, then 300–323 | Load one side of the crate and vary when the robot tightens its grip |
| [14](protocol-14.md) | New starts 400–423 | Test which commands still deliver after a second jolt |
| [15](protocol-15.md) | The same load states from 13 and 14 | Check sensitivity to handle stiffness and integration rate |

[Build criteria](decision.md) record the practical thresholds chosen during collection, before inspecting second-load outcomes. These criteria are separate from the original test plans. The primary comparison is being run first. The complete tests use the same simulation code and reuse the primary files. The [signed tilt follow-up](orientation-plan.md) tests a clue from calibration on the still unseen starts separately.

[Response selection and monitoring](analysis-addendum.md) were defined before inspecting pushed outcomes from 04. The separate [40 mm handle warning](handle-plan.md) was developed later. Its evaluation excludes starts 100–102. The additional breakdowns in `replication_details.py` were specified during collection. The intervention and numerical follow-ups use their own designs. Avoid adding shared states, reruns or control checks to the sample size.

## Reading the measurements

- **Parent** means a simulation beginning with pickup. The 900 s mission clock starts after 3 s of initialization. The 47.25 m nominal route, free handled 2 kg crate, environment, policy and destination stay fixed. A successful placement requires release and a stable three-second verification on the dispatch table, including a 1 cm inset. The estimated physical magnitudes are simulator outputs.
- **Seed** determines initial XY offsets with standard deviation 2 mm and initial yaw with standard deviation 0.004 radians. The two rates share a seed. Encounters with a surface or obstacle after impact never determine inclusion in the primary contrast.
- **State** includes MuJoCo's full integration vector, the task, controller and policy histories. The native checkpoint digest includes model identity. The matching digest also called `physics` in the CSVs omits static model identity, the friction table and the assigned tile coefficient from task parameters. The model is checked separately. Onset and pre-response equality are checked across matched materials. Different approach actions are only matched at their common upstream state.
- **Commands** are `continue`, `stop`, `backstep`, `lateral_escape` (body +Y) and `lateral_negative` (body −Y). Positive world X points toward the tiles. The ordinary 36 N s push lasts exactly 10 policy ticks, ending before the first override. Stop lasts 2 s. A requested step lasts 1.5 s followed by 1.5 s at zero velocity. The command is a request. The feet and body can move differently.
- **K** counts successful commands out of five. The oracle gets credit if any command succeeds at that state. Shared successes are dependent. A strict zero requires five actual drops or simulator falls. The `payload_dropped` criterion tests whether the bottom is below 0.25 m. The mission detects a fall threshold at pelvis tilt over 70° or base height under 0.35 m. It declares `robot_fell` if the threshold is met at least 8 s after the first crossing. The timer can include an intervening recovery. A placement miss and timeout each fail the task. Neither alone proves physical impossibility.
- **Progress** requires at least 0.5 m along the projected route after the response, tilt below 20°, an unsupported crate bottom above 0.5 m and both hand normal loads above 1 N. The stronger check requires the same conditions in carry for one second. The handle warning measures the larger change from the pre-push main bar position in the corresponding palm frame, at the first confirmation. It uses privileged simulation state. Normal force is not the vertical support component.
- **Clocks** in observation CSVs use seconds. `clock_s` is mission time at onset, `elapsed_s` is mission time at termination. Event times such as `sustained_s` and `tile_s` are relative to push onset unless specified otherwise. For follow-ups `duration_s` is time since the saved split. Sampled poses are float32, typically 50 Hz through the first 12 s then 25 Hz. Sampled kinematics can miss brief contacts. The contact recorder separately samples each physics substep for the first 12 s. A timeout can end one 20 ms tick after the final sampled pose. The terminal check reads the native final state.
- **Uncertainty** uses equal-weight means over the two rates within a start and 20,000 resamples of starts with NumPy seed 20261216. Sign tests omit ties. Repeated actions and rates do not constitute independent trials. Intervals describe sensitivity to the sample of initial conditions in this setup. They contain no model uncertainty and are not safety guarantees.

## Rebuilding the reports from full local evidence

The raw run tree resides in `artifacts/warehouse` and is excluded from version control. Native files can include machine-specific policy paths. `integrity.py` recomputes hashes directly over the JSON and binary arrays. It checks task clocks, terminal labels, delivered force traces and overrides. Run the following commands from this repository root with the analysis environment.

```bash
python studies/warehouse/checkpoint.py
python studies/warehouse/analysis.py timing --verify-files
python studies/warehouse/case_study.py
python studies/warehouse/delayed_results.py
python studies/warehouse/delayed_report.py
python studies/warehouse/analysis.py replication --verify-files
python studies/warehouse/replication_details.py
python studies/warehouse/delayed_results.py --grip
python studies/warehouse/reserve_results.py development --verify-files --lock
python studies/warehouse/forecast.py train
python studies/warehouse/forecast.py freeze
python studies/warehouse/reserve_results.py test --verify-files
python studies/warehouse/forecast_results.py
python studies/warehouse/arm_results.py
python studies/warehouse/rate_results.py delayed
python studies/warehouse/rate_results.py near
```

After the test, the model, prediction and choice files are compared byte for byte against the original locks. A missing first prediction lock cannot be manufactured after the test. It cannot silently be replaced. The scripts reject incomplete data. Use the earlier checkpoint commands on their own if the archive is incomplete. The PDF, chart and video builders use ReportLab, Matplotlib and Pillow. `ffmpeg` is used on Thor for the replays.

## Native run prerequisites and commands

Physics and kinematic replay were performed on AGX Thor in the existing TwinBench research engine, using MuJoCo 4.0.1, NumPy 2.5.3, ONNX Runtime 1.30.0 and Python 3.14.4. In addition to the matching TwinBench engine, the simulation requires the G1-43 model, GEAR-WBC policy files and the archived refined mission manifests with source snapshots. The two provenance parents have IDs `0db4d06b18a742b5` and `125487c47b83450e` under the engine's `.cache/cargo-refined-missions`. The actual single-floor controls start over from pickup. The scripts do not install the engine or distribute its assets. All output goes to a dedicated run directory. Existing histories are never overwritten.

Use a shell in the engine root with `PY` set to the native interpreter, `S` to this study directory and `D` to a fresh dedicated directory. The following examples show the independent primary replication and the later paired test. They are expensive and unnecessary for portable verification.

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 MUJOCO_GL=egl
"$PY" "$S/campaign.py" "$D" --max-workers 10
"$PY" "$S/diagnostics.py" "$D"
"$PY" "$S/grasp.py" "$D"
"$PY" "$S/reserve_batch.py" "$D/reserve" development --max-jobs 10 --total 12
```

To run the prevention holdout, first mirror the new study to the analysis machine. Use the verified development command above in a separate working copy. Copy that run's `choice.json` from the local reserve directory to its corresponding directory on Thor. Only an eligible locked candidate proceeds. The test starts are fixed. The additional pre-incident prediction test extracts features from protocol 04 and simulates each of the 48 unpushed test parents before the protocol 06 holdout. Do not run the actual test comparisons until the predictions are recorded.

```bash
"$PY" "$S/forecast_trials.py" "$D" training
"$PY" "$S/forecast_trials.py" "$D" parents --workers 9
"$PY" "$S/forecast_trials.py" "$D" forecast
```

Mirror the new parent and forecast records. Run `forecast.py train` and `forecast.py freeze` on the analysis machine. Copy `forecast-lock.json` from the local forecast directory back to the corresponding host directory. Issue the one-time receipt before the pushed test. The receipt checks the prediction hashes and that no test approaches, test plan or pushed branches exist. These local timestamps establish experiment order within the workspace. They do not constitute independent registration.

```bash
"$PY" "$S/forecast_receipt.py" "$D"
"$PY" "$S/reserve_batch.py" "$D/reserve" test --max-jobs 10 --total 11
"$PY" "$S/rate_trials.py" "$D" near
```

For development, the original `fork.py` for 01 is recoverable with the [pilot patch](../../reports/warehouse/evidence/stage-1-fork.patch) applied in a temporary copy. It differs from the later file by the prepared-state adapter and metadata fields. The historical diagnostics are recoverable with the [v1 patch](../../reports/warehouse/evidence/diagnostic-v1.patch). The distributed diagnostic code handles the timeout sample gap. No original outcome was replaced.

1. Use `run_parent.py HZ MATERIAL 1 OUT`, then `gates.py OUT ID MODE` in the order nominal, avoid, replay. For the six conditions in `checkpoint.CONDS` run the pilot `fork.py OUT ID LINE MARK 36 ACTION` on all five commands. Repeat for both rates. Use the ordinary study source for all later protocols.
2. Run `cross_rate.py OUT HZ continue 0` and then `cross_rate.py OUT HZ ACTION 36` for each low-traction source rate and action. Use `timing.py OUT ID` for all four parents before adding the six noncentral markers per parent with `--mark=near+04 --action=stop` and the other five markers and commands. Each marker is a signed number of 20 ms ticks. Rerun the incremental diagnostics and grasp measurement commands.
3. Run `delayed.py OUT` and then `grasp.py OUT --native`, `grip_view.py OUT --view 0`, `late_movie.py OUT` and `replay.py OUT`. Copy the selected replays, metadata and images into the media directory for the report. Run `arm_trials.py OUT` and `rate_trials.py OUT delayed` after their protocol 05 controls are present. Separate rate workers can partition a finite roster using `--part` and `--count`.
4. Mirror the full archive locally before offline verification. Preserve all failed conditions. Never resume a run with modified experimental code. A new experiment uses a new directory and its own evidence identifiers.
