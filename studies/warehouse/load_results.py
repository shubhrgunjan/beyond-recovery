"""Verify protocol 13 outcomes and freeze the setting using only unmodified development runs."""
from __future__ import annotations

import argparse
from collections import Counter
import json

import numpy as np

from analysis import describe,grouped
from evidence import DATA,OUTCOMES,RAW,check,export,export_csv,read,script_hash,sha,verify_stamp
from integrity import native,validate_trace
from load_checks import (ORDINARY,compare,diagnostics,load,placed,sensor_check,targets,trace_check)
from load_design import (FILES,HANDS,LEVELS,MOVES,PRE_Y,PROTOCOL,activation,choice,label,roster,start_y,
                         trial,wrench)
from preparation import RATES,TEST
from support_results import model

ROOT=RAW/"load"


def runners():
    return {f:script_hash(f) for f in FILES}


def common(r,s,h,name,lock):
    verify_stamp(r,PROTOCOL,name)
    check(r["seed"]==s and r["hz"]==h and r["id"]==name and r["runner"]==runners() and
          r["selection_sha256"]==lock and r["outcome"] in OUTCOMES and r["finish"]>=r["start"],
          (name,"record"))


def gate(s,h,hand,lock):
    name=label(s,h,hand)
    folder=ROOT/"gates"/name
    gf=folder/"gate.json"
    g=read(gf)
    common(g,s,h,name,lock)
    model(g["support"],"firm")
    base=RAW/"reserve"/"parents"/f"s{s}-{h}-low"
    p=read(base/"manifest.json")
    verify_stamp(p,"protocol-06.md",name)
    near=p["checkpoints"]["near"]
    native(base/"near",near)
    check(g["parent"]==p["id"]==base.name and p["outcome"]=="completed" and g["hand"]==hand
          and g["parent_sha256"]==sha(base/"manifest.json") and p["model"]==g["support"]["original_model"]
          and g["origin"]==near["digest"] and g["physics"]==near["physical_digest"]
          and g["reference"]==p["checkpoints"]["terminal"]["physical_digest"] and
          g["initial"]!=g["origin"] and g["threshold"]==start_y(s),"gate history")
    validate_trace(folder,g)
    end=g["checkpoints"]["terminal"]
    meta=native(folder/"terminal",end)
    placed(meta,g["outcome"],g["elapsed_s"])
    ok=g["outcome"]=="completed"
    check(ok==g["exact"] and g["elapsed_s"]==end["task_s"] and
          (hand!="ordinary" or end["physical_digest"]==g["reference"]),"gate outcome")
    c=g["checkpoints"].get("exposure")
    if c:
        cp=native(folder/"exposure",c)
        check(PRE_Y<=g["start_y"]<PRE_Y+.01 and 0<=c["xyz"][1]-start_y(s)<.01
              and g["approach_steps"]>=25 and
              abs(c["task_s"]-g["start_s"]-g["approach_steps"]/50)<1.e-6 and
              g["hand_target"]==cp["controller"]["target"]["data"][-14:],"preparation")
        targets(np.array([g["hand_target"]]),.90 if hand=="anticipate" else .65)
        with np.load(folder/"trace.npz") as tr:
            times=tr["time"].ravel().astype(float)-meta["task_state"]["pick"]["start"]
            counts=np.rint((times-g["start_s"])*50).astype(int)
            pre=counts<=g["approach_steps"]
            curl=.65+.25*np.clip(counts[pre]/25,0.,1.) if hand=="anticipate" else np.full(pre.sum(),.65)
            check(np.allclose(tr["target"][pre,-14:],curl[:,None]*ORDINARY/.65,atol=1.e-6,rtol=0)
                  and not tr["applied"].any(),"preparatory ramp")
    else:
        check(not ok,"missing exposure")
    return dict(id=name,seed=s,hz=h,hand=hand,model=g["support"]["model"],parent=g["parent"],
                parent_sha256=g["parent_sha256"],origin=g["origin"],physics=g["physics"],
                preparation=g.get("preparation"),start_s=g.get("start_s"),start_y=g.get("start_y"),
                threshold=start_y(s),approach_steps=g["approach_steps"],tile_before=g["tile_before"],
                exposure=c["digest"] if c else None,clock_s=c["task_s"] if c else None,
                x_m=c["xyz"][0] if c else None,y_m=c["xyz"][1] if c else None,
                terminal=end["physical_digest"],reference=g["reference"],outcome=g["outcome"],
                qualified=int(ok),elapsed_s=g["elapsed_s"],gate_sha256=sha(gf),
                trace_sha256=g["trace_sha256"],selection_sha256=lock)


def check_branch(s,h,hand,f,move,g,lock):
    name=trial(s,h,hand,f,move)
    root=ROOT/"trials"/name
    file=root/"summary.json"
    r=read(file)
    common(r,s,h,name,lock)
    gate_dir=ROOT/"gates"/g["id"]
    request=wrench(f)
    check(r["hand"]==hand and r["move"]==move and r["load_n"]==f and r["model"]==g["model"]
          and r["gate_sha256"]==g["gate_sha256"] and r["clock_s"]==g["clock_s"] and
          r["exposure"]==g["exposure"] and r["physics"]==read(gate_dir/"gate.json")["checkpoints"]
          ["exposure"]["physical_digest"] and r["ramp_tick"]==activation(hand) and
          r["goal_wrench"]==list(request),"trial binding")
    a=ROOT/"audit"/(name+".json")
    audit=read(a)
    check(audit["status"]=="complete" and audit["source_sha256"]==sha(file) and audit["id"]==name
          and audit["script_sha256"]==script_hash("load_audit.py") and audit["runner"]==runners()
          and audit["protocol_sha256"]==script_hash(PROTOCOL) and audit["sensor_steps"]==r["sensor_steps"]
          and audit["trace_equal"] and audit["sensors_equal"] and audit["pulse_equal"],"independent audit")
    tr=trace_check(root,r,gate_dir,"exposure",base=.90 if hand=="anticipate" else .65,
                   ramp=activation(hand),move=move)
    metrics=sensor_check(root,r,request,cut=tr["threshold_s"],verified=audit)
    return dict(**{k:r[k] for k in ("id","seed","hz","hand","move","load_n","ramp_tick","model","outcome",
                "clock_s","elapsed_s","duration_s","progress_s","after_load","exposure","physics",
                "gate_sha256","sensor_sha256","trace_sha256","selection_sha256")},
                terminal=r["terminal"]["physical_digest"],success=int(r["outcome"]=="completed"),
                **tr,**metrics,audit_sha256=sha(a),summary_sha256=sha(file))


def assemble(mode,decision):
    controls=[]
    rows=[]
    dev=mode=="development"
    lock=None if dev else sha(ROOT/"choice.json")
    for s,h in roster(mode):
        gg={hand:gate(s,h,hand,lock) for hand in (("ordinary",) if dev else HANDS[:2])}
        controls.extend(gg.values())
        for hand in (("ordinary",) if dev else HANDS):
            start=gg["anticipate" if hand=="anticipate" else "ordinary"]
            if start["qualified"]:
                for f in (LEVELS if dev else (decision["load_n"],)):
                    for move in (("continue",) if dev else MOVES):
                        rows.append(check_branch(s,h,hand,f,move,start,lock))
    return controls,rows


def pairing(mode,controls,rows,decision=None):
    dev=mode=="development"
    by={c["id"]:c for c in controls}
    data={r["id"]:r for r in rows}
    lock=None if dev else sha(DATA/"load-choice.json")
    check(len(by)==len(controls) and len(data)==len(rows),"duplicates")
    expected=set()
    planned=set()
    if not dev:
        check(decision["load_n"] in LEVELS and decision["protocol_sha256"]==script_hash(PROTOCOL)
              and decision["runner"]==runners(),"invalid force lock")
    for s,h in roster(mode):
        origin=by[label(s,h,"ordinary")]
        for hand in (("ordinary",) if dev else HANDS[:2]):
            g=by[label(s,h,hand)]
            planned.add(g["id"])
            check(g["hand"]==hand and g["hz"]==h and g["seed"]==s and g["selection_sha256"]==lock and
                  g["qualified"]==int(g["outcome"]=="completed") and g["threshold"]==start_y(s)
                  and all(g[k]==origin[k] for k in ("model","origin","physics","parent_sha256")) and
                  (not g["qualified"] or (g["exposure"] and g["preparation"]==origin["preparation"] and
                   0<=g["y_m"]-g["threshold"]<.01 and g["start_s"]==origin["start_s"] and
                   (hand!="ordinary" or g["terminal"]==g["reference"]))),"load gate pairing")
        for f in (LEVELS if dev else (decision["load_n"],)):
            pulse={}
            for hand in (("ordinary",) if dev else HANDS):
                g=by[label(s,h,"anticipate" if hand=="anticipate" else "ordinary")]
                if not g["qualified"]:
                    continue
                for move in (("continue",) if dev else MOVES):
                    name=trial(s,h,hand,f,move)
                    r=data[name]
                    expected.add(name)
                    binding=(r["exposure"],r["physics"],r["after_load"])
                    check((s,h,hand,f,move)==tuple(r[k] for k in ("seed","hz","hand","load_n","move"))
                          and pulse.setdefault(g["id"],binding)==binding and r["ramp_tick"]==activation(hand)
                          and r["exposure"]==g["exposure"] and r["gate_sha256"]==g["gate_sha256"]
                          and r["success"]==int(r["outcome"]=="completed") and r["outcome"] in OUTCOMES
                          and r["selection_sha256"]==lock and r["model"]==g["model"] and
                          np.allclose([r["pulse_fz_ns"],r["pulse_mx_nms"],r["pulse_my_nms"]],
                                      [-.2*f,0.,-.2*.13*f],rtol=0,atol=1.e-9),"unmatched load")
    check(expected==set(data) and planned==set(by),"extra inputs")


def setting(controls,rows):
    pairing("development",controls,rows)
    return dict(**choice(rows),protocol_sha256=script_hash(PROTOCOL),runner=runners(),
                audit_script_sha256=script_hash("load_audit.py"),
                evidence={f"load-development-{k}.csv":sha(DATA/f"load-development-{k}.csv")
                          for k in ("controls","actions")})


def summary(mode,controls,rows,decision):
    pairing(mode,controls,rows,decision)
    result=dict(mode=mode,n=len(rows),gates=len(controls),pre_tile=sum(c["tile_before"] for c in controls),
                unqualified=[c["id"] for c in controls if not c["qualified"]],load_n=decision["load_n"],
                outcomes=dict(Counter(r["outcome"] for r in rows)),diagnostics=diagnostics(rows),
                progress_and_fail=sum(r["progress_s"] is not None and not r["success"] for r in rows),
                sustained_and_fail=sum(r["sustained_s"] is not None and not r["success"] for r in rows))
    if mode=="development":
        result["untreated"]=decision["untreated"]
        result["levels"]={str(f):diagnostics(v) for (f,),v in grouped(rows,"load_n").items()}
        return result,[]
    info={(r["seed"],r["hz"],r["hand"],r["move"]):r for r in rows}
    groups={c["id"]:c for c in controls}
    scores=[]
    z={}
    for s,h in roster(mode):
        for hand in HANDS:
            d=groups[label(s,h,"anticipate" if hand=="anticipate" else "ordinary")]
            values={a:info[s,h,hand,a]["success"] if d["qualified"] else 0 for a in MOVES}
            x=dict(seed=s,hz=h,hand=hand,qualified=d["qualified"],**values,
                   k=sum(values.values()),any=int(any(values.values())),control_s=d["elapsed_s"])
            scores.append(x)
            z[s,h,hand]=x
    result["by_hand"]={}
    for hand in HANDS:
        selected=[r for r in rows if r["hand"]==hand]
        counts={}
        for h in (*RATES,None):
            v=[r for r in scores if r["hand"]==hand and (h is None or h==r["hz"])]
            counts[str(h) if h else "all"]=dict(n=len(v),both=sum(r["k"]==2 for r in v),
                  **{k:sum(r[k] for r in v) for k in ("any","k",*MOVES)})
        result["by_hand"][hand]=dict(completion=counts,diagnostics=diagnostics(selected),
                 outcomes=dict(Counter(r["outcome"] for r in selected)),
                 before_ramp=sum(round(r["duration_s"]*50)<=activation(hand)
                                 for r in selected if activation(hand) is not None))
    result["contrasts"]={}
    for a,b in (("anticipate","immediate"),("immediate","delayed"),("anticipate","ordinary"),
                ("immediate","ordinary"),("delayed","ordinary")):
        result["contrasts"][a+"-"+b]={k:compare(
            {(s,h):z[s,h,a][k]-z[s,h,b][k] for s,h in roster(mode)},TEST,2 if k=="k" else 1)
            for k in (*MOVES,"k","any")}
    result["control_cost_s"]=describe(z[s,h,"anticipate"]["control_s"]-z[s,h,"ordinary"]["control_s"]
                                      for s,h in roster(mode) if all(z[s,h,j]["qualified"] for j in HANDS[:2]))
    return result,scores


def save_lock(path,decision):
    text=json.dumps(decision,allow_nan=False,sort_keys=True,indent=2)+"\n"
    if path.exists():
        check(path.read_text()==text,"earlier lock differs")
    else:
        with path.open("x",encoding="utf-8") as fp:
            fp.write(text)


def build(mode,lock=False):
    if mode=="test":
        check(not lock and sha(ROOT/"choice.json")==sha(DATA/"load-choice.json"),"selection copy")
        decision=read(ROOT/"choice.json")
        check(decision["load_n"] is not None,"no held-out study planned")
    else:
        decision=None
    controls,rows=assemble(mode,decision)
    pairing(mode,controls,rows,decision)
    for k,v in (("controls",controls),("actions",rows)):
        path=DATA/f"load-{mode}-{k}.csv"
        export_csv(path,v)
        check(load(path)==v,"load CSV round trip")
    if mode=="development":
        decision=setting(controls,rows)
        if lock:
            for file in (ROOT/"choice.json",DATA/"load-choice.json"):
                save_lock(file,decision)
    out,scores=summary(mode,controls,rows,decision)
    if scores:
        export_csv(DATA/"load-test-scores.csv",scores)
    export(DATA/f"load-{mode}-summary.json",out)
    print(out["outcomes"],out.get("untreated",{}),"chosen",out["load_n"])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("development","test"))
    p.add_argument("--lock",action="store_true")
    build(**vars(p.parse_args()))
