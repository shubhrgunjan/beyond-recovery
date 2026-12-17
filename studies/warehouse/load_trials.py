"""Native off-center cargo loads past the tiles. Protocol 13 only."""
from __future__ import annotations

import argparse
import fcntl
from pathlib import Path
import shutil
import time

from controls import PUSH_TICKS, RATE, override, resumed, route_m
from grasp import delta, handle_vectors
from load_design import (FILES,HANDS,LEVELS,MOVES,PRE_Y,PROTOCOL,activation,label,
                         roster,start_y,trial,wrench)
from preparation import DEV, TEST, closure
from run_parent import BASE, Trace, name, physical_digest, save_checkpoint, utc
from support_model import corrected, move
from verify_parents import (RecoveryCheckpoint,model_hash,mujoco,np,read,require,restore,sha,step,write)
from twinbench_engine.cargo import set_hand_closure


def identity():
    return {f:sha(BASE/f) for f in FILES}


def stamp(record):
    require(record["status"]=="complete" and record["protocol_sha256"]==sha(BASE/PROTOCOL)
            and record["runner"]==identity(),"unexpected prior run")


def reference(out,s,h):
    ident=name(h,"low",s)
    parent=out/"reserve"/"parents"/ident
    pf=parent/"manifest.json"
    p=read(pf)
    require(p["id"]==ident and p["status"]=="complete" and
            p["protocol_sha256"]==sha(BASE/"protocol-06.md") and
            p["outcome"]=="completed" and p["seed"]==s and p["hz"]==h,"parent eligibility")
    cp=RecoveryCheckpoint.load(parent/"near")
    require(cp.digest==p["checkpoints"]["near"]["digest"] and
            physical_digest(cp)==p["checkpoints"]["near"]["physical_digest"],"approach cp")
    return cp,p,sha(pf)


def inspect_state(sim,scratch):
    m=sim.model
    scratch.qpos[:]=sim.data.qpos
    scratch.qvel[:]=sim.data.qvel
    mujoco.mj_forward(m,scratch)
    return handle_vectors(m,scratch)


def safe(sim,old):
    d=sim.data
    require(sim.policy.inference_count==old+1 and not sim.last_fault and
            np.isfinite(d.qpos).all() and np.isfinite(d.qvel).all() and
            not any(w.number for w in d.warning),"physics error")


def record(s,h,identifier,lock):
    return dict(id=identifier,seed=s,hz=h,start=utc(),status="running",protocol=PROTOCOL,
                protocol_sha256=sha(BASE/PROTOCOL),runner=identity(),selection_sha256=lock)


def nearer(sim,mission,tiles):
    """Reproduce the ordinary gait to preparation and watch for tile exposure."""
    before=sim.policy.inference_count
    seen=False
    for _ in range(sim._decim):
        sim.step(1)
        if any(a in tiles or b in tiles for a,b in sim.data.contact.geom):
            seen=True
    safe(sim,before)
    require(not sim.data.xfrc_applied.any() and mission.state["route_index"]==5,"unexpected force or segment")
    return seen


def gate(out,s,h,hand,lock):
    require(hand=="ordinary" or (s in TEST and hand=="anticipate"),"gate arm")
    n=label(s,h,hand)
    target=out/"load"/"gates"/n
    path=target/"gate.json"
    if path.exists():
        old=read(path)
        stamp(old)
        require(old["selection_sha256"]==lock and old["id"]==n,"stale gate")
        return old
    start=time.monotonic()
    source,p,pid=reference(out,s,h)
    sim,ev=corrected(h,"low","firm")
    cp,state,mission=move(source,sim,ev,p["model"])
    target.mkdir(parents=True,exist_ok=False)
    r=record(s,h,n,lock)
    r.update(hand=hand,parent=p["id"],parent_sha256=pid,origin=source.digest,support=ev,
             initial=cp.digest,physics=physical_digest(cp),threshold=start_y(s),
             reference=p["checkpoints"]["terminal"]["physical_digest"],checkpoints={},
             exact=False,tile_before=False,approach_steps=0)
    write(path,r)
    tr=Trace(sim)
    did=False
    steps=0
    exposure=None
    outcome="task_timeout"
    for i in range(45000):
        if sim.data.time-state["pick"]["start"]>=900:
            break
        if not did and sim.data.qpos[1]>=PRE_Y and not mission.state["finished"]:
            r["start_y"]=float(sim.data.qpos[1])
            r["start_s"]=sim.data.time-state["pick"]["start"]
            r["preparation"]=physical_digest(RecoveryCheckpoint.capture(sim,state))
            did=True
        if exposure is None and sim.data.qpos[1]>=start_y(s) and not mission.state["finished"]:
            require(did and steps>=25 and sim.data.qpos[1]-start_y(s)<.01 and
                    mission.state["phase"]=="carry" and mission.state["route_index"]==5,"exposure")
            exposure=save_checkpoint(sim,state,target,"exposure")
            r["checkpoints"]["exposure"]=exposure
            r["approach_steps"]=steps
            r["hand_target"]=sim.ctl.target[-14:].tolist()
            if hand=="ordinary":
                stored=RecoveryCheckpoint.load(target/"exposure")
                # Capture the task and mission through the same restore to avoid stale state.
                state,mission=restore(sim,stored)
        mission.update()
        if exposure is None:
            if did:
                if hand=="anticipate" and mission.state["phase"]=="carry":
                    set_hand_closure(sim,closure(steps))
                steps+=1
            r["tile_before"]|=nearer(sim,mission,tr.tiles)
        else:
            step(sim)
        if i%2==0 or mission.state["finished"]:
            tr.sample(mission.state["phase"],mission.state["route_index"])
        if mission.state["finished"]:
            outcome=mission.state["outcome"]
            break
    end=save_checkpoint(sim,state,target,"terminal")
    r["checkpoints"]["terminal"]=end
    require(model_hash(sim)==ev["model"],"model changed")
    if hand=="ordinary":
        require(end["physical_digest"]==r["reference"],"ordinary endpoint changed")
    if outcome=="completed":
        require(exposure is not None and mission.state["placement"]["qualified_sample"] and end["task_s"]<=900,
                "control placement")
        if hand=="anticipate":
            c=RecoveryCheckpoint.load(target/"exposure")
            again,repeat=restore(sim,c)
            while sim._tick<end["tick"]:
                require(not repeat.state["finished"],"early repeat finish")
                repeat.update()
                step(sim)
            require(RecoveryCheckpoint.capture(sim,again).digest==end["digest"],"alternative replay")
        r["exact"]=True
    r.update(tr.save(target),outcome=outcome,elapsed_s=end["task_s"],status="complete",
             wall_s=round(time.monotonic()-start,3),finish=utc())
    write(path,r)
    print(utc(),n,"gate",outcome,r["tile_before"],r["wall_s"],flush=True)
    return r


class Sensors:
    """Physics-step contact and effort checks for the load window."""
    def __init__(self,sim,tr):
        m=sim.model
        self.tr=tr
        self.m=m
        self.d=sim.data
        self.box=m.body("cargo_box").id
        self.base=sim._base
        require(abs(m.body_mass[self.box]-2)<1e-10,"mass")
        require(np.array_equal(m.opt.gravity,[0.,0.,-9.81]) and m.actuator_ctrllimited.all(),"environment")
        self.moving=m.body_rootid[m.geom_bodyid]
        self.box_geoms=set(np.flatnonzero(m.geom_bodyid==self.box))
        self.hand_geoms={i for i in range(m.ngeom) if "_hand_" in m.body(m.geom_bodyid[i]).name
                         or "wrist_yaw_link" in m.body(m.geom_bodyid[i]).name}
        self.per_tick=[]
        self.force=np.zeros(6)
        self.upper=m.actuator_ctrlrange[:,1]
        self.lower=m.actuator_ctrlrange[:,0]
        self.cols=["time_s","tile","shelf","external_support","max_hand_n","max_hand_penetration_m",
                   "max_robot_n","max_robot_penetration_m","grip_at_limit","other_at_limit",
                   "applied_fx","applied_fy","applied_fz","applied_mx","applied_my","applied_mz"]

    def sample(self,n,h,actual):
        d=self.d
        tile=shelf=outside=False
        hand=hand_dist=robot=robot_dist=0.
        for k,(a,b) in enumerate(d.contact.geom):
            is_box=a in self.box_geoms or b in self.box_geoms
            is_tile=a in self.tr.tiles or b in self.tr.tiles
            is_shelf=a in self.tr.shelves or b in self.tr.shelves
            if not (is_box or is_tile or is_shelf):
                continue
            mujoco.mj_contactForce(self.m,d,k,self.force)
            f=float(self.force[0])
            if f<=.001:
                continue
            tile|=is_tile
            shelf|=is_shelf
            if is_box:
                other=b if a in self.box_geoms else a
                if self.moving[other]!=self.base:
                    outside=True
                else:
                    penetration=max(0.,-d.contact[k].dist)
                    robot=max(robot,f)
                    robot_dist=max(robot_dist,penetration)
                    if other in self.hand_geoms:
                        hand=max(hand,f)
                        hand_dist=max(hand_dist,penetration)
        values=d.actuator_force
        at=(values>=self.upper-1e-7)|(values<=self.lower+1e-7)
        self.per_tick.append((n/h,tile,shelf,outside,hand,hand_dist,robot,robot_dist,
                              at[-14:].sum(),at[:-14].sum(),*actual))

    def save(self,folder):
        series=np.array(self.per_tick,dtype=float)
        file=folder/"sensors.npz"
        np.savez_compressed(file,rows=series,columns=self.cols)
        return dict(sensor_sha256=sha(file),maxima=dict(zip(self.cols[1:10],series[:,1:10].max(0).tolist())),
                    sensor_steps=len(series))


def branch(out,s,h,hand,load,action,lock):
    origin="anticipate" if hand=="anticipate" else "ordinary"
    gate_folder=out/"load"/"gates"/label(s,h,origin)
    gf=gate_folder/"gate.json"
    g=read(gf)
    stamp(g)
    require(g["exact"] and g["selection_sha256"]==lock and g["outcome"]=="completed","unqualified gate")
    ident=trial(s,h,hand,load,action)
    dest=out/"load"/"trials"/ident
    file=dest/"summary.json"
    if file.exists():
        r=read(file)
        stamp(r)
        require(r["gate_sha256"]==sha(gf) and r["selection_sha256"]==lock and r["id"]==ident,"stale result")
        return
    t0=time.monotonic()
    sim,ev=corrected(h,"low","firm")
    cp=RecoveryCheckpoint.load(gate_folder/"exposure")
    require(ev==g["support"] and cp.digest==g["checkpoints"]["exposure"]["digest"]
            and physical_digest(cp)==g["checkpoints"]["exposure"]["physical_digest"],"exposure gate")
    state,mission=restore(sim,cp)
    d=sim.data
    tr=Trace(sim)
    sensors=Sensors(sim,tr)
    offset=activation(hand)
    dest.mkdir(parents=True,exist_ok=False)
    r=record(s,h,ident,lock)
    r.update(gate_sha256=sha(gf),hand=hand,move=action,load_n=load,model=ev["model"],
             goal_wrench=wrench(load),exposure=cp.digest,physics=physical_digest(cp),ramp_tick=offset,
             clock_s=g["checkpoints"]["exposure"]["task_s"],grasp={})
    write(file,r)
    scratch=mujoco.MjData(sim.model)
    reference=inspect_state(sim,scratch)
    start=route_m(d.qpos[:2],5,state["layout"]["route"])
    measured=np.zeros(6)
    target=np.array(wrench(load))
    zero=np.zeros(6)
    outcome="task_timeout"
    progress=None
    tr.sample("carry",5)
    push_end=PUSH_TICKS*sim._decim
    for i in range(45000):
        if d.time-state["pick"]["start"]>=900:
            break
        mission.update()
        cmd=override(i,action)
        if cmd is not None:
            sim.policy.command[:]=cmd
        if offset is not None and i>=offset and mission.state["phase"]=="carry":
            set_hand_closure(sim,closure(i-offset))
        if i<12*RATE:
            before=sim.policy.inference_count
            for j in range(sim._decim):
                n=i*sim._decim+j
                applied=target if n<push_end else zero
                d.xfrc_applied[sensors.box]=applied
                sim.step(1)
                v=d.xfrc_applied[sensors.box]
                require(np.array_equal(v,applied) and np.count_nonzero(d.xfrc_applied)==np.count_nonzero(applied)
                        and not d.qfrc_applied.any(),"wrench history")
                measured+=v
                sensors.sample(n,h,v)
            safe(sim,before)
        else:
            step(sim)
        tick=i+1
        if tick==PUSH_TICKS:
            d.xfrc_applied[sensors.box]=0.
            r["after_load"]=physical_digest(RecoveryCheckpoint.capture(sim,state))
        if tick in (10,35,60,85,160,250,500,600):
            current=inspect_state(sim,scratch)
            r["grasp"][str(tick)]=dict(shift_m=delta(reference,current).tolist(),
                                       tilt_deg=sim.base_tilt_deg(),xyz=d.qpos[50:53].tolist())
        if tick<=12*RATE or tick%2==0 or mission.state["finished"]:
            obj,_=tr.sample(mission.state["phase"],mission.state["route_index"])
            if progress is None:
                arc=route_m(d.qpos[:2],mission.state["route_index"],state["layout"]["route"])-start
                if resumed(tick,action,arc,sim.base_tilt_deg(),obj["bottom_height_m"],obj["support_contacts"],
                           min(obj["hand_normal_force_n"].values())):
                    progress=tick/RATE
        if mission.state["finished"]:
            outcome=mission.state["outcome"]
            break
    end=save_checkpoint(sim,state,dest,"terminal")
    require(not d.xfrc_applied.any() and "after_load" in r and
            np.allclose(measured/h,target*.2,atol=1e-9,rtol=0) and model_hash(sim)==ev["model"],"impulse")
    if outcome=="completed":
        require(mission.state["placement"]["qualified_sample"] and end["task_s"]<=900,"placement")
    r.update(tr.save(dest),**sensors.save(dest),terminal=end,outcome=outcome,progress_s=progress,
             first_fall_s=mission.state.get("fall_time"),applied_impulse=(measured/h).tolist(),
             placement=mission.state.get("placement",{}).get("criteria"),elapsed_s=end["task_s"],
             duration_s=end["task_s"]-r["clock_s"],finish=utc(),wall_s=round(time.monotonic()-t0,3),
             status="complete")
    write(file,r)
    print(utc(),ident,outcome,round(r["duration_s"],2),r["wall_s"],flush=True)


def run(out,mode,part,count):
    root=out/"load"
    root.mkdir(exist_ok=True)
    handle=(root/f"{mode}-{part}.lock").open("a")
    fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
    selected=None
    lock=None
    if mode=="test":
        file=root/"choice.json"
        selection=read(file)
        selected=selection["load_n"]
        require(selected in LEVELS and selection["protocol_sha256"]==sha(BASE/PROTOCOL)
                and selection["runner"]==identity() and (out/"forecast"/"receipt.json").is_file(),"load choice")
        lock=sha(file)
    jobs=roster(mode)[part::count]
    roster_file=root/f"{mode}-{part}.json"
    plan=dict(mode=mode,part=part,count=count,assigned=[list(z) for z in jobs],runner=identity(),
              selection_sha256=lock,protocol_sha256=sha(BASE/PROTOCOL))
    if roster_file.exists():
        require(read(roster_file)==plan,"design changed")
    else:
        write(roster_file,plan)
    for s,h in jobs:
        require(shutil.disk_usage(out).free>6*1024**3,"storage")
        controls={k:gate(out,s,h,k,lock) for k in (("ordinary","anticipate") if selected else ("ordinary",))}
        for f in ((selected,) if selected else LEVELS):
            for hand in (HANDS if selected else ("ordinary",)):
                if not controls["anticipate" if hand=="anticipate" else "ordinary"]["exact"]:
                    continue
                for a in (MOVES if selected else ("continue",)):
                    branch(out,s,h,hand,f,a,lock)
    print(utc(),"done",mode,part,count,flush=True)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out",type=Path)
    ap.add_argument("mode",choices=("development","test"))
    ap.add_argument("--part",type=int,default=0)
    ap.add_argument("--count",type=int,default=1)
    args=ap.parse_args()
    require(0<=args.part<args.count<=12,"invalid worker")
    run(**vars(args))
