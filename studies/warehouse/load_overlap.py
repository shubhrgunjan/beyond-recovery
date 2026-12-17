"""Identify the two collision geometries responsible for peak penetration during load tests."""
from __future__ import annotations

import argparse
from pathlib import Path

from controls import PUSH_TICKS,RATE
from load_design import (LEVELS, label, roster,trial,wrench)
from load_trials import stamp,safe
from run_parent import BASE,Trace,physical_digest
from support_model import corrected
from verify_parents import (RecoveryCheckpoint,model_hash,mujoco,np,read,require,restore,sha,write)


def replay(out,s,h,level):
    root=out/"load"
    name=trial(s,h,"ordinary",level,"continue")
    folder=root/"trials"/name
    path=folder/"summary.json"
    source=read(path)
    stamp(source)
    dest=root/"overlap"/(name+".json")
    if dest.exists():
        prev=read(dest)
        require(prev["script_sha256"]==sha(__file__) and prev["summary_sha256"]==sha(path),"prior file")
        return prev
    require(source["sensor_sha256"]==sha(folder/"sensors.npz") and
            source["trace_sha256"]==sha(folder/"trace.npz"),"incorrect records")
    with np.load(folder/"sensors.npz") as f:
        sensors=f["rows"]
    with np.load(folder/"trace.npz") as f:
        tr={k:f[k] for k in ("time","qpos","qvel","ctrl","command","target")}
    gate=root/"gates"/label(s,h,"ordinary")
    cp=RecoveryCheckpoint.load(gate/"exposure")
    sim,ev=corrected(h,"low","firm")
    require(source["model"]==model_hash(sim)==ev["model"] and source["exposure"]==cp.digest and
            source["gate_sha256"]==sha(gate/"gate.json"),"replay history")
    state,mission=restore(sim,cp)
    m=sim.model
    d=sim.data
    box=m.body("cargo_box").id
    roots=m.body_rootid[m.geom_bodyid]
    parts=set(np.flatnonzero(m.geom_bodyid==box))
    vec=np.zeros(6)
    target=np.asarray(wrench(level))
    zero=np.zeros(6)
    idx=int(sensors[:,7].argmax())
    last=max(PUSH_TICKS,(idx//sim._decim)+1)
    result=None
    for i in range(last):
        mission.update()
        before=sim.policy.inference_count
        for j in range(sim._decim):
            n=i*sim._decim+j
            d.xfrc_applied[box]=target if n<h//5 else zero
            sim.step(1)
            require(np.array_equal(sensors[n,10:],d.xfrc_applied[box]),"off-center load")
            if n==idx:
                values=[]
                for k,(a,b) in enumerate(d.contact.geom):
                    if not (a in parts or b in parts):
                        continue
                    if b in parts:
                        a,b=b,a
                    if roots[b]!=sim._base:
                        continue
                    mujoco.mj_contactForce(m,d,k,vec)
                    if vec[0]<=.001:
                        continue
                    values.append(dict(cargo=m.geom(a).name or "crate",partner=m.body(m.geom_bodyid[b]).name,
                        depth_m=float(max(0.,-d.contact[k].dist)),normal_n=float(vec[0]),
                        xyz=d.contact[k].pos.tolist(),cargo_id=int(a),robot_id=int(b),
                        cargo_size=m.geom_size[a].tolist(),partner_bound=m.geom_size[b].tolist()))
                result=max(values,key=lambda x:x["depth_m"])
                require(result["depth_m"]==sensors[idx,7],"wrong contact")
        safe(sim,before)
        if i+1==PUSH_TICKS:
            d.xfrc_applied[box]=0.
            require(physical_digest(RecoveryCheckpoint.capture(sim,state))==source["after_load"],"pulse")
        for key,val in zip(tr,([d.time],d.qpos,d.qvel,d.ctrl,sim.policy.command,sim.ctl.target),strict=True):
            require(np.array_equal(tr[key][i+1],np.asarray(val,dtype=np.float32)),"different trace")
    data=dict(seed=s,hz=h,id=name,level=level,summary_sha256=sha(path),sensor_sha256=sha(folder/"sensors.npz"),
              script_sha256=sha(__file__),time_s=idx/h,replayed_ticks=last,peak=result,
              over_5mm_s=float(np.count_nonzero(sensors[:,7]>.005)/h))
    write(dest,data)
    print(name,"paired row",round(result["depth_m"]*1.e3,3),result["cargo"],result["partner"],flush=True)
    return data


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    args=p.parse_args()
    for s,h in roster("development"):
        for level in LEVELS[-2:]:
            replay(args.out,s,h,level)
