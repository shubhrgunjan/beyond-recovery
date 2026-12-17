"""Transfer all eligible marker states, replay controls and log signed loads on Thor."""
from __future__ import annotations

import argparse
import fcntl
from pathlib import Path
import shutil

import fork
from contact import Contacts
from floor_audit import Balance, original
from run_parent import BASE, physical_digest, utc
from support_design import INPUTS, PROTOCOL, SETTINGS, actions, matrix, uid
from support_model import corrected, move
from verify_parents import read, require, sha, write


class Signed(Contacts):
    """Augment the unchanged rollout logger while observing its native substeps."""
    def __init__(self,sim,origin,trace,mu):
        super().__init__(sim,origin,trace,mu)
        self.balance=Balance(sim,trace.tiles)
        self.begin=None

    def observe(self):
        n=len(self.hits)
        super().observe()
        now=self.sim._tick-self.origin-1
        # Check every substep containing a loaded tile. Include unloaded substeps
        # within the first 0.2 s for a complete window and zero impulse.
        loaded=any(hit[1]==0 for hit in self.hits[n:])
        if loaded and self.begin is None:
            self.begin=now
        early=self.begin is not None and now<self.begin+self.balance.hz//5
        if loaded or early:
            self.balance.sample(now*self.dt)

    def save(self,folder):
        record=super().save(folder)
        audited=self.balance.foot_time
        record["all_loaded"]=self.balance.describe()
        self.balance.foot_time=audited[:self.balance.hz//5]
        self.balance.example=None
        record["early"]=self.balance.describe()
        self.balance.foot_time=audited
        return record


def identity():
    return {k:sha(BASE/k) for k in INPUTS}


def execute(root,info,sim,cp,mission,state,details,gate,ident,line,mark,impulse,action,protocol):
    prepared=(info,sim,cp,state,mission,gate)
    require(fork.Contacts is Contacts,"logger already changed")
    fork.Contacts=Signed
    try:
        fork.run(root,ident,line,mark,impulse,action,protocol,prepared=prepared,design=details)
    finally:
        fork.Contacts=Contacts


def source(out,parent,mark,setting):
    manifest=out/"parents"/parent/"manifest.json"
    info=read(manifest)
    f=out/"forks"/uid(parent,mark,"continue")/"summary.json"
    r=read(f)
    require(info["status"]==r["status"]=="complete" and info["outcome"]=="completed"
            and r["parent"]==info["id"]==parent and r["mark"]==mark
            and r["model"]==info["model"] and r["applied_ns"]==[36,0,0]
            and r["protocol_sha256"]==sha(BASE/r["protocol"]),"original not qualified")
    gate=out/"timing"/parent/"gate.json"
    if r["seed"]==1 and mark=="near":
        gate=out/"gates"/parent/"nominal"/"gate.json"
    proof=read(gate)
    require(sha(gate)==r["gate_sha256"] and proof["status"]=="complete"
            and proof["model"]==r["model"] and proof["parent_sha256"]==sha(manifest),"gate invalid")
    cp=original(out,r)
    sim,ev=corrected(info["hz"],info["material"],setting)
    new,state,mission=move(cp,sim,ev,r["model"])
    design=dict(support=ev,runner=identity(),parent_sha256=sha(manifest),
                original_checkpoint=cp.digest,source_sha256=sha(f),
                original_physics=physical_digest(cp),transferred_physics=physical_digest(new),
                reference_terminal=info["checkpoints"]["terminal"]["physical_digest"])
    return dict(info,model=ev["model"]),sim,new,mission,state,design,sha(gate)


def cell(out,setting,parent,mark):
    root=out/"support"/setting
    control=None
    for a in actions(parent,mark):
        name=uid(parent,mark,a)
        file=root/"forks"/name/"summary.json"
        if not file.exists():
            p,sim,cp,mission,state,design,gate=source(out,parent,mark,setting)
            if a:
                ref=out/"forks"/name/"summary.json"
                prev=read(ref)
                require(prev["checkpoint"]==design["original_checkpoint"] and prev["action"]==a
                        and prev["status"]=="complete" and prev["physics"]==design["original_physics"],
                        "unavailable matched action")
                design.update(control_sha256=sha(control),matched_sha256=sha(ref))
            execute(root,p,sim,cp,mission,state,design,gate,parent,"nominal",mark,
                    36 if a else 0,a or "continue",BASE/PROTOCOL)
        r=read(file)
        require(r["id"]==name and r["status"]=="complete" and r["design"]["runner"]==identity()
                and r["protocol_sha256"]==sha(BASE/PROTOCOL)
                and r["design"]["support"]["setting"]==setting,"incorrect record")
        if not a:
            control=file
            if r["outcome"]!="completed" or r["terminal"]["physical_digest"]!=r["design"]["reference_terminal"]:
                print(utc(),name,"zero control ineligible",r["outcome"],flush=True)
                return
        else:
            require(r["pre_response"]==prev_pulse(out,name),"history deviated before response")


def prev_pulse(out,name):
    return read(out/"forks"/name/"summary.json")["pre_response"]


def run(out,setting,mode,part,count):
    target=out/"support"/setting
    target.mkdir(parents=True,exist_ok=True)
    work=list(matrix(mode))
    require(len(set(work))==len(work)==(28 if mode=="timing" else 80),"wrong roster")
    lock=(target/f"{mode}-{part}.lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    ledger=dict(protocol=PROTOCOL,protocol_sha256=sha(BASE/PROTOCOL),runner=identity(),
                setting=setting,mode=mode,part=part,count=count,
                assigned=[list(v) for v in work[part::count]])
    path=target/f"{mode}-{part}.json"
    if path.exists():
        require(read(path)==ledger,"changed plan")
    else:
        write(path,ledger)
    for parent,mark in work[part::count]:
        require(shutil.disk_usage(target).free>6*1024**3,"storage")
        print(utc(),setting,parent,mark,"start",flush=True)
        cell(out,setting,parent,mark)
    print(utc(),"done",setting,mode,part,count,flush=True)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out",type=Path)
    ap.add_argument("setting",choices=SETTINGS)
    ap.add_argument("mode",choices=("timing","replication"))
    ap.add_argument("--part",type=int,default=0)
    ap.add_argument("--count",type=int,default=1)
    a=ap.parse_args()
    require(0<=a.part<a.count<=12,"bad shard")
    run(**vars(a))
