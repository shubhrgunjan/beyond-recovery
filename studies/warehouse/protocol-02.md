# Matched-state timestep check

Declared 2026-12-16 UTC after seed 1's two primary low-traction banks and before starting crossed-rate continuations. These are numerical diagnostics, not additional mission seeds.

The ordinary approach at y = 14.27 m produced three successes at 800 Hz and zero at 1,600 Hz. Before the push, world lateral pelvis velocity was −0.077 m/s in one and +0.154 m/s in the other. The full trajectories differ in more than the integration step.

Cross the **same two native states** with the two physics rates. For the low-traction ordinary line, retain the ten already executed same-rate cases. Take each complete saved native and controller state from the same stage 1 fork. Change only the timestep and the simulation tick counter needed to preserve elapsed time and control phase. Check binary model equivalence after accounting for timestep, exact native arrays, identical controller, policy history and task, and cadence. Preserve original simulation time, warm start, command and 900 s clock. No retiming of an earlier trajectory, joint resetting or state projection.

For each crossing first require a full successful zero-push continuation under that rate. If this fails, report it as a failed diagnostic control. A crossed trajectory need not reproduce the original terminal state at a different rate. Then run all five commands at +36 N s in the original horizontal world direction. Two zero controls and ten new disturbed runs. Record all endpoint changes. Invariance by starting state would support sensitivity to the state reached under the original rate. Changes for identical starting states demonstrate numerical sensitivity. Neither outcome by itself establishes a specific gait mechanism or a physical threshold.
