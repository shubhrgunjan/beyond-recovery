"""Analyze protocol 08 by starting state and by seed. Original and crossed outcomes stay paired."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from statistics import mean

from analysis import describe,grouped,load_csv,paired
from evidence import (ACTIONS,DATA,MATERIALS,OUTCOMES,RAW,RATES,SEEDS,check,export,
                      export_csv,script_hash,sha)
from rate_design import PROTOCOL, code, histories, matrix, opposite
from rate_evidence import delayed, near


def from_file(path):
    strings={"id","history","mark","grip","action","material","outcome","original_outcome",
             "original_checkpoint","source_physics","physics","checkpoint","pre_response","terminal"}
    def parse(k,v):
        if not v:
            return None
        if k in strings or k.endswith("_sha256"):
            return v
        if k in ("success","seed","source_hz","hz"):
            return int(v)
        return float(v)
    with path.open(newline="",encoding="utf8") as f:
        return [{k:parse(k,v) for k,v in r.items()} for r in csv.DictReader(f)]


def later(rows):
    check(len(rows)==60 and {r["id"] for r in rows}=={"--".join(v) for v in histories()},
          "delayed transfer matrix")
    out={}
    for (history,mark),v in grouped(rows,"history","mark").items():
        check(len({r["pre_response"] for r in v})==len({r["checkpoint"] for r in v})==1,
              "unmatched response group")
        for (grip,),g in grouped(v,"grip").items():
            check(len(g)==5 and {r["action"] for r in g}==set(ACTIONS),"incomplete set")
            drops=[r for r in g if r["outcome"]==r["original_outcome"]=="payload_dropped"]
            out["_".join((history,mark,grip))]=dict(k=sum(r["success"] for r in g),
                original_k=sum(r["original_outcome"]=="completed" for r in g),
                outcomes=dict(Counter(r["outcome"] for r in g)),
                paired_drop_time_delta_s=describe(r["duration_s"]-r["original_duration_s"] for r in drops))
    return dict(n=len(rows),cells=out,history={
        h:dict(n=len(v),k=sum(r["success"] for r in v),outcomes=dict(Counter(r["outcome"] for r in v)),
               changed=sum(r["outcome"]!=r["original_outcome"] for r in v))
        for (h,),v in grouped(rows,"history").items()})


def cells(original,controls,switched):
    ctrl={(r["seed"],r["source_hz"],r["material"]):r for r in controls}
    check(len(ctrl)==len(controls)==80 and set(ctrl)==set(matrix()),"incomplete control matrix")
    trials=grouped(switched,"seed","source_hz","material")
    same=grouped([r for r in original if r["mark"]=="near"],"seed","hz","material")
    out=[]
    for key,control in ctrl.items():
        s,h,m=key
        check(control["id"]==code(s,h,m) and control["hz"]==opposite(h) and
              control["success"]==int(control["outcome"]=="completed"),(key,"control"))
        for rate,v in [(h,same.pop(key,[])),(opposite(h),trials.pop(key,[]))]:
            if rate!=h and not control["success"]:
                check(not v,"failed control must not contribute")
                continue
            check(len(v)==5 and {r["action"] for r in v}==set(ACTIONS) and
                  all(r["outcome"] in OUTCOMES and r["success"]==int(r["outcome"]=="completed")
                      and r["hz"]==rate and r["clock_s"]==control["clock_s"] for r in v),
                  (key,"wrong branch"))
            if rate==h:
                check(all(r["physics"]==control["source_physics"] for r in v),"original mismatch")
            else:
                check(all(r["physics"]==control["physics"] and r["source_physics"]==control["source_physics"]
                          and r["checkpoint"]==control["checkpoint"] for r in v),"transfer mismatch")
            check(len({r["pre_response"] for r in v})==1,(key,"post-push mismatch"))
            out.append(dict(seed=s,source_hz=h,hz=rate,material=m,k=sum(r["success"] for r in v),
                            physical_zero=int(all(r["outcome"] in ("robot_fell","payload_dropped") for r in v)),
                            physics=v[0]["physics"],pre_response=v[0]["pre_response"],
                            **{r["action"]:r["success"] for r in v}))
    check(not trials and not same,"unassigned observations")
    return out


def differences(banks):
    contrast=[]
    agreement=[]
    for (seed,source),v in sorted(grouped(banks,"seed","source_hz").items()):
        by={(r["hz"],r["material"]):r for r in v}
        check(len(v)==len(by)<=4,"duplicate cell")
        for h in RATES:
            dry,low=by.get((h,"dry")),by.get((h,"low"))
            if not dry or not low:
                continue
            check(dry["physics"]==low["physics"] and dry["pre_response"]==low["pre_response"],
                  (seed,source,h,"material pairing"))
            contrast.append(dict(seed=seed,source_hz=source,hz=h,dry=dry["k"],low=low["k"],
                dry_minus_low=dry["k"]-low["k"],
                strict_loss=int(dry["k"]>0 and low["physical_zero"]),
                strict_reverse=int(low["k"]>0 and dry["physical_zero"]),
                dry_only=sum(dry[a]>low[a] for a in ACTIONS),low_only=sum(low[a]>dry[a] for a in ACTIONS)))
        for m in MATERIALS:
            low,high=by.get((800,m)),by.get((1600,m))
            if not low or not high:
                continue
            agreement.append(dict(seed=seed,source_hz=source,material=m,k800=low["k"],k1600=high["k"],
                high_minus_low=high["k"]-low["k"],only800=sum(low[a]>high[a] for a in ACTIONS),
                only1600=sum(high[a]>low[a] for a in ACTIONS),union=sum(max(low[a],high[a]) for a in ACTIONS),
                intersection=sum(min(low[a],high[a]) for a in ACTIONS),
                **{a:low[a]*high[a] for a in ACTIONS}))
    per_start=[]
    history=[]
    for (seed,source),v in sorted(grouped(contrast,"seed","source_hz").items()):
        other=[r for r in agreement if (r["seed"],r["source_hz"])==(seed,source)]
        if len(v)!=2 or len(other)!=2:
            continue
        a,b=sorted(v,key=lambda r:r["hz"])
        dry,low=sorted(other,key=lambda r:r["material"])
        fm=sum(r["dry_only"]+r["low_only"] for r in v)/10
        fn=sum(r["only800"]+r["only1600"] for r in other)/10
        record=dict(seed=seed,source_hz=source,material_effect=mean(r["dry_minus_low"] for r in v),
            step_effect=mean(r["high_minus_low"] for r in other),
            interaction=b["dry_minus_low"]-a["dry_minus_low"],
            material_flip=fm,numerical_flip=fn,excess_flip=fm-fn,
            robust_dry=dry["intersection"],robust_low=low["intersection"],
            robust_effect=dry["intersection"]-low["intersection"],
            strict_both=int(a["strict_loss"] and b["strict_loss"]),
            reverse_both=int(a["strict_reverse"] and b["strict_reverse"]),
            strict_either=int(a["strict_loss"] or b["strict_loss"]),
            reverse_either=int(a["strict_reverse"] or b["strict_reverse"]),
            sign_reversal=int(a["dry_minus_low"]*b["dry_minus_low"]<0),
            positive_both=int(min(a["dry_minus_low"],b["dry_minus_low"])>0))
        history.append(record)
    metrics={"material_effect":5,"step_effect":5,"interaction":10,"material_flip":1,"numerical_flip":1,
             "excess_flip":1,"robust_effect":5}
    for (seed,),v in sorted(grouped(history,"seed").items()):
        if len(v)!=2:
            continue
        d=dict(seed=seed,**{k:mean(r[k] for r in v) for k in metrics})
        for k in ("strict_both","reverse_both","positive_both"):
            d[k+"_histories"]=int(all(r[k] for r in v))
            d[k+"_any_history"]=int(any(r[k] for r in v))
        per_start.append(d)
    summary=dict(effects={k:paired([r[k] for r in per_start],planned=len(SEEDS),bound=bound)
                          for k,bound in metrics.items()},
        matched_histories=len(history),matched_seeds=len(per_start),
        history_counts={k:sum(r[k] for r in history) for k in ("strict_both","reverse_both","strict_either",
                                                               "reverse_either","sign_reversal","positive_both")},
        all_seeds={k:sum(r[k] for r in per_start) for k in ("strict_both_histories","reverse_both_histories",
              "positive_both_histories","strict_both_any_history","reverse_both_any_history")},
        changes=dict(surface_pairs=len(contrast)*5,numerical_pairs=len(agreement)*5,
            dry_only=sum(r["dry_only"] for r in contrast),low_only=sum(r["low_only"] for r in contrast),
            only800=sum(r["only800"] for r in agreement),only1600=sum(r["only1600"] for r in agreement)),
        per_surface={},per_rate={})
    for (m,),v in grouped(agreement,"material").items():
        summary["per_surface"][m]=dict(n=len(v),union=sum(r["union"] for r in v),
            intersection=sum(r["intersection"] for r in v),
            at_least_one_both=sum(r["intersection"]>0 for r in v),
            at_least_one_either=sum(r["union"]>0 for r in v),
            commands={a:sum(r[a] for r in v) for a in ACTIONS})
    for (source,h),v in grouped(contrast,"source_hz","hz").items():
        summary["per_rate"][f"{source}_to_{h}"]=dict(n=len(v),
                dry=describe(r["dry"] for r in v),low=describe(r["low"] for r in v),
                delta=paired([r["dry_minus_low"] for r in v],planned=20),
                strict=sum(r["strict_loss"] for r in v),reverse=sum(r["strict_reverse"] for r in v))
    return summary,dict(surfaces=contrast,integration=agreement,histories=history,seeds=per_start)


def build(mode):
    if mode=="delayed":
        data=delayed()
        result=later(data)
        inputs={"delayed":data}
        tables={}
    else:
        controls,obs=near()
        original=load_csv(DATA/"replication.csv")
        b=cells(original,controls,obs)
        result,tables=differences(b)
        result.update(control_outcomes=dict(Counter(r["outcome"] for r in controls)),
                      action_outcomes=dict(Counter(r["outcome"] for r in obs)),
                      replication_sha256=sha(DATA/"replication.csv"))
        inputs={"controls":controls,"actions":obs}
        tables["banks"]=b
    result["protocol_sha256"]=script_hash(PROTOCOL)
    for label,rows in {**inputs,**tables}.items():
        file=DATA/f"rate-{label}.csv"
        export_csv(file,rows)
        if label in inputs:
            check(from_file(file)==rows,"changed observation")
    export(DATA/f"rate-{mode}-summary.json",result)
    return result


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode",choices=("near","delayed"))
    ap.add_argument("--preview",action="store_true")
    a=ap.parse_args()
    if a.preview:
        if a.mode=="near":
            c,rows=near(partial=True,verify_files=False)
            print(len(c),"rate controls",len(rows),"crossed outcomes")
        else:
            print(len(delayed(partial=True,verify_files=False)),"follow-ups")
    else:
        result=build(a.mode)
        print(result.get("effects",result.get("history")))
