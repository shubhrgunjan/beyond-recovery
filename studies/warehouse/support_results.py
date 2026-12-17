"""Check the support intervention against the original state, signed loads and full endpoint."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from statistics import mean

import numpy as np

from analysis import describe, grouped, load_csv, paired
from controls import ACTIONS
from diagnostics import cargo, prefix
from evidence import (DATA, MATERIALS, OUTCOMES, RATES, RAW, SEEDS, check, export, export_csv,
                      read, script_hash, sha, verify_stamp)
from integrity import follow_checks, native, validate_fork
from rate_design import histories
from support_design import INPUTS, PROTOCOL, SETTINGS, matrix, uid

KEY=("seed","hz","material","mark")
IDS=("parent","action","id","checkpoint","reference_terminal","terminal","model","source",
     "pre_response","physics","mark","material","setting","outcome","pre_tile_trace","history","grip",
     "original","original_outcome")
INTS=("seed","hz","success","impulse","opposed","reverse","shared","early_opposed","early_shared",
      "verified","n","offset_ticks")


def load(path):
    def parse(k,v):
        if not v:
            return None
        if k in IDS or k.endswith("_sha256"):
            return v
        if v in ("True","False"):
            return v=="True"
        if k in INTS:
            return int(v)
        return float(v)
    with open(path,newline="") as f:
        return [{k:parse(k,v) for k,v in r.items()} for r in csv.DictReader(f)]


def model(ev,setting):
    firm=setting=="firm"
    check(ev["setting"]==setting and ev["bottom_m"]==-.1 and ev["tile_ids"]==list(range(93,101))
          and ev["top_m"]==[.005,.01,.015,.005,.01,.015,.005,.01]
          and ev["solref"]==([.004,1.] if firm else [.02,1.])
          and ev["solimp"]==([.97,.995,.001,.5,2.] if firm else [.9,.95,.001,.5,2.])
          and ev["original_model"]!=ev["model"],"changed support setting")


def measure(folder,r,route):
    validate_fork(folder,r)
    with np.load(folder/"terminal/recovery-checkpoint.npz") as cp:
        q=cp["native_state"][1:58].copy()
    with np.load(folder/"trace.npz") as tr:
        trace={k:tr[k] for k in ("qpos","qvel","time","phase","phases","load","ctrl","target","command")}
    with np.load(folder/"contacts.npz") as f:
        tile=f["rows"]
    tile=tile[tile[:,1]==0]
    start=r["contact_12s"]["tile"]["first_s"]
    check((not len(tile) and start is None) or (len(tile)>0 and tile[0,0]==start and
          np.all(tile[:,5]==(.1 if r["material"]=="low" else 1.))), "tile observations")
    stop=r["first_fall_s"]
    before=tile if stop is None else tile[tile[:,0]<stop-1.e-7]
    s=r["contact_12s"]["all_loaded"]
    e=r["contact_12s"]["early"]
    check((start is None)==(s is None)==(e is None),"contact accounting")
    if s:
        check(s["first_s"]==start==e["first_s"] and e["steps"]<=r["hz"]//5
              and s["balance_error_n"]<1.e-5 and 0<=s["opposed_steps"]<=s["inverted_steps"]<=s["steps"],
              "reaction audit")
    task=cargo(r,trace,route,q)
    return dict(progress_s=task["progress_s"],sustained_s=task["sustained_s"],
                tile_s=start,pre_tile_trace=prefix(trace,dict(foot_t=start)),
                shelf_s=r["contact_12s"]["shelf"]["first_s"],
                early_opposed=e["opposed_steps"] if e else 0,
                early_shared=e["shared_up_steps"] if e else 0,
                opposed=s["opposed_steps"] if s else 0,reverse=s["inverted_steps"] if s else 0,
                shared=s["shared_up_steps"] if s else 0,
                penetration_m=s["max_penetration_m"] if s else 0.,
                vertical_ns=s["signed_vertical_ns"] if s else 0.,
                force_error_n=s["balance_error_n"] if s else 0.,
                peak_sphere_n=s["peak_n"] if s else 0.,
                peak_tile_before_fall_n=float(max(before[:,6],default=0.)))


def observation(setting,parent,mark,action,control):
    name=uid(parent,mark,action)
    folder=RAW/"support"/setting/"forks"/name
    path=folder/"summary.json"
    r=read(path)
    design=r["design"]
    ev=design["support"]
    model(ev,setting)
    verify_stamp(r,PROTOCOL,name)
    parent_dir=RAW/"parents"/parent
    p=read(parent_dir/"manifest.json")
    check(p["model"]==ev["original_model"] and r["model"]==ev["model"] and
          design["parent_sha256"]==sha(parent_dir/"manifest.json") and
          design["runner"]=={k:script_hash(k) for k in INPUTS} and
          r["id"]==name and r["parent"]==p["id"]==parent and r["mark"]==mark
          and r["action"]==(action or "continue") and r["line"]=="nominal" and
          r["impulse"]==(36 if action else 0) and r["applied_ns"]==[r["impulse"],0,0]
          and r["physics"]==design["original_physics"]==design["transferred_physics"]
          and design["reference_terminal"]==p["checkpoints"]["terminal"]["physical_digest"],
          (name,"model or transfer"))
    legacy=RAW/"forks"/uid(parent,mark,action or "continue")/"summary.json"
    ref=read(legacy)
    check(ref["checkpoint"]==design["original_checkpoint"] and
          all(ref[k]==r[k] for k in (*KEY,"physics","clock_s","xyz","velocity","gate_sha256"))
          and design["source_sha256"]==sha(RAW/"forks"/uid(parent,mark,"continue")/"summary.json"),
          (name,"origin"))
    if action:
        check(design["control_sha256"]==control["summary_sha256"]
              and design["matched_sha256"]==sha(legacy) and ref["pre_response"]==r["pre_response"]
              and control["checkpoint"]==r["checkpoint"],(name,"pulse mismatch"))
    ok=r["outcome"]=="completed"
    check(r["outcome"] in OUTCOMES and (not ok or (r["elapsed_s"]<=900 and
          all(r["placement"].values()) and len(r["placement"])==8)),(name,"invalid delivery"))
    metrics=measure(folder,r,read(parent_dir/"layout.json")["route"])
    return dict(setting=setting,**{k:r[k] for k in ("id","parent",*KEY,"impulse","action","clock_s",
        "elapsed_s","outcome","physics","checkpoint","pre_response","model","trace_sha256","contacts_sha256")},
        success=int(ok),terminal=r["terminal"]["physical_digest"],reference_terminal=design["reference_terminal"],
        **metrics,source_sha256=sha(legacy),summary_sha256=sha(path))


def assemble(setting,mode):
    rows=[]
    for parent,mark in matrix("timing" if mode=="timing-dry" else mode):
        if mode=="timing-dry" and not parent.endswith("-dry"):
            continue
        control=observation(setting,parent,mark,None,None)
        rows.append(control)
        if control["success"] and control["reference_terminal"]==control["terminal"]:
            rows.extend(observation(setting,parent,mark,a,control) for a in ACTIONS)
    return rows


def rates(rows):
    return dict(n=len(rows),completed=sum(r["success"] for r in rows),
        outcomes=dict(Counter(r["outcome"] for r in rows)),
        successes={a:sum(r["success"] for r in rows if r["action"]==a) for a in ACTIONS},
        loaded=sum(r["tile_s"] is not None for r in rows),
        opposed=sum(r["opposed"]>0 for r in rows),inverted=sum(r["reverse"]>0 for r in rows),
        shared=sum(r["shared"]>0 for r in rows),early_shared=sum(r["early_shared"]>0 for r in rows),
        early_opposed=sum(r["early_opposed"]>0 for r in rows),
        force_error_n=max((r["force_error_n"] for r in rows),default=None),
        peak_before_fall=describe(r["peak_tile_before_fall_n"] for r in rows),
        penetration_m=describe(r["penetration_m"] for r in rows if r["tile_s"] is not None),
        progressed_then_failed=sum(r["progress_s"] is not None and not r["success"] for r in rows),
        sustained_then_failed=sum(r["sustained_s"] is not None and not r["success"] for r in rows))


def table(rows,mode,setting):
    old=load_csv(DATA/("replication.csv" if mode=="replication" else "timing.csv"))
    old={r["id"]:r for r in old if r["mark"].startswith("near")}
    controls=[r for r in rows if not r["impulse"]]
    pushed=[r for r in rows if r["impulse"]]
    ix={r["id"]:r for r in rows}
    reference=list(matrix("replication" if mode=="replication" else "timing"))
    if mode=="timing-dry":
        reference=[r for r in reference if r[0].endswith("-dry")]
    check(len(ix)==len(rows) and len(controls)==len(reference),"control count")
    expected=set()
    summaries=[]
    missing=[]
    for parent,mark in reference:
        control=ix[uid(parent,mark)]
        expected.add(control["id"])
        check(control["setting"]==setting and not control["impulse"] and
              control["source_sha256"]==old[uid(parent,mark,"continue")]["summary_sha256"],
              (parent,mark,"control"))
        if not control["success"] or control["terminal"]!=control["reference_terminal"]:
            missing.append(control["id"])
            continue
        group=[ix[uid(parent,mark,a)] for a in ACTIONS]
        ids=[r["id"] for r in group]
        expected.update(ids)
        check(len({r["pre_response"] for r in group})==1,"unmatched pulse")
        for a,r in zip(ACTIONS,group,strict=True):
            prior=old[r["id"]]
            check(r["impulse"]==36 and r["action"]==a and r["success"]==int(r["outcome"]=="completed")
                  and all(r[k]==prior[k] for k in (*KEY,"action","physics","pre_response","clock_s"))
                  and r["physics"]==control["physics"] and r["checkpoint"]==control["checkpoint"]
                  and r["model"]==control["model"] and r["setting"]==setting
                  and r["source_sha256"]==prior["summary_sha256"] and r["force_error_n"]<1.e-5,
                  (r["id"],"changed condition"))
        prior=[old[k] for k in ids]
        s=dict(**{k:control[k] for k in KEY},physics=control["physics"],
               k=sum(r["success"] for r in group),old_k=sum(r["success"] for r in prior),
               physical_zero=all(r["outcome"] in ("robot_fell","payload_dropped") for r in group),
               **{r["action"]:r["success"] for r in group})
        summaries.append(s)
    check(expected==set(ix),"unexpected observations")
    result=dict(setting=setting,mode=mode,controls=len(controls),qualified=len(summaries),missing=missing,
                groups={},all=rates(pushed))
    for (mu,),v in grouped(pushed,"material").items():
        n=rates(v)
        n.update(legacy=sum(old[r["id"]]["success"] for r in v),
                 gained=sum(r["success"]>old[r["id"]]["success"] for r in v),
                 lost=sum(r["success"]<old[r["id"]]["success"] for r in v),
                 same_prefix=sum(r["pre_tile_trace"]==old[r["id"]]["pre_tile_trace"] for r in v),
                 same_contact_time=sum(r["tile_s"]==old[r["id"]]["tile_s"] for r in v),
                 states=sum(s["material"]==mu for s in summaries),
                 any=sum(s["k"]>0 for s in summaries if s["material"]==mu),
                 by_rate={str(h):rates([r for r in v if r["hz"]==h]) for h in RATES})
        result["groups"][mu]=n
    pairs=[]
    for (s,h,m),v in sorted(grouped(summaries,"seed","hz","mark").items()):
        if len(v)<2:
            continue
        a,b=sorted(v,key=lambda x:x["material"])
        check(a["physics"]==b["physics"] and a["material"]=="dry" and b["material"]=="low",
              "different material starting point")
        diff=a["k"]-b["k"]
        prev=a["old_k"]-b["old_k"]
        pairs.append(dict(seed=s,hz=h,mark=m,dry=a["k"],low=b["k"],difference=diff,previous=prev,
                   change=diff-prev,strict_loss=int(a["k"]>0 and b["physical_zero"]),
                   strict_reverse=int(b["k"]>0 and a["physical_zero"]),
                   sign_change=int(diff*prev<0)))
    result["paired_states"]=len(pairs)
    for field in ("difference","previous","change","strict_loss","strict_reverse","sign_change"):
        result[field]=describe(r[field] for r in pairs)
    if mode=="replication":
        complete=[v for key,v in grouped(pairs,"seed").items() if {r["hz"] for r in v}==set(RATES)]
        balanced={k:paired([mean(r[k] for r in v) for v in complete],planned=len(SEEDS),
                           bound=10 if k=="change" else 5) for k in ("difference","previous","change")}
        for k in ("strict_loss","strict_reverse"):
            balanced[k+"_either"]=sum(any(r[k] for r in v) for v in complete)
            balanced[k+"_both"]=sum(all(r[k] for r in v) for v in complete)
        for h in RATES:
            balanced[str(h)]=paired([r["difference"] for r in pairs if r["hz"]==h],planned=len(SEEDS))
        result["balanced"]=balanced
    return result,summaries,pairs


def build(mode,setting):
    if mode=="follow":
        return build_follow(setting)
    rows=assemble(setting,mode)
    prefix=DATA/f"{setting}-{mode}"
    export_csv(prefix.with_suffix(".csv"),rows)
    check(load(prefix.with_suffix(".csv"))==rows,"round trip")
    result,groups,pairs=table(rows,mode,setting)
    export_csv(DATA/f"{setting}-{mode}-banks.csv",groups)
    if pairs:
        export_csv(DATA/f"{setting}-{mode}-pairs.csv",pairs)
    export(prefix.with_suffix(".json"),result)
    print(result["all"],result.get("balanced",{}))


def replay_record(setting,history,mark,grip,action):
    ident="--".join((history,mark,grip,action))
    root=RAW/"support"/setting/"follow"/ident
    folder=RAW/"delayed"/"trials"/ident
    gate=RAW/"delayed"/"gates"/history
    g=read(gate/"gate.json")
    start=g["checkpoints"][mark]
    native(gate/mark,start)
    r=read(root/"summary.json")
    old=read(folder/"summary.json")
    verify_stamp(r,PROTOCOL,ident)
    verify_stamp(old,"protocol-05.md",ident)
    model(r["support"],setting)
    check(r["id"]==old["id"]==ident and r["first"]==history and r["action"]==action and
          r["mark"]==mark and r["grip"]==grip and r["original"]==old["checkpoint"]==start["digest"]
          and r["checkpoint"]!=r["original"] and r["physics"]==start["physical_digest"]
          and r["support"]["original_model"]==g["model"]==old["model"]
          and r["clock_s"]==old["clock_s"]==start["task_s"] and r["delay_s"]==.2
          and r["additional_impulse_ns"]==0 and r["gate_sha256"]==sha(gate/"gate.json")
          and r["source_sha256"]==sha(folder/"summary.json") and r["outcome"] in OUTCOMES,
          (ident,"follow-up binding"))
    follow_checks(root,r)
    follow_checks(folder,old)
    with np.load(root/"trace.npz") as a,np.load(folder/"trace.npz") as b:
        same=a.files==b.files and all(np.array_equal(a[k],b[k]) for k in a)
        # Protocol 05 recorded the full digest here. Protocol 10 uses the physical
        # digest without the changed model. Compare the actual common samples.
        delay_same=same or all(np.array_equal(a[k][:11],b[k][:11])
                               for k in ("qpos","qvel","time","ctrl","command","target","load"))
    check(same==r["trace_equal"] and r["physical_equal"]==(
          r["terminal"]["physical_digest"]==old["terminal"]["physical_digest"]),"state comparison")
    if r["outcome"]=="completed":
        m=read(root/"terminal"/"recovery-checkpoint.json")["task_state"]["mission"]
        check(r["elapsed_s"]<=900 and m["placement"]["qualified_sample"] and
              all(m["placement"]["criteria"].values()),"end placement")
    return dict(setting=setting,id=ident,history=history,**{k:r[k] for k in
            ("mark","grip","action","original","checkpoint","physics","pre_response","clock_s",
             "elapsed_s","outcome","physical_equal","trace_equal","trace_sha256","source_sha256")},
            model=r["support"]["model"],original_outcome=old["outcome"],delay_equal=delay_same,
            terminal=r["terminal"]["physical_digest"],success=int(r["outcome"]=="completed"),
            summary_sha256=sha(root/"summary.json"))


def follow_table(rows,setting):
    old={r["id"]:r for r in load(DATA/"delayed-actions.csv")}
    check({r["id"] for r in rows}==set(old)=={"--".join(t) for t in histories()} and len(rows)==60,
          "follow-up grid")
    for r in rows:
        a=old[r["id"]]
        check(r["id"]=="--".join(r[k] for k in ("history","mark","grip","action"))
              and r["setting"]==setting and r["original_outcome"]==a["outcome"]
              and r["source_sha256"]==a["summary_sha256"] and r["clock_s"]==a["clock_s"]
              and r["original"]==a["checkpoint"] and r["success"]==int(r["outcome"]=="completed")
              and (not r["physical_equal"] or (r["outcome"]==a["outcome"] and r["elapsed_s"]==a["end_s"]))
              and (not r["trace_equal"] or r["elapsed_s"]==a["end_s"]),(r["id"],"follow-up source"))
    sets=grouped(rows,"history","mark")
    for key,v in sets.items():
        check(len(v)==10 and len({(r["physics"],r["checkpoint"],r["pre_response"],r["model"]) for r in v})==1,
              (key,"unmatched history"))
    return dict(setting=setting,histories=len(sets),trials=len(rows),
                same_observed_delay=sum(r["delay_equal"] for r in rows),
                same_terminal=sum(r["physical_equal"] for r in rows),
                same_traces=sum(r["trace_equal"] for r in rows),
                switched=[r["id"] for r in rows if r["original_outcome"]!=r["outcome"]],
                results={k:dict(Counter(r["outcome"] for r in v)) for (k,),v in grouped(rows,"history").items()})


def build_follow(setting):
    rows=[replay_record(setting,*h) for h in histories()]
    path=DATA/f"{setting}-follow.csv"
    export_csv(path,rows)
    check(load(path)==rows,"follow round trip")
    result=follow_table(rows,setting)
    export(path.with_suffix(".json"),result)
    print(result)


def matched_case():
    """Keep two zero checks, two changed continuations, and the original trace together."""
    keys=("s001-1600-dry","near-04")
    name=uid(*keys,"lateral_negative")
    legacy=RAW/"forks"/name
    prior=read(legacy/"summary.json")
    validate_fork(legacy,prior)
    measurements=[]
    for setting in SETTINGS:
        control=observation(setting,*keys,None,None)
        x=observation(setting,*keys,"lateral_negative",control)
        check(control["terminal"]==control["reference_terminal"] and control["success"]
              and x["tile_s"]==prior["contact_12s"]["tile"]["first_s"],"case control")
        with np.load(legacy/"trace.npz") as old,np.load(RAW/"support"/setting/"forks"/name/"trace.npz") as new:
            first={k:float(np.flatnonzero(np.any(old[k][:300]!=new[k][:300],axis=1))[0]/50)
                   for k in ("qpos","qvel","ctrl","command")}
        check(min(first.values())>x["tile_s"],"pre-contact trajectory")
        measurements.append(dict(control=control,trial=x,first_different_sample_s=first))
    export(DATA/"support-case.json",dict(records=measurements,id=name,
        original_outcome=prior["outcome"],original_progress_s=prior["resumed_s"],
        original_shelf_s=prior["contact_12s"]["shelf"]["first_s"],
        original_sha256=sha(legacy/"summary.json"),protocol_sha256=script_hash(PROTOCOL)))


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode",choices=("timing-dry","timing","replication","follow"))
    ap.add_argument("setting",choices=SETTINGS)
    build(**vars(ap.parse_args()))
