"""Second responses from verified native checkpoints after an apparent recovery (protocol 05)."""
from __future__ import annotations

import argparse
import time
from pathlib import Path

from controls import ACTIONS, PUSH_TICKS, RATE, force, override, route_m
from gates import load_mark, validated
from run_parent import BASE, Trace, save_checkpoint, utc
from verify_parents import (RecoveryCheckpoint, model_hash, np, read, require, sha, step, write)
from twinbench_engine.cargo import set_hand_closure

PROTOCOL=BASE/"protocol-05.md"
PARENT="s001-1600-dry"
MARK="near-04"
FIRST=("lateral_negative","continue")
TARGETS={"resumed":(30.70,5),"straight":(32.,5),"corner":(33.6,6)}
GRIPS=("unchanged","flexion")


def identity():
    return {f:sha(BASE/f) for f in ["delayed.py","controls.py","gates.py","run_parent.py","verify_parents.py"]}


def records(out,first):
    folder=out/"forks"/f"{PARENT}-nominal-{MARK}-+36-{first}"
    file=folder/"summary.json"
    info=read(file)
    gate=out/"timing"/PARENT/"gate.json"
    require(info["parent"]==PARENT and info["mark"]==MARK and info["action"]==first
            and info["status"]=="complete" and info["gate_sha256"]==sha(gate)
            and info["protocol_sha256"]==sha(BASE/"protocol-03.md")
            and info["trace_sha256"]==sha(folder/"trace.npz")
            and info["applied_ns"]==[36.,0.,0.],"bad primary run")
    return folder,file,info


def at_mark(sim,state):
    m=state["mission"]
    xy=sim.data.qpos[:2]
    index=m["route_index"]
    if m["phase"]!="carry" or index not in (5,6):
        return None
    cross=abs(xy[0]+1.30) if index==5 else abs(xy[1]-17.20)
    if cross>.20:
        return None
    return route_m(xy,index,state["layout"]["route"])


def qualify(out,first):
    t0=time.monotonic()
    origin,sf,info=records(out,first)
    _,p,sim=validated(out,PARENT)
    src=out/"timing"/PARENT
    g=read(src/"gate.json")
    require(info["model"]==g["model"]==p["model"]==model_hash(sim) and
            g["verified_terminal"]==p["checkpoints"]["terminal"]["digest"],"unexpected model")
    cp,state,mission=load_mark(sim,src,g,MARK)
    require(cp.digest==info["checkpoint"],"wrong origin")
    folder=out/"delayed"/"gates"/first
    folder.mkdir(parents=True)
    dest=folder/"gate.json"
    result=dict(parent=info["id"],initial_action=first,protocol=PROTOCOL.name,
                protocol_sha256=sha(PROTOCOL),runner=identity(),start=utc(),checkpoints={},
                model=info["model"],primary_sha256=sha(sf),status="running")
    write(dest,result)
    with np.load(origin/"trace.npz") as f:
        fields=("qpos","qvel","ctrl","target","command")
        old={k:f[k] for k in fields}
    def match(j):
        for key,v in zip(fields,[sim.data.qpos,sim.data.qvel,sim.data.ctrl,sim.ctl.target,
                                  sim.policy.command]):
            require(np.array_equal(old[key][j],np.asarray(v,dtype=np.float32)),
                    f"{first} failed replay at row {j}, field {key}")
    match(0)
    vector=np.asarray(force(36))
    sim._push=(vector.copy(),(PUSH_TICKS*sim._decim-.5)/1600)
    j=0
    for tick in range(1,45001):
        mission.update()
        override_cmd=override(tick-1,first)
        if override_cmd is not None:
            sim.policy.command[:]=override_cmd
        step(sim)
        if tick<=600 or tick%2==0 or mission.state["finished"]:
            j+=1
            match(j)
        if tick==PUSH_TICKS:
            from run_parent import physical_digest
            require(sim._push is None and physical_digest(RecoveryCheckpoint.capture(sim,state))
                    ==info["pre_response"],"wrong first push")
        progress=at_mark(sim,state)
        for label,(target,index) in TARGETS.items():
            if (progress is not None and mission.state["route_index"]==index
                    and progress>=target and label not in result["checkpoints"]):
                require(progress-target<.01,"missed progress mark")
                record=save_checkpoint(sim,state,folder,label)
                record.update(progress=progress,after_push_s=tick/RATE)
                result["checkpoints"][label]=record
                cp,state,mission=load_mark(sim,folder,result,label)
                print(first,label,tick/RATE,round(progress,4),flush=True)
        if mission.state["finished"]:
            break
    check=RecoveryCheckpoint.capture(sim,state)
    require(len(result["checkpoints"])==3 and j+1==len(old["qpos"]) and
            check.digest==info["terminal"]["digest"] and mission.state["outcome"]==info["outcome"],
            "terminal mismatch")
    result.update(sample_matches=j+1,terminal=check.digest,outcome=info["outcome"],
                  finish=utc(),status="complete",wall_s=round(time.monotonic()-t0,3))
    write(dest,result)
    print("verified",first,j+1,result["wall_s"],flush=True)


def follow(out,first,mark,grip,action):
    t0=time.monotonic()
    source,sf,info=records(out,first)
    _,_,sim=validated(out,PARENT)
    gate=out/"delayed"/"gates"/first
    gf=gate/"gate.json"
    g=read(gf)
    require(g["status"]=="complete" and g["model"]==model_hash(sim)
            and g["primary_sha256"]==sha(sf) and g["runner"]==identity()
            and g["terminal"]==info["terminal"]["digest"] and
            g["protocol_sha256"]==sha(PROTOCOL),"gate outdated")
    cp,state,mission=load_mark(sim,gate,g,mark)
    origin=g["checkpoints"][mark]
    name=f"{first}--{mark}--{grip}--{action}"
    dest=out/"delayed"/"trials"/name
    dest.mkdir(parents=True,exist_ok=False)
    rec=dict(id=name,original=info["id"],first=first,mark=mark,grip=grip,action=action,
             protocol=PROTOCOL.name,protocol_sha256=sha(PROTOCOL),runner=identity(),
             gate_sha256=sha(gf),start=utc(),model=g["model"],checkpoint=cp.digest,
             progress=origin["progress"],clock_s=origin["task_s"],after_push_s=origin["after_push_s"],
             status="running",additional_impulse_ns=0.,delay_s=PUSH_TICKS/RATE)
    write(dest/"summary.json",rec)
    tr=Trace(sim)
    tr.sample("carry",mission.state["route_index"])
    outcome="task_timeout"
    require(sim._push is None and state["mission"]["parameters"]["curl"]==.65,
            "unexpected grip or push")
    for i in range(45000):
        if sim.data.time-state["pick"]["start"]>=900:
            break
        mission.update()
        requested=override(i,action)
        if requested is not None:
            sim.policy.command[:]=requested
        if grip=="flexion" and i>=PUSH_TICKS and mission.state["phase"]=="carry":
            q=.65+.25*min(1.,(i-PUSH_TICKS+1)/(RATE*.5))
            set_hand_closure(sim,q)
        step(sim)
        require(sim._push is None and not sim.data.xfrc_applied[sim._base,:3].any(),
                "unexpected second force")
        if i+1==PUSH_TICKS:
            rec["pre_response"]=RecoveryCheckpoint.capture(sim,state).digest
        if i<600 or (i+1)%2==0 or mission.state["finished"]:
            tr.sample(mission.state["phase"],mission.state["route_index"])
        if mission.state["finished"]:
            outcome=mission.state["outcome"]
            break
    terminal=save_checkpoint(sim,state,dest,"terminal")
    require("pre_response" in rec and model_hash(sim)==g["model"],"bad second trial")
    if grip=="unchanged" and action=="continue":
        require(terminal["digest"]==g["terminal"] and outcome==info["outcome"],"control mismatch")
    if outcome=="completed":
        require(mission.state["placement"]["qualified_sample"] and terminal["task_s"]<=900,
                "placement integrity")
    rec.update(tr.save(dest),outcome=outcome,terminal=terminal,elapsed_s=terminal["task_s"],
               first_fall_s=mission.state.get("fall_time"),finish=utc(),status="complete",
               placement=mission.state.get("placement",{}).get("criteria"),
               duration_s=terminal["task_s"]-origin["task_s"],wall_s=round(time.monotonic()-t0,3))
    write(dest/"summary.json",rec)
    print(name,outcome,round(rec["duration_s"],2),rec["wall_s"],flush=True)


def campaign(out):
    for first in FIRST:
        gf=out/"delayed"/"gates"/first/"gate.json"
        if gf.exists():
            g=read(gf)
            require(g["status"]=="complete" and g["runner"]==identity(),"review previous gate")
        else:
            qualify(out,first)
        other=FIRST[0]
        a,b=(records(out,x)[2] for x in (first,other))
        require(a["pre_response"]==b["pre_response"],"different primary events")
        for mark in TARGETS:
            for grip in GRIPS:
                for action in ACTIONS:
                    folder=out/"delayed"/"trials"/f"{first}--{mark}--{grip}--{action}"
                    if folder.exists():
                        r=read(folder/"summary.json")
                        require(r["status"]=="complete" and r["runner"]==identity()
                                and r["gate_sha256"]==sha(gf),"review previous trial")
                        continue
                    follow(out,first,mark,grip,action)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out",type=Path)
    ap.add_argument("--qualify",choices=FIRST)
    args=ap.parse_args()
    if args.qualify:
        qualify(args.out,args.qualify)
    else:
        campaign(args.out)
