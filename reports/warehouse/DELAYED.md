# The robot resumed walking. Which actions could still save the crate?

**Beyond Recovery · matched case study · 17 December 2026 IST**

> **Contact warning.** A [physics audit](CONTACT.md) found that a foot could penetrate a thin tile and be squeezed between its underside and the floor. These original replays describe that simulator. The tile results cannot establish how a real change in traction affects recovery.

**Earlier action worked.** [Changing the response time](INTERVENTION.md) saved all five stronger-grip deliveries at first progress, one at confirmation and none at the first later decision. [Changing the buried tile geometry](CONTACT.md) prevented the original loss.

At three matching points on the same delivery route, the robot was upright and still carrying the crate. After one initial response, **0 of 30** follow-ups delivered. After a different response to the very same push, **30 of 30** delivered. No second push was applied.

[Watch the 31-second replay](media/beyond-recovery-delayed-drop.mp4) · [Inspect all 60 outcomes](data/delayed-actions.csv) · [Read the case protocol](../../studies/warehouse/protocol-05.md)

![Both histories at the same three points on the route, with the handles highlighted](media/grip-comparison.jpg)

## What happened

The G1 was carrying a free 2 kg crate on a 47.25 m route. In this 1,600 Hz dry-floor example, a 200 ms push began 80 ms before the near marker. Ordinary continuation delivered. A negative body Y request for 1.5 s followed by a 1.5 s stop left the robot against shelving. It freed itself, progressed 0.5 m and met the hand-load, height and balance criteria **49.36 s** after the push began. All those conditions persisted through **50.36 s**.

The robot then rounded the corner. The crate dropped at **82.20 s**. Between first resumption and the drop the pelvis never tilted past 9.1° in the saved samples. The robot advanced 3.60 m. Both hands registered over 1 N in only 69.3% of the samples in that interval. The 14 arm and 14 finger joint targets remained unchanged throughout carry. The joints themselves moved.

![Measured progress, pelvis and cargo orientation, and intermittent hand load](figures/delayed-loss.png)

## Hold route progress constant and try again

The two histories shared the entire state immediately after the same 36 N s pulse. At each of three later locations, we saved both histories, including the shorter time remaining after the shelf encounter. The largest difference in projected route progress was 1.78 mm. The two histories reached those locations roughly 42 seconds apart. They differ in pose, contacts, elapsed time and controller memory.

After 0.20 s of observation at each checkpoint, we tried continuing, stopping, backing up and two lateral commands. We repeated each command with increased finger flexion. Only the original, released and stable dispatch-table placement before the 900 s deadline counts as a success.

Each pair below gives the displaced grasp first, then the intact comparison. Shift is the larger of the two changes in handle location relative to its own palm since before the push.

| Route progress | Time after push | Handle shift | Displaced grasp delivered | Intact grasp delivered |
| --- | ---: | ---: | ---: | ---: |
| 30.70 m | 50.58 / 8.58 s | 75.5 / 0.6 mm | 0/10 | 10/10 |
| 32.00 m | 61.06 / 19.04 s | 82.1 / 0.2 mm | 0/10 | 10/10 |
| 33.60 m | 77.86 / 35.44 s | 99.0 / 0.7 mm | 0/10 | 10/10 |

At the final checkpoint, the left fingers and wrist registered no normal contact load on the crate. The simulator link named `left_elbow_link` registered about 18 N, while the right wrist registered about 27 N. These are sums of normal contact loads. Vertical support and human arm anatomy cannot be inferred from them. [Exact contact snapshots](data/contact-snapshots.json)

## More finger flexion changed the timing

At the first checkpoint, time to drop increased from 31.62–32.86 s to 43.08–45.40 s. Matching movement commands one by one, the average added time was **11.37 s** at the first checkpoint, **5.26 s** at the second, and **-0.02 s** after the corner.

A retention test ending anywhere between 32.86 and 43.08 seconds after the first checkpoint would show a perfect split. At **35 seconds**, for example, all five unchanged grips had dropped the crate. With more flexion, all five robots were upright, with the crate bottom over 0.80 m high, no outside support and at least one hand loaded. **All five eventually lost it.** We chose this cutoff after examining the drop times. [Recorded 35-second measurements](data/delayed-audit.json)

![Seconds to drop for the same movement command with and without increased finger flexion](figures/flexion-intervals.png)

## What this establishes

This is one selected history pair, two original responses and six saved states. The 60 follow-ups include six deliberate continuations that reproduced their original endings. They share a single initial condition. The result limits what these commands can accomplish after the observed loss of grasp. A different arm movement, earlier action, grasp controller or numerical setting could change it.

The warning threshold is imperfect. In the [timing survey](TIMING.md), 97 continuations passed the one-second check. Of the 7 with handle movement above 40 mm, 5 still delivered. The test on [fresh starts](../../studies/warehouse/handle-plan.md) uses a threshold fixed before those observations. The [interruption and arm experiment](../../studies/warehouse/protocol-07.md) and [integration-rate comparison](../../studies/warehouse/protocol-08.md) directly challenge the limits of this case.

## Audit trail

Both initial histories replayed exactly through their terminal state. Positions, velocities, controls, joint targets and requested velocities matched at all 2,356 and 4,742 saved samples. The six native state digests, 60 follow-up traces, requested commands and terminal states were checked after transmission. The video uses recorded positions with two cameras and a variable playback speed printed on every frame. The turquoise highlight and hidden outer walls affect display only.

[State table](data/delayed-states.csv) · [Numerical summary](data/delayed-summary.json) · [Integrity checks](data/delayed-audit.json) · [Raw sampled measurements](data/delayed-loss-trace.csv) · [Prior work](RELATED.md)
