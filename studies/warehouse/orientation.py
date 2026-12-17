"""Check the signed crate slope 12 s after the first load, with separate early exits."""
from __future__ import annotations

import argparse
from collections import Counter
from math import acos, asin, degrees, isfinite

import numpy as np

from analysis import describe
from controls import RATE
from evidence import DATA,RAW,RATES,check,export,export_csv,read,script_hash,sha
from load_checks import compare,load
from preparation import DEV,TEST
from repeat_design import SEEDS,history_name

PLAN="orientation-plan.md"
HORIZON=12
STEP=HORIZON*RATE
FLAGS=("slope","unsigned","displacement","never")
SOURCE={"calibration":("load-development-actions",RAW/"load"/"trials"),
        "original":("load-test-actions",RAW/"load"/"trials"),
        "firmer":("grip-test-actions",RAW/"grip"/"test"/"trials"),
        "history":("repeat-primary-histories",RAW/"repeat"/"histories"),
        "history-firmer":("grip-repeat-histories",RAW/"grip"/"repeat"/"histories")}


def angles(q):
    w,x,y,z=map(float,q)
    norm=w*w+x*x+y*y+z*z
    check(isfinite(norm) and abs(norm-1)<1.e-5,"invalid orientation")
    u=2*(x*z-w*y)/norm
    upward=1-2*(x*x+y*y)/norm
    return u,degrees(asin(min(1.,max(-1.,u)))),degrees(acos(min(1.,max(-1.,upward))))


def flags(u,tilt,shift):
    return dict(slope=int(u<-.5),unsigned=int(tilt>30),displacement=int(shift>.04),never=0)


def extract(root,r):
    """Read posture only at onset and the stated measurement time. Labels are scored later."""
    folder=root/r["id"]
    path=folder/"trace.npz"
    check(sha(path)==r["trace_sha256"] and sha(folder/"summary.json")==r["summary_sha256"],"trace binding")
    with np.load(path) as f:
        t=f["time"][:,0].astype(float)
        q=f["qpos"][:,53:57].astype(float)
        phase=f["phases"][f["phase"][:,0].astype(int)]
    check(len(t)==len(q)==len(phase) and phase[0]=="carry" and abs(t[0]-r["clock_s"]-3)<1.e-4,
          "orientation trial clock")
    x=dict(id=r["id"],seed=r["seed"],hz=r["hz"],load_n=r["load_n"],trace_sha256=r["trace_sha256"],
           summary_sha256=r["summary_sha256"])
    _,x["start_slope_deg"],x["start_tilt_deg"]=angles(q[0])
    ongoing=r["duration_s"]>HORIZON+1.e-6
    if ongoing:
        check(len(t)>STEP and abs(t[STEP]-t[0]-HORIZON)<1.e-4 and r["shift_600_m"] is not None,
              "missing twelve-second posture")
        u,slope,tilt=angles(q[STEP])
        ph=str(phase[STEP])
        at=q[STEP].tolist()
    else:
        check(not r["success"],"unexpected early success")
        u=slope=tilt=ph=None
        at=[None]*4
    live=ongoing and ph=="carry"
    x.update(eligible=int(live),phase=ph,**dict(zip(("w","x","y","z"),at,strict=True)),
             up_x=u,slope_deg=slope,tilt_deg=tilt,shift_m=r["shift_600_m"],
             **(flags(u,tilt,r["shift_600_m"]) if live else {k:None for k in FLAGS}))
    x.update(outcome=r["outcome"],failure=1-r["success"],duration_s=r["duration_s"],
             after_warning_s=r["duration_s"]-HORIZON if live and not r["success"] else None,
             progress_before=int(r["sustained_s"] is not None and r["sustained_s"]<=HORIZON))
    return x


def candidates(kind):
    path,_=SOURCE[kind]
    data=load(DATA/(path+".csv"))
    rows=[r for r in data if r["hand"]=="ordinary" and r["load_n"]==(
          100 if kind.startswith("history") else 120) and r["move"]=="continue"]
    starts=DEV if kind=="calibration" else (SEEDS[1:] if kind.startswith("history") else TEST[1:])
    rows=[r for r in rows if r["seed"] in starts]
    check(len(rows)==len({(r["seed"],r["hz"]) for r in rows}) and all(r["hz"] in RATES for r in rows),
          "duplicate orientation observation")
    return starts,rows


def table(kind,write=False):
    starts,source=candidates(kind)
    file=DATA/f"orientation-{kind}.csv"
    if write:
        observations=[extract(SOURCE[kind][1],r) for r in source]
        export_csv(file,observations)
    data=load(file,fields=("phase",),ints=("eligible","failure","progress_before",*FLAGS))
    check(len(data)==len(source),"orientation coverage")
    for r,x in zip(source,data,strict=True):
        check(all(x[k]==r[k] for k in ("id","seed","hz","load_n","summary_sha256","trace_sha256",
              "outcome","duration_s")) and x["failure"]==1-r["success"] and x["shift_m"]==r["shift_600_m"]
              and x["eligible"]==int(r["duration_s"]>HORIZON+1.e-6 and x["phase"]=="carry") and
              x["progress_before"]==int(r["sustained_s"] is not None and r["sustained_s"]<=HORIZON),
              "orientation label")
        if x["eligible"]:
            a=angles([x[k] for k in ("w","x","y","z")])
            check(np.allclose(a,[x[k] for k in ("up_x","slope_deg","tilt_deg")],rtol=0,atol=1.e-10)
                  and flags(a[0],a[2],x["shift_m"])=={k:x[k] for k in FLAGS} and
                  x["after_warning_s"]==(x["duration_s"]-HORIZON if x["failure"] else None),
                  "warning reconstruction")
        else:
            check(all(x[k] is None for k in (*FLAGS,"after_warning_s")),"credited early exit")
    return starts,data


def confusion(v,key):
    true=[x for x in v if x[key] and x["failure"]]
    tp=len(true)
    fp=sum(x[key] and not x["failure"] for x in v)
    fn=sum(not x[key] and x["failure"] for x in v)
    tn=len(v)-tp-fp-fn
    return dict(warned_failure=tp,false_alarm=fp,missed_failure=fn,correct_pass=tn,
                recall=tp/(tp+fn) if tp+fn else None,precision=tp/(tp+fp) if tp+fp else None,
                placement_warnings=sum(r["outcome"]=="placement_failed" for r in true),
                progress_warnings=sum(r["progress_before"] for r in true),
                remaining_s=describe(r["after_warning_s"] for r in true))


def summary(starts,rows):
    present=[r for r in rows if r["eligible"]]
    def tally(data):
        return dict(n=len(data),labels=dict(Counter(x["outcome"] for x in data)),
                    progress_then_failed=sum(r["progress_before"] and r["failure"] for r in data),
                    **{k:confusion(data,k) for k in FLAGS})
    errors={}
    for k in FLAGS[1:]:
        v={(r["seed"],r["hz"]):abs(r["slope"]-r["failure"])-abs(r[k]-r["failure"]) for r in present}
        errors[k]=compare(v,starts,1)
    return dict(planned_starts=len(starts),missing_controls=len(starts)*2-len(rows),attempted=len(rows),
        early_failures=[r["id"] for r in rows if r["duration_s"]<=HORIZON+1.e-6],
        not_carrying=[r["id"] for r in rows if not r["eligible"] and r["phase"] is not None],
        counts=tally(present),by_rate={str(h):tally([r for r in present if r["hz"]==h]) for h in RATES},
        error_difference=errors)


def options(rows,prefix,force):
    pairs=load(DATA/f"{prefix}-contrasts.csv")
    seen={(r["seed"],r["hz"]):r for r in pairs if r["second_n"]==force and r["station"]=="late"}
    selected=[]
    for r in rows:
        x=seen[r["seed"],r["hz"]]
        check(r["id"]==history_name(r["seed"],r["hz"],100,"ordinary") and
              x["first_control"]==1-r["failure"],"control identity")
        if (r["eligible"] and not r["failure"] and x["delay_s"] is not None and x["delay_s"]>HORIZON):
            selected.append((r,x))
    def distribution(g):
        paired=[b for a,b in g if b["both_controls"]]
        return dict(n=len(g),k=dict(Counter(str(int(b["after_first"])) for a,b in g)),
                none=sum(b["after_first"]==0 for a,b in g),
                paired_controls=len(paired),untouched=dict(Counter(str(int(b["untouched"])) for b in paired)),
                after_prior=sum(int(b["after_first"]) for b in paired),
                before_prior=sum(int(b["untouched"]) for b in paired))
    return {key:distribution([(r,x) for r,x in selected if r["slope"]==v])
            for key,v in (("alert",1),("no_alert",0))}


def study(kind,write=False,full=False):
    starts,rows=table(kind,write)
    result=dict(plan_sha256=script_hash(PLAN),kind=kind,**summary(starts,rows))
    if kind.startswith("history"):
        prefix="repeat-primary" if kind=="history" else "grip-repeat"
        result["late100"]=options(rows,prefix,100)
        if full and kind=="history":
            result["late120"]=options(rows,"repeat",120)
    path=DATA/f"orientation-{kind}.json"
    if write:
        export(path,result)
    check(read(path)==result,"orientation comparison")
    return result


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kind",choices=tuple(SOURCE))
    cli.add_argument("--full",action="store_true")
    a=cli.parse_args()
    out=study(a.kind,True,a.full)
    print(out["counts"],out.get("late100"),out.get("late120"))
