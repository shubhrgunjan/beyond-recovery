"""Timing comparison on a single selected history, including earlier reference outcomes."""

from controls import ACTIONS

PLAN="protocol-11.md"
SPLITS=(*range(2468,2539,5),2539)
ANCHORS=(2468,2518,2539)
SOURCES=("window_design.py","window_trials.py","controls.py","preparation.py","grasp.py","gates.py",
         "arm_trials.py","arm_design.py","rate_trials.py","rate_design.py","delayed.py","run_parent.py",
         "verify_parents.py","support_model.py")
RATES=(800,1600)


def roster():
    for tick in SPLITS:
        for grip in (("flexion","unchanged") if tick in ANCHORS else ("flexion",)):
            for action in ACTIONS:
                for hz in RATES:
                    yield tick,hz,grip,action


def uid(tick,hz,grip,action):
    return f"t{tick:04d}-{hz}-{grip}-{action}"


def reuse(tick,hz,grip,action):
    if hz==1600 and tick in ANCHORS:
        if tick==2539:
            return "delayed",f"lateral_negative--resumed--{grip}--{action}"
        return "interrupt",f"t{tick:04d}--none--{grip}--{action}"
    return None
