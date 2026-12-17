# The crate can lean just as far and still be fine

**Which end goes down could matter.** In one trip the robot carried the box with its far end about 44° up. In another it was about 45° down. Both robots kept walking, both reached the table, and only the first put the box down upright. These are two different starts under the same load. The pictures come from the recorded simulation poses.

![Two 1,600 Hz runs at 12 seconds and at the table. The same end slopes up on the successful carry and down on the missed placement.](media/crate-slope.jpg)

## What happened in the pilot

The robot carried a 2 kg crate. After it passed the repaired floor we briefly pulled down on one side of the crate for a fifth of a second. The robot kept walking with its usual grip. The six starting positions were replayed at two physics update rates. Each row reuses those starts.

| Downward force | Delivered at 800 updates per second | Delivered at 1,600 updates per second |
| --- | ---: | ---: |
| 20, 40, 60, 80 or 100 N, each tested separately | 6 / 6 at each force | 6 / 6 at each force |
| 120 N | 6 / 6 | 3 / 6 |

At 120 N, one box dropped after 0.72 seconds. Two trips passed the sustained walking check in under four seconds, then failed placement **154.86 and 156.70 seconds** after the jolt. Both boxes rested on their sides. One hand still pressed on the box in the first case. No robot fell. The results cover a deliberately imposed load in simulation.

## A candidate warning

Imagine painting a dot on the end of the crate that normally rides higher. Twelve seconds after the jolt, is that end pointing down by more than 30°? We chose the time, direction and cutoff *after* looking at these examples. Of the twelve 120 N trips, eleven were still carrying the box by then. The quick drop had already happened.

| Warning at 12 seconds | Later failures flagged out of 2 | False alarms out of 9 deliveries |
| --- | ---: | ---: |
| Usual high end pointing down by more than 30° | 2 | 0 |
| Crate tilted more than 30° in any direction | 2 | 4 |
| Either handle shifted more than 40 mm in the palm | 2 | 5 |
| Never warn | 0 | 0 |

The warning preceded the recorded failures by 142.86 and 144.70 seconds. That is time until the simulator declared failure. There is no evidence yet that the robot could have fixed the grip for that long. A rule chosen from just two misses can easily look better than it is.

## What could invalidate it

All three failures occurred at the finer simulation step. In the first missed placement a simulated thumb and handle overlapped by **9.25 mm** 0.34 seconds after loading. The two rates came from different walks, so this alone cannot isolate the cause. A separate check changes only the future physics rate or the stiffness of the six handle contacts on identical saved states.

We verified the first 12 seconds of each of the 72 trials against a separate replay, up to termination for early exits. Grouping motors by their names corrected an earlier diagnostic that grouped them by position in the array. At least one arm motor reached its effort limit on 43 trials. No finger motor hit its limit. A motor reaching its limit does not on its own explain a miss.

The force selection rule chose 120 N. The [warning test](../../studies/warehouse/orientation-plan.md) holds back the first test start because some of its outcomes were already visible when we wrote the rule. The remaining 23 starts will show how often the warning fails on new trips. A separate [two-jolt test](../../studies/warehouse/protocol-14.md) asks whether there are fewer ways to recover while a normal finish is still possible.

[All 72 trials](data/load-development-actions.csv) · [12 controls](data/load-development-controls.csv) · [Contact pairs](data/load-overlap.csv) · [Orientation readings](data/orientation-calibration.csv) · [Warning counts](data/orientation-calibration.json) · [Force choice](data/load-choice.json) · [Protocol 13](../../studies/warehouse/protocol-13.md) · [Physics controls](../../studies/warehouse/protocol-15.md)
