"""Verify the selected history pair, the secondary commands, and the early grip diagnostic."""
from __future__ import annotations

import argparse
from collections import Counter
from statistics import mean

from analysis import describe, grouped, load_csv
from evidence import (ACTIONS, DATA, OUTCOMES, RAW, WEB, check, export, export_csv, read,
                      script_hash, sha, verify_stamp)
from grasp import delta

STATIONS={"resumed":30.70,"straight":32.0,"corner":33.6}
HISTORIES=("lateral_negative","continue")
FINGERS=("unchanged","flexion")


def case_data(root=RAW,*,partial=False,verify_files=True):
    source=root/"delayed"
    snapshots=read(source/"contact-snapshots.json")
    poses=read(WEB/"media/grip-comparison.json")
    check(poses["sha256"]==sha(WEB/"media/grip-comparison.jpg") and
          poses["script_sha256"]==script_hash("grip_view.py"),"display provenance")
    origins=set()
    checkpoints=[]
    rows=[]
    for history in HISTORIES:
        gatefile=source/"gates"/history/"gate.json"
        g=read(gatefile)
        verify_stamp(g,"protocol-05.md",history)
        original=root/"forks"/g["parent"]/"summary.json"
        r=read(original)
        check(g["primary_sha256"]==sha(original) and g["initial_action"]==history==r["action"]
              and g["terminal"]==r["terminal"]["digest"] and g["sample_matches"]==r["samples"]
              and g["outcome"]==r["outcome"] and g["model"]==r["model"],"original trace mismatch")
        origins.add((r["pre_response"],r["physics"],r["checkpoint"]))
        check(snapshots["pre_push_digest"]==r["checkpoint"],"wrong reference position")
        for mark,y in STATIONS.items():
            cp=g["checkpoints"][mark]
            native=snapshots[history][mark]
            check(native["digest"]==cp["digest"]==poses["poses"][history][mark]
                  and native["progress_m"]==cp["progress"] and y<=cp["progress"]<y+.01
                  and native["after_push_s"]==cp["after_push_s"],"wrong progress")
            offset=delta(snapshots["pre_push"]["handle_in_palm_m"],native["handle_in_palm_m"])
            check(native["shift_m"]==offset.tolist(),"bad contact measurement")
            checkpoints.append(dict(history=history,mark=mark,progress_m=cp["progress"],
                after_push_s=cp["after_push_s"],task_s=cp["task_s"],x_m=cp["xyz"][0],
                y_m=cp["xyz"][1],body_deg=native["body_deg"],left_m=offset[0],
                right_m=offset[1],state_sha256=cp["digest"],n_matched_samples=g["sample_matches"]))
            prep=set()
            for grip in FINGERS:
                for a in ACTIONS:
                    uid=f"{history}--{mark}--{grip}--{a}"
                    folder=source/"trials"/uid
                    sf=folder/"summary.json"
                    if partial and (not sf.exists() or read(sf)["status"]!="complete"):
                        continue
                    t=read(sf)
                    verify_stamp(t,"protocol-05.md",uid)
                    check(t["id"]==uid and t["original"]==g["parent"] and t["first"]==history
                          and t["action"]==a and t["mark"]==mark and t["grip"]==grip and
                          t["gate_sha256"]==sha(gatefile) and t["checkpoint"]==cp["digest"]
                          and t["clock_s"]==cp["task_s"] and t["progress"]==cp["progress"]
                          and t["additional_impulse_ns"]==0 and t["delay_s"]==.20
                          and t["outcome"] in OUTCOMES and t["model"]==g["model"]
                          and abs(t["duration_s"]+t["clock_s"]-t["elapsed_s"])<1e-6,
                          ("trial binding",uid))
                    if verify_files:
                        check(sha(folder/"trace.npz")==t["trace_sha256"],("trace changed",uid))
                    prep.add(t["pre_response"])
                    if a=="continue" and grip=="unchanged":
                        check(t["terminal"]["digest"]==g["terminal"],"ordinary continuation differs")
                    if t["outcome"]=="completed":
                        check(t["placement"] and all(t["placement"].values()) and t["elapsed_s"]<=900,
                              ("failed placement scored as success",uid))
                    rows.append(dict(id=uid,history=history,mark=mark,grip=grip,action=a,
                                     progress_m=t["progress"],clock_s=t["clock_s"],end_s=t["elapsed_s"],
                                     duration_s=round(t["duration_s"],5),outcome=t["outcome"],
                                     first_fall_mission_s=(t["first_fall_s"]-3 if t["first_fall_s"] is not None else None),
                                     success=int(t["outcome"]=="completed"),checkpoint=cp["digest"],
                                     pre_response=t["pre_response"],terminal=t["terminal"]["digest"],
                                     trace_sha256=t["trace_sha256"],summary_sha256=sha(sf)))
            check(len(prep)<=1 and (bool(prep) or partial),"unmatched second responses")
    check(len(origins)==1,"different primary events")
    if not partial:
        check(len(rows)==60 and len({r["id"] for r in rows})==60,"incomplete second chances")
    return rows,checkpoints,snapshots


def case_summary(rows,states):
    counts={}
    for history in HISTORIES:
        counts[history]={}
        for mark in STATIONS:
            counts[history][mark]={}
            for grip in FINGERS:
                v=[r for r in rows if (r["history"],r["mark"],r["grip"])==(history,mark,grip)]
                counts[history][mark][grip]=dict(n=len(v),k=sum(r["success"] for r in v),
                      outcomes=dict(Counter(r["outcome"] for r in v)),
                      duration_s=describe(r["duration_s"] for r in v))
            other=[r for r in rows if r["mark"]==mark and r["history"]==history]
            if len(other)==10:
                changes=[]
                for (a,),pair in grouped(other,"action").items():
                    rec={x["grip"]:x for x in pair}
                    if all(x["outcome"]=="payload_dropped" for x in pair):
                        changes.append(rec["flexion"]["duration_s"]-rec["unchanged"]["duration_s"])
                counts[history][mark]["paired_drop_delay_s"]=describe(changes)
    v=grouped(states,"mark")
    return dict(counts=counts,n=len(rows),successes={a:sum(r["success"] for r in rows if r["history"]==a)
                                          for a in HISTORIES},
                max_progress_difference_m=max(abs(a["progress_m"]-b["progress_m"]) for a,b in v.values()),
                time_gap_s={mark[0]:abs(a["after_push_s"]-b["after_push_s"]) for mark,(a,b) in v.items()},
                protocol=script_hash("protocol-05.md"))


def grip_table(records,root=RAW):
    rows=[]
    for r in records:
        f=root/"grasp"/(r["id"]+".json")
        g=read(f)
        check(g["source"]==r["summary_sha256"] and g["t"]==r["sustained_s"]
              and g["script"]==script_hash("grasp.py") and
              g["plan"]==script_hash("handle-plan.md") and g["outcome"]==r["outcome"],
              ("handle measurement provenance",r["id"]))
        check(g["delayed_drop"]==bool(g["t"] is not None and g["delay_s"]>=5 and
              r["outcome"]=="payload_dropped" and r["first_fall_s"] is None),"late drop mismatch")
        rows.append({key:val for key,val in g.items() if key not in ("before","after")})
    return rows


def evaluate_grip(rows):
    valid=[r for r in rows if r["t"] is not None]
    def score(v):
        return dict(cases=len(v),flagged=sum(r["warn"] for r in v),
                    starts=len({r["seed"] for r in v}),
                    flagged_starts=len({r["seed"] for r in v if r["warn"]}))
    return dict(n_total=len(rows),with_signal=score(valid),
                by_outcome={k:score([r for r in valid if r["outcome"]==k]) for k in OUTCOMES},
                delayed_drops=score([r for r in valid if r["delayed_drop"]]),
                delayed_drop_ids=[r["id"] for r in valid if r["delayed_drop"]],
                protocol=script_hash("handle-plan.md"))


def export_grip():
    dev=grip_table(load_csv(DATA/"timing.csv"))
    evaluation=grip_table(load_csv(DATA/"replication.csv"))
    export_csv(DATA/"handle-positions.csv",[*dev,*evaluation])
    results=dict(timing=evaluate_grip(dev),descriptive=evaluate_grip(evaluation),
                 evaluation=evaluate_grip([r for r in evaluation if r["seed"]>=103]))
    export(DATA/"handle-positions-summary.json",results)
    return results


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--preview",action="store_true")
    ap.add_argument("--grip",action="store_true")
    a=ap.parse_args()
    if a.grip:
        print(export_grip()["evaluation"])
    else:
        rows,states,native=case_data(partial=a.preview,verify_files=not a.preview)
        s=case_summary(rows,states)
        if not a.preview:
            export(DATA/"delayed-summary.json",s)
            export_csv(DATA/"delayed-actions.csv",rows)
            export_csv(DATA/"delayed-states.csv",states)
            export(DATA/"contact-snapshots.json",native)
        print(s["n"],s["successes"],"max progress mismatch",s["max_progress_difference_m"])
