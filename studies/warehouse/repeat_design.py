"""A fixed pair of load events on new starts. No outcome-dependent assignments."""
from __future__ import annotations

from hashlib import sha256

PLAN="protocol-14.md"
FILES=("repeat_design.py","repeat_trials.py","load_audit.py","load_trials.py","load_design.py",
       "controls.py","run_parent.py","support_model.py","verify_parents.py","grasp.py","preparation.py")
SEEDS=tuple(range(400,424))
RATES=(800,1600)
INITIAL=(0,100)
HANDS=("ordinary","early")
SITES=("early","late")
LOADS=(100,120)
MOVES=("continue","stop")
LEVELS={"first":16.20,"early":16.84,"late":.30}


def threshold(s,site):
    if s not in SEEDS or site not in LEVELS:
        raise ValueError("unplanned history")
    start=400+(s-400)//6*6
    order=sorted(range(start,start+6),key=lambda i:sha256(f"br-repeat/{site}/{i}".encode()).digest())
    return LEVELS[site]+.07*(order.index(s)+.5)/6


def wrench(site,force):
    if site not in LEVELS or force not in (INITIAL if site=="first" else LOADS):
        raise ValueError("unplanned disturbance")
    torque=-.13*force
    return (0.,0.,-float(force),torque if site=="late" else 0.,0. if site=="late" else torque,0.)


def roster():
    return [(s,h) for s in SEEDS for h in RATES]


def start_name(s,h):
    return f"s{s}-{h}-low"


def history_name(s,h,first,hand):
    return f"s{s}-{h}-{first:03d}n-{hand}"


def trial_name(s,h,first,hand,station,force,move,grip):
    return f"{history_name(s,h,first,hand)}-{station}-{force:03d}n-{move}-{grip}"


def responses(hand):
    if hand not in HANDS:
        raise ValueError("hand")
    for action in MOVES:
        for grip in (("hold","tighten") if hand=="ordinary" else ("hold",)):
            yield action,grip
