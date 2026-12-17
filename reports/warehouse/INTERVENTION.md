# A one-second wait changed which actions could save the delivery

**Beyond Recovery · intervention study · 17 December 2026**

The simulated robot looked more upright. A handle moved slightly closer to its original position in the palm. Yet **waiting for one second of confirmed progress cost four of the five successful responses** on this selected history.

| Decision after original push | Body tilt | Larger handle shift | Ordinary grip | More flexion |
| --- | ---: | ---: | ---: | ---: |
| First progress at 49.36 s | 6.88° | 81.4 mm | 0 / 5 | **5 / 5** |
| Confirmation at 50.36 s | 4.53° | 77.2 mm | 0 / 5 | **1 / 5** |
| Next tested decision at 50.78 s | — | — | 0 / 5 | **0 / 5** |

The last decision is the route checkpoint at 50.58 s plus its 200 ms observation delay. The sole survivor at 50.36 s was a requested stop combined with a stronger grip. At each decision the same five body commands were tested, with and without increasing the normalized finger target from 0.65 to 0.90 over half a second. We judged every response at the actual end of the delivery. There was no extra push.

**This is a test of a particular damaged grasp.** In the [original event](DELAYED.md) the foot model became trapped under a tile. [Extending the tile bases](CONTACT.md) removed the original drop. The time series therefore gives an existence example in that simulation and a reason to test action timing elsewhere. It gives no general deadline for grasp recovery.

[Watch the synchronized replay, 29 seconds](media/one-second.mp4) · [Frame at the drop](media/one-second-drop.jpg) · [Source identities and times](media/one-second.json)

Both sides keep walking and receive the same half-second finger ramp. Their clocks start at first progress. On the right the robot waits one second before tightening its grip and drops the crate at +45.36 s. On the left the robot tightens immediately and completes stable placement at +174.08 s. The video uses recorded positions and marks the time jump to placement.

![All five commands at each time, with and without more grip](figures/response-window.png)

## A failed response set can become useful again

At 12 s, all ten tested responses failed. At 25 s the five with added flexion delivered, even as the base was tilted by about 44°. They also delivered at 40 and 45 s. Progress and tilt by themselves would have been misleading guides to intervention. A zero at an intermediate instant does not prove that the robot can never regain options.

The 15 interruption times cover 150 command choices. Five reuse earlier outcomes. The sixteenth column in the figure comes from the separate matched case test. All these choices share a single original history. The narrow interval near resumption was inspected after seeing the results. We do not interpolate a last possible intervention time.

## Stronger alternatives and numerical checks

At three later progress checkpoints, 60 additional attempts used bounded arm target adjustments based on the measured handle displacement. We tried two correction sizes with both grip settings and all five movement commands. **All 60 dropped the crate.** The measured handle displacement was no larger one second later in just 16 of the 60 attempts. A one-time adjustment of a target often failed to move the actual grasp closer. Continuous feedback, release and regrasp, or other maneuvers remain untested.

We also transferred the six saved damaged and intact states in the [matched follow-up](DELAYED.md) from 1,600 Hz to 800 Hz. All 30 damaged follow-ups again dropped their cargo. All 30 intact follow-ups again delivered. This tests how a given grasp evolves. It does not show that both integration rates create it with similar frequency.

[All interruption times](data/interrupt-times.csv) · [Arm adjustments](data/interrupt-arms.csv) · [Figure data](data/response-window.csv) · [Rate transfers](data/rate-delayed.csv) · [Protocol 07](../../studies/warehouse/protocol-07.md) · [Protocol 08](../../studies/warehouse/protocol-08.md)
