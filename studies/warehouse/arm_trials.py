"""Run the bounded interrupt and arm probes from protocol 07. Native Thor execution."""
from __future__ import annotations

import argparse
import fcntl
from pathlib import Path
import shutil
import time

from arm_design import (HISTORY, MARKS, SCALES, TICKS, arm_fraction, commands, delay,
                        identifier, joint_change, roster, timed)
from controls import PUSH_TICKS, RATE, force, override
from delayed import PARENT, MARK, identity as delayed_identity, records
from gates import load_mark, validated
from grasp import delta, handle_vectors
from run_parent import BASE, Trace, physical_digest, save_checkpoint, utc
from verify_parents import (RecoveryCheckpoint, model_hash, mujoco, np, read, require,
                            sha, step, write)
from twinbench_engine.cargo import set_hand_closure

PROTOCOL=BASE/"protocol-07.md"


def identity():
    return {f:sha(BASE/f) for f in (*delayed_identity(),"arm_design.py","arm_trials.py","grasp.py")}


def kinematics(sim,data):
    """Use separate data so measurements cannot perturb warm start or control."""
    data.qpos[:]=sim.data.qpos
    data.qvel[:]=sim.data.qvel
    mujoco.mj_forward(sim.model,data)
    return handle_vectors(sim.model,data)


def qualify(out):
    t0=time.monotonic()
    folder=out/"interrupt"/"gates"
    folder.mkdir(parents=True,exist_ok=False)
    source,sf,info=records(out,HISTORY)
    _,p,sim=validated(out,PARENT)
    origin=out/"timing"/PARENT
    g=read(origin/"gate.json")
    cp,state,mission=load_mark(sim,origin,g,MARK)
    require(cp.digest==info["checkpoint"] and g["model"]==info["model"]==p["model"],
            "original state")
    data=mujoco.MjData(sim.model)
    before=kinematics(sim,data)
    reference=read(out/"delayed"/"contact-snapshots.json")
    require(reference["pre_push_digest"]==cp.digest and
            np.array_equal(before,reference["pre_push"]["handle_in_palm_m"]),"grasp reference")
    dest=folder/"gate.json"
    record=dict(protocol=PROTOCOL.name,protocol_sha256=sha(PROTOCOL),status="running",
                runner=identity(),primary_sha256=sha(sf),model=g["model"],start=utc(),
                reference=before.tolist(),parent=info["id"],checkpoints={})
    write(dest,record)
    with np.load(source/"trace.npz") as f:
        old={k:f[k] for k in ("qpos","qvel","ctrl","target","command")}
    def match(j):
        values=(sim.data.qpos,sim.data.qvel,sim.data.ctrl,sim.ctl.target,sim.policy.command)
        for key,value in zip(old,values):
            require(np.array_equal(old[key][j],np.asarray(value,dtype=np.float32)),(key,j,"mismatch"))
    match(0)
    sim._push=(np.asarray(force(36)),(PUSH_TICKS*sim._decim-.5)/1600)
    j=0
    for tick in range(1,45001):
        mission.update()
        cmd=override(tick-1,HISTORY)
        if cmd is not None:
            sim.policy.command[:]=cmd
        step(sim)
        if tick<=600 or tick%2==0 or mission.state["finished"]:
            j+=1
            match(j)
        if tick in TICKS:
            m=timed(tick)
            require(mission.state["phase"]=="carry" and sim._push is None,"invalid split")
            r=save_checkpoint(sim,state,folder,m)
            r.update(shift_m=delta(before,kinematics(sim,data)).tolist(),after_push_s=tick/RATE,
                     body_deg=sim.base_tilt_deg())
            if tick==PUSH_TICKS:
                require(r["physical_digest"]==info["pre_response"],"force history")
            record["checkpoints"][m]=r
            cp,state,mission=load_mark(sim,folder,record,m)
        if mission.state["finished"]:
            break
    terminal=RecoveryCheckpoint.capture(sim,state)
    require(terminal.digest==info["terminal"]["digest"] and j+1==len(old["qpos"])
            and len(record["checkpoints"])==len(TICKS) and
            mission.state["outcome"]==info["outcome"]=="payload_dropped","terminal mismatch")
    require(model_hash(sim)==p["model"],"model changed")
    record.update(status="complete",outcome=info["outcome"],terminal=terminal.digest,
                  samples=j+1,finish=utc(),wall_s=round(time.monotonic()-t0,3))
    write(dest,record)
    print("interrupt checks",j+1,record["wall_s"],flush=True)


def arm_targets(sim,data,reference,scale):
    """Build once, from the information at the intervention, against the held carry targets."""
    m=sim.model
    observed=kinematics(sim,data)
    result={}
    for idx,side in enumerate(("left","right")):
        ids=[i for i,n in enumerate(sim.ctl.names) if n.startswith(side+"_")
             and "_hand_" not in n and any(word in n for word in ("shoulder","elbow","wrist"))]
        require(len(ids)==7,"expected seven arm joints")
        ids=np.asarray(ids)
        site=m.site(side+"_palm_ik").id
        jp,jr=np.zeros((2,3,m.nv))
        mujoco.mj_jacSite(m,data,jp,jr,site)
        rot=data.site_xmat[site].reshape(3,3)
        va=sim.ctl.vadr[ids]
        begin=sim.ctl.target[ids].copy()
        bounds=np.array([m.joint(sim.ctl.names[i]).range.copy() for i in ids])
        lower,upper=bounds[:,0]+.005,bounds[:,1]-.005
        for i,j in enumerate(ids):
            if "shoulder_roll" in sim.ctl.names[j]:
                if side=="left":
                    lower[i]=max(.08,lower[i])
                else:
                    upper[i]=min(-.08,upper[i])
        requested,change=joint_change(observed[idx]-reference[idx],rot,jp[:,va],jr[:,va],
                                       begin,lower,upper,SCALES[scale])
        result[side]=dict(ids=ids.tolist(),start=begin.tolist(),offset=change.tolist(),
                          requested_world_m=requested.tolist(),predicted_world_m=(jp[:,va]@change).tolist(),
                          lower=lower.tolist(),upper=upper.tolist())
    return result


def intervene(out,key):
    m,scale,grip,action=key
    t0=time.monotonic()
    uid=identifier(*key)
    source,sf,info=records(out,HISTORY)
    _,_,sim=validated(out,PARENT)
    root=out/"interrupt"
    grid=root/"gates"
    origin=out/"delayed"/"gates"/HISTORY if m in MARKS else grid
    g=read(origin/"gate.json")
    design=read(grid/"gate.json")
    for gate,code,protocol in ((design,identity(),PROTOCOL),
                               (g,delayed_identity() if m in MARKS else identity(),
                                BASE/"protocol-05.md" if m in MARKS else PROTOCOL)):
        require(gate["status"]=="complete" and gate["runner"]==code and
                gate["primary_sha256"]==sha(sf) and gate["model"]==info["model"]
                and gate["terminal"]==info["terminal"]["digest"] and
                gate["protocol_sha256"]==sha(protocol),"wrong history")
    cp,state,mission=load_mark(sim,origin,g,m)
    dest=root/"trials"/uid
    dest.mkdir(exist_ok=False,parents=True)
    start=g["checkpoints"][m]
    rec=dict(id=uid,mark=m,scale=scale,grip=grip,action=action,protocol=PROTOCOL.name,
             protocol_sha256=sha(PROTOCOL),runner=identity(),status="running",start=utc(),
             model=g["model"],checkpoint=cp.digest,gate_sha256=sha(origin/"gate.json"),
             grid_sha256=sha(grid/"gate.json"),after_push_s=start["after_push_s"],
             clock_s=start["task_s"],delay_s=delay(m)/RATE,additional_impulse_ns=0.,
             changes={},grasp_at_s={})
    write(dest/"summary.json",rec)
    scratch=mujoco.MjData(sim.model)
    tr=Trace(sim)
    tr.sample("carry",mission.state["route_index"])
    outcome="task_timeout"
    reference=np.array(design["reference"])
    for i in range(45000):
        if sim.data.time-state["pick"]["start"]>=900:
            break
        j=i-delay(m)
        if j==0:
            require(mission.state["phase"]=="carry","left carry before action")
            rec["decision"]=RecoveryCheckpoint.capture(sim,state).digest
            rec["decision_shift_m"]=delta(reference,kinematics(sim,scratch)).tolist()
            if m in MARKS:
                control=out/"delayed"/"trials"/identifier(HISTORY,m,grip,action)/"summary.json"
                expected=read(control)
                require(expected["pre_response"]==rec["decision"] and
                        expected["checkpoint"]==cp.digest and expected["status"]=="complete",
                        "wrong matched control")
                rec["control_sha256"]=sha(control)
                rec["changes"]=arm_targets(sim,scratch,reference,scale)
            else:
                require(rec["decision"]==cp.digest,"changed at split")
        mission.update()
        requested=commands(m,i,action)
        if requested is not None:
            sim.policy.command[:]=requested
        if j>=0 and mission.state["phase"]=="carry":
            if grip=="flexion":
                set_hand_closure(sim,.65+.25*min(1.,(j+1)/(RATE*.5)))
            if rec["changes"] and j<RATE:
                for d in rec["changes"].values():
                    sim.ctl.target[d["ids"]]=np.asarray(d["start"])+arm_fraction(j)*np.asarray(d["offset"])
        step(sim)
        require(sim._push is None and not sim.data.xfrc_applied[sim._base,:3].any(),
                "force after split")
        if j+1 in (25,50,100,250,500) and mission.state["phase"]=="carry":
            rec["grasp_at_s"][str((j+1)/RATE)]=delta(reference,kinematics(sim,scratch)).tolist()
        if i<600 or (i+1)%2==0 or mission.state["finished"]:
            tr.sample(mission.state["phase"],mission.state["route_index"])
        if mission.state["finished"]:
            outcome=mission.state["outcome"]
            break
    term=save_checkpoint(sim,state,dest,"terminal")
    require("decision" in rec and model_hash(sim)==info["model"],"invalid experiment")
    if m not in MARKS and int(m[1:])>=160 and grip=="unchanged" and action=="continue":
        require(term["digest"]==info["terminal"]["digest"],"interrupted no-op changed outcome")
    if outcome=="completed":
        require(mission.state["placement"]["qualified_sample"] and term["task_s"]<=900,"delivery")
    rec.update(tr.save(dest),terminal=term,elapsed_s=term["task_s"],outcome=outcome,
               first_fall_s=mission.state.get("fall_time"),finish=utc(),status="complete",
               placement=mission.state.get("placement",{}).get("criteria"),
               wall_s=round(time.monotonic()-t0,3))
    write(dest/"summary.json",rec)
    print(utc(),uid,outcome,round(term["task_s"]-start["task_s"],2),rec["wall_s"],flush=True)


def run(out,gate_only,shard,count):
    root=out/"interrupt"
    root.mkdir(parents=True,exist_ok=True)
    token=(root/f"part-{shard}.lock").open("a")
    fcntl.flock(token,fcntl.LOCK_EX|fcntl.LOCK_NB)
    gf=root/"gates"/"gate.json"
    if not gf.exists():
        require(shard==0,"first prepare gates")
        qualify(out)
    g=read(gf)
    require(g["status"]=="complete" and g["runner"]==identity() and
            g["protocol_sha256"]==sha(PROTOCOL),"review previous gate")
    if gate_only:
        return
    schedule=list(roster())
    require(len(schedule)==205 and len(set(schedule))==205,"bad roster")
    for i,key in enumerate(schedule):
        if i%count!=shard:
            continue
        folder=root/"trials"/identifier(*key)
        file=folder/"summary.json"
        if file.exists():
            r=read(file)
            require(r["status"]=="complete" and r["runner"]==identity() and
                    r["grid_sha256"]==sha(gf),"review incomplete records")
            continue
        require(shutil.disk_usage(root).free>6*1024**3,"insufficient storage")
        intervene(out,key)
    print(utc(),"done",shard,count,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    parser.add_argument("--gate-only",action="store_true")
    parser.add_argument("--shard",type=int,default=0)
    parser.add_argument("--count",type=int,default=1)
    a=parser.parse_args()
    require(0<=a.shard<a.count<=4,"shard")
    run(**vars(a))
