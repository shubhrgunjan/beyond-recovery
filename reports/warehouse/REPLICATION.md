# The original 20-start result and the fault that changes its interpretation

**Beyond Recovery · 17 December 2026 · TwinBench G1-43 warehouse simulation**

[Illustrated checkpoint](../../output/pdf/beyond-recovery-evidence.pdf) · [Contact audit](CONTACT.md) · [Timing of the intervention](INTERVENTION.md) · [Study design](../../studies/warehouse/protocol-04.md)

All 80 pickup-to-placement controls delivered. All 80 suffix replays exactly recovered their recorded terminal state. The 800 pushed continuations include four conditions at each of 20 randomized starts, both physics rates and five possible responses. There were **no missing outcomes**. The two rates describe different numerical histories of the same start.

**The original simulator showed a large loss of useful responses close to the tiles. The causal interpretation failed a contact check.** Within 200 ms of first loaded tile contact, at least one toe was being squeezed under a tile in 246 of the 400 near-tile continuations, spanning all 20 starts. Those 246 included 160 of 177 failures and 86 of 223 successes. The complete counts stay in the record. Removing these observations would condition on a consequence of the treatment.

![Successful responses at all four locations and surfaces, split by start and numerical rate](figures/paired-starts.png)

## What the controller could still do

K counts the successful responses out of five for a single saved state. Each response had a 200 ms, 36 N s push toward the strip and the original deadline. A success requires carrying the free 2 kg crate all the way to dispatch, releasing it and satisfying the stability checks. A trial got one push, at one marked location. We never combined three disturbances on a single trajectory.

| Location and surface | 800 Hz | 1,600 Hz | Delivered / actions | Mean K |
| --- | ---: | ---: | ---: | ---: |
| Before, low traction | 100 | 100 | 200 / 200 | 5.000 |
| Near, low traction | 41 | 41 | 82 / 200 | 2.050 |
| Near, dry | 72 | 69 | 141 / 200 | 3.525 |
| Past, low traction | 100 | 100 | 200 / 200 | 5.000 |

All 200 matched dry and low-traction pairs had the same complete state after the push, the same sampled motion through the preceding frame, and first contact with the same right foot at the same time and position. Both surfaces succeeded in 71 pairs. Only dry succeeded in 70, only low traction in 11, and both failed in 48.

Averaging over both rates inside each start, the **dry minus low difference was 1.475 commands**. The paired 95% interval was 1.025 to 1.950 using 20,000 bootstrap resamples of starts. Eighteen starts favored dry, one favored low traction and one tied. The descriptive two-sided sign test gives p = 0.000076. At 800 Hz the mean difference was 1.55, and at 1,600 Hz it was 1.40. Counting placement misses and timeouts as successes on either side would move the difference within 1.40 to 1.55. No statistical interval here accounts for contact-model error.

The decrease from the mean of the two flanking positions to the near position was 2.95 commands, interval 2.525 to 3.350. This compares three different states along one route. The test does not separate travel time from pose, velocity or surrounding geometry.

## Losing some choices was much more common than losing all five

In three starts the low-traction surface produced five physical failures at one rate with at least one dry success. **None of the three reproduced that result at both rates.** A reversal to five physical failures on dry never occurred.

| Start | Dry K at 800 Hz | Low K at 800 Hz | Dry K at 1,600 Hz | Low K at 1,600 Hz |
| --- | ---: | ---: | ---: | ---: |
| 101 | 4 | 1 | 3 | 0 |
| 107 | 3 | 0 | 3 | 1 |
| 110 | 4 | 0 | 4 | 4 |

The 40 low-traction states included 37 with at least one possible delivery. Only 15 delivered under ordinary continuation. A two-second stop, chosen from the separate timing study, delivered in 27. It saved 14 ordinary failures and lost two ordinary successes. Its paired gain was 30 percentage points, interval 12.5 to 47.5. The velocity-sign rule also delivered in 27. No rule could use the 37 hindsight successes without correctly identifying which action would work. On dry tiles the preselected positive body Y request delivered in 33 of 40 versus 30 under ordinary continuation. The paired interval for that gain spans −7.5 to +22.5 percentage points.

## Walking looked better than delivery

Of the 800 trials, 623 delivered, 117 ended in the simulator fall state, 54 dropped the crate, four timed out and two missed final placement. Of the 177 failures, 100 passed the first progress check. Requiring a full second of continued progress reduced that number to 26 and rejected one valid delivery. Those 26 included 18 falls, three drops, three timeouts and two placement misses.

The separate 40 mm handle warning had poor discrimination on the 17 starts set aside for that diagnostic. Among 554 continuations that passed the one-second check, it flagged ten. Nine of the ten delivered and the other missed final placement. No drop met the five-second delay and no-fall criteria for the selected case in this subset. We cannot estimate sensitivity to that specific loss. The warning should not control the robot on this evidence.

## What changed after the audit

The [complete comparison on deeper, firmer tiles](SUPPORT.md) changed all 177 near-marker failures to successful deliveries. Dry and low traction each delivered 200 times in 200 attempts. All 80 controls matched the original unpushed endpoints. The average difference in count fell to zero. The original result is specific to the support model.

[Every action](data/replication.csv) · [Response groups](data/replication-banks.csv) · [Paired outcomes](data/replication-pairs.csv) · [Per-start differences](data/replication-seeds.csv) · [Summary and intervals](data/replication-summary.json) · [Sensitivity](data/replication-details.json) · [Contact counts](data/replication-floor.json) · [Handle warning](data/handle-positions-summary.json) · [First dry retest](data/firm-timing-dry.json)
