# What a quarter of a second changed

**Beyond Recovery · 17 December 2026 IST · one simulated delivery start**

> **Contact warning.** A [physics audit](CONTACT.md) found that a foot could penetrate a thin tile and be squeezed between its underside and the floor. These original replays describe that simulator. The tile results cannot establish how a real change in traction affects recovery.

The strongest result so far is the distinction between **brief progress and a saved delivery**. In one replay the robot freed itself from a shelf, walked another 3.60 m around a corner and dropped the crate 32.84 seconds after meeting the progress test. Its pelvis stayed within 9.1° of vertical throughout those 32.84 seconds. The ordinary response to the same push delivered.

![Route progress, pelvis tilt, crate tilt and hand loads in the delayed drop](figures/delayed-loss.png)

This case was selected after inspection. We reproduced all 2,356 sampled states in the saved trace for position, velocity, controls, targets and requested velocity, and reproduced the original terminal state exactly. [Case measurements](data/delayed-loss.json) · [Every sampled row](data/delayed-loss-trace.csv)

## A small change in timing can change the answer

The robot is carrying a free 2 kg handled crate on a 47.25 m mission. A 200 ms push towards the tiles starts at one of seven points in a single stride. Each response gets the same initial state, a 36 N s impulse, the original controller and the remaining time on a 900 s clock. To count, the crate has to arrive, be released and stay on the dispatch table for three seconds. The five responses are continue, stop, backstep, and one lateral command in each direction.

Each cell counts how many of the five responses finished. Zero is the first crossing of the near marker. Negative times mean an earlier push.

| Physics rate and surface | -240 ms | -160 | -80 | 0 | +80 | +160 | +240 | Mean out of 5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 800 Hz dry | 4 | 5 | 5 | 4 | 4 | 4 | 4 | 4.29 |
| 800 Hz low traction | 1 | 4 | 2 | 3 | 3 | 2 | 4 | 2.71 |
| 1,600 Hz dry | 5 | 4 | 4 | 4 | 2 | 3 | 4 | 3.71 |
| 1,600 Hz low traction | 5 | 3 | 3 | **0** | **0** | 1 | 2 | 2.00 |

At 1,600 Hz the robot advanced just 2.95 cm between the first and center pushes. Its lateral speed changed from 0.173 m/s away from the tiles to 0.154 m/s toward them. Posture, position and velocity changed together. The effect cannot be attributed to velocity alone.

The result that survives averaging over the seven times is a loss of **1.57 commands at 800 Hz and 1.71 commands at 1,600 Hz** on lower traction. A complete loss of these five responses occurred at two of the seven times at 1,600 Hz and none at 800 Hz. The two rates integrate the same system numerically. They do not provide two independent starts.

## Same approach, same first contact, different endings

All 70 matched dry and low-traction pairs had identical sampled robot, crate and controller motion through the last sample before tile contact. First contact was with the same right foot at the same time and location in every pair. First contact came 0.459 to 0.629 seconds after push onset. The matched unpushed deliveries completed.

| Paired outcome for the same response | Count |
| --- | ---: |
| Delivered on both surfaces | 31 |
| Delivered only on dry tiles | 25 |
| Delivered only on low traction | 2 |
| Failed on both surfaces | 12 |

Lower traction sometimes helped. The median change in the first loaded ankle's lateral motion over 200 ms was just 0.23 mm. Its range was -8.85 to +35.37 mm. Ankle motion includes foot rotation and rolling. These observations do not establish a simple sliding mechanism.

## The best-looking early signal still makes mistakes

Of 140 continuations, 89 delivered, 37 ended in the simulator's fall state, 13 dropped the crate and one timed out after missing a turn. Four sampled surface-contact peaks during the first 12 s exceeded 10 kN, all after a fall threshold. Impact magnitudes are unreliable.

| When the progress signal fires | Failed deliveries that passed | Successful deliveries that passed |
| --- | ---: | ---: |
| One sample of 0.5 m progress with loaded hands, elevated cargo and low tilt | 30 / 51 | 89 / 89 |
| All conditions persist for a full second while carrying | 9 / 51 | 88 / 89 |

The stricter rule missed a success. The delayed drop passed both rules. The task controller also can miss a waypoint when pushed sideways. One robot came within 37.5 cm of a turn with a 12 cm acceptance radius, continued north and ran out of time. We retain it as a failed delivery and distinguish it from physical loss.

## The next tests

On low traction, the two-second stop delivered in 11 of 14 states, ordinary continuation in 4, and a response chosen with hindsight in 12. On dry tiles, a positive body Y command delivered in all 14. We fixed the comparison rule before inspecting the new pushed starts. A separate 20-start test evaluates the response selected from these development results. The [matched follow-up](DELAYED.md) tested all five commands with and without more flexion at three points after walking resumed. All 30 follow-ups dropped the crate after the negative lateral request. All 30 delivered after ordinary continuation.

The 140 continuations include the 20 center results from the pilot and 120 new ones. Never add the pilot and timing results as independent experiments. The robot uses a frozen GEAR-WBC lower body and simulator-state arm control. The two tile friction values of 1.00 and 0.10 are a stress test. No conclusion about real warehouses, all possible strategies, other payloads or a trained prevention policy follows from this single start.

[Study design](../../studies/warehouse/protocol-03.md) · [Matched pairs](data/timing-pairs.csv) · [All 140 outcomes](data/timing.csv) · [Numerical summary](data/timing-summary.json) · [Earlier pilot](../../output/pdf/beyond-recovery-pilot.pdf) · [Next study design](../../studies/warehouse/protocol-04.md)
