"""Exact replay between the earlier branches. Audit all substeps for west-tile loads."""
from __future__ import annotations

import argparse
import fcntl
from pathlib import Path
import shutil
import time

from arm_design import HISTORY
from arm_trials import identity as arm_identity, kinematics
from controls import PUSH_TICKS, RATE, override, route_m
from delayed import PARENT, identity as delayed_identity, records
from gates import load_mark,validated
from grasp import delta
from preparation import closure
from rate_trials import transfer
from run_parent import BASE, Trace, physical_digest, save_checkpoint, utc
from support_model import corrected,move
from verify_parents import (RecoveryCheckpoint, model_hash, mujoco, np, read, require, sha, step, write)
from twinbench_engine.cargo import object_state,set_hand_closure
from window_design import PLAN,SOURCES,SPLITS,reuse,roster,uid


def identity():
    return {s:sha(BASE/s) for s in SOURCES}


def verified(r):
    require(r["protocol_sha256"]==sha(BASE/PLAN) and r["runner"]==identity()
            and r["status"]=="complete","gate or trial incomplete")


def qualify(out):
    folder=out/"window"/"gates"
    folder.mkdir(exist_ok=False,parents=True)
    original,path,old=records(out,HISTORY)
    _,parent,sim=validated(out,PARENT)
    origin=out/"interrupt"/"gates"
    later=out/"delayed"/"gates"/HISTORY
    a=read(origin/"gate.json")
    b=read(later/"gate.json")
    for previous,code,plan in ((a,arm_identity(),"protocol-07.md"),(b,delayed_identity(),"protocol-05.md")):
        require(previous["runner"]==code and previous["protocol_sha256"]==sha(BASE/plan) and
                previous["primary_sha256"]==sha(path) and previous["status"]=="complete" and
                previous["model"]==parent["model"]==old["model"] and
                previous["terminal"]==old["terminal"]["digest"],"original gate")
    delay_path=out/"delayed"/"trials"/"lateral_negative--resumed--flexion--continue"/"summary.json"
    d=read(delay_path)
    require(d["gate_sha256"]==sha(later/"gate.json") and d["status"]=="complete" and
            d["runner"]==delayed_identity() and d["after_push_s"]==50.58 and d["delay_s"]==.2,"delay")
    expected={k:a["checkpoints"][f"t{k}"]["digest"] for k in (2468,2518)}
    expected.update({2529:b["checkpoints"]["resumed"]["digest"],2539:d["pre_response"]})
    g=dict(parent=PARENT,primary_sha256=sha(path),model=parent["model"],protocol=PLAN,
           protocol_sha256=sha(BASE/PLAN),runner=identity(),start=utc(),status="running",checkpoints={},
           expected=expected,interrupt_sha256=sha(origin/"gate.json"),delayed_sha256=sha(later/"gate.json"),
           matched_sha256=sha(delay_path))
    write(folder/"gate.json",g)
    cp,state,mission=load_mark(sim,origin,a,"t2468")
    scratch=mujoco.MjData(sim.model)
    ref=np.array(a["reference"])
    views=("qpos","qvel","ctrl","target","command")
    with np.load(original/"trace.npz") as t:
        ticks=np.rint((t["time"].ravel().astype(float)-t["time"][0,0])*RATE).astype(int)
        lookup=dict(zip(ticks,range(len(ticks))))
        tr={k:t[k] for k in views}
    matches=0
    for tick in range(SPLITS[0],ticks[-1]+1):
        if tick in lookup:
            j=lookup[tick]
            values=(sim.data.qpos,sim.data.qvel,sim.data.ctrl,sim.ctl.target,sim.policy.command)
            require(all(np.array_equal(tr[k][j],np.asarray(val,dtype=np.float32))
                        for k,val in zip(views,values,strict=True)),(tick,"wrong trajectory"))
            matches+=1
        if tick in expected:
            require(RecoveryCheckpoint.capture(sim,state).digest==expected[tick],(tick,"old anchor"))
        if tick in SPLITS:
            mark=f"t{tick}"
            require(mission.state["phase"]=="carry" and not mission.state["finished"] and
                    sim._push is None and not sim.data.xfrc_applied.any(),"decision unavailable")
            item=save_checkpoint(sim,state,folder,mark)
            g["checkpoints"][mark]=item
            cp,state,mission=load_mark(sim,folder,g,mark)
            handles=kinematics(sim,scratch)
            box=sim.model.body("cargo_box").id
            tilt=np.rad2deg(np.arccos(np.clip(scratch.xmat[box,8],-1.,1.)))
            obj=object_state(sim)
            progress=route_m(sim.data.qpos[:2],mission.state["route_index"],state["layout"]["route"])
            item.update(tick_after_push=tick,shift_m=delta(ref,handles).tolist(),crate_deg=float(tilt),
                        handles=handles.tolist(),body_deg=sim.base_tilt_deg(),progress_m=progress,
                        hand_n=obj["hand_normal_force_n"],bottom_m=obj["bottom_height_m"])
        if mission.state["finished"]:
            break
        mission.update()
        step(sim)
    end=RecoveryCheckpoint.capture(sim,state)
    require(end.digest==old["terminal"]["digest"] and mission.state["outcome"]=="payload_dropped" and
            matches==int(np.count_nonzero(ticks>=SPLITS[0])) and len(g["checkpoints"])==len(SPLITS)
            and model_hash(sim)==parent["model"],"end state")
    g.update(terminal=end.digest,matched_samples=matches,status="complete",finish=utc())
    write(folder/"gate.json",g)
    print(utc(),"anchors matched",matches,flush=True)


def source(out,key,setting):
    tick,hz,grip,action=key
    _,p,sim=validated(out,PARENT)
    path=out/"window"/"gates"/"gate.json"
    g=read(path)
    verified(g)
    cp,state,mission=load_mark(sim,path.parent,g,f"t{tick}")
    original=cp.digest
    transfer_info=None
    support=None
    model=p["model"]
    if hz==800:
        sim,cp,state,mission,model,transfer_info=transfer(out,p,cp)
    if setting=="deep":
        sim,support=corrected(hz,"dry",setting)
        cp,state,mission=move(cp,sim,support,model)
        model=support["model"]
    r=dict(id=uid(*key),tick_after_push=tick,hz=hz,grip=grip,action=action,setting=setting,
           model=model,protocol=PLAN,protocol_sha256=sha(BASE/PLAN),runner=identity(),
           gate_sha256=sha(path),original=original,checkpoint=cp.digest,physics=physical_digest(cp),
           clock_s=g["checkpoints"][f"t{tick}"]["task_s"],delay_s=0.,additional_impulse_ns=0.,
           transfer=transfer_info,support=support,status="running",start=utc(),reused=None)
    return sim,state,mission,r


def branch(out,key,setting="original"):
    dest=out/"window"/("trials" if setting=="original" else "deep")/uid(*key)
    file=dest/"summary.json"
    if file.exists():
        r=read(file)
        verified(r)
        require(r["gate_sha256"]==sha(out/"window"/"gates"/"gate.json") and r["id"]==uid(*key),"prior ID")
        return r
    t0=time.monotonic()
    tick,hz,grip,action=key
    sim,state,mission,r=source(out,key,setting)
    match=reuse(*key) if setting=="original" else None
    # Reuse the previously reported outcome. Its replay is for substep contact auditing.
    if match:
        path=out/match[0]/"trials"/match[1]/"summary.json"
        prior=read(path)
        stored=prior["decision"] if match[0]=="interrupt" else prior["pre_response"]
        require(prior["status"]=="complete" and prior["id"]==match[1] and stored==r["original"]
                and prior["action"]==action and prior["grip"]==grip and prior["model"]==r["model"],
                "old decision")
        r.update(reused=match[1],prior_sha256=sha(path))
    dest.mkdir(parents=True,exist_ok=False)
    write(file,r)
    tr=Trace(sim)
    tr.sample("carry",mission.state["route_index"])
    d=sim.data
    first=None
    tiles=tr.tiles
    max_n=0.
    loaded=0
    f=np.zeros(6)
    outcome="task_timeout"
    for i in range(45000):
        if d.time-state["pick"]["start"]>=900:
            break
        mission.update()
        cmd=override(i+PUSH_TICKS,action)
        if cmd is not None:
            sim.policy.command[:]=cmd
        if grip=="flexion" and mission.state["phase"]=="carry":
            set_hand_closure(sim,closure(i))
        before=sim.policy.inference_count
        for j in range(sim._decim):
            sim.step(1)
            present=False
            for k,(a,b) in enumerate(d.contact.geom):
                if a in tiles or b in tiles:
                    mujoco.mj_contactForce(sim.model,d,k,f)
                    if f[0]>.001:
                        if first is None:
                            first=(i*sim._decim+j)/hz
                        max_n=max(max_n,float(f[0]))
                        present=True
            loaded+=int(present)
        require(sim._push is None and not d.xfrc_applied.any() and not d.qfrc_applied.any() and
                sim.policy.inference_count==before+1 and not sim.last_fault and
                np.isfinite(d.qpos).all() and np.isfinite(d.qvel).all() and
                not any(w.number for w in d.warning),"physics")
        if i<600 or (i+1)%2==0 or mission.state["finished"]:
            tr.sample(mission.state["phase"],mission.state["route_index"])
        if mission.state["finished"]:
            outcome=mission.state["outcome"]
            break
    end=save_checkpoint(sim,state,dest,"terminal")
    require(model_hash(sim)==r["model"],"model")
    if outcome=="completed":
        require(mission.state["placement"]["qualified_sample"] and end["task_s"]<=900,"delivery")
    if match:
        require(end==prior["terminal"] and prior["outcome"]==outcome,"reference differs")
    r.update(tr.save(dest),outcome=outcome,terminal=end,elapsed_s=end["task_s"],status="complete",
             duration_s=end["task_s"]-r["clock_s"],first_fall_s=mission.state.get("fall_time"),
             first_tile_s=first,loaded_steps=loaded,peak_tile_n=max_n,finish=utc(),
             wall_s=round(time.monotonic()-t0,3))
    write(file,r)
    print(utc(),setting,r["id"],outcome,loaded,r["wall_s"],flush=True)
    return r


def run(out,mode,part,count):
    root=out/"window"
    root.mkdir(exist_ok=True)
    lock=(root/f"{mode}-{part}.lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    file=root/"gates"/"gate.json"
    if mode=="gates" and not file.exists():
        qualify(out)
    verified(read(file))
    if mode=="gates":
        return
    planned=list(roster())
    require(len(planned)==len(set(planned))==190,"unexpected schedule")
    jobs=planned[part::count]
    assignment=dict(jobs=[list(x) for x in jobs],part=part,count=count,protocol_sha256=sha(BASE/PLAN),
                    runner=identity(),gate_sha256=sha(file))
    todo=root/f"{mode}-{part}.json"
    if todo.exists():
        require(read(todo)==assignment,"assignment changed")
    else:
        write(todo,assignment)
    for key in jobs:
        require(shutil.disk_usage(out).free>6*1024**3,"storage")
        r=branch(out,key)
        if r["loaded_steps"]:
            branch(out,key,"deep")
    print(utc(),"done",mode,part,count,flush=True)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out",type=Path)
    ap.add_argument("mode",choices=("gates","trials"))
    ap.add_argument("--part",type=int,default=0)
    ap.add_argument("--count",type=int,default=1)
    args=ap.parse_args()
    require(0<=args.part<args.count<=8,"shard")
    run(**vars(args))
