"""Extract training states and forecast two unpushed approach trajectories before test pushes."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import fcntl
from pathlib import Path
import shutil
import subprocess
import sys
import time

from forecast_model import PROTOCOL,vector
from gates import load_mark,validated
from preparation import DEV,END_Y,LINES,RATES,TEST,trigger
from prepare_trials import check_selection,modify
from run_parent import BASE, name, physical_digest, utc
from verify_parents import (RecoveryCheckpoint, build, model_hash, mujoco, np, read, require,
                            sha, step, write)

GRID=tuple(trigger(s) for s in DEV)


def identity():
    return {s:sha(BASE/s) for s in ("forecast_trials.py","forecast_model.py","gates.py",
           "prepare_trials.py","preparation.py","controls.py","verify_parents.py","run_parent.py")}


def measure(sim,d):
    m=sim.model
    d.qpos[:]=sim.data.qpos
    mujoco.mj_kinematics(m,d)
    left=d.xpos[m.body("left_ankle_roll_link").id]
    right=d.xpos[m.body("right_ankle_roll_link").id]
    rot=d.xmat[sim._base].reshape(3,3)
    values=vector(d.qpos,sim.data.qvel,left,right,rot)
    require(np.isfinite(list(values.values())).all(),"bad observation")
    return values


def training(out):
    root=out/"forecast"/"training"
    root.mkdir(parents=True,exist_ok=True)
    for hz in RATES:
        sim,_=build(hz,.10)
        scratch=mujoco.MjData(sim.model)
        model=model_hash(sim)
        for seed in range(100,120):
            ident=name(hz,"low",seed)
            file=root/(ident+".json")
            folder=out/"timing"/ident
            src=folder/"gate.json"
            if file.exists():
                old=read(file)
                require(old["runner"]==identity() and old["gate_sha256"]==sha(src)
                        and old["protocol_sha256"]==sha(BASE/PROTOCOL),"changed training inputs")
                continue
            g=read(src)
            p=out/"parents"/ident/"manifest.json"
            require(g["status"]=="complete" and g["model"]==model and
                    g["protocol_sha256"]==sha(BASE/"protocol-04.md") and
                    g["verified_terminal"]==read(p)["checkpoints"]["terminal"]["digest"]
                    and g["parent_sha256"]==sha(p),"training gate")
            cp,state,mission=load_mark(sim,folder,g,"near")
            obs=measure(sim,scratch)
            require(RecoveryCheckpoint.capture(sim,state).digest==cp.digest,"observation changed state")
            write(file,dict(id=ident,seed=seed,hz=hz,material="low",mark="near",runner=identity(),
                  status="complete",protocol=PROTOCOL,protocol_sha256=sha(BASE/PROTOCOL),
                  gate_sha256=sha(src),model=model,physics=physical_digest(cp),checkpoint=cp.digest,
                  features=obs,finish=utc()))
            print(ident,"features",flush=True)


def sim_approach(source,p,sim,modes):
    scratch=mujoco.MjData(sim.model)
    data=[]
    for mode in modes:
        cp,state,mission=load_mark(sim,source,p,"approach")
        end=False
        samples=[]
        for i in range(30000):
            if sim.data.time-state["pick"]["start"]>=900:
                break
            mission.update()
            if not end and not mission.state["finished"]:
                require(mission.state["phase"]=="carry" and mission.state["route_index"]==5,"left aisle")
                modify(sim,mode,i)
            step(sim)
            if mission.state["finished"]:
                break
            if not end and sim.data.qpos[1]>=END_Y:
                end=True
                require(sim.data.qpos[1]<GRID[0],"premature exposure")
            if sim.data.qpos[1]>=GRID[len(samples)]:
                y=GRID[len(samples)]
                require(end and sim.data.qpos[1]-y<.010 and mission.state["phase"]=="carry"
                        and mission.state["route_index"]==5,"wrong checkpoint")
                event=RecoveryCheckpoint.capture(sim,state)
                obs=measure(sim,scratch)
                samples.append(dict(threshold=y,available=True,progress=float(sim.data.qpos[1]),
                    prediction_horizon_s=(i+1)/50.,clock_s=sim.data.time-state["pick"]["start"],
                    checkpoint=event.digest,physics=physical_digest(event),features=obs))
                if len(samples)==len(GRID):
                    break
        for y in GRID[len(samples):]:
            require(mission.state["finished"] or sim.data.time-state["pick"]["start"]>=900,
                    "forecast unexpectedly truncated")
            samples.append(dict(threshold=y,available=False))
        data.append(dict(approach=cp.digest,line=mode,predictions=samples))
    require(model_hash(sim)==p["model"],"changed forecast environment")
    return data


def pilot(out):
    for hz in RATES:
        ident=name(hz,"low",DEV[0])
        source,p,sim=validated(out/"reserve",ident)
        data=sim_approach(source,p,sim,LINES)
        for item in data:
            gate=read(out/"reserve"/"choices"/ident/item["line"]/"gate.json")
            a=item["predictions"][0]
            require(gate["checkpoints"]["near"]["digest"]==a["checkpoint"] and
                    gate["target_y"]==a["threshold"] and a["physics"]==gate["checkpoints"]["near"]["physical_digest"],
                    "held-out measurement would not match")
        print(ident,"calibration",len(data),len(GRID),flush=True)


def absent(base):
    paths=list((base/"forks").glob("s3*"))+list((base/"choices").glob("s3*"))
    require(not paths and not (base/"test-plan.json").exists(),"holdout already started")


def entry(out,seed,hz,mode):
    base=out/"reserve"
    ident=name(hz,"low",seed)
    dest=base/"parents"/ident/"manifest.json"
    lock=check_selection(base,seed,"ordinary")
    require(shutil.disk_usage(out).free>6*1024**3,"insufficient space")
    selected=read(base/"choice.json")["selection"]
    if mode=="parents":
        if dest.exists():
            d=read(dest)
            require(d["status"]=="complete" and d["protocol_sha256"]==sha(BASE/"protocol-06.md")
                    and d["id"]==ident,"incomplete prior parent")
            return
        log=base/"logs"/("parent-"+ident+".log")
        with log.open("x") as f:
            subprocess.run([sys.executable,"-u",str(BASE/"run_parent.py"),str(hz),"low",str(seed),
                            str(base),"--protocol",str(BASE/"protocol-06.md")],check=True,
                           stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT)
        r=read(dest)
        print(utc(),ident,r["outcome"],r["wall_s"],flush=True)
        return
    target=out/"forecast"/"test"/(ident+".json")
    if target.exists():
        old=read(target)
        require(old["status"]=="complete" and old["runner"]==identity() and
                old["selection_sha256"]==lock and old["parent_sha256"]==sha(dest) and
                old["protocol_sha256"]==sha(BASE/PROTOCOL),"unexpected previous predictor")
        return
    p=read(dest)
    info=dict(id=ident,seed=seed,hz=hz,protocol=PROTOCOL,protocol_sha256=sha(BASE/PROTOCOL),
              runner=identity(),selection_sha256=lock,parent_sha256=sha(dest),
              model=p["model"],start=utc(),status="running",options=[])
    require(p["status"]=="complete" and p["protocol_sha256"]==sha(BASE/"protocol-06.md"),
            "unverified qualification")
    if p["outcome"]=="completed":
        source,p,sim=validated(base,ident)
        info["options"]=sim_approach(source,p,sim,("ordinary",selected))
    info.update(finish=utc(),status="complete")
    write(target,info)
    print(utc(),ident,"forecast trajectories",len(info["options"]),flush=True)


def run(out,mode,workers,part,count):
    if mode=="training":
        training(out)
    elif mode=="calibrate":
        pilot(out)
    else:
        absent(out/"reserve")
        token=(out/f"forecast-{mode}-{part}.lock").open("a")
        fcntl.flock(token,fcntl.LOCK_EX|fcntl.LOCK_NB)
        keys=[(s,h) for s in TEST for h in RATES][part::count]
        if mode=="parents":
            with ThreadPoolExecutor(max_workers=workers) as pool:
                list(pool.map(lambda x:entry(out,*x,mode),keys))
        else:
            for s,h in keys:
                entry(out,s,h,mode)
        absent(out/"reserve")
        print(utc(),mode,"finished",len(keys),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    parser.add_argument("mode",choices=("training","calibrate","parents","forecast"))
    parser.add_argument("--workers",type=int,choices=range(1,11),default=8)
    parser.add_argument("--part",type=int,default=0)
    parser.add_argument("--count",type=int,default=1)
    a=parser.parse_args()
    require(0<=a.part<a.count<=8 and (a.mode=="forecast" or a.count==1),"invalid forecast shard")
    run(**vars(a))
