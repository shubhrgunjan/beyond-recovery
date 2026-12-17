# What would be a research contribution here?

**Literature check · 17 December 2026 IST · selected primary papers**

A robot can stay upright and still fail to deliver a box. Prior work already shows that distinction. The interesting question is more specific. **At an apparently successful point in a delivery, which remaining actions can still complete it? Can a decision made before a disturbance improve the outcome of a response the robot can actually choose?**

## The closest comparison

[Workhorse, section V-B and figure 8](https://arxiv.org/pdf/2610.09117#page=7) shows a real G1 recovering during box transport. Its simulated comparison reports 100 pushed episodes per variant. With pushes the full system completed 64% of episodes and fell in 15%. A joint-command alternative completed 42% while falling in only 4%. Ranking those two by falls alone would reverse their order by task success. The tasks, objects, policies and disturbances differ from this warehouse study. Its percentages are not benchmarks for ours.

## Where similar ideas already exist

- **Planning for future responses.** [Lin, Righetti and Berenson](https://arxiv.org/abs/1909.09233) plan contact sequences accounting for alternative contacts and zero- or one-step capturability. [Recovery-guided model-based diffusion](https://arxiv.org/abs/2611.19775) uses predicted clearance under a recovery policy as a terminal planning signal. These papers make anticipation an existing idea. Our outcome includes continued manipulation and final release at a destination.
- **Detecting and repairing a failing carry.** [Pro-HOI](https://arxiv.org/abs/2603.01126) addresses slippage detection and regrasping on a G1. [FRAMES](https://arxiv.org/abs/2609.22538) monitors a sequence of whole-body skills and supports recovery after failure. A change in handle position can serve as a diagnostic here. Calling it an advance in perception would require comparing sensors, reaction times and ensuing success.
- **Using surroundings.** [RecoverFormer](https://arxiv.org/abs/2604.22911) predicts contacts that can assist balance recovery in simulation. A shelf can help the body regain support while leaving the cargo difficult to deliver. A matched history test can measure the joint outcome. It cannot attribute the effect to the shelf without an intervention on that contact.

## What evidence would change the conclusion?

Measure the change in the number of commands that succeed from precisely replayed states, including changes after visible recovery. Separately measure how often a fixed rule actually delivers. A change in the count alone can come from adding very similar commands. Even a reproducible count change may leave the best deployable response unaffected.

A stronger result would be an intervention decided before an incident that improves a fixed response on fresh starts and retains the gain under other directions, payloads and task controllers. The [prospective prevention test](../../studies/warehouse/protocol-06.md) addresses part of that requirement. It covers a single payload and one controller in an uncalibrated simulator. The selected papers bound our claims. A systematic novelty review remains open.
