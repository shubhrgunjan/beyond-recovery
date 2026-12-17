"""Transfer complete native states to the other declared rate. No selection on outcomes."""
from __future__ import annotations

import argparse
import copy
import fcntl
from pathlib import Path
import shutil
import time

import fork
from controls import ACTIONS, PUSH_TICKS, RATE, override
from delayed import PARENT, identity as delayed_identity
from gates import load_mark, validated
from rate_design import INPUTS, PROTOCOL, alias, code, histories, matrix, name, opposite
from run_parent import BASE, Trace, physical_digest, save_checkpoint, utc
from timing import requested
from verify_parents import (RecoveryCheckpoint, build, model_hash, np, read, require,
                            restore, sha, step, write)
from twinbench_engine.cargo import set_hand_closure
from twinbench_engine.recovery_checkpoint import _canonical_json, _model_fingerprint


def identity():
    return {s:sha(BASE/s) for s in INPUTS}


def transfer(out,info,cp):
    hz=info["hz"]
    to=opposite(hz)
    sim,layout=build(to,info["mu"])
    target=read(out/"parents"/name(info["seed"],to,info["material"])/"manifest.json")
    require(target["hz"]==to and target["mu"]==info["mu"] and target["seed"]==info["seed"]
            and sim._decim==to//50 and sim.model.opt.timestep==1/to
            and model_hash(sim)==target["model"] and cp.simulator["tick"]%(hz//50)==0,"cadence")
    sim.model.opt.timestep=1/hz
    require(model_hash(sim)==info["model"],"model differs beyond timestep")
    sim.model.opt.timestep=1/to
    src=copy.deepcopy(cp)
    src.simulator["tick"]=cp.simulator["tick"]*to//hz
    src.model_fingerprint=_model_fingerprint(sim.model)
    state,mission=restore(sim,src)
    now=RecoveryCheckpoint.capture(sim,state)
    require(now.digest==src.digest and model_hash(sim)==target["model"] and
            cp.simulator["tick"]*to==sim._tick*hz and sim._tick%sim._decim==0
            and np.array_equal(cp.geom_friction,now.geom_friction)
            and np.array_equal(cp.native_state,now.native_state),"transfer mismatch")
    for key in ("controller","policy","policy_identity","task_state"):
        require(_canonical_json(getattr(cp,key))==_canonical_json(getattr(now,key)),key)
    require(_canonical_json(dict(cp.simulator,tick=sim._tick))==_canonical_json(now.simulator),
            "changed simulator state")
    details=dict(original_checkpoint=cp.digest,original_parent=info["id"],original_hz=hz,
                 target_hz=to,original_model=info["model"],original_tick=cp.simulator["tick"],
                 target_tick=sim._tick,original_physics=physical_digest(cp),runner=identity(),
                 target_physics=physical_digest(now),native_equal=True,controller_equal=True,
                 task_equal=True,model_equal_except_dt=True)
    return sim,now,state,mission,target["model"],details


def source(out,seed,hz,material):
    ident=name(seed,hz,material)
    root,info,original=validated(out,ident)
    gatefile=out/"timing"/ident/"gate.json"
    g=read(gatefile)
    require(g["status"]=="complete" and g["protocol_sha256"]==sha(BASE/"protocol-04.md")
            and g["parent_sha256"]==sha(root/"manifest.json") and g["model"]==info["model"]
            and g["verified_terminal"]==info["checkpoints"]["terminal"]["digest"]
            and tuple(g["planned"]["near"])==requested(info)["near"],"protocol 04 source")
    for file,digest in g["runner"].items():
        require(sha(BASE/file)==digest,"source gate changed")
    partner=out/"timing"/name(seed,hz,"dry" if material=="low" else "low")/"gate.json"
    other=read(partner)
    require(other["status"]=="complete" and other["protocol_sha256"]==g["protocol_sha256"]
            and g["checkpoints"]["near"]["physical_digest"]==other["checkpoints"]["near"]["physical_digest"],
            "missing material match")
    cp,_,_=load_mark(original,gatefile.parent,g,"near")
    for a in ACTIONS:
        trial=out/"forks"/fork.identifier(ident,"nominal","near",36,a)/"summary.json"
        r=read(trial)
        require(r["status"]=="complete" and r["checkpoint"]==cp.digest and
                r["protocol_sha256"]==g["protocol_sha256"] and r["gate_sha256"]==sha(gatefile)
                and r["action"]==a and r["applied_ns"]==[36,0,0],"unavailable original comparison")
    sim,now,state,mission,model,details=transfer(out,info,cp)
    details["partner_gate"]=sha(partner)
    return (dict(info,hz=opposite(hz),model=model),sim,now,state,mission,sha(gatefile)),details


def near(out,seed,hz,material):
    root=out/"rate"
    origin=(seed,hz,material)
    for a in (None,*ACTIONS):
        uid=code(*origin,a)
        proof=root/"forks"/uid/"summary.json"
        if not proof.exists():
            prepared,details=source(out,*origin)
            if a is not None:
                control=root/"forks"/code(*origin)/"summary.json"
                r=read(control)
                require(r["design"]==details and r["status"]=="complete" and r["outcome"]=="completed"
                        and r["checkpoint"]==prepared[2].digest and r["model"]==prepared[0]["model"],
                        "no valid rate control")
                details["zero_sha256"]=sha(control)
            fork.run(root,alias(*origin),"nominal","near",36 if a else 0,a or "continue",
                     BASE/PROTOCOL,prepared=prepared,design=details)
        check=read(proof)
        require(check["id"]==uid and check["status"]=="complete" and check["design"]["runner"]==identity()
                and check["protocol_sha256"]==sha(BASE/PROTOCOL),"inconsistent prior output")
        if a is None and check["outcome"]!="completed":
            print(utc(),uid,"ineligible rate control",check["outcome"],flush=True)
            return


def delayed(out,history,mark,grip,action):
    t0=time.monotonic()
    uid="--".join((history,mark,grip,action))
    dest=out/"rate"/"delayed"/uid
    record=dest/"summary.json"
    if record.exists():
        r=read(record)
        require(r["status"]=="complete" and r["runner"]==identity()
                and r["protocol_sha256"]==sha(BASE/PROTOCOL) and r["id"]==uid,"bad previous trial")
        return
    parent,p,original=validated(out,PARENT)
    gate=out/"delayed"/"gates"/history/"gate.json"
    g=read(gate)
    match=out/"delayed"/"trials"/uid/"summary.json"
    old=read(match)
    cp,_,_=load_mark(original,gate.parent,g,mark)
    require(g["runner"]==old["runner"]==delayed_identity() and
            g["protocol_sha256"]==old["protocol_sha256"]==sha(BASE/"protocol-05.md")
            and old["checkpoint"]==cp.digest and old["status"]==g["status"]=="complete"
            and old["gate_sha256"]==sha(gate) and g["model"]==p["model"],"history mismatch")
    sim,now,state,mission,model,design=transfer(out,p,cp)
    dest.mkdir(parents=True,exist_ok=False)
    r=dict(id=uid,first=history,mark=mark,grip=grip,action=action,protocol=PROTOCOL,runner=identity(),
           protocol_sha256=sha(BASE/PROTOCOL),design=design,gate_sha256=sha(gate),
           control_sha256=sha(match),checkpoint=now.digest,clock_s=old["clock_s"],model=model,
           start=utc(),delay_s=.20,additional_impulse_ns=0,status="running")
    write(record,r)
    tr=Trace(sim)
    tr.sample("carry",mission.state["route_index"])
    outcome="task_timeout"
    for i in range(45000):
        if sim.data.time-state["pick"]["start"]>=900:
            break
        mission.update()
        requested_value=override(i,action)
        if requested_value is not None:
            sim.policy.command[:]=requested_value
        if grip=="flexion" and i>=PUSH_TICKS and mission.state["phase"]=="carry":
            set_hand_closure(sim,.65+.25*min(1.,(i-PUSH_TICKS+1)/(RATE*.5)))
        step(sim)
        require(sim._push is None and not sim.data.xfrc_applied[sim._base,:3].any(),"new force")
        if i+1==PUSH_TICKS:
            r["pre_response"]=RecoveryCheckpoint.capture(sim,state).digest
        if i<600 or (i+1)%2==0 or mission.state["finished"]:
            tr.sample(mission.state["phase"],mission.state["route_index"])
        if mission.state["finished"]:
            outcome=mission.state["outcome"]
            break
    term=save_checkpoint(sim,state,dest,"terminal")
    require("pre_response" in r and model_hash(sim)==model,"target state missing")
    if outcome=="completed":
        require(mission.state["placement"]["qualified_sample"] and term["task_s"]<=900,"placement")
    r.update(tr.save(dest),terminal=term,outcome=outcome,elapsed_s=term["task_s"],
             duration_s=term["task_s"]-r["clock_s"],first_fall_s=mission.state.get("fall_time"),
             placement=mission.state.get("placement",{}).get("criteria"),finish=utc(),status="complete",
             wall_s=round(time.monotonic()-t0,3))
    write(record,r)
    print(utc(),uid,outcome,round(r["duration_s"],2),r["wall_s"],flush=True)


def run(out,part,count,mode):
    target=out/"rate"
    target.mkdir(parents=True,exist_ok=True)
    lock=(target/f"{mode}-{part}.lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    work=list(histories() if mode=="delayed" else matrix())
    require(len(set(work))==len(work)==(60 if mode=="delayed" else 80),"wrong roster")
    ledger=dict(protocol=PROTOCOL,sha256=sha(BASE/PROTOCOL),runner=identity(),mode=mode,
                part=part,count=count,assigned=[list(v) for v in work[part::count]])
    path=target/f"{mode}-{part}.json"
    if path.exists():
        require(read(path)==ledger,"changed plan")
    else:
        write(path,ledger)
    for args in work[part::count]:
        require(shutil.disk_usage(target).free>6*1024**3,"storage")
        if mode=="delayed":
            delayed(out,*args)
        else:
            near(out,*args)
    print(utc(),"done",mode,part,count,flush=True)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out",type=Path)
    ap.add_argument("mode",choices=("delayed","near"))
    ap.add_argument("--part",type=int,default=0)
    ap.add_argument("--count",type=int,default=1)
    a=ap.parse_args()
    require(0<=a.part<a.count<=10,"bad worker index")
    run(**vars(a))
