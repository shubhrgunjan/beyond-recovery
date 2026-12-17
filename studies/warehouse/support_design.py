"""Roster for the support sensitivity study. No outcomes or simulator imports."""
from __future__ import annotations

from controls import ACTIONS

PROTOCOL="protocol-10.md"
SETTINGS=("firm","deep")
INPUTS=("support_design.py","support_model.py","support_trials.py","floor_audit.py",
        "fork.py","contact.py","controls.py","verify_parents.py","run_parent.py","gates.py")


def matrix(mode):
    if mode=="timing":
        for n in (-4,0,-12,-8,4,8,12):
            mark="near"+(f"{n:+03d}" if n else "")
            for hz in (1600,800):
                for mat in ("dry","low"):
                    yield f"s001-{hz}-{mat}",mark
    elif mode=="replication":
        for seed in range(100,120):
            for hz in (800,1600):
                for mat in ("dry","low"):
                    yield f"s{seed}-{hz}-{mat}","near"
    else:
        raise ValueError(mode)


def uid(parent,mark,a=None):
    return f'{parent}-nominal-{mark}-{"+36" if a else "+0"}-{a or "continue"}'


def actions(parent,mark):
    # Inspect both known first responses early, without changing the full roster.
    if parent=="s001-1600-dry" and mark=="near-04":
        return (None,"lateral_negative","continue",*ACTIONS[1:-1])
    return (None,*ACTIONS)
