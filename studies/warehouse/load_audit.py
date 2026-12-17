"""Replay the actual load window and check actuator limits by name, including both hands.

The controller's target order differs from the model's actuator order. The original
load sensor partitions the last 14 and the first 29 actuator IDs. These two raw
partitions jointly cover all motors, but neither should be interpreted anatomically.
Keep those records immutable and require agreement with a named, independent audit.
"""
from __future__ import annotations

import argparse
import fcntl
from pathlib import Path
import time

from controls import PUSH_TICKS,RATE,override
from load_design import PROTOCOL,activation,roster,wrench
from load_trials import Sensors,label,safe,stamp
from preparation import closure
from run_parent import BASE,Trace,physical_digest,utc
from support_model import corrected
from verify_parents import (RecoveryCheckpoint,model_hash,np,read,require,restore,sha,write)
from twinbench_engine.cargo import set_hand_closure


def actuator_map(m):
    names=[m.actuator(i).name for i in range(m.nu)]
    fingers=[i for i,n in enumerate(names) if "_hand_" in n]
    arms=[i for i,n in enumerate(names) if any(k in n for k in ("wrist","shoulder","elbow"))]
    rest=[i for i in range(m.nu) if i not in fingers+arms]
    joint=m.actuator_trnid[:,0]
    require(len(names)==len(set(names))==43 and [len(fingers),len(arms),len(rest)]==[14,14,15]
            and len(set(fingers+arms+rest))==m.nu and m.actuator_ctrllimited.all()
            and (m.actuator_gear[:,0]==1).all() and not m.actuator_gear[:,1:].any()
            and (m.actuator_gainprm[:,0]==1).all() and not m.actuator_biasprm.any()
            and (m.actuator_trntype==0).all() and len(set(joint))==m.nu
            and m.jnt_actfrclimited[joint].all() and
            np.array_equal(m.jnt_actfrcrange[joint],m.actuator_ctrlrange)
            and np.array_equal(-m.actuator_ctrlrange[:,0],m.actuator_ctrlrange[:,1]),
            "unexpected motor or joint limits")
    return dict(names=names,fingers=fingers,arms=arms,rest=rest,limits=m.actuator_ctrlrange[:,1].tolist())


class Named(Sensors):
    """Augment the original sensors with the exact vector of physical actuator efforts."""

    def __init__(self,sim,tr):
        super().__init__(sim,tr)
        self.actuators=actuator_map(sim.model)
        self.efforts=[]

    def sample(self,n,h,actual):
        super().sample(n,h,actual)
        self.efforts.append(self.d.actuator_force.copy())

    def audit(self,hz,start_s=0.):
        a=np.stack(self.efforts)
        lim=np.array(self.actuators["limits"])
        require(np.isfinite(a).all() and (abs(a)<=lim+1.e-8).all(),"motor range")
        groups={}
        cut=int(round(hz*start_s))
        require(cut<len(a),"time slice")
        for group in ("fingers","arms","rest"):
            ids=self.actuators[group]
            f=abs(a[cut:,ids])
            at=f>=lim[ids]-1.e-7
            active=at.any(axis=1)
            groups[group]=dict(peak_fraction=float((f/lim[ids]).max()),steps=int(active.sum()),
                               first_s=float(np.argmax(active)/hz+start_s) if active.any() else None,
                               names=[self.actuators["names"][i] for i in np.array(ids)[at.any(axis=0)]])
        return groups

    def archive(self,folder,hz):
        info=super().save(folder)
        path=folder/"actuators.npz"
        info.update(motors=self.actuators,limits=self.audit(hz))
        np.savez_compressed(path,efforts=np.stack(self.efforts).astype(np.float32))
        info["actuator_sha256"]=sha(path)
        return info


def replay(out,r):
    t0=time.monotonic()
    stamp(r)
    root=out/"load"
    trial=root/"trials"/r["id"]
    gate="anticipate" if r["hand"]=="anticipate" else "ordinary"
    path=root/"gates"/label(r["seed"],r["hz"],gate)
    file=root/"audit"/(r["id"]+".json")
    key=dict(id=r["id"],protocol_sha256=sha(BASE/PROTOCOL),script_sha256=sha(__file__),
             source_sha256=sha(trial/"summary.json"),runner=r["runner"])
    if file.exists():
        old=read(file)
        require(all(old[k]==v for k,v in key.items()) and old["status"]=="complete","prior audit")
        return
    hz=r["hz"]
    sim,ev=corrected(hz,"low","firm")
    cp=RecoveryCheckpoint.load(path/"exposure")
    require(cp.digest==r["exposure"] and sha(path/"gate.json")==r["gate_sha256"] and
            model_hash(sim)==r["model"]==ev["model"] and sha(trial/"sensors.npz")==r["sensor_sha256"]
            and sha(trial/"trace.npz")==r["trace_sha256"],"history")
    state,mission=restore(sim,cp)
    d=sim.data
    tr=Trace(sim)
    sensor=Named(sim,tr)
    offset=activation(r["hand"])
    target,zero=np.array(wrench(r["load_n"])),np.zeros(6)
    steps=r["sensor_steps"]
    require(steps%sim._decim==0 and hz//5<=steps<=hz*12,"sample count")
    with np.load(trial/"trace.npz") as data:
        trace={k:data[k][:steps//sim._decim+1] for k in ("qpos","qvel","ctrl","target","command","actuator_force")}
    for i in range(steps//sim._decim):
        mission.update()
        cmd=override(i,r["move"])
        if cmd is not None:
            sim.policy.command[:]=cmd
        if offset is not None and i>=offset and mission.state["phase"]=="carry":
            set_hand_closure(sim,closure(i-offset))
        before=sim.policy.inference_count
        for j in range(sim._decim):
            n=i*sim._decim+j
            applied=target if n<hz//5 else zero
            d.xfrc_applied[sensor.box]=applied
            sim.step(1)
            sensor.sample(n,hz,d.xfrc_applied[sensor.box])
        safe(sim,before)
        if i+1==PUSH_TICKS:
            d.xfrc_applied[sensor.box]=0.
            require(physical_digest(RecoveryCheckpoint.capture(sim,state))==r["after_load"],"pulse mismatch")
        values=(d.qpos,d.qvel,d.ctrl,sim.ctl.target,sim.policy.command,d.actuator_force)
        require(all(np.array_equal(trace[k][i+1],np.asarray(v,dtype=np.float32))
                    for k,v in zip(trace,values,strict=True)),("replay mismatch",i+1))
    with np.load(trial/"sensors.npz") as previous:
        series=np.array(sensor.per_tick,dtype=float)
        require(np.array_equal(previous["rows"],series) and previous["columns"].tolist()==sensor.cols,"sensor trace")
    a=np.stack(sensor.efforts)
    observed=abs(a)>=np.array(sensor.actuators["limits"])-1.e-7
    require(np.array_equal(observed.sum(axis=1),series[:,8:10].sum(axis=1)),"limit counts")
    limits=sensor.audit(hz)
    key.update(motors=sensor.actuators,limits=limits,sensor_steps=steps,trace_equal=True,
               sensors_equal=True,pulse_equal=True,status="complete",
               wall_s=round(time.monotonic()-t0,3),finish=utc())
    write(file,key)
    print(utc(),r["id"],limits["fingers"]["steps"],limits["arms"]["steps"],key["wall_s"],flush=True)


def run(out,mode,part,count):
    root=out/"load"
    lock=(root/f"audit-{mode}-{part}.lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    for seed,hz in roster(mode)[part::count]:
        for path in sorted((root/"trials").glob(f"s{seed}-{hz}-*/summary.json")):
            record=read(path)
            if record["status"]=="complete":
                replay(out,record)
    print(utc(),"scanned",mode,part,count,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    p.add_argument("mode",choices=("development","test"))
    p.add_argument("--part",type=int,default=0)
    p.add_argument("--count",type=int,default=1)
    a=p.parse_args()
    require(0<=a.part<a.count<=12,"worker")
    run(**vars(a))
