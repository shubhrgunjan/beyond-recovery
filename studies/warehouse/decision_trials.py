"""Run the primary 14/15 comparisons first, with no change to either experiment."""
from __future__ import annotations

import argparse
import fcntl
from pathlib import Path
import shutil

from repeat_design import HANDS, INITIAL, SEEDS, responses, start_name


def schedule(part,count):
    """Six workers at 800 Hz, eight at 1600. The first start already has two native workers."""
    if count!=14 or not 0<=part<count:
        raise ValueError("expected one of 14 primary workers")
    hz,offset,width=(800,part,6) if part<6 else (1600,part-6,8)
    return [(s,hz,s==400) for s in SEEDS[offset::width]]


def original(t,root,s,h):
    controls={}
    for first in INITIAL:
        for hand in HANDS:
            controls[first,hand]=t.experiment(root,s,h,first,hand)
        a,b=(controls[first,j] for j in HANDS)
        t.require(a["exposure"]==b["exposure"] and a["after_load"]==b["after_load"],"timing")
    for first in INITIAL:
        for hand in HANDS:
            if "late" not in controls[first,hand]["checkpoints"]:
                continue
            checks={t.experiment(root,s,h,first,hand,"late",100,move,grip)["after_load"]
                    for move,grip in responses(hand)}
            t.require(len(checks)==1,"unpaired responses")


def adjusted(g,out,s,h):
    root=out/"grip"/"repeat"
    path=g.adjusted(out,"repeat",s,h,"handles","ordinary")
    g.require(path is not None,"source eligibility")
    for first in INITIAL:
        shared=set()
        for hand in HANDS:
            file,r=g.run_trial(root,path,"repeat",hand,first,site="first",prior=first,
                               grip="tighten" if hand=="early" else "hold")
            shared.add(r["after_load"])
            if "late" not in r["checkpoints"]:
                continue
            after=set()
            for move,grip in responses(hand):
                _,x=g.run_trial(root,file,"repeat",hand,100,site="late",prior=first,action=move,grip=grip)
                after.add(x["after_load"])
            g.require(len(after)==1,"unpaired secondary challenges")
        g.require(len(shared)==1,"different initial pulse")


def run(out,part,count):
    import repeat_trials as t
    import grip_trials as g
    roster=schedule(part,count)
    folder=out/"decision"
    folder.mkdir(exist_ok=True)
    token=(folder/f"{part}.lock").open("a")
    fcntl.flock(token,fcntl.LOCK_EX|fcntl.LOCK_NB)
    file=folder/f"{part}.json"
    record=dict(part=part,count=count,jobs=[list(x) for x in roster],original=t.identity(),
                sensitivity=g.identity(),plan={n:t.sha(t.BASE/n) for n in
                                               (t.PLAN,g.PLAN,"decision.md","decision_trials.py")})
    if file.exists():
        t.require(t.read(file)==record,"different roster")
    else:
        t.write(file,record)
    for s,h,already_running in roster:
        print(t.utc(),"primary",s,h,flush=True)
        t.require(shutil.disk_usage(out).free>6*1024**3,"storage")
        root=out/"repeat"
        if already_running:
            name=start_name(s,h)
            start=t.previous(root/"starts"/name/"gate.json",name)
        else:
            start=t.start(root,s,h)
        if start["eligible"]:
            if not already_running:
                original(t,root,s,h)
            adjusted(g,out,s,h)
        print(t.utc(),"verified primary block",s,h,already_running,flush=True)
    print(t.utc(),"done",part,count,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    p.add_argument("--part",type=int,required=True)
    p.add_argument("--count",type=int,default=14)
    run(**vars(p.parse_args()))
