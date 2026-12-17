"""Deterministic design and selection for the independent anticipatory choice study."""
from __future__ import annotations

from hashlib import sha256
import math

DEV = tuple(range(200,206))
TEST = tuple(range(300,324))
CANDIDATES = ("clearance","pace","grip")
LINES = ("ordinary",*CANDIDATES)
PULSES = (36,30,-36)
RATES = (800,1600)
END_Y = 14.25


def trigger(seed):
    if seed in DEV:
        index=seed-200
    elif seed in TEST:
        start=seed-seed%6
        block=sorted(range(start,start+6),
                     key=lambda i:sha256(f"br-reserve-v1/{i}".encode("ascii")).hexdigest())
        index=block.index(seed)
    else:
        raise ValueError("unplanned start")
    return 14.27+.07*(index+.5)/6


def pace(yaw,nominal):
    c,s=math.cos(yaw),math.sin(yaw)
    vx=c*nominal[0]-s*nominal[1]
    vy=.10
    return (max(-.22,min(.22,c*vx+s*vy)),max(-.18,min(.18,-s*vx+c*vy)),nominal[2])


def closure(tick):
    return .65+.25*max(0,min(1.,(tick+1)/25))


def select(scores):
    """A score contains a full pair, one observation for each new start and rate."""
    expected={(seed,hz,line) for seed in DEV for hz in RATES for line in LINES}
    seen={(r["seed"],r["hz"],r["line"]) for r in scores}
    if len(scores)!=len(expected) or seen!=expected:
        raise ValueError("incomplete or duplicated development matrix")
    table={}
    for line in LINES:
        v=[r for r in scores if r["line"]==line]
        ok=all(r["qualified"] for r in v)
        by_rate=[sum(r["k"] for r in v if r["hz"]==hz)/len(DEV) for hz in RATES]
        table[line]=dict(eligible=ok,mean_k=sum(by_rate)/2,
                         rate_means=by_rate,min_rate=min(by_rate),
                         stop=sum(r["stop"] for r in v),
                         mean_s=sum(r["time_s"] for r in v)/len(v) if ok else None)
    def rank(line):
        d=table[line]
        return d["mean_k"],d["min_rate"],d["stop"],-d["mean_s"]
    eligible=[a for a in CANDIDATES if table[a]["eligible"]]
    return dict(selection=max(eligible,key=rank) if eligible else None,table=table)
