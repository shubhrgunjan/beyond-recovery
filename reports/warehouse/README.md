# Can the robot still handle the next problem?

Imagine carrying a heavy box. You stumble, catch it, and keep walking. Your grip is worse now. You might still get the box to the table, but what happens if someone bumps you again?

That is the question behind Beyond Recovery. We want to find the moment when a robot can still finish an easy trip, but has fewer ways to save the delivery if the next thing goes wrong. Ultimately we want the robot to recognize that risk early enough to do something about it.

## How we test it

We use a simulated humanoid carrying a 2 kg crate. We can save the whole robot and its surroundings, rewind to that instant, and try another response. For instance, we can keep walking, stop briefly, or tighten the grip. Every attempt has to reach the table, release the crate and leave it upright and stable for three seconds. Getting back on its feet or walking a few more metres earns no credit on its own.

## What we know

- **The floor fooled us.** Near a rough patch the robot finished 223 of 400 attempts. Its simulated toes could get caught *under* the floor tiles. After changing the support underneath those tiles and making the contacts firmer, the same pushes and responses produced 400 of 400 deliveries. That experiment no longer supports a claim that low traction took away the robot's options.
- **Timing is worth testing.** In one incident caused by the original setup, tightening the grip as walking resumed worked with all five movement choices. Waiting a second left just one. [Watch the same walk side by side](media/one-second.mp4). This is one unusual example. It gives no general one-second rule.
- **The problem can show up much later.** We briefly pulled down on one side of the crate after the robot passed the tiles. In a small first test, two attempts looked fine while walking but failed at the table more than two minutes later. All three failures, including one quick drop, occurred at the finer simulation step. That makes the way the simulator models contact a live concern. [Compare the two directions of crate tilt](CALIBRATION.md).

## The test that matters most

Start twice from the same saved moment. Give one version a jolt to the crate and leave the other alone. First check that both can finish the trip without further trouble. Now repeat both trips with another jolt at the same point on the route.

| What we observe | What we can say |
| --- | --- |
| Both still have the same successful responses | No evidence of lost options in that comparison |
| The robot that got the first jolt has fewer successful responses | Some options have disappeared |
| Only the untouched robot has any successful response | The first jolt removed every option we tried |
| Tightening the grip earlier improves actual deliveries | We have a candidate way to prevent the loss |

We test the same starting conditions with two different physics time steps and check the way the hand contacts the crate. A result that disappears when the physics settings change is weak evidence about a real robot.

## Evidence

[Illustrated report](../../output/pdf/beyond-recovery-evidence.pdf) · [Floor comparison](SUPPORT.md) · [Why the original test misled us](CONTACT.md) · [One-second example](INTERVENTION.md) · [Calibration data](data/load-development-actions.csv) · [When to build](../../studies/warehouse/decision.md) · [Two-jolt test plan](../../studies/warehouse/protocol-14.md) · [Methods](../../studies/warehouse/README.md)
