"""Offline audit of the realized crate wrench, contact history, movement and finger commands."""
from __future__ import annotations

import csv
from statistics import mean

import numpy as np

from analysis import describe,paired
from controls import PUSH_TICKS,RATE,end_tick,override,route_m
from diagnostics import cargo,check
from evidence import OUTCOMES,RATES,sha
from integrity import native,validate_trace
from preparation import closure


FIELDS={"id","parent","hand","move","setting","case","outcome","model","physics","origin","original",
        "checkpoint","terminal","reference","preparation","exposure","after_load","gate","history","grip",
        "station","post","stage","pre_response","action","gate_id","primary","condition","finger_names","original_model",
        "rate","command","contrast","scope","measure","line","first_post","contact","first_state",
        "surface","early","late","start_state","start_physics","start_target","arm_names","rest_names"}
INTS={"hz","response_samples","source_hz","seed","success","qualified","load_n","first_n","sensor_steps","approach_steps","tile_steps",
      "external_steps","shelf_steps","ramp_tick","fingers_steps","arms_steps","rest_steps","branch",
      "pulse_ticks","failed_before_ramp","second_n","before_steps","n","k","ordinary","stop","any",
      "preserved","start_tick","end_tick","pulse_end_tick"}
NAMES=("time_s","tile","shelf","external_support","max_hand_n","max_hand_penetration_m",
       "max_robot_n","max_robot_penetration_m","grip_at_limit","other_at_limit",
       "applied_fx","applied_fy","applied_fz","applied_mx","applied_my","applied_mz")
# The nominal carry target in controller order. Each finger direction is determined by its joint range.
ORDINARY=np.array([0.,.374374,.623955475,-.561561,-.623955475,-.561561,-.623955475,
                   0.,-.374374,-.623955475,.561561,.623955475,.561561,.623955475])


def load(path,*,fields=(),ints=()):
    def parse(k,v):
        if not v:
            return None
        if k in FIELDS or k in fields or k.endswith("_sha256"):
            return v
        if v in ("True","False"):
            return v=="True"
        return int(v) if k in INTS or k in ints else float(v)
    with path.open(newline="",encoding="utf-8") as fp:
        return [{k:parse(k,v) for k,v in r.items()} for r in csv.DictReader(fp)]


def placed(meta,outcome,elapsed):
    st=meta["task_state"]
    m=st["mission"]
    check(outcome in OUTCOMES and ((m["finished"] and m["outcome"]==outcome)
             or (outcome=="task_timeout" and elapsed>=900.-1.e-7)),"wrong endpoint")
    if outcome=="completed":
        criteria=m["placement"]["criteria"]
        check(elapsed<=900 and elapsed+st["pick"]["start"]-m["stable_since"]>=3.-1.e-7 and
              m["placement"]["qualified_sample"] and len(criteria)==8 and all(criteria.values()),
              "delivery or stability")


def targets(values,base=.65,start=None):
    """Match the entire commanded ramp, allowing terminal failures before it starts."""
    n=len(values)
    fractions=np.full(n,float(base))
    if start is not None:
        fractions[start+1:]=[closure(i) for i in range(max(n-start-1,0))]
    check(values.shape==(n,14) and np.allclose(values,fractions[:,None]*ORDINARY/.65,
          rtol=0,atol=1.e-6),"finger targets")


def effort_details(motors,limits,steps,hz):
    names=motors["names"]
    fingers=[i for i,n in enumerate(names) if "_hand_" in n]
    arms=[i for i,n in enumerate(names) if "wrist" in n or "elbow" in n or "shoulder" in n]
    rest=[i for i in range(len(names)) if i not in fingers+arms]
    check(len(names)==len(set(names))==43 and len(motors["limits"])==43 and len(fingers)==len(arms)==14
          and motors["fingers"]==fingers and motors["arms"]==arms and motors["rest"]==rest
          and all(v>0 for v in motors["limits"]),"actuator names")
    detail={}
    for group in ("fingers","arms","rest"):
        g=limits[group]
        check(0<=g["peak_fraction"]<=1.+1.e-8 and 0<=g["steps"]<=steps and
              (g["steps"]==0)==(g["first_s"] is None)==(not g["names"]) and
              (g["first_s"] is None or 0<=g["first_s"]<steps/hz) and
              all(names.index(n) in motors[group] for n in g["names"]),"limit report")
        detail[group+"_steps"]=g["steps"]
        detail[group+"_fraction"]=g["peak_fraction"]
        detail[group+"_first_s"]=g["first_s"]
    return detail


def sensor_check(folder,r,expected,*,cut=None,verified=None):
    file=folder/"sensors.npz"
    check(sha(file)==r["sensor_sha256"],"sensor checksum")
    with np.load(file,allow_pickle=False) as f:
        x=f["rows"]
        check(tuple(f["columns"].tolist())==NAMES and np.isfinite(x).all(),"sensor format")
    steps=len(x)
    hz=r["hz"]
    pulse=r.get("pulse_ticks",PUSH_TICKS)
    n=pulse*(hz//RATE)
    check(0<pulse<=PUSH_TICKS and (pulse==PUSH_TICKS or
          (steps==n and r["outcome"]!="completed" and round(r["duration_s"]*hz)==n))
          and steps==r["sensor_steps"] and n<=steps<=12*hz and x.shape==(steps,len(NAMES)) and
          steps%int(hz/RATE)==0 and np.array_equal(x[:,0],np.arange(steps)/hz) and
          np.array_equal(x[:n,10:],np.broadcast_to(expected,(n,6))) and not x[n:,10:].any() and
          np.allclose(x[:,10:].sum(0)/hz,np.array(expected)*pulse/RATE,atol=1.e-9,rtol=0) and
          np.allclose(r["applied_impulse"],np.array(expected)*pulse/RATE,atol=1.e-9,rtol=0),
          (r["id"],"realized load"))
    check(r["maxima"]==dict(zip(NAMES[1:10],x[:,1:10].max(0).tolist())) and
          np.isin(x[:,1:4],[0.,1.]).all() and (x[:,4:10]>=0).all() and
          (x[:,6]>=x[:,4]).all() and (x[:,7]>=x[:,5]).all(),"contacts")
    # Exclude impacts after the first recorded failure threshold from the physical diagnostic.
    # The full time series and unconditional maxima remain available.
    before=x if cut is None else x[x[:,0]<cut]
    def peak(col):
        return float(before[:,col].max()) if len(before) else None
    out=dict(sensor_steps=steps,tile_steps=int(x[:,1].sum()),shelf_steps=int(x[:,2].sum()),
             external_steps=int(x[:,3].sum()),external_before=bool(before[:,3].any()),
             hand_peak_n=float(x[:,4].max()),hand_depth_m=float(x[:,5].max()),
             peak_n=float(x[:,6].max()),depth_m=float(x[:,7].max()),
             before_n=peak(6),before_depth_m=peak(7),
             pulse_depth_m=float(x[:n,7].max()),pulse_peak_n=float(x[:n,6].max()),
             pulse_fz_ns=float(x[:n,12].sum()/hz),pulse_mx_nms=float(x[:n,13].sum()/hz),
             pulse_my_nms=float(x[:n,14].sum()/hz))
    if verified is not None:
        out.update(effort_details(verified["motors"],verified["limits"],steps,hz))
        # The two historical sensor counts are index partitions. Use only their sum.
        hot=(x[:,8]+x[:,9])>0
        lim=verified["limits"]
        check(max(g["steps"] for g in lim.values())<=int(hot.sum())<=sum(g["steps"] for g in lim.values())
              and (not hot.any() or x[hot,0][0]==min(g["first_s"] for g in lim.values() if g["steps"])),
              "actuator count disagreement")
    return out


def trace_check(folder,r,gate,mark,*,base=.65,ramp=None,move="continue"):
    validate_trace(folder,r)
    meta=native(folder/"terminal",r["terminal"])
    placed(meta,r["outcome"],r["elapsed_s"])
    m=meta["task_state"]["mission"]
    if r["outcome"]=="completed" and "placement" in r:
        check(r["placement"]==m["placement"]["criteria"],"criteria binding")
    check(r["terminal"]["task_s"]==r["elapsed_s"] and r["elapsed_s"]-r["clock_s"]==r["duration_s"] and
          r["first_fall_s"]==m["fall_time"] and
          r["sensor_steps"]==min(12*r["hz"],round(r["duration_s"]*r["hz"])),"event time")
    with np.load(gate/mark/"recovery-checkpoint.npz") as f:
        start=f["native_state"][1:58]
    with np.load(folder/"terminal/recovery-checkpoint.npz") as f:
        end=f["native_state"][1:58]
    with np.load(folder/"trace.npz") as f:
        tr={k:f[k] for k in ("time","qpos","command","applied","target","phase","phases","load")}
    q=tr["qpos"]
    check(not tr["applied"].any() and len(q)==r["samples"] and np.array_equal(q[0],start.astype(np.float32))
          and abs(tr["time"][0,0]-(r["clock_s"]+meta["task_state"]["pick"]["start"]))<1.e-4,
          "command trace")
    n=min(len(q),12*RATE+1)
    stop=min(n-1,end_tick(move))
    for i in range(PUSH_TICKS,stop):
        cmd=np.asarray(override(i,move),dtype=tr["command"].dtype)
        check(np.array_equal(tr["command"][i+1],cmd),"movement target")
    check(not np.ptp(tr["target"][:n,15:29],axis=0).any(),"arm target changed")
    targets(tr["target"][:n,29:],base,ramp)
    route=meta["task_state"]["layout"]["route"]
    arc0=route_m(start[:2],int(tr["phase"][0,1]),route)
    summary=dict(r,initial_arc=arc0,action=move,resumed_s=r["progress_s"])
    info=cargo(summary,tr,route,end)
    threshold=(tr["load"][:n,2]<.25)|(tr["load"][:n,4]>70)|(tr["load"][:n,5]<.35)
    cut=float(np.argmax(threshold)/RATE) if threshold.any() else None
    fall=None if r["first_fall_s"] is None else r["first_fall_s"]-meta["task_state"]["pick"]["start"]-r["clock_s"]
    if fall is not None:
        cut=fall if cut is None else min(cut,fall)
    last=r.get("pulse_ticks",PUSH_TICKS)
    out=dict(sustained_s=info["sustained_s"],first_fall_s=fall,threshold_s=cut,
             separated_s=info["separated_s"],bottom_pulse_m=float(tr["load"][last,2]),
             tilt_pulse_deg=float(tr["load"][last,4]),
             min_pulse_hand_n=float(tr["load"][last,:2].min()),
             min_bottom_m=float(tr["load"][:n,2].min()),peak_body_deg=float(tr["load"][:n,4].max()))
    for tick in (10,35,60,85,160,250,500,600):
        val=r["grasp"].get(str(tick))
        check((val is not None)==(tick<n),"grasp measurement schedule")
        if val:
            check(np.array_equal(np.array(val["xyz"],np.float32),q[tick,50:53]) and
                  np.float32(val["tilt_deg"])==tr["load"][tick,4] and
                  len(val["shift_m"])==2 and min(val["shift_m"])>=0,"grasp sample")
        out[f"shift_{tick}_m"]=max(val["shift_m"]) if val else None
    return out


def compare(values,seeds,bound):
    """One pair of rates per seed. Never count responses as independent."""
    return {"overall":paired([mean(values[s,h] for h in RATES) for s in seeds
                              if all((s,h) in values for h in RATES)],planned=len(seeds),bound=bound),
            **{str(h):paired([values[s,h] for s in seeds if (s,h) in values],
                             planned=len(seeds),bound=bound) for h in RATES}}


def diagnostics(rows):
    details=dict(loaded_tile=sum(bool(r["tile_steps"]) for r in rows),
                 shelf=sum(bool(r["shelf_steps"]) for r in rows),
                 external_before=sum(r["external_before"] for r in rows),
                 external=sum(bool(r["external_steps"]) for r in rows),
                 fell=sum(r["first_fall_s"] is not None for r in rows))
    for key in ("duration_s","peak_body_deg","before_depth_m","pulse_depth_m","before_n",
                "pulse_peak_n","shift_10_m","shift_35_m","shift_250_m","shift_600_m"):
        details[key]=describe(r[key] for r in rows)
    for group in ("fingers","arms","rest"):
        details[group+"_saturated"]=sum(r[group+"_steps"]>0 for r in rows)
        details[group+"_fraction"]=describe(r[group+"_fraction"] for r in rows)
    return details
