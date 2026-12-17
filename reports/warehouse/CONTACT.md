# A foot was getting trapped under the tiles

**Beyond Recovery · native contact audit · 17 December 2026 IST**

In the [one-start timing experiment](TIMING.md), 49 of the 51 failed deliveries showed a simulator artifact within the first 200 ms of touching the tiles. It also appeared in 32 successful deliveries. This invalidates a simple interpretation of the original experiment as evidence that slipping caused the losses.

## What the raw loads concealed

The robot model has four collision spheres of 5 mm radius on each foot. The eight test tiles are shallow boxes, between 5 and 15 mm thick, sitting on an active floor plane. Under the original soft contact settings a toe could penetrate a box far enough for the closest surface to become the underside. The box then pushed the toe **down**, while the floor pushed the same toe **up**. The old logger recorded the magnitude of each normal load, which conceals its direction in world coordinates.

![Upward and downward loads across the same right toe sphere, with a section through the tile](figures/toe-forces.png)

At 0.60 s after this push started, the sphere center lay 4.62 mm below the nominal floor. On that sphere, +933.19 N from the floor and −836.61 N from the tile sum to +96.58 N vertically. Summing the absolute values would give 1,769.81 N. The horizontal friction on these contacts can affect the motion even when much of the vertical load cancels. The values are specific to this numerical model. [Series at 1,600 Hz](data/toe-forces.csv)

## How often did this happen?

We counted a trial if a single sphere simultaneously carried opposing tile and floor reactions in a physics step during the first 200 ms after loaded tile contact. Both normal forces had to exceed 1 mN and point within about 26 degrees of the relevant vertical direction. The median affected duration among positive trials was 192.5 ms out of 200 ms. Every affected trial had a **net downward** vertical impulse from all tile contacts on foot spheres over that interval.

| Original timing survey | Affected / total | Delivered when affected | Delivered otherwise |
| --- | ---: | ---: | ---: |
| Dry, 800 and 1,600 Hz | 38 / 70 | 24 / 38 | 32 / 32 |
| Low traction, 800 and 1,600 Hz | 43 / 70 | 8 / 43 | 25 / 27 |
| Both settings | 81 / 140 | 32 / 81 | 57 / 59 |

Of the 70 matched commands, 36 had this problem on both surfaces, 25 on neither, seven on low traction only and two on dry only. Changing friction can change whether the problem appears. Filtering out the affected trials would select on something that happens **after** the intervention. The valid comparison repeats the full set with different contact models, keeping the original results visible.

The [delayed drop in the movie](DELAYED.md) showed opposing contacts for 10.953 seconds in the first 12 seconds after the push, starting at 0.501 seconds. The matched successful history showed none in that window. The later comparison of saved grasp states remains informative about those states. The original foot contact makes the route into that situation suspect.

## Checks and limits

The replay reproduced 66,178 individual recorded contact rows and 5,126 sampled frames through the early windows of the 140 continuations. After orienting each contact force onto the moving body, the summed external contact vector agreed with the robot and crate's combined free-joint translational constraint forces to within 1.4 × 10⁻¹² N per component. These are two ways to read the same simulator, so agreement checks the signs and bookkeeping. It cannot validate the physical contact law. [MuJoCo contact conventions](https://mujoco.readthedocs.io/en/stable/computation/index.html#contact) · [Contact parameter selection](https://mujoco.readthedocs.io/en/stable/modeling.html#contact-parameters)

This is distinct from the [two older missions with an extra floor](AUDIT.md). A single active floor and exact state replay are necessary checks. They did not detect the shallow-box problem.

Two follow-ups keep the tile tops, footprint, friction settings, controller, forces, deadline and native starting states. One extends the tile bases 10 cm below the floor. Another also increases the stiffness of just those tiles. The geometry-only control can still share upward support with the plane beneath a tile. Neither configuration is a calibrated model of a real warehouse.

[Design](../../studies/warehouse/protocol-10.md) · [Native replay and force calculation](../../studies/warehouse/floor_audit.py) · [Early checks per trial](data/timing-floor.csv) · [Summary](data/timing-floor.json) · [Four extended replays](data/floor-examples.csv)

## Replication and the buried-face control

In the [20-start replication](REPLICATION.md) the opposing contacts occurred in 246 of 400 near-tile actions. That included 160 of 177 failures and 86 of 223 successes. The summed reaction check agreed within 2.3 × 10⁻¹² N. [All 400 force checks](data/replication-floor.csv)

For the selected delayed loss we preserved the native pre-push state, visible tile heights, friction, controller, timing and identical command. The geometry-only change extended the bottom of the tiles to 10 cm below the floor. A further change made just these tiles stiffer. Both unpushed replays matched the original physical endpoint.

| Support at the same dry incident | First tile contact | First shelf contact | First progress | End |
| --- | ---: | ---: | ---: | --- |
| Original | 0.494375 s | 1.24125 s | 49.36 s | Dropped |
| Deeper bases only | 0.494375 s | 1.20750 s | 11.08 s | Delivered |
| Deeper and firmer | 0.494375 s | 1.09375 s | 12.24 s | Delivered |

The robot still hit shelving in both successful replays. No opposing foot contacts occurred in either repaired replay during the first 12 s. Maximum penetration of a loaded foot sphere was 14.24 mm in the deeper-only version and 2.09 mm in the firmer one. Removing the downward reaction is an improvement. The residual penetration still needs care. [Run identities, forces and terminal evidence](data/support-case.json)

Across all 20 starts on the deeper and firmer support, the commanded push still produced tile contact in all 400 trials. **Every one delivered.** No recorded foot sphere had opposing vertical reactions on the two surfaces. [Complete paired retest and remaining contact limits](SUPPORT.md)
