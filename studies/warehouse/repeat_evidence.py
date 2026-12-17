"""Offline state, force, motor and trajectory checks for protocol 14."""
from __future__ import annotations

from functools import lru_cache
from hashlib import sha256
import numpy as np

from controls import PUSH_TICKS,RATE
from evidence import RAW,check,read,script_hash,sha,verify_stamp
from grasp import delta
from integrity import native,validate_trace
from load_checks import placed,sensor_check,targets,trace_check
from repeat_design import (FILES,HANDS,INITIAL,LOADS,PLAN,SITES,history_name,responses,roster,
                           start_name,threshold,trial_name,wrench)
from support_results import model

ROOT=RAW/"repeat"


def header(r,s,h,ident):
    verify_stamp(r,PLAN,ident)
    check(r["id"]==ident and r["seed"]==s and r["hz"]==h and r["finish"]>=r["start"] and
          r["runner"]=={f:script_hash(f) for f in FILES},(ident,"source"))


def cp_view(folder,mark,item,view,s,hand,ref=None):
    meta=native(folder/mark,item)
    index=6 if mark=="late" else 5
    axis=0 if mark=="late" else 1
    m=meta["task_state"]["mission"]
    check(m["phase"]=="carry" and m["route_index"]==index and not m["finished"]
          and 0<=item["xyz"][axis]-threshold(s,mark)<.02 and view["body_xyz"]==item["xyz"]
          and view["finger_target"]==meta["controller"]["target"]["data"][-14:],"exposure")
    targets(np.array([view["finger_target"]]),.90 if hand=="early" else .65)
    with np.load(folder/mark/"recovery-checkpoint.npz") as f:
        q=f["native_state"][1:58]
        w,x,y,z=q[53:57]
        deg=np.rad2deg(np.arccos(np.clip(1.-2.*(x*x+y*y)/(w*w+x*x+y*y+z*z),-1.,1.)))
        check(np.array_equal(q[50:53],view["crate_xyz"]) and abs(view["crate_deg"]-deg)<1.e-6,
              "crate state")
    if ref is not None:
        check(np.array_equal(delta(ref,view["vectors"]),view["shift_m"]),"handle displacement")


@lru_cache(maxsize=48)
def start(s,h):
    ident=start_name(s,h)
    directory=ROOT/"parents"/ident
    path=directory/"manifest.json"
    p=read(path)
    verify_stamp(p,PLAN,ident)
    rng=np.random.default_rng(s)
    check(p["id"]==ident and p["seed"]==s and p["hz"]==h and np.array_equal(rng.normal(0,.002,2),p["xy"])
          and rng.normal(0,.004)==p["yaw"] and p["parameters"]["mass"]==2 and p["material"]=="low"
          and p["mu"]==.1 and p["route_m"]==47.25 and p["deadline_s"]==900
          and p["parameters"]["physics_dt"]==1/h and not p["sampled_max_loads"][3],"new parent")
    validate_trace(directory,p)
    root=ROOT/"starts"/ident
    gf=root/"gate.json"
    g=read(gf)
    header(g,s,h,ident)
    check(g["parent_sha256"]==sha(path) and g["outcome"]==p["outcome"] and
          g["eligible"]==(p["outcome"]=="completed") and g["threshold"]==threshold(s,"first"),
          (ident,"parent link"))
    item=g["checkpoints"].get("first")
    view=g.get("snapshot",{})
    if g["eligible"]:
        validate_trace(root,g)
        near=p["checkpoints"]["near"]
        model(g["support"],"firm")
        cp_view(root,"first",item,view,s,"ordinary")
        check(p["model"]==g["support"]["original_model"] and p["pickup"]["handoff_qualified"]
              and g["reference"]==p["checkpoints"]["terminal"]["physical_digest"] and
              g["physics"]==near["physical_digest"] and g["original"]==near["digest"] and
              g["before_steps"]==item["tick"]-near["tick"] and g["initial"]!=g["original"],
              "pre-load history")
        with np.load(root/"trace.npz") as f:
            check(len(f["time"])==g["samples"]==g["before_steps"]//(h//RATE)+1 and
                  not f["applied"].any() and (f["qpos"][:-1,1]<g["threshold"]+1.e-6).all() and
                  np.array_equal(f["qpos"][-1,:3],np.array(item["xyz"],np.float32)),"first crossing")
    row=dict(id=ident,seed=s,hz=h,outcome=p["outcome"],qualified=int(g["eligible"]),
             tile_before=g["tile_before"],threshold=g["threshold"],x_m=item["xyz"][0] if item else None,
             y_m=item["xyz"][1] if item else None,clock_s=item["task_s"] if item else None,
             reference=g.get("reference"),exposure=item["digest"] if item else None,
             physics=item["physical_digest"] if item else None,body_deg=view.get("body_deg"),
             crate_deg=view.get("crate_deg"),parent_sha256=sha(path),gate_sha256=sha(gf),
             trace_sha256=g.get("trace_sha256"),model=g.get("support",{}).get("model"))
    return g,row


def saved_efforts(root,r):
    fp=root/"actuators.npz"
    check(sha(fp)==r["actuator_sha256"],"motor checksum")
    with np.load(fp) as f:
        a=abs(f["efforts"].astype(float))
    m=r["motors"]
    limit=np.array(m["limits"])
    check(a.shape==(r["sensor_steps"],43) and (a<=limit+1.e-6).all(),"efforts")
    for kind,record in r["limits"].items():
        ids=m[kind]
        ratio=(a[:,ids]/limit[ids]).max()
        # The archive is float32. Bound the count at the original full-precision threshold.
        at=limit[ids]-1.e-7
        eps=np.spacing(limit[ids].astype(np.float32))*.51
        low=(a[:,ids]>=at+eps).any(axis=1).sum()
        high=(a[:,ids]>=at-eps).any(axis=1).sum()
        check(abs(ratio-record["peak_fraction"])<1.e-6 and low<=record["steps"]<=high,"named efforts")


def behavior(folder):
    """Count distinct realized inputs and poses, catching indistinguishable responses."""
    with np.load(folder/"trace.npz") as z:
        sl=slice(PUSH_TICKS+1,12*RATE+1)
        made=z["command"][sl]
        target=z["target"][sl,29:]
        pose=z["qpos"][sl]
    return dict(response_samples=len(made),
                input_sha256=sha256(made.tobytes()+target.tobytes()).hexdigest(),
                pose_sha256=sha256(pose.tobytes()).hexdigest())


def initial_state(s,h,sensitivity):
    if sensitivity:
        from grip_evidence import repeat_start
        return repeat_start(s,h)
    return start(s,h)


def measure(s,h,first,hand,site="first",force=None,action="continue",grip="hold",*,sensitivity=False):
    history=history_name(s,h,first,hand)
    initial=site=="first"
    src,start_row=initial_state(s,h,sensitivity)
    root=RAW/"grip"/"repeat" if sensitivity else ROOT
    config="config" if sensitivity else "support"
    if initial:
        g=src
        gf=root/"starts"/src["id"]/"gate.json"
        force=first
        grip="tighten" if hand=="early" else "hold"
        ident=history
        folder=root/"histories"/history
    else:
        gf=root/"histories"/history/"summary.json"
        g=read(gf)
        check(g["suffix_checked"] and (action,grip) in responses(hand),"history")
        ident=trial_name(s,h,first,hand,site,force,action,grip)
        folder=root/"trials"/ident
    path=folder/"summary.json"
    r=read(path)
    if sensitivity:
        import grip_evidence
        grip_evidence.header(r,s,h,ident,"repeat","handles")
        check(r["source"]==gf.parent.name and r["ramp_tick"]==(PUSH_TICKS if grip=="tighten" else None),
              "adjusted source")
    else:
        header(r,s,h,ident)
    marker=g["checkpoints"][site]
    check(r["history"]==history and r["first_n"]==first and r["hand"]==hand and
          r["station"]==site and r["load_n"]==force and r["move"]==action and r["grip"]==grip
          and r["goal_wrench"]==list(wrench(site,force)) and r["model"]==r[config]["model"]
          and r[config]==g[config]==src[config] and r["gate_sha256"]==sha(gf)
          and r["clock_s"]==marker["task_s"] and r["exposure"]==marker["digest"]
          and r["physics"]==marker["physical_digest"] and
          r["terminal"]["tick"]==marker["tick"]+round(h*r["duration_s"]),"branch check")
    tr=trace_check(folder,r,gf.parent,site,base=.65 if initial or hand=="ordinary" else .90,
                   ramp=PUSH_TICKS if grip=="tighten" else None,move=action)
    saved_efforts(folder,r)
    info=sensor_check(folder,r,wrench(site,force),cut=tr["threshold_s"],verified=r)
    row=dict(**{k:r[k] for k in ("id","seed","hz","history","first_n","hand","station","load_n","move",
              "grip","model","clock_s","physics","exposure","after_load","outcome","elapsed_s","duration_s",
              "progress_s","pulse_ticks","gate_sha256","sensor_sha256","trace_sha256","actuator_sha256")},
             terminal=r["terminal"]["physical_digest"],success=int(r["outcome"]=="completed"),
             **tr,**info,**behavior(folder),summary_sha256=sha(path))
    stations=[]
    if initial:
        if not sensitivity and first==0 and hand=="ordinary":
            check(row["success"] and row["terminal"]==start_row["reference"],"zero replay")
        check(set(r["stations"])==set(r["checkpoints"]) and bool(r["stations"])==r["suffix_checked"]
              and (not row["success"] or set(r["checkpoints"])==set(SITES)),"saved histories")
        with np.load(folder/"trace.npz") as raw:
            times=raw["time"][:,0].astype(float)
            tr_ticks=np.rint((times-times[0])*RATE).astype(int)
            q=raw["qpos"]
        for station in SITES:
            if station not in r["checkpoints"]:
                continue
            item=r["checkpoints"][station]
            view=r["stations"][station]
            cp_view(folder,station,item,view,s,hand,src["snapshot"]["vectors"])
            delay=item["task_s"]-r["clock_s"]
            check(0.70-1.e-6<=delay<r["duration_s"] and
                  round(delay*h)==item["tick"]-marker["tick"],"exposure timing")
            location=np.flatnonzero(tr_ticks==round(delay*RATE))
            if len(location):
                check(np.array_equal(q[location[0],:3],np.array(item["xyz"],np.float32)),"marker mismatch")
            stations.append(dict(seed=s,hz=h,history=history,first_n=first,hand=hand,station=station,
                       threshold=threshold(s,station),x_m=item["xyz"][0],y_m=item["xyz"][1],
                       vx=item["speed_xy"][0],vy=item["speed_xy"][1],clock_s=item["task_s"],delay_s=delay,
                       body_deg=view["body_deg"],crate_deg=view["crate_deg"],bottom_m=view["bottom_m"],
                       left_n=view["hand_n"]["left"],right_n=view["hand_n"]["right"],
                       left_m=view["shift_m"][0],right_m=view["shift_m"][1],supported=view["supported"],
                       exposure=item["digest"],physics=item["physical_digest"],gate_sha256=sha(path)))
    return row,stations


def assemble(*,sensitivity=False,primary_only=False,starts_and_rates=None):
    starts=[]
    histories=[]
    stations=[]
    trials=[]
    for s,h in (roster() if starts_and_rates is None else starts_and_rates):
        g,row=initial_state(s,h,sensitivity)
        starts.append(row)
        if not g["eligible"]:
            continue
        for first in INITIAL:
            for hand in HANDS:
                control,events=measure(s,h,first,hand,sensitivity=sensitivity)
                histories.append(control)
                stations.extend(events)
                for place in events:
                    for force in LOADS:
                        if (sensitivity or primary_only) and (place["station"],force)!=("late",100):
                            continue
                        for a,k in responses(hand):
                            trial,_=measure(s,h,first,hand,place["station"],force,a,k,sensitivity=sensitivity)
                            trials.append(trial)
        print(s,h,len(histories),len(trials),flush=True)
    return starts,histories,stations,trials
