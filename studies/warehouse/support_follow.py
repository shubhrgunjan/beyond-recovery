"""Replay the matched later histories with all original controls under corrected support."""
from __future__ import annotations

import argparse
import fcntl
from pathlib import Path
import time

from controls import PUSH_TICKS, RATE, override
from delayed import identity as delayed_identity
from rate_design import histories
from run_parent import BASE, Trace, physical_digest, save_checkpoint, utc
from support_design import PROTOCOL, SETTINGS
from support_model import corrected, move
from verify_parents import (RecoveryCheckpoint, model_hash, np, read, require, sha, step, write)
from twinbench_engine.cargo import set_hand_closure


def identity():
    return {k:sha(BASE/k) for k in ("support_design.py","support_model.py","support_follow.py",
            "verify_parents.py","delayed.py","run_parent.py","controls.py","rate_design.py")}


def replay(out,setting,history,mark,grip,action):
    start=time.monotonic()
    uid="--".join((history,mark,grip,action))
    root=out/"delayed"
    gate=root/"gates"/history/"gate.json"
    g=read(gate)
    source=root/"trials"/uid/"summary.json"
    old=read(source)
    target=out/"support"/setting/"follow"/uid
    file=target/"summary.json"
    if file.exists():
        prev=read(file)
        require(prev["status"]=="complete" and prev["runner"]==identity() and
                prev["protocol_sha256"]==sha(BASE/PROTOCOL) and prev["source_sha256"]==sha(source),
                "existing record incomplete")
        return
    cp=RecoveryCheckpoint.load(gate.parent/mark)
    require(g["protocol_sha256"]==old["protocol_sha256"]==sha(BASE/"protocol-05.md")
            and old["gate_sha256"]==sha(gate) and g["runner"]==old["runner"]==delayed_identity()
            and cp.digest==g["checkpoints"][mark]["digest"]==old["checkpoint"]
            and g["status"]==old["status"]=="complete" and old["trace_sha256"]==sha(source.parent/"trace.npz")
            and old["model"]==g["model"],"source changed")
    sim,ev=corrected(1600,"dry",setting)
    now,state,mission=move(cp,sim,ev,g["model"])
    r=dict(id=uid,first=history,mark=mark,grip=grip,action=action,protocol=PROTOCOL,
           protocol_sha256=sha(BASE/PROTOCOL),runner=identity(),support=ev,start=utc(),status="running",
           gate_sha256=sha(gate),source_sha256=sha(source),original=cp.digest,checkpoint=now.digest,
           physics=physical_digest(now),clock_s=old["clock_s"],additional_impulse_ns=0.,delay_s=.20)
    target.mkdir(parents=True,exist_ok=False)
    write(file,r)
    tr=Trace(sim)
    tr.sample("carry",mission.state["route_index"])
    outcome="task_timeout"
    for i in range(45000):
        if sim.data.time-state["pick"]["start"]>=900:
            break
        mission.update()
        requested=override(i,action)
        if requested is not None:
            sim.policy.command[:]=requested
        if grip=="flexion" and i>=PUSH_TICKS and mission.state["phase"]=="carry":
            set_hand_closure(sim,.65+.25*min(1.,(i-PUSH_TICKS+1)/(RATE*.5)))
        step(sim)
        require(sim._push is None and not sim.data.xfrc_applied[sim._base,:3].any(),"extra force")
        if i+1==PUSH_TICKS:
            r["pre_response"]=physical_digest(RecoveryCheckpoint.capture(sim,state))
        if i<600 or (i+1)%2==0 or mission.state["finished"]:
            tr.sample(mission.state["phase"],mission.state["route_index"])
        if mission.state["finished"]:
            outcome=mission.state["outcome"]
            break
    term=save_checkpoint(sim,state,target,"terminal")
    require("pre_response" in r and model_hash(sim)==ev["model"],"terminal model")
    if outcome=="completed":
        require(mission.state["placement"]["qualified_sample"] and term["task_s"]<=900,"placement")
    r.update(tr.save(target),terminal=term,outcome=outcome,elapsed_s=term["task_s"],
             duration_s=term["task_s"]-r["clock_s"],finish=utc(),status="complete",
             physical_equal=term["physical_digest"]==old["terminal"]["physical_digest"],
             wall_s=round(time.monotonic()-start,3))
    with np.load(target/"trace.npz") as actual,np.load(source.parent/"trace.npz") as wanted:
        r["trace_equal"]=actual.files==wanted.files and all(np.array_equal(actual[k],wanted[k]) for k in actual)
    write(file,r)
    print(utc(),setting,uid,outcome,r["physical_equal"],r["trace_equal"],r["wall_s"],flush=True)


def run(out,setting,part,count):
    dest=out/"support"/setting
    dest.mkdir(exist_ok=True,parents=True)
    lock=(dest/f"follow-{part}.lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    work=list(histories())
    require(len(work)==len(set(work))==60,"follow-up matrix")
    for args in work[part::count]:
        replay(out,setting,*args)
    print(utc(),"done",setting,part,count,flush=True)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out",type=Path)
    ap.add_argument("setting",choices=SETTINGS)
    ap.add_argument("--part",type=int,default=0)
    ap.add_argument("--count",type=int,default=1)
    args=ap.parse_args()
    require(0<=args.part<args.count<=8,"invalid worker")
    run(**vars(args))
