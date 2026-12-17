"""Intervention restricted to handle compliance or future timestep in each numerical control."""
from __future__ import annotations

from load_design import roster as single_roster
from repeat_design import FILES as REPEAT,roster as repeated_roster

PLAN="protocol-15.md"
FILES=("grip_design.py","grip_trials.py","grip_model.py",*REPEAT)
SETTINGS=("rate","handles")
MODES=("development","test","repeat")
REF=(.004,1.)
IMP=(.97,.995,.001,.5,2.)
ORIGINAL_REF=(.02,1.)
ORIGINAL_IMP=(.9,.95,.001,.5,2.)


def roster(mode):
    if mode not in MODES:
        raise ValueError(mode)
    if mode=="repeat":
        return [(s,h,"handles") for s,h in repeated_roster()]
    return [(s,h,setting) for s,h in single_roster(mode) for setting in
            (SETTINGS if mode=="development" else ("handles",))]


def single(s,h,setting,hand,f):
    return f"s{s}-{h}-{setting}-{hand}-{f:03d}n"
