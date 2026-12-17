# Warehouse continuation study, stage 1

Written 2026-12-16 UTC before new single-floor outcomes. This is a local time-stamped protocol, not a third-party registration. It is exploratory. The archived December audit motivated every choice here, including the historically sensitive surface and push.

## Question and qualification

Can one change the number of ways to **finish the original delivery** by a choice made before a perturbation? First separate loss in this fixed response set from failure of the unassisted controller, a temporary interruption and a failed placement.

Use the archived G1-43 warehouse, GEAR-WBC lower body, simulator-state IK hands, free 2 kg handled crate, 47.25 m nominal route and unchanged 900 s clock. No teleport, weld, reset after pickup or extra time. Same handling, 1 cm placement inset and 3 s stable release. The robot may stand on the original flat ground only, with the optional overlapping slope surface disabled at initialization and during restore. Eight shallow tiles stay in their last declared location (15 cm toward the aisle), matched priority 3 and contact dimension 3. Compare sliding coefficient 0.10 with 1.00, uncalibrated simulation conditions. This is an intentionally severe stress test, not a measured warehouse exposure.

First run seed 1 at 800 and 1,600 Hz in both worlds from pickup, with 50 Hz policy/task and 200 Hz joint control. Initial root x/y and yaw vary as in the historic protocol. Require sustained unsupported bilateral lift through handoff, real final placement and exact full-state replay to completion. Check compiled model hash, collision masks, policy and controller state, task, history, source files and clocks. Compare the two materials at a given rate only if robot and controller state match before contact. Different integration rates produce different gait states. Report these as separate robustness checks, never independent seeds. No successful baseline selection by retry. Archive every failure.

## Fixed comparisons

From the same trajectory, sample the northbound segment at first reaching y = 13.80 m (before the strip), 14.27 m (near the strip) and 16.20 m (past it). Use the original mission trigger convention and record the actual positions. A same-heading upstream state is a better control than the historical early checkpoint mid-turn. Compare a 36 N s horizontal push toward the strip, fixed world +X, applied at the pelvis for exactly 0.20 s (180 N). The world direction avoids changing the impulse with posture. This differs from older body-axis interventions. Keep all five after-push commands in their *original body frame*. Use integer ticks for both force and response duration. Run every command near the strip in both materials at each rate, and before and past the strip in the low-traction world. Require a no-force continuation control for each tested state. No-push comparisons that share the same uninterrupted suffix must still verify exact replay. Where useful for interpretation run the no-push responses as controls, distinct from ordinary replay.

1. Continue the ordinary mission.
2. Issue a stop command for 2 s, then resume.
3. Command a 0.1 m/s backstep for 1.5 s then stop for 1.5 s.
4. Command +0.1 m/s body Y for 1.5 s then stop for 1.5 s.
5. Command −0.1 m/s body Y for 1.5 s then stop for 1.5 s.

A requested velocity is not a measured step. These are five command interventions on one controller, not independent policies. Compare the very same onset and force across commands. Check actual traction contacts, wall contacts and whether responses diverge before failure.

## Decision before impact

Branch from the upstream state, target a line 10 cm farther from the tiles (toward the wall) until y = 14.27 m, then revert to the identical mission controller. Freeze the first control instant at this progress, regardless of speed, gait or time. Record added time, cross-track motion, wall/shelf contacts, gait and speed. Qualify the entire unpushed alternative and exact replay before scoring. Compare the same five actions and same 36 N s push at both resolutions. A gain from this line is a total effect of a feasible task choice, which includes changes in pose and gait. A matched dry control, oppositely directed push, phase variation and new seeds are needed before interpreting a gain as preserving foothold space or generalizing. If the offset touches the wall, retain and flag that as a separate explanation. A failure to qualify the alternative is an engineering result.

## Endpoints

Primary per state and specified disturbance is the number K of the five commands completing the physical placement in time. K = 0 means the tested responses all failed. Existence of an option is an offline upper bound only. A physically strong loss requires actual fall or dropped cargo for all five, with a successful matched no-push task and at least one success in the comparison state. Also show unassisted completion and physical failures separately. Report timeout and placement failures at the original deadline without labeling them physical impossibility. Count first resumed progress separately (at least 0.5 m along route after the intervention, tilt under 20°, unsupported crate bottom over 0.5 m, both hands over 1 N). Use the task's fall continuation. Technical faults are excluded with reason and must never enter a denominator as failures. Do not pool responses, checkpoints, materials or integration rates as independent observations. A threshold search after these conditions requires a separate declaration. Held-out evaluation requires a separate plan fixed before its outcomes.
