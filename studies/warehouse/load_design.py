"""Prespecified intervention, launch roster and development-only load choice."""
from __future__ import annotations

from controls import PUSH_TICKS, RATE
from preparation import DEV, TEST, RATES, trigger

PROTOCOL="protocol-13.md"
LEVELS=(20,40,60,80,100,120)
HANDS=("ordinary","anticipate","immediate","delayed")
MOVES=("continue","stop")
LEVER=.13
PRE_Y=15.85
FILES=("load_design.py","load_trials.py","controls.py","grasp.py","preparation.py",
       "run_parent.py","support_model.py","verify_parents.py")


def start_y(seed):
    return 16.2+(trigger(seed)-14.27)


def wrench(magnitude):
    if magnitude not in (0,*LEVELS):
        raise ValueError("unknown load")
    return (0.,0.,-float(magnitude),0.,-LEVER*float(magnitude),0.)


def activation(hand):
    if hand not in HANDS:
        raise ValueError(hand)
    return {"ordinary":None,"anticipate":None,"immediate":PUSH_TICKS,
            "delayed":PUSH_TICKS+RATE}[hand]


def roster(mode):
    if mode not in ("development","test"):
        raise ValueError(mode)
    return [(seed,hz) for seed in (DEV if mode=="development" else TEST) for hz in RATES]


def label(seed,hz,hand):
    return f"s{seed:03d}-{hz}-{hand}"


def trial(seed,hz,hand,f,move):
    return f"{label(seed,hz,hand)}-{f:03d}n-{move}"


def choice(rows):
    """Score only the prespecified unmodified motion at every load and start."""
    keys=[(r["seed"],r["hz"],r["load_n"]) for r in rows]
    expected={(s,h,f) for s,h in roster("development") for f in LEVELS}
    if set(keys)!=expected or len(keys)!=len(expected) or any(
            r["hand"]!="ordinary" or r["move"]!="continue" or r["success"] not in (0,1) for r in rows):
        raise ValueError("incomplete or ineligible development outcomes")
    by_force={}
    for force in LEVELS:
        successes=[sum(r["success"] for r in rows if r["hz"]==h and r["load_n"]==force) for h in RATES]
        by_force[force]=dict(count=sum(successes),by_rate=successes,
                             minimum_mix=min(min(n,len(DEV)-n) for n in successes))
    def rank(f):
        stat=by_force[f]
        return abs(stat["count"]-len(DEV)),-stat["minimum_mix"],f
    result=min(LEVELS,key=rank) if len({r["success"] for r in rows})>1 else None
    return dict(load_n=result,untreated={str(f):d for f,d in by_force.items()})
