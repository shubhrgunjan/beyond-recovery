"""Reproduce a locked approach with altered support, then apply the original command bank."""
from __future__ import annotations

import argparse
import fcntl
from pathlib import Path
import shutil

from controls import ACTIONS
from preparation import END_Y,trigger
from prepare_trials import modify,runner
from run_parent import BASE,Trace,physical_digest,utc
from support_model import corrected,move
from support_trials import execute
from transfer_design import FILES,PLAN,name,parent,roster,uid
from verify_parents import RecoveryCheckpoint,model_hash,np,read,require,sha,write


def identity():
    return {k:sha(BASE/k) for k in FILES}


def source(out,s,h,line):
    base=out/"reserve"
    forecast=out/"forecast"
    lock=base/"choice.json"
    receipt=read(forecast/"receipt.json")
    require(read(lock)["selection"]=="pace" and receipt["test_absent"] and
            receipt["lock_sha256"]==sha(forecast/"forecast-lock.json") and
            read(forecast/"forecast-lock.json")["evidence"]["choice.json"]==sha(lock),"selection")
    path=base/"parents"/parent(s,h)/"manifest.json"
    p=read(path)
    require(p["status"]=="complete" and p["seed"]==s and p["hz"]==h and p["material"]=="low"
            and p["protocol_sha256"]==sha(BASE/"protocol-06.md"),"original parent")
    gf=base/"choices"/parent(s,h)/line/"gate.json"
    g=None
    if p["outcome"]=="completed":
        g=read(gf)
        require(g["status"]=="complete" and g["start"]>=receipt["time"] and g["runner"]==runner()
                and g["line"]==line and g["parent_sha256"]==sha(path)
                and g["selection_sha256"]==sha(lock) and g["target_y"]==trigger(s)
                and g["protocol_sha256"]==p["protocol_sha256"] and g["model"]==p["model"],"original gate")
    return path,p,gf,g


def verify_approach(out,s,h,line):
    """Re-run only the approach under the intervention, before loading the original exact state."""
    file=out/"transfer"/"gates"/name(s,h,line)/"gate.json"
    path,p,gf,g=source(out,s,h,line)
    ref=sha(gf) if g else None
    if file.exists():
        a=read(file)
        require(a["status"]=="complete" and a["runner"]==identity() and a["gate_sha256"]==ref
                and a["protocol_sha256"]==sha(BASE/PLAN) and a["parent_sha256"]==sha(path),"prior transfer")
        return a
    a=dict(id=name(s,h,line),seed=s,hz=h,line=line,protocol=PLAN,protocol_sha256=sha(BASE/PLAN),
           runner=identity(),start=utc(),parent_sha256=sha(path),gate_sha256=ref,
           selection_sha256=sha(out/"reserve"/"choice.json"),receipt_sha256=sha(out/"forecast"/"receipt.json"),
           status="running",eligible=False,reason=None)
    write(file,a)
    if not g or g["outcome"]!="completed":
        a["reason"]="failed_parent" if not g else "failed_approach"
    else:
        sim,ev=corrected(h,"low","firm")
        start=RecoveryCheckpoint.load(path.parent/"approach")
        final=RecoveryCheckpoint.load(gf.parent/"near")
        r=g["checkpoints"]["near"]
        require(start.digest==g["approach"]==p["checkpoints"]["approach"]["digest"]
                and final.digest==r["digest"] and physical_digest(final)==r["physical_digest"]
                and g["exact_replay"] and g["replayed_terminal"]==g["checkpoints"]["terminal"]["digest"],
                "original checkpoints")
        baseline,state,mission=move(start,sim,ev,p["model"])
        tiles=Trace(sim).tiles
        done=False
        n=0
        contact=0
        seen=None
        target=r["tick"]
        while sim._tick<target:
            require(not mission.state["finished"] and sim.data.qpos[1]<trigger(s),"wrong approach clock")
            mission.update()
            if not done:
                modify(sim,line,n)
            calls=sim.policy.inference_count
            for j in range(sim._decim):
                sim.step(1)
                if any(i in tiles or k in tiles for i,k in sim.data.contact.geom):
                    contact+=1
                    if seen is None:
                        seen=(n*sim._decim+j)/h
            require(sim.policy.inference_count==calls+1 and not sim.last_fault and
                    not any(w.number for w in sim.data.warning) and np.isfinite(sim.data.qpos).all()
                    and np.isfinite(sim.data.qvel).all() and not sim.data.xfrc_applied.any(),"physics")
            n+=1
            if not done and sim.data.qpos[1]>=END_Y:
                done=True
                require(n==g["intervention_steps"],"different duration")
        replay=RecoveryCheckpoint.capture(sim,state)
        revised,_,_=move(final,sim,ev,p["model"])
        a.update(support=ev,original_checkpoint=final.digest,physics=physical_digest(final),
                 transferred_checkpoint=revised.digest,replayed_checkpoint=replay.digest,
                 first_contact=seen,contact_steps=contact,approach=start.digest,initial=baseline.digest,
                 compared_steps=n*sim._decim,reference_terminal=g["checkpoints"]["terminal"]["physical_digest"])
        require(done and sim._tick==target and model_hash(sim)==ev["model"],"missed exposure")
        if contact or replay.digest!=revised.digest:
            a["reason"]="prior_contact" if contact else "diverged"
        else:
            a["eligible"]=True
    a.update(status="complete",finish=utc())
    write(file,a)
    print(utc(),a["id"],"transfer",a["eligible"],a["reason"],flush=True)
    return a


def cell(out,s,h,line):
    a=verify_approach(out,s,h,line)
    if not a["eligible"]:
        return
    root=out/"transfer"
    gf=root/"gates"/a["id"]/"gate.json"
    path,p,f,g=source(out,s,h,line)
    original=RecoveryCheckpoint.load(f.parent/"near")
    sim,ev=corrected(h,"low","firm")
    require(ev==a["support"] and original.digest==a["original_checkpoint"],"changed seed")
    for action in (None,*ACTIONS):
        trial=uid(s,h,line,action)
        file=root/"forks"/trial/"summary.json"
        legacy=out/"reserve"/"forks"/uid(s,h,line,action or "continue")/"summary.json"
        prior=read(legacy)
        require(prior["gate_sha256"]==sha(f) and prior["checkpoint"]==original.digest and
                prior["status"]=="complete" and prior["physics"]==a["physics"] and
                prior["applied_ns"]==[36,0,0] and prior["action"]==(action or "continue"),"comparison")
        design=dict(runner=identity(),support=ev,original_checkpoint=original.digest,
                    transfer_sha256=sha(gf),reference_terminal=a["reference_terminal"],
                    source_sha256=sha(legacy),control_sha256=sha(control) if action else None)
        if not file.exists():
            cp,state,mission=move(original,sim,ev,p["model"])
            require(cp.digest==a["replayed_checkpoint"],"different checkpoint")
            execute(root,dict(p,model=ev["model"]),sim,cp,mission,state,design,sha(f),p["id"],line,
                    "near",36 if action else 0,action or "continue",BASE/PLAN)
        r=read(file)
        require(r["status"]=="complete" and r["design"]==design and r["protocol_sha256"]==sha(BASE/PLAN)
                and r["checkpoint"]==a["transferred_checkpoint"] and r["physics"]==a["physics"]
                and r["gate_sha256"]==sha(f) and r["id"]==trial,"prior result")
        if action:
            require(r["pre_response"]==prior["pre_response"],"different force window")
        else:
            control=file
            if r["outcome"]!="completed" or r["terminal"]["physical_digest"]!=a["reference_terminal"]:
                print(utc(),trial,"control ineligible",r["outcome"],flush=True)
                return


def run(out,part,count):
    root=out/"transfer"
    root.mkdir(exist_ok=True)
    handle=(root/f"worker-{part}.lock").open("a")
    fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
    jobs=roster()[part::count]
    path=root/f"worker-{part}.json"
    plan=dict(part=part,count=count,assigned=[list(v) for v in jobs],protocol_sha256=sha(BASE/PLAN),
              runner=identity(),receipt_sha256=sha(out/"forecast"/"receipt.json"))
    if path.exists():
        require(read(path)==plan,"changed assignment")
    else:
        write(path,plan)
    for key in jobs:
        require(shutil.disk_usage(out).free>6*1024**3,"storage")
        cell(out,*key)
    print(utc(),"done",part,count,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    p.add_argument("--part",type=int,default=0)
    p.add_argument("--count",type=int,default=1)
    a=p.parse_args()
    require(0<=a.part<a.count<=12,"worker")
    run(**vars(a))
