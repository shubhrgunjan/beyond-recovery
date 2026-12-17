"""Analysis for the timing survey, paired replication and diagnostic addendum.

All summaries can be recomputed without a simulator from the two observations CSVs.
This module never uses a replication action outcome to choose a response rule.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from itertools import combinations
from math import comb
from statistics import mean, median

import numpy as np

from evidence import (ACTIONS, CODE, DATA, MATERIALS, OUTCOMES, RAW, RATES, SEEDS, STRIDE,
                      assemble, check, export, export_csv, read, script_hash, sha)


def load_csv(path):
    strings={"id","action","material","mark","outcome","protocol","line","first_foot",
             "physics","pre_response","pre_tile_trace","terminal"}
    ints={"seed","hz","offset_ticks","success"}
    def parse(k,v):
        if v=="":
            return None
        if k in strings or k.endswith("_sha256"):
            return v
        if v in ("True","False"):
            return v=="True"
        return int(v) if k in ints else float(v)
    with path.open(newline="",encoding="utf-8") as f:
        return [{k:parse(k,v) for k,v in r.items()} for r in csv.DictReader(f)]


def grouped(rows, *keys):
    groups=defaultdict(list)
    for r in rows:
        groups[tuple(r[k] for k in keys)].append(r)
    return dict(groups)


def sign_test(samples):
    pos=sum(x>0 for x in samples)
    neg=sum(x<0 for x in samples)
    n=pos+neg
    p=min(1.,2*sum(comb(n,j) for j in range(min(pos,neg)+1))/2**n)
    return dict(positive=pos,negative=neg,tied=len(samples)-n,sign_p=p)


def paired(samples,*,planned=None,bound=5):
    """Each supplied value must represent one seed."""
    v=list(samples)
    check(planned is None or planned>=len(v),"too many independent observations")
    result=dict(n=len(v),mean=None,ci95=None,**sign_test(v))
    if v:
        rng=np.random.default_rng(20261216)
        b=rng.choice(np.array(v,float),size=(20000,len(v)),replace=True).mean(axis=1)
        result.update(mean=float(mean(v)),ci95=np.percentile(b,[2.5,97.5]).tolist())
    if planned:
        worst=bound*(planned-len(v))
        result.update(planned=planned,missing=len(range(len(v),planned)),
                      identification_bounds=[(sum(v)-worst)/planned,(sum(v)+worst)/planned])
    return result


def describe(x):
    a=[float(v) for v in x if v is not None]
    if not a:
        return dict(n=0,mean=None,median=None,min=None,max=None)
    return dict(n=len(a),mean=mean(a),median=median(a),min=min(a),max=max(a))


def progress(rows):
    by=Counter(r["outcome"] for r in rows)
    totals={k:by[k] for k in OUTCOMES}
    d=dict(n=len(rows),outcomes=totals,failed=len(rows)-by["completed"],
           ever_fall=sum(r["first_fall_s"] is not None for r in rows),
           separated=sum(r["separated_s"] is not None for r in rows),
           empty_arrivals=[r["id"] for r in rows if r["empty_arrival"]])
    for signal in ("progress_s","sustained_s"):
        yes=[r for r in rows if r[signal] is not None]
        bad=[r for r in yes if not r["success"]]
        d[signal]=dict(signaled=len(yes),true_positive=len(yes)-len(bad),
                       false_positive=len(bad),false_negative=by["completed"]-len(yes)+len(bad),
                       true_negative=d["failed"]-len(bad),
                       false_positive_outcomes=dict(Counter(r["outcome"] for r in bad)),
                       signal_time_s=describe(r[signal] for r in yes))
    high=[r for r in rows if r["peak_n"]>10000]
    d.update(force_outliers=len(high),
             force_before_threshold=sum(r["pre_threshold_peak_n"]>10000 for r in rows),
             peak_n=max((r["peak_n"] for r in rows),default=0.))
    return d


def banks(rows):
    out=[]
    for (seed,hz,mu,mark),v in grouped(rows,"seed","hz","material","mark").items():
        check(len(v)==5 and {r["action"] for r in v}==set(ACTIONS),"incomplete response set")
        check(len({r["physics"] for r in v})==1 and len({r["pre_response"] for r in v})==1,
              "incomparable actions")
        a={r["action"]:r for r in v}
        check(all((r["outcome"]=="completed")==bool(r["success"]) for r in v),
              "success label error")
        j=v[0]
        d=dict(seed=seed,hz=hz,material=mu,mark=mark,offset_ticks=j["offset_ticks"],vx=j["vx"],
               vy=j["vy"],x_m=j["x_m"],y_m=j["y_m"],clock_s=j["clock_s"],physics=j["physics"],
               k=sum(r["success"] for r in v),physical_zero=all(
                   r["outcome"] in ("robot_fell","payload_dropped") for r in v),
               n_progress=sum(r["progress_s"] is not None for r in v),
               post_progress_failure=sum(not r["success"] and r["progress_s"] is not None for r in v),
               first_contact_min_s=min((r["tile_s"] for r in v if r["tile_s"] is not None),default=None),
               first_contact_max_s=max((r["tile_s"] for r in v if r["tile_s"] is not None),default=None))
        d.update({k:a[k]["success"] for k in ACTIONS})
        d.update({k+"_label":a[k]["outcome"] for k in ACTIONS})
        out.append(d)
    return sorted(out,key=lambda r:(r["seed"],r["hz"],r["material"],r["mark"][:4],r["offset_ticks"]))


def near_pairs(rows):
    result=[]
    for (seed,hz,mark,k),acts in grouped(rows,"seed","hz","mark","action").items():
        if not mark.startswith("near"):
            continue
        if len(acts)<2:
            continue
        check(len(acts)==2,"duplicate pair")
        a,b=sorted(acts,key=lambda r:r["material"])   # dry then low
        check(a["material"]=="dry" and b["material"]=="low" and a["physics"]==b["physics"],
              "unmatched material")
        hit=all(r["tile_s"] is not None for r in (a,b))
        foot=all(r["foot_dx_m"] is not None for r in (a,b)) and a["first_foot"]==b["first_foot"]
        same_contact=hit and all(a[k]==b[k] for k in ("first_foot","tile_s","foot_x","foot_y"))
        both_support=foot and all(r["foot_end_support"] and r["foot_support_fraction"]>=.9 for r in (a,b))
        result.append(dict(seed=seed,hz=hz,mark=mark,offset_ticks=a["offset_ticks"],action=k,
             dry=a["success"],low=b["success"],dry_outcome=a["outcome"],low_outcome=b["outcome"],
             vx=a["vx"],same_prefix=a["pre_tile_trace"]==b["pre_tile_trace"],
             same_post_push=a["pre_response"]==b["pre_response"],both_contact=hit,
             same_contact=same_contact,first_foot=a["first_foot"],tile_s=a["tile_s"],
             both_supported=both_support,
             dx_low=b["foot_dx_m"],dx_dry=a["foot_dx_m"],
             dx_low_minus_dry_m=b["foot_dx_m"]-a["foot_dx_m"] if foot else None,
             extra_shelf=(b["shelf_s"] is not None)-(a["shelf_s"] is not None)))
    return result


def contact_stats(pairs):
    return dict(n=len(pairs),both_contact=sum(p["both_contact"] for p in pairs),
                same_contact=sum(p["same_contact"] for p in pairs),
                same_prefix=sum(p["same_prefix"] for p in pairs),
                same_post_push=sum(p["same_post_push"] for p in pairs),
                first_foot=dict(Counter(str(p["first_foot"]) for p in pairs)),
                tile_s=describe(p["tile_s"] for p in pairs),
                change_dx_m=describe(p["dx_low_minus_dry_m"] for p in pairs),
                supported_change_dx_m=describe(p["dx_low_minus_dry_m"] for p in pairs if p["both_supported"]),
                dry_only=sum(p["dry"]>p["low"] for p in pairs),
                low_only=sum(p["dry"]<p["low"] for p in pairs),
                both_success=sum(p["dry"]*p["low"] for p in pairs),
                both_failed=sum(not (p["dry"] or p["low"]) for p in pairs))


def action_profile(v):
    counts={a:sum(b[a] for b in v) for a in ACTIONS}
    covered={}
    for n in (1,2,3,4,5):
        options=[(c,sum(any(b[a] for a in c) for b in v)) for c in combinations(ACTIONS,n)]
        winners=max(options,key=lambda o:o[1])
        covered[str(n)]=dict(actions=list(winners[0]),count=winners[1])
    return dict(n=len(v),fixed=counts,any=sum(b["k"]>0 for b in v),
                strict_zero=sum(b["physical_zero"] for b in v),
                k=describe(b["k"] for b in v),best_subsets_descriptive=covered)


def fit_from_timing(b):
    """Material-only and velocity-split rules, trained on the full development grid."""
    slots={(r["seed"],r["hz"],r["material"],r["offset_ticks"]) for r in b}
    check(len(b)==28 and slots=={(1,h,m,t) for h in RATES for m in MATERIALS for t in STRIDE},
          "training requires only the completed timing grid")
    rule={}
    for m in MATERIALS:
        pool=[r for r in b if r["material"]==m]
        rule[m]={}
        for key in ("all","negative","nonnegative"):
            subset=[r for r in pool if key=="all" or (r["vx"]<0)==(key=="negative")]
            train=subset or pool
            counts={a:sum(r[a] for r in train) for a in ACTIONS}
            rule[m][key]=dict(n=len(subset),successes=counts,action=max(ACTIONS,key=counts.get),
                              predicted_k=mean(r["k"] for r in train))
    return rule


def compare_rules(b,rule):
    result=[]
    for r in b:
        if r["mark"]!="near":
            continue
        check(r["seed"] in SEEDS,"not an evaluation seed")
        states=rule[r["material"]]
        fixed=states["all"]
        split=states["negative" if r["vx"]<0 else "nonnegative"]
        result.append(dict(seed=r["seed"],hz=r["hz"],material=r["material"],
              k=r["k"],vx=r["vx"],ordinary=r["continue"],any=int(r["k"]>0),
              fixed_action=fixed["action"],fixed=r[fixed["action"]],
              split_action=split["action"],split=r[split["action"]],
              fixed_abs_error=abs(r["k"]-fixed["predicted_k"]),
              split_abs_error=abs(r["k"]-split["predicted_k"])))
    return result


def rule_stats(v,expected=RATES):
    groups=grouped(v,"seed")
    check(all(len(g)==len({r["hz"] for r in g}) for g in groups.values()),"duplicate decision")
    complete=[g for g in groups.values() if {r["hz"] for r in g}==set(expected)]
    def diff(a,b):
        return paired([mean(x[a]-x[b] for x in g) for g in complete])
    return dict(n=len(v),ordinary=sum(x["ordinary"] for x in v),
                any=sum(x["any"] for x in v),fixed=sum(x["fixed"] for x in v),
                split=sum(x["split"] for x in v),
                mae_fixed=describe(x["fixed_abs_error"] for x in v)["mean"],
                mae_split=describe(x["split_abs_error"] for x in v)["mean"],
                split_minus_fixed=diff("split","fixed"),fixed_minus_ordinary=diff("fixed","ordinary"),
                fixed_minus_split_mae=diff("fixed_abs_error","split_abs_error"))


def stage3(rows):
    b=banks(rows)
    pairs=near_pairs(rows)
    rule=fit_from_timing(b)
    out=dict(rules=rule,progress=progress(rows),contact=contact_stats(pairs),profiles={})
    for (hz,mu),v in grouped(b,"hz","material").items():
        out["profiles"][f"{hz}_{mu}"]=dict(
            counts=[r["k"] for r in v],vx=[r["vx"] for r in v],
            x_m=[r["x_m"] for r in v],y_m=[r["y_m"] for r in v],**action_profile(v))
    return b,pairs,out


def contrasts(b):
    """One contrast per rate, then one per independent perturbation of the starting pose."""
    rates=[]
    for (seed,hz),v in sorted(grouped(b,"seed","hz").items()):
        idx={(r["material"],r["mark"]):r for r in v}
        check(len(idx)==len(v),"multiple states at one marker")
        low=idx.get(("low","near"))
        dry=idx.get(("dry","near"))
        before=idx.get(("low","approach"))
        past=idx.get(("low","past"))
        paired_ok=bool(low and dry)
        localized=bool(before and low and past)
        if paired_ok:
            check(low["physics"]==dry["physics"],"unmatched near states")
        entry=dict(seed=seed,hz=hz,offset_ticks=v[0]["offset_ticks"],
                   before=before["k"] if before else None,near_low=low["k"] if low else None,
                   near_dry=dry["k"] if dry else None,past=past["k"] if past else None,
                   dry_minus_low=dry["k"]-low["k"] if paired_ok else None,
                   local_dip=(before["k"]+past["k"])/2-low["k"] if localized else None,
                   strict_loss=int(dry["k"]>0 and low["physical_zero"]) if paired_ok else None,
                   strict_reverse=int(low["k"]>0 and dry["physical_zero"]) if paired_ok else None,
                   route_loss=int(before["k"]>0 and low["k"]==0 and past["k"]>0) if localized else None,
                   continue_delta=dry["continue"]-low["continue"] if paired_ok else None,
                   any_delta=int(dry["k"]>0)-int(low["k"]>0) if paired_ok else None)
        rates.append(entry)
    seeds=[]
    for (seed,),v in grouped(rates,"seed").items():
        d=dict(seed=seed,offset_ticks=v[0]["offset_ticks"])
        for key in ("dry_minus_low","local_dip","continue_delta","any_delta","near_low","near_dry"):
            d[key]=mean(r[key] for r in v) if len(v)==2 and all(r[key] is not None for r in v) else None
        for key in ("strict_loss","strict_reverse","route_loss"):
            counted=[r[key] for r in v if r[key] is not None]
            d[key+"_both"]=int(all(counted)) if len(counted)==2 else None
            d[key+"_either"]=int(any(counted)) if len(counted)==2 else None
        seeds.append(d)
    return rates,seeds


def contrast_summary(rates,seeds):
    def stats(rows):
        fields=("dry_minus_low","local_dip","continue_delta","any_delta")
        d={k:paired([r[k] for r in rows if r.get(k) is not None],planned=len(SEEDS),
                    bound=5 if k in fields[:2] else 1) for k in fields}
        for k in ("strict_loss","strict_reverse","route_loss"):
            for suffix in ("","_both","_either"):
                col=k+suffix
                if rows and col in rows[0]:
                    vals=[r[col] for r in rows if r[col] is not None]
                    d[col]=dict(n=len(vals),count=sum(vals))
        d.update(near_low=describe(r["near_low"] for r in rows),
                 near_dry=describe(r["near_dry"] for r in rows))
        return d
    return {"balanced":stats(seeds), **{str(h):stats([r for r in rates if r["hz"]==h]) for h in RATES}}


def replicated_actions(b):
    result={}
    for (mu,marker),v in grouped(b,"material","mark").items():
        balanced=[g for g in grouped(v,"seed").values() if len(g)==2]
        both={a:sum(all(r[a] for r in g) for g in balanced) for a in ACTIONS}
        any_both=sum(all(r["k"]>0 for r in g) for g in balanced)
        common=sum(any(all(r[a] for r in g) for a in ACTIONS) for g in balanced)
        result[mu+"_"+marker]=dict(n_seeds=len(balanced),same_fixed_both=both,
             hindsight_per_rate_both=any_both,hindsight_common_both=common,
             by_rate={str(h):action_profile([x for x in v if x["hz"]==h]) for h in RATES},
             pooled=action_profile(v))
    return result


def stage4(rows,rule):
    b=banks(rows)
    rates,seeds=contrasts(b)
    pairs=near_pairs(rows)
    decisions=compare_rules(b,rule)
    effects={}
    who={}
    for mu in MATERIALS:
        selected=[r for r in decisions if r["material"]==mu]
        who[mu]=dict(pooled=rule_stats(selected),
                     by_rate={str(h):rule_stats([r for r in selected if r["hz"]==h],(h,)) for h in RATES})
        effects[mu]=dict()
        for sgn,side in ((True,"negative"),(False,"nonnegative")):
            chosen=[r for r in b if r["material"]==mu and r["mark"]=="near" and (r["vx"]<0)==sgn]
            effects[mu][side]=action_profile(chosen)
    near=[r for r in rows if r["mark"]=="near"]
    results=dict(contrasts=contrast_summary(rates,seeds),profiles=replicated_actions(b),
                 progress=progress(rows),progress_near=progress(near),
                 progress_by_material={m:progress([r for r in near if r["material"]==m]) for m in MATERIALS},
                 contact=contact_stats(pairs),velocity=effects,decisions=who)
    return b,pairs,rates,seeds,decisions,results


def build(mode,*,verify_files=False,raw=RAW,target=DATA):
    parents,rows,missing=assemble(raw,mode,verify_files=verify_files)
    check(bool(rows),"no valid records")
    if mode=="timing":
        check(not missing,"timing sweep incomplete")
        b,pairs,result=stage3(rows)
    else:
        training=load_csv(target/"timing.csv")
        rule=fit_from_timing(banks(training))
        check(read(target/"timing-summary.json")["rules"]==rule,"training file or response rule changed")
        b,pairs,rates,seeds,decisions,result=stage4(rows,rule)
        for part,values in (("contrasts",rates),("seeds",seeds),("decisions",decisions)):
            export_csv(target/f"{mode}-{part}.csv",values)
        result["training_sha256"]=sha(target/"timing.csv")
    for suffix,values in (("",rows),("-parents",parents),("-banks",b),("-pairs",pairs)):
        export_csv(target/f"{mode}{suffix}.csv",values)
    result.update(designs={p.name:sha(p) for p in sorted(CODE.glob("protocol-0[1-4].md"))},
                  diagnostic_plan=script_hash("analysis-addendum.md"),
                  missing=missing,parents=len(parents),gates=sum(x["exact_replay"] for x in parents),
                  parent_outcomes=dict(Counter(r["outcome"] for r in parents)),
                  parent_elapsed_s=describe(r["elapsed_s"] for r in parents),
                  parent_paths_identical=sum(len(v)==2 and v[0]["trace_sha256"]==v[1]["trace_sha256"]
                     for v in grouped(parents,"seed","hz").values()),
                  csv_sha256=sha(target/f"{mode}.csv"),unique_outcomes=len(rows))
    export(target/f"{mode}-summary.json",result)
    # Check the portable CSV can independently reproduce the full response analysis.
    reloaded=load_csv(target/f"{mode}.csv")
    check(reloaded==rows,"round trip changed the observations")
    return result


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode",choices=("timing","replication"))
    ap.add_argument("--verify-files",action="store_true")
    ap.add_argument("--preview",action="store_true",help="Show counts only. Never publish an interim analysis.")
    a=ap.parse_args()
    if a.preview:
        parents,rows,missing=assemble(RAW,a.mode,partial=True)
        print(len(parents),"completed parents",len(rows),"records in complete banks",len(missing),"gaps")
    else:
        result=build(a.mode,verify_files=a.verify_files)
        print(result["unique_outcomes"],"audited action outcomes")
        print(result.get("contrasts",{}).get("balanced",result.get("rules")))
