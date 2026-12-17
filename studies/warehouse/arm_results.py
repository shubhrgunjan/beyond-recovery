"""Offline audit of intervention timing and the wider set of carry adjustments (protocol 07)."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from statistics import mean

import numpy as np
from analysis import describe,grouped
from arm_design import (HISTORY, MARKS, TICKS, SCALES, FINGERS, delay, identifier, roster,
                        timed)
from controls import ACTIONS, PUSH_TICKS, RATE
from evidence import DATA, RAW, OUTCOMES, check, export, export_csv, read, sha, verify_stamp
from integrity import follow_checks, native, validate_fork


def from_file(path):
    def convert(k,v):
        if not v:
            return None
        if k in ("id","mark","scale","grip","action","outcome","checkpoint","decision","terminal") or k.endswith("_sha256"):
            return v
        if k in ("success","reused"):
            return int(v)
        return float(v)
    with path.open(newline="",encoding="utf8") as f:
        return [{k:convert(k,v) for k,v in r.items()} for r in csv.DictReader(f)]


def assemble(base=RAW, *,partial=False,verify_files=True):
    root = base/"interrupt"
    grid = root/"gates"
    prior = base/"delayed"/"gates"/HISTORY
    g = read(grid/"gate.json")
    d = read(prior/"gate.json")
    verify_stamp(g,"protocol-07.md","time sweep")
    verify_stamp(d,"protocol-05.md","matched stages")
    original = base/"forks"/g["parent"]/"summary.json"
    r = read(original)
    check(g["primary_sha256"]==d["primary_sha256"]==sha(original) and
          g["samples"]==r["samples"] and
          g["terminal"]==r["terminal"]["digest"]==d["terminal"] and
          g["model"]==r["model"]==d["model"] and g["outcome"]==r["outcome"]=="payload_dropped"
          and r["action"]==HISTORY and r["applied_ns"]==[36,0,0], "wrong primary history")
    check(set(g["checkpoints"])==set(map(timed,TICKS)) and set(d["checkpoints"])==set(MARKS),
          "wrong checkpoint schedule")
    if verify_files:
        validate_fork(original.parent,r)
        with np.load(original.parent/"trace.npz",allow_pickle=False) as z:
            check(not np.ptp(z["target"][:,15:],axis=0).any(),"carry targets changed")
        for directory,gate in ((grid,g),(prior,d)):
            for name,cp in gate["checkpoints"].items():
                native(directory/name,cp)
    rows=[]
    for key in roster(reuse=True):
        mark,scale,grip,action=key
        uid=identifier(*key)
        stage=mark in MARKS
        file=(prior if stage else grid)/"gate.json"
        cp=(d if stage else g)["checkpoints"][mark]
        reused=mark==timed(PUSH_TICKS) and grip=="unchanged"
        if reused:
            probe=base/"forks"/(g["parent"].removesuffix(HISTORY)+action)/"summary.json"
        else:
            probe=root/"trials"/uid/"summary.json"
        if partial and (not probe.exists() or read(probe)["status"]!="complete"):
            continue
        t=read(probe)
        verify_stamp(t,"protocol-03.md" if reused else "protocol-07.md",uid)
        check(t["outcome"] in OUTCOMES and t["action"]==action and t["model"]==g["model"] and
              t["elapsed_s"]==t["terminal"]["task_s"] and t["elapsed_s"]>cp["task_s"],(uid,"outcome"))
        if t["outcome"]=="completed":
            check(t["placement"] and all(t["placement"].values()) and t["elapsed_s"]<=900,(uid,"placement"))
        if reused:
            check(t["physics"]==r["physics"] and t["applied_ns"]==[36,0,0]
                  and t["pre_response"]==cp["physical_digest"],(uid,"original action"))
            if verify_files:
                validate_fork(probe.parent,t)
            measured = cp["shift_m"]
            decision = cp["digest"]
        else:
            check(t["id"]==uid and t["scale"]==scale and t["mark"]==mark and t["grip"]==grip and
                  t["gate_sha256"]==sha(file) and t["grid_sha256"]==sha(grid/"gate.json") and
                  t["checkpoint"]==cp["digest"] and t["clock_s"]==cp["task_s"] and
                  t["after_push_s"]==cp["after_push_s"] and t["delay_s"]==delay(mark)/RATE and
                  t["additional_impulse_ns"]==0,(uid,"intervention"))
            decision=t["decision"]
            measured=t["decision_shift_m"]
            if stage:
                control=base/"delayed"/"trials"/identifier(HISTORY,mark,grip,action)/"summary.json"
                check(t["control_sha256"]==sha(control) and read(control)["pre_response"]==decision
                      and set(t["changes"])=={"left","right"}, (uid,"arm control"))
            else:
                check(not t["changes"] and decision==cp["digest"] and measured==cp["shift_m"]
                      and int(mark[1:])/RATE==cp["after_push_s"],(uid,"time"))
                if int(mark[1:])>=160 and action=="continue" and grip=="unchanged":
                    check(t["terminal"]["digest"]==g["terminal"],(uid,"no-op mismatch"))
            if verify_files:
                follow_checks(probe.parent,t,delay(mark))
        delta1 = t.get("grasp_at_s",{}).get("1.0")
        delta5 = t.get("grasp_at_s",{}).get("5.0")
        rows.append(dict(id=uid,mark=mark,scale=scale,grip=grip,action=action,reused=int(reused),
            after_push_s=cp["after_push_s"],delay_s=delay(mark)/RATE,elapsed_s=t["elapsed_s"],
            clock_s=cp["task_s"],duration_s=round(t["elapsed_s"]-cp["task_s"],6),
            outcome=t["outcome"],success=int(t["outcome"]=="completed"),
            left_m=measured[0],right_m=measured[1],body_deg=cp.get("body_deg"),
            max_shift_m=max(measured),shift_1s_m=max(delta1) if delta1 else None,
            shift_5s_m=max(delta5) if delta5 else None,
            max_offset_rad=max((abs(v) for e in t.get("changes",{}).values() for v in e["offset"]),default=0.),
            checkpoint=cp["digest"],decision=decision,terminal=t["terminal"]["digest"],
            summary_sha256=sha(probe),trace_sha256=t["trace_sha256"]))
    return rows


def summarize(rows):
    check(len(rows)==210 and {r["id"] for r in rows}=={identifier(*key) for key in roster(reuse=True)},
          "incomplete protocol 07")
    times=[]
    arm=[]
    for (mark,),v in grouped(rows,"mark").items():
        for k in ("after_push_s","clock_s","delay_s","decision","checkpoint","left_m","right_m"):
            check(len({r[k] for r in v})==1,(mark,k,"different history"))
        for (scale,grip),w in grouped(v,"scale","grip").items():
            check(len(w)==5 and {r["action"] for r in w}==set(ACTIONS),"incomplete actions")
            sample=w[0]
            outcome=Counter(r["outcome"] for r in w)
            check(outcome["completed"]==sum(r["success"] for r in w),"bad success labels")
            d=dict(mark=mark,scale=scale,grip=grip,after_push_s=sample["after_push_s"],
                   k=outcome["completed"],max_shift_m=sample["max_shift_m"],body_deg=sample["body_deg"],
                   duration_mean_s=mean(r["duration_s"] for r in w),
                   shift_1s_m=describe(r["shift_1s_m"] for r in w)["mean"],
                   **{a:next(r["outcome"] for r in w if r["action"]==a) for a in ACTIONS})
            (arm if mark in MARKS else times).append(d)
    def profile(v):
        end=Counter(r["outcome"] for r in v)
        return dict(n=len(v),k=end["completed"],outcomes=dict(end),
                    positive_markers=sorted({r["after_push_s"] for r in v if r["success"]}),
                    delivered=[r["id"] for r in v if r["success"]],
                    distinct_terminals=len({r["terminal"] for r in v}),
                    same_1s_or_smaller=sum(r["shift_1s_m"]<=r["max_shift_m"] for r in v if r["shift_1s_m"] is not None),
                    observed_1s=sum(r["shift_1s_m"] is not None for r in v),
                    shift_1s_delta_m=describe(r["shift_1s_m"]-r["max_shift_m"] for r in v if r["shift_1s_m"] is not None))
    summary=dict(n=len(rows),unique_executions=sum(not r["reused"] for r in rows),
                 distinct_terminal_states=len({r["terminal"] for r in rows}),
                 timed={a:profile([r for r in rows if r["scale"]=="none" and r["grip"]==a]) for a in FINGERS},
                 arm={a:profile([r for r in rows if r["scale"]==a]) for a in SCALES})
    return times,arm,summary


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--preview",action="store_true")
    args=ap.parse_args()
    rows=assemble(partial=args.preview,verify_files=not args.preview)
    if args.preview:
        print(len(rows),"available",sum(not r["reused"] for r in rows),"new")
    else:
        times,arm,summary=summarize(rows)
        export_csv(DATA/"interrupt-actions.csv",rows)
        check(from_file(DATA/"interrupt-actions.csv")==rows,"round trip changed results")
        export_csv(DATA/"interrupt-times.csv",times)
        export_csv(DATA/"interrupt-arms.csv",arm)
        export(DATA/"interrupt-summary.json",summary)
        print([(r["after_push_s"],r["grip"],r["k"]) for r in times if r["k"]])
        print({s:d["k"] for s,d in summary["arm"].items()})
