"""Immutable timing grid and one-shot joint command for protocol 07."""
from __future__ import annotations

import numpy as np

from controls import ACTIONS, PUSH_TICKS, RATE, override

TICKS = (10,30,50,70,90,110,130,160,250,600,1250,2000,2250,2468,2518)
MARKS = ("resumed","straight","corner")
SCALES = {"half":.5,"full":1.}
FINGERS = ("unchanged","flexion")
HISTORY = "lateral_negative"


def timed(tick):
    if tick not in TICKS:
        raise ValueError("time not in protocol")
    return f"t{tick:04d}"


def delay(mark):
    if mark in MARKS:
        return PUSH_TICKS
    if mark in tuple(map(timed,TICKS)):
        return 0
    raise ValueError("unknown split")


def commands(mark,step,action):
    return override(step+PUSH_TICKS-delay(mark),action)


def arm_fraction(step):
    v = min(1.,max(0.,(step+1)/RATE))
    return v*v*(3-2*v)


def joint_change(error_local, rotation, jp, jr, start, lower, upper, scale):
    """Bound the goal in task space, then the joint request. These are target offsets."""
    err = scale*(rotation @ error_local)
    shift = err * min(1.,.06/max(1e-12,np.linalg.norm(err)))
    matrix = np.vstack([jp,.12*jr,.03*np.eye(7)])
    target = np.r_[shift,np.zeros(10)]
    change = np.linalg.lstsq(matrix,target,rcond=None)[0]
    lo = np.maximum(lower-start,-.18)
    hi = np.minimum(upper-start,.18)
    if (lo>hi).any() or (lower>=upper).any():
        raise ValueError("incompatible command limits")
    return shift, np.clip(change,lo,hi)


def roster(reuse=False):
    for m in [timed(t) for t in TICKS]+list(MARKS):
        for scale in (SCALES if m in MARKS else ("none",)):
            for fingers in FINGERS:
                if m==timed(PUSH_TICKS) and fingers=="unchanged" and not reuse:
                    continue
                for action in ACTIONS:
                    yield (m,scale,fingers,action)


def identifier(mark,scale,grip,action):
    return "--".join((mark,scale,grip,action))
