# The floor model erased an apparent loss of recovery options

**20 matched starts · 17 December 2026 · G1 warehouse simulation**

Every one of the **177 original near-tile failures became a successful delivery** when we extended the bases of eight tiles and made their contacts firmer. None of the 223 successes was lost. All 400 continuations still contacted the tiles. The new result rules out the original test as evidence that reduced traction alone removed useful responses. This configuration is also too easy for estimating how much traction matters.

| Simulated support | Dry, out of 200 | Low traction, out of 200 | Mean dry advantage, commands out of 5 | Starts favoring dry |
| --- | ---: | ---: | ---: | ---: |
| Original, shallow | 141 | 82 | 1.475 | 18 of 20 |
| Deeper and firmer | 200 | 200 | 0 | 0 of 20 |

Each start contributes both integration rates and all five movement commands on each surface. The two rates are repeated tests of that start. The change in the mean dry advantage was −1.475 commands, with a paired 95% bootstrap interval from −1.950 to −1.025 over 20 starts. All 20 new differences were zero. Resampling those zeros cannot measure the risk of losing a command on an unseen start.

## What we held fixed

- All 80 unpushed controls reproduced the original physical endpoint. We copied the full solver, controller and task state, including the elapsed time. No trial or start was replaced.
- For every pushed continuation, the complete physical state at the end of the 200 ms, 36 N s pulse matched the original. Sampled motion before tile contact and first loaded contact time matched in all 400. The tile tops, footprints and friction remained fixed within each old and new pair.
- We checked the original release and placement criteria through the 900 s task deadline. Each of the five commands delivered in all 80 of its tests across the two rates and two traction settings. No ranking of these commands is possible here.

The [contact audit](CONTACT.md) found opposing vertical reactions on a single toe in 246 of 400 original trials within the first 200 ms of loaded contact. We saw zero during the complete 12 s monitored window on the firmer tiles. The largest loaded foot-sphere penetration there was 4.66 mm. A monitored tile load peaked at 10.86 kN. These checks establish a change in the numerical mechanism. They do not calibrate the simulator to a real floor.

## Reaching a damaged state and recovering from it are separate questions

Across the 140 actions in the single-start timing survey, deliveries increased from 89 to 140. All 28 unpushed checks matched. This removed the [original delayed drop](DELAYED.md) as well.

We then changed the floor **after** loading six later checkpoints, including the displaced grasp. All 30 attempts from the damaged history still dropped the crate. All 30 from the intact history delivered. All 60 agreed throughout the 200 ms delay. In 58 cases the entire recorded trajectory and terminal physical state matched exactly. The two exceptions both requested negative body Y from the first intact checkpoint, one with each grip. They encountered a tile again 1.62 s into the continuation. Both still delivered. This distinction explains why a rescue experiment can reproduce even if the original failure becomes hard to generate.

[Original comparison](REPLICATION.md) · [Design](../../studies/warehouse/protocol-10.md) · [All controls and actions](data/firm-replication.csv) · [Matched banks](data/firm-replication-banks.csv) · [Intervals and contact checks](data/firm-replication.json) · [Timing survey](data/firm-timing.json) · [Later states](data/firm-follow.csv)
