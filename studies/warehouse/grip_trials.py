"""Handle and timestep sensitivity from qualified 13 and 14 checkpoints. Protocol 15."""
from __future__ import annotations

import argparse
import fcntl
from pathlib import Path
import shutil
import time

from controls import PUSH_TICKS,RATE,override,resumed,route_m
from grasp import delta
from grip_design import FILES,MODES,PLAN,roster,single
from grip_model import configured,transfer
from load_audit import Named
from load_design import (HANDS as TIMINGS, LEVELS,activation,label,wrench as load_wrench)
from load_trials import inspect_state,safe,stamp
from preparation import closure
from repeat_design import (INITIAL,HANDS,SITES,history_name,trial_name,responses,start_name,threshold,wrench)
from repeat_trials import hit,previous as repeat_previous,snapshot,validate_suffix
from run_parent import BASE,Trace,physical_digest,save_checkpoint,utc
from verify_parents import RecoveryCheckpoint,model_hash,mujoco,np,read,require,restore,sha,step,write
from twinbench_engine.cargo import set_hand_closure


def identity():
    return {k:sha(BASE/k) for k in FILES}


def check(r,name):
    require(r["status"]=="complete" and r["protocol_sha256"]==sha(BASE/PLAN)
            and r["id"]==name and r["runner"]==identity(),"incomplete prior job")


def adjusted(out,mode,s,h,setting,hand):
    repeated=mode=="repeat"
    if repeated:
        base=out/"repeat"/"starts"/start_name(s,h)
        original=repeat_previous(base/"gate.json",base.name)
        mark="first"
    else:
        base=out/"load"/"gates"/label(s,h,"anticipate" if hand=="anticipate" else "ordinary")
        original=read(base/"gate.json")
        stamp(original)
        mark="exposure"
    if not original["eligible" if repeated else "exact"]:
        return None
    root=out/"grip"/mode
    item=original["checkpoints"][mark]
    cp=RecoveryCheckpoint.load(base/mark)
    require(cp.digest==item["digest"] and physical_digest(cp)==item["physical_digest"]
            and original["seed"]==s and original["hz"]==h,"baseline marker")
    sim,config,now,state,mission=transfer(cp,original["support"]["model"],h,setting)
    name=base.name+"-"+setting
    folder=root/"starts"/name
    file=folder/"gate.json"
    if file.exists():
        g=read(file)
        check(g,name)
        require(g["source_sha256"]==sha(base/"gate.json") and g["model"]==config["model"] and
                now.digest==g["checkpoints"][mark]["digest"],"prior source")
        return file
    g=dict(id=name,seed=s,hz=config["hz"],source_hz=h,mode=mode,setting=setting,protocol=PLAN,
           protocol_sha256=sha(BASE/PLAN),runner=identity(),start=utc(),status="running",
           model=config["model"],config=config,source_sha256=sha(base/"gate.json"),source=base.name,
           original=item["digest"],original_physics=item["physical_digest"],original_tick=item["tick"],
           checkpoints={},projection=mark,eligible=True)
    folder.mkdir(exist_ok=False,parents=True)
    write(file,g)
    n=save_checkpoint(sim,state,folder,mark)
    g["checkpoints"][mark]=n
    require(n["digest"]==now.digest and n["task_s"]==item["task_s"] and n["xyz"]==item["xyz"],
            "transfer changed state")
    g.update(snapshot=snapshot(sim,now),status="complete",finish=utc())
    write(file,g)
    return file


def run_trial(root,path,mode,hand,force,*,site="exposure",prior=None,action="continue",grip="hold"):
    t=time.monotonic()
    g=read(path)
    check(g,path.parent.name)
    s=g["seed"]
    source_hz=g["source_hz"]
    h=g["hz"]
    setting=g["setting"]
    is_first=site=="first"
    repeated=mode=="repeat"
    if repeated:
        history=history_name(s,h,prior,hand)
        name=history if is_first else trial_name(s,h,prior,hand,site,force,action,grip)
        target=wrench(site,force)
        offset=PUSH_TICKS if grip=="tighten" else None
    else:
        history=g["id"]
        name=single(s,source_hz,setting,hand,force)
        target=load_wrench(force)
        offset=activation(hand)
        grip="tighten" if offset is not None else "hold"
    folder=root/("histories" if is_first else "trials")/name
    file=folder/"summary.json"
    if file.exists():
        r=read(file)
        check(r,name)
        require(r["gate_sha256"]==sha(path),"changed history")
        return file,r
    sim,config=configured(source_hz,setting)
    cp=RecoveryCheckpoint.load(path.parent/site)
    marker=g["checkpoints"][site]
    require(cp.digest==marker["digest"] and physical_digest(cp)==marker["physical_digest"] and
            config==g["config"] and h==config["hz"] and (site!="late" or g["suffix_checked"]),"state")
    state,mission=restore(sim,cp)
    index=mission.state["route_index"]
    require(index==(6 if site=="late" else 5) and mission.state["phase"]=="carry","condition")
    d=sim.data
    tr=Trace(sim)
    tr.sample("carry",index)
    sen=Named(sim,tr)
    scratch=mujoco.MjData(sim.model)
    ref=inspect_state(sim,scratch)
    require(np.array_equal(ref,(g["stations"][site] if site=="late" else g["snapshot"])["vectors"]),
            "grasp")
    origin=route_m(d.qpos[:2],index,state["layout"]["route"])
    target=np.asarray(target)
    zero=np.zeros(6)
    measured=np.zeros(6)
    progress=None
    r=dict(id=name,seed=s,hz=h,mode=mode,source_hz=source_hz,setting=setting,protocol=PLAN,
           protocol_sha256=sha(BASE/PLAN),runner=identity(),start=utc(),status="running",config=config,
           model=config["model"],gate_sha256=sha(path),source=path.parent.name,exposure=cp.digest,
           physics=physical_digest(cp),clock_s=marker["task_s"],goal_wrench=target.tolist(),hand=hand,
           station=site,move=action,grip=grip,ramp_tick=offset,history=history,first_n=prior,load_n=force,
           checkpoints={},grasp={},stations={},suffix_checked=False)
    folder.mkdir(exist_ok=False,parents=True)
    write(file,r)
    outcome="task_timeout"
    for i in range(45000):
        if d.time-state["pick"]["start"]>=900:
            break
        if is_first:
            for place in SITES:
                if place in r["checkpoints"] or not hit(sim,mission,s,place):
                    continue
                axis=0 if place=="late" else 1
                require(d.qpos[axis]-threshold(s,place)<.02 and i>=35,"wrong exposure")
                r["checkpoints"][place]=save_checkpoint(sim,state,folder,place)
                here=RecoveryCheckpoint.load(folder/place)
                r["stations"][place]=snapshot(sim,here,ref)
        mission.update()
        cmd=override(i,action)
        if cmd is not None:
            sim.policy.command[:]=cmd
        if offset is not None and i>=offset and mission.state["phase"]=="carry" and (
                not repeated or i<offset+25):
            set_hand_closure(sim,closure(i-offset))
        if i<12*RATE:
            before=sim.policy.inference_count
            for j in range(sim._decim):
                n=i*sim._decim+j
                external=target if n<h//5 else zero
                d.xfrc_applied[sen.box]=external
                sim.step(1)
                v=d.xfrc_applied[sen.box]
                require(np.array_equal(v,external) and not d.qfrc_applied.any()
                        and np.count_nonzero(d.xfrc_applied)==np.count_nonzero(external),"wrench")
                measured+=v
                sen.sample(n,h,v)
            safe(sim,before)
        else:
            step(sim)
        tick=i+1
        if tick==PUSH_TICKS or (tick<PUSH_TICKS and mission.state["finished"]):
            d.xfrc_applied[sen.box]=0.
            r.update(pulse_ticks=tick,after_load=physical_digest(RecoveryCheckpoint.capture(sim,state)))
        if tick in (10,35,60,85,160,250,500,600):
            r["grasp"][str(tick)]=dict(shift_m=delta(ref,inspect_state(sim,scratch)).tolist(),
                                       tilt_deg=sim.base_tilt_deg(),xyz=d.qpos[50:53].tolist())
        if tick<=12*RATE or tick%2==0 or mission.state["finished"]:
            obj,_=tr.sample(mission.state["phase"],mission.state["route_index"])
            if progress is None:
                arc=route_m(d.qpos[:2],mission.state["route_index"],state["layout"]["route"])-origin
                if resumed(tick,action,arc,sim.base_tilt_deg(),obj["bottom_height_m"],obj["support_contacts"],
                           min(obj["hand_normal_force_n"].values())):
                    progress=tick/RATE
        if mission.state["finished"]:
            outcome=mission.state["outcome"]
            break
    end=save_checkpoint(sim,state,folder,"terminal")
    require(not d.xfrc_applied.any() and "after_load" in r and
            np.allclose(measured/h,target*(r["pulse_ticks"]/RATE),atol=1.e-9,rtol=0)
            and model_hash(sim)==r["model"] and sim._push is None,"final state")
    if outcome=="completed":
        require(mission.state["placement"]["qualified_sample"] and end["task_s"]<=900 and
                (not is_first or len(r["checkpoints"])==2),"placement")
    r.update(tr.save(folder),**sen.archive(folder,h),terminal=end,outcome=outcome,progress_s=progress,
             first_fall_s=mission.state.get("fall_time"),applied_impulse=(measured/h).tolist(),
             placement=mission.state.get("placement",{}).get("criteria"),elapsed_s=end["task_s"],
             duration_s=end["task_s"]-r["clock_s"])
    if is_first:
        validate_suffix(sim,folder,r)
    r.update(status="complete",finish=utc(),wall_s=round(time.monotonic()-t,3))
    write(file,r)
    print(utc(),name,outcome,round(r["duration_s"],2),r["wall_s"],flush=True)
    return file,r


def run(out,mode,part,count):
    root=out/"grip"/mode
    root.mkdir(parents=True,exist_ok=True)
    token=(root/f"worker-{part}.lock").open("a")
    fcntl.flock(token,fcntl.LOCK_EX|fcntl.LOCK_NB)
    jobs=roster(mode)[part::count]
    file=root/f"worker-{part}.json"
    ledger=dict(mode=mode,part=part,count=count,jobs=[list(x) for x in jobs],
                protocol_sha256=sha(BASE/PLAN),runner=identity())
    if mode=="test":
        lock=out/"load"/"choice.json"
        chosen=read(lock)["load_n"]
        require(chosen in LEVELS,"no selection")
        ledger["choice_sha256"]=sha(lock)
    if file.exists():
        require(read(file)==ledger,"changed roster")
    else:
        write(file,ledger)
    for s,h,setting in jobs:
        require(shutil.disk_usage(root).free>6*1024**3,"storage")
        if mode=="repeat":
            path=adjusted(out,mode,s,h,setting,"ordinary")
            if path is None:
                continue
            for force in INITIAL:
                shared=set()
                for hand in HANDS:
                    file,r=run_trial(root,path,mode,hand,force,site="first",prior=force,
                                     grip="tighten" if hand=="early" else "hold")
                    shared.add(r["after_load"])
                    if "late" not in r["checkpoints"]:
                        continue
                    pulses=set()
                    for action,grip in responses(hand):
                        _,x=run_trial(root,file,mode,hand,100,site="late",prior=force,action=action,grip=grip)
                        pulses.add(x["after_load"])
                    require(len(pulses)==1,"unpaired secondary challenges")
                require(len(shared)==1,"different initial pulse")
        else:
            armed={}
            for hand in (TIMINGS[:2] if mode=="test" else ("ordinary",)):
                gate=adjusted(out,mode,s,h,setting,hand)
                if gate is None:
                    continue
                _,r=run_trial(root,gate,mode,hand,0)
                if r["outcome"]=="completed":
                    armed[hand]=gate
            for force in ((chosen,) if mode=="test" else (100,120)):
                equal={}
                for hand in (TIMINGS if mode=="test" else ("ordinary",)):
                    origin="anticipate" if hand=="anticipate" else "ordinary"
                    if origin in armed:
                        _,r=run_trial(root,armed[origin],mode,hand,force)
                        require(equal.setdefault(origin,r["after_load"])==r["after_load"],"unmatched load")
    print(utc(),"done",mode,part,count,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    p.add_argument("mode",choices=MODES)
    p.add_argument("--part",type=int,default=0)
    p.add_argument("--count",type=int,default=1)
    a=p.parse_args()
    require(0<=a.part<a.count<=12,"shard")
    run(**vars(a))
