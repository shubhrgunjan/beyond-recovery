"""All matched integration-step tests, no outcome-based sampling."""
from __future__ import annotations

from controls import ACTIONS

PROTOCOL="protocol-08.md"
INPUTS=("rate_design.py","rate_trials.py","fork.py","contact.py","run_parent.py","controls.py",
        "gates.py","verify_parents.py","delayed.py","timing.py")


def opposite(hz):
    if hz not in (800,1600):
        raise ValueError("unplanned integration rate")
    return 2400-hz


def name(seed,hz,material):
    return f"s{seed:03d}-{hz}-{material}"


def alias(seed,hz,material):
    return f"{name(seed,hz,material)}-to{opposite(hz)}"


def code(seed,hz,material,action=None):
    return f'{alias(seed,hz,material)}-nominal-near-{"+0" if not action else "+36"}-{action or "continue"}'


def matrix():
    for seed in range(100,120):
        for hz in (800,1600):
            for material in ("dry","low"):
                yield seed,hz,material


def histories():
    for place in ("resumed","straight","corner"):
        for grip in ("unchanged","flexion"):
            for action in ACTIONS:
                for h in ("lateral_negative","continue"):
                    yield h,place,grip,action
