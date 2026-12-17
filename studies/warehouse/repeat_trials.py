"""Two-stage, state-matched load experiment. All integration happens on Thor."""
from __future__ import annotations

import argparse
import fcntl
from pathlib import Path
import shutil
import time
from types import SimpleNamespace

from controls import PUSH_TICKS,RATE,override,resumed,route_m
from grasp import delta,handle_vectors
from load_audit import Named
from load_trials import inspect_state,nearer,safe
from preparation import closure
from repeat_design import (FILES,HANDS,INITIAL,LOADS,PLAN,SITES,history_name,responses,roster,
                           start_name,threshold,trial_name,wrench)
from run_parent import BASE,Trace,physical_digest,run as pickup,save_checkpoint,utc
from support_model import corrected,move
from verify_parents import (NATIVE_STATE,RecoveryCheckpoint,model_hash,mujoco,np,read,require,restore,
                            sha,step,write)
from twinbench_engine.cargo import object_state,set_hand_closure


def identity():
    return {f:sha(BASE/f) for f in FILES}


def record(s,h,identifier):
    return dict(id=identifier,seed=s,hz=h,protocol=PLAN,protocol_sha256=sha(BASE/PLAN),
                runner=identity(),status="running",start=utc())


def previous(file,identifier):
    r=read(file)
    require(r["status"]=="complete" and r["id"]==identifier and r["runner"]==identity()
            and r["protocol_sha256"]==sha(BASE/PLAN),"changed or incomplete record")
    return r


def parent(root,s,h):
    folder=root/"parents"/start_name(s,h)
    file=folder/"manifest.json"
    if not file.exists():
        pickup(h,"low",s,root,BASE/PLAN)
    p=read(file)
    require(p["status"]=="complete" and p["seed"]==s and p["hz"]==h and
            p["id"]==folder.name and p["protocol_sha256"]==sha(BASE/PLAN)
            and p["runner"]=={k:sha(BASE/k) for k in ("verify_parents.py","run_parent.py")}
            and p["material"]=="low" and sha(folder/"trace.npz")==p["trace_sha256"],"parent")
    return file,p


def snapshot(sim,cp,reference=None):
    # mj_step leaves derived quantities one substep behind. Rebuild them in a separate data object.
    m=sim.model
    d=mujoco.MjData(m)
    mujoco.mj_setState(m,d,cp.native_state,NATIVE_STATE)
    mujoco.mj_forward(m,d)
    box=m.body("cargo_box").id
    obj=object_state(SimpleNamespace(model=m,data=d,objects=sim.objects))
    vectors=handle_vectors(m,d)
    return dict(vectors=vectors.tolist(),finger_target=sim.ctl.target[-14:].tolist(),
                shift_m=delta(reference,vectors).tolist() if reference is not None else None,
                crate_deg=float(np.rad2deg(np.arccos(np.clip(d.xmat[box,8],-1.,1.)))),
                hand_n=obj["hand_normal_force_n"],bottom_m=obj["bottom_height_m"],
                contacts=obj["contact_bodies"],supported=bool(obj["support_contacts"]),
                body_deg=sim.base_tilt_deg(),crate_xyz=d.qpos[50:53].tolist(),
                body_xyz=d.qpos[:3].tolist(),grasp_velocity=d.qvel[-6:].tolist())


def start(root,s,h):
    path,p=parent(root,s,h)
    folder=root/"starts"/p["id"]
    file=folder/"gate.json"
    if file.exists():
        g=previous(file,p["id"])
        require(g["parent_sha256"]==sha(path),"prior parent")
        return g
    t=time.monotonic()
    folder.mkdir(parents=True,exist_ok=False)
    g=record(s,h,p["id"])
    g.update(parent_sha256=sha(path),threshold=threshold(s,"first"),before_steps=0,tile_before=False,
             checkpoints={},eligible=False)
    write(file,g)
    if p["outcome"]=="completed":
        old=RecoveryCheckpoint.load(path.parent/"near")
        require(old.digest==p["checkpoints"]["near"]["digest"] and
                physical_digest(old)==p["checkpoints"]["near"]["physical_digest"],"pickup state")
        sim,ev=corrected(h,"low","firm")
        base,state,mission=move(old,sim,ev,p["model"])
        g.update(support=ev,original=old.digest,initial=base.digest,physics=physical_digest(base),
                 reference=p["checkpoints"]["terminal"]["physical_digest"])
        tr=Trace(sim)
        tr.sample("carry",5)
        while sim.data.qpos[1]<g["threshold"]:
            require(not mission.state["finished"] and sim.data.time-state["pick"]["start"]<900
                    and mission.state["phase"]=="carry","initial exposure unavailable")
            mission.update()
            g["tile_before"]|=nearer(sim,mission,tr.tiles)
            g["before_steps"]+=sim._decim
            tr.sample(mission.state["phase"],mission.state["route_index"])
        require(0<=sim.data.qpos[1]-g["threshold"]<.01 and model_hash(sim)==ev["model"]
                and not sim.data.xfrc_applied.any() and sim._push is None,"first exposure")
        g["checkpoints"]["first"]=save_checkpoint(sim,state,folder,"first")
        cp=RecoveryCheckpoint.load(folder/"first")
        g.update(tr.save(folder),snapshot=snapshot(sim,cp),eligible=True,outcome=p["outcome"])
    else:
        g.update(outcome=p["outcome"])
    g.update(status="complete",finish=utc(),wall_s=round(time.monotonic()-t,3))
    write(file,g)
    print(utc(),g["id"],"ready",g["eligible"],g["tile_before"],flush=True)
    return g


def hit(sim,mission,s,site):
    axis,index=(0,6) if site=="late" else (1,5)
    return (mission.state["phase"]=="carry" and mission.state["route_index"]==index and
            sim.data.qpos[axis]>=threshold(s,site) and not mission.state["finished"])


def validate_suffix(sim,folder,r):
    """Replay exactly from the first later boundary, through the next, until the true endpoint."""
    marks=r["checkpoints"]
    if "early" not in marks:
        require("late" not in marks and r["outcome"]!="completed","missing early boundary")
        return
    origin=RecoveryCheckpoint.load(folder/"early")
    require(origin.digest==marks["early"]["digest"],"early boundary")
    state,mission=restore(sim,origin)
    seen=False
    while sim._tick<r["terminal"]["tick"]:
        if "late" in marks and sim._tick==marks["late"]["tick"]:
            early_end=RecoveryCheckpoint.capture(sim,state)
            require(early_end.digest==marks["late"]["digest"],"later exposure mismatch")
            state,mission=restore(sim,early_end)
            seen=True
        require(not mission.state["finished"],"premature finish")
        mission.update()
        step(sim)
    require(seen==("late" in marks) and RecoveryCheckpoint.capture(sim,state).digest==r["terminal"]["digest"],
            "unperturbed endpoint")
    r["suffix_checked"]=True


def experiment(root,s,h,first,hand,site="first",force=None,action="continue",grip="hold"):
    is_start=site=="first"
    history=history_name(s,h,first,hand)
    if is_start:
        force=first
        grip="tighten" if hand=="early" else "hold"
        ident=history
        folder=root/"histories"/ident
        orig=root/"starts"/start_name(s,h)
        path=orig/"gate.json"
    else:
        require((action,grip) in responses(hand),"movement")
        ident=trial_name(s,h,first,hand,site,force,action,grip)
        folder=root/"trials"/ident
        orig=root/"histories"/history
        path=orig/"summary.json"
    file=folder/"summary.json"
    if file.exists():
        old=previous(file,ident)
        require(old["gate_sha256"]==sha(path),"wrong exposure")
        return old
    t=time.monotonic()
    g=previous(path,orig.name)
    require(g["eligible"] if is_start else g["suffix_checked"],"unverified history")
    c=g["checkpoints"][site]
    cp=RecoveryCheckpoint.load(orig/site)
    sim,ev=corrected(h,"low","firm")
    require(ev==g["support"] and cp.digest==c["digest"] and physical_digest(cp)==c["physical_digest"],
            "marker mismatch")
    state,mission=restore(sim,cp)
    d=sim.data
    index=mission.state["route_index"]
    require(index==(6 if site=="late" else 5) and not d.xfrc_applied.any() and
            not d.qfrc_applied.any() and mission.state["phase"]=="carry","unexpected initial state")
    arc=route_m(d.qpos[:2],index,state["layout"]["route"])
    tr=Trace(sim)
    sensors=Named(sim,tr)
    scratch=mujoco.MjData(sim.model)
    initial=inspect_state(sim,scratch)
    ref=g["snapshot"] if is_start else g["stations"][site]
    require(np.array_equal(initial,ref["vectors"]),"handle measurement")
    tr.sample("carry",index)
    target=np.array(wrench(site,force))
    zero=np.zeros(6)
    measured=np.zeros(6)
    progress=None
    r=record(s,h,ident)
    r.update(history=history,first_n=first,hand=hand,station=site,load_n=force,move=action,grip=grip,
             support=ev,model=ev["model"],gate_sha256=sha(path),exposure=cp.digest,
             physics=physical_digest(cp),clock_s=c["task_s"],goal_wrench=target.tolist(),grasp={},
             checkpoints={},stations={},suffix_checked=False)
    folder.mkdir(parents=True,exist_ok=False)
    write(file,r)
    outcome="task_timeout"
    for i in range(45000):
        if d.time-state["pick"]["start"]>=900:
            break
        if is_start:
            for place in SITES:
                if place in r["checkpoints"] or not hit(sim,mission,s,place):
                    continue
                axis=0 if place=="late" else 1
                require(d.qpos[axis]-threshold(s,place)<.02 and i>=35 and not d.xfrc_applied.any(),
                        "unexpected location or incomplete hand change")
                mark=save_checkpoint(sim,state,folder,place)
                r["checkpoints"][place]=mark
                r["stations"][place]=snapshot(sim,RecoveryCheckpoint.load(folder/place),initial)
        mission.update()
        cmd=override(i,action)
        if cmd is not None:
            sim.policy.command[:]=cmd
        if grip=="tighten" and PUSH_TICKS<=i<PUSH_TICKS+25 and mission.state["phase"]=="carry":
            set_hand_closure(sim,closure(i-PUSH_TICKS))
        if i<12*RATE:
            before=sim.policy.inference_count
            for j in range(sim._decim):
                n=i*sim._decim+j
                applied=target if n<h//5 else zero
                d.xfrc_applied[sensors.box]=applied
                sim.step(1)
                v=d.xfrc_applied[sensors.box]
                require(np.array_equal(v,applied) and np.count_nonzero(d.xfrc_applied)==np.count_nonzero(applied)
                        and not d.qfrc_applied.any(),"incorrect applied force")
                measured+=v
                sensors.sample(n,h,v)
            safe(sim,before)
        else:
            step(sim)
        tick=i+1
        if tick==PUSH_TICKS or (tick<PUSH_TICKS and mission.state["finished"]):
            d.xfrc_applied[sensors.box]=0.
            r.update(pulse_ticks=tick,after_load=physical_digest(RecoveryCheckpoint.capture(sim,state)))
        if tick in (10,35,60,85,160,250,500,600):
            r["grasp"][str(tick)]=dict(shift_m=delta(initial,inspect_state(sim,scratch)).tolist(),
                                       tilt_deg=sim.base_tilt_deg(),xyz=d.qpos[50:53].tolist())
        if tick<=12*RATE or tick%2==0 or mission.state["finished"]:
            obj,_=tr.sample(mission.state["phase"],mission.state["route_index"])
            if progress is None:
                diff=route_m(d.qpos[:2],mission.state["route_index"],state["layout"]["route"])-arc
                if resumed(tick,action,diff,sim.base_tilt_deg(),obj["bottom_height_m"],
                           obj["support_contacts"],min(obj["hand_normal_force_n"].values())):
                    progress=tick/RATE
        if mission.state["finished"]:
            outcome=mission.state["outcome"]
            break
    end=save_checkpoint(sim,state,folder,"terminal")
    require(not d.xfrc_applied.any() and "after_load" in r and
            np.allclose(measured/h,target*(r["pulse_ticks"]/RATE),atol=1.e-9,rtol=0)
            and model_hash(sim)==ev["model"] and tr.sim._push is None,"pulse integrity")
    if outcome=="completed":
        require(mission.state["placement"]["qualified_sample"] and end["task_s"]<=900 and
                (not is_start or len(r["checkpoints"])==2),"placement")
    if is_start and first==0 and hand=="ordinary":
        require(g["reference"]==end["physical_digest"],"ordinary no-load terminal differs")
    r.update(tr.save(folder),**sensors.archive(folder,h),terminal=end,outcome=outcome,
             progress_s=progress,first_fall_s=mission.state.get("fall_time"),
             applied_impulse=(measured/h).tolist(),placement=mission.state.get("placement",{}).get("criteria"),
             elapsed_s=end["task_s"],duration_s=end["task_s"]-r["clock_s"])
    if is_start:
        validate_suffix(sim,folder,r)
    r.update(status="complete",finish=utc(),wall_s=round(time.monotonic()-t,3))
    write(file,r)
    print(utc(),ident,outcome,round(r["duration_s"],2),r["wall_s"],flush=True)
    return r


def run(out,mode,part,count):
    root=out/"repeat"
    root.mkdir(exist_ok=True)
    token=(root/f"{mode}-{part}.lock").open("a")
    fcntl.flock(token,fcntl.LOCK_EX|fcntl.LOCK_NB)
    jobs=roster()[part::count]
    file=root/f"{mode}-{part}.json"
    ledger=dict(mode=mode,part=part,count=count,runner=identity(),protocol_sha256=sha(BASE/PLAN),
                jobs=[list(x) for x in jobs])
    if file.exists():
        require(read(file)==ledger,"changed assignment")
    else:
        write(file,ledger)
    for s,h in jobs:
        require(shutil.disk_usage(out).free>6*1024**3,"storage")
        g=start(root,s,h)
        if mode=="parents" or not g["eligible"]:
            continue
        controls={}
        for first in INITIAL:
            for hand in HANDS:
                controls[first,hand]=experiment(root,s,h,first,hand)
            a,b=(controls[first,j] for j in HANDS)
            require(a["exposure"]==b["exposure"] and a["after_load"]==b["after_load"],"timing mismatch")
        if mode=="histories":
            continue
        for site in ("late","early"):
            for force in LOADS:
                for first in INITIAL:
                    for hand in HANDS:
                        if site not in controls[first,hand]["checkpoints"]:
                            continue
                        after=set()
                        for action,grip in responses(hand):
                            require(shutil.disk_usage(out).free>6*1024**3,"storage")
                            r=experiment(root,s,h,first,hand,site,force,action,grip)
                            after.add(r["after_load"])
                        require(len(after)==1,"unpaired responses")
    print(utc(),"done",mode,part,count,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    p.add_argument("mode",choices=("parents","histories","trials"))
    p.add_argument("--part",type=int,default=0)
    p.add_argument("--count",type=int,default=1)
    a=p.parse_args()
    require(0<=a.part<a.count<=48,"worker")
    run(**vars(a))
