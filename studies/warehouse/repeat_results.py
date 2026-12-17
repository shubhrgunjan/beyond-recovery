"""Analyze temporal response loss across matched first-load histories. No simulation imports."""
from __future__ import annotations

import argparse
from collections import Counter
import numpy as np

from analysis import describe,grouped
from controls import PUSH_TICKS,RATE
from evidence import DATA,OUTCOMES,check,export,export_csv,script_hash,sha
from load_checks import compare,diagnostics,load
from repeat_design import (HANDS,INITIAL,LOADS,MOVES,PLAN,RATES,SEEDS,SITES,history_name,responses,roster,
                           start_name,threshold,trial_name,wrench)

FILES=("starts","histories","stations","actions")
RESPONSES=tuple(a+"_"+b for a,b in responses("ordinary"))


def validate_force(r,site,level):
    issued=wrench(site,level)
    n=r["pulse_ticks"]
    check(0<n<=PUSH_TICKS and (n==PUSH_TICKS or (r["outcome"]!="completed" and
          abs(n/RATE-r["duration_s"])<1.e-6)) and
          np.allclose([r["pulse_fz_ns"],r["pulse_mx_nms"],r["pulse_my_nms"]],
                      np.array(issued[2:5])*n/RATE,atol=1.e-9,rtol=0)
          and int(r["outcome"]=="completed")==r["success"] and r["outcome"] in OUTCOMES
          and abs(r["elapsed_s"]-r["clock_s"]-r["duration_s"])<1.e-7
          and (not r["success"] or r["elapsed_s"]<=900),(r["id"],"wrench or outcome"))


def matrices(starts,histories,stations,trials,*,sensitivity=False,primary_only=False,blocks=None):
    """Bind every second pulse to its own ordinary-suffix reference and original pickup."""
    planned=roster() if blocks is None else blocks
    check(set(planned)<=set(roster()) and len(set(planned))==len(planned),"unplanned start")
    begin={r["id"]:r for r in starts}
    past={r["history"]:r for r in histories}
    split={(r["history"],r["station"]):r for r in stations}
    opts={r["id"]:r for r in trials}
    check(len(begin)==len(starts)==len(planned) and len(past)==len(histories)
          and len(split)==len(stations) and len(opts)==len(trials),"duplicate records")
    expected_past=set()
    expected_trials=set()
    expected_stations=set()
    for s,h in planned:
        z=begin[start_name(s,h)]
        check(z["seed"]==s and z["hz"]==h and z["qualified"]==int(z["outcome"]=="completed") and
              z["threshold"]==threshold(s,"first"),"start")
        if not z["qualified"]:
            continue
        check(0<=z["y_m"]-z["threshold"]<.01,"first trigger")
        for f in INITIAL:
            after=set()
            for hand in HANDS:
                key=history_name(s,h,f,hand)
                expected_past.add(key)
                p=past[key]
                check(p["id"]==key and p["gate_sha256"]==z["gate_sha256"] and
                      all(z[k]==p[k] for k in ("clock_s","exposure","physics","seed","hz","model")) and
                      p["load_n"]==p["first_n"]==f and p["hand"]==hand and p["station"]=="first"
                      and p["move"]=="continue" and p["grip"]==("tighten" if hand=="early" else "hold"),
                      (key,"history"))
                validate_force(p,"first",f)
                after.add(p["after_load"])
                if f==0 and hand=="ordinary" and not sensitivity:
                    check(z["reference"]==p["terminal"] and p["success"],"baseline outcome")
                for site in SITES:
                    if (key,site) not in split:
                        check(not p["success"],"missing milestone")
                        continue
                    x=split[key,site]
                    expected_stations.add((key,site))
                    axis="y_m" if site=="early" else "x_m"
                    check(all(x[k]==p[k] for k in ("seed","hz","first_n","hand","history")) and
                          x["threshold"]==threshold(s,site) and 0<=x[axis]-x["threshold"]<.02
                          and x["gate_sha256"]==p["summary_sha256"] and x["clock_s"]<p["elapsed_s"]
                          and abs(x["clock_s"]-p["clock_s"]-x["delay_s"])<1.e-7 and
                          (site=="early" or split[key,"early"]["clock_s"]<x["clock_s"]),"second exposure")
                    if (sensitivity or primary_only) and site=="early":
                        continue
                    for force in LOADS:
                        if (sensitivity or primary_only) and force!=100:
                            continue
                        pulse=set()
                        for move,grip in responses(hand):
                            name=trial_name(s,h,f,hand,site,force,move,grip)
                            expected_trials.add(name)
                            r=opts[name]
                            check(all(r[k]==x[k] for k in ("seed","hz","first_n","hand","history","station",
                                  "clock_s","physics","exposure","gate_sha256"))
                                  and r["model"]==z["model"] and r["load_n"]==force
                                  and r["move"]==move and r["grip"]==grip,"response binding")
                            validate_force(r,site,force)
                            pulse.add(r["after_load"])
                        check(len(pulse)==1,(key,site,force,"pulse mismatch"))
            check(len(after)==1,"unmatched preparatory action")
    check(expected_past==set(past) and expected_stations==set(split) and expected_trials==set(opts),
          "out-of-plan observations")
    return begin,past,split,opts


def score(starts,histories,stations,trials,*,sensitivity=False,primary_only=False,blocks=None):
    planned=roster() if blocks is None else blocks
    _,past,split,opts=matrices(starts,histories,stations,trials,sensitivity=sensitivity,
                               primary_only=primary_only,blocks=planned)
    rows=[]
    for s,h in planned:
        for site in SITES:
            for force in LOADS:
                if (sensitivity or primary_only) and (site,force)!=("late",100):
                    continue
                for f in INITIAL:
                    for hand in HANDS:
                        key=history_name(s,h,f,hand)
                        p=past.get(key)
                        x=split.get((key,site))
                        values={}
                        runs=[]
                        for a,k in responses(hand):
                            r=opts.get(trial_name(s,h,f,hand,site,force,a,k))
                            check(bool(r)==bool(x),"missing response")
                            values[a+"_"+k]=r["success"] if r else 0
                            if r:
                                runs.append(r)
                        k=sum(values.values())
                        rows.append(dict(seed=s,hz=h,history=key,first_n=f,hand=hand,station=site,
                            second_n=force,baseline_success=p["success"] if p else 0,
                            reached=int(bool(x)),n=len(runs),k=k,any=int(k>0),
                            input_patterns=len({r["input_sha256"] for r in runs if r["response_samples"]}),
                            pose_patterns=len({r["pose_sha256"] for r in runs if r["response_samples"]}),
                            physical_zero=int(bool(runs) and all(r["outcome"] in ("payload_dropped","robot_fell")
                                              for r in runs)),
                            confirmed=int(bool(x) and p["sustained_s"] is not None and p["sustained_s"]<=x["delay_s"]),
                            elapsed_before_s=x["delay_s"] if x else None,body_deg=x["body_deg"] if x else None,
                            shift_m=max(x["left_m"],x["right_m"]) if x else None,
                            **{cmd:values.get(cmd) for cmd in RESPONSES}))
    return rows


def contrast(base,loaded,prepared,clean):
    """Always score delivery, even if already failed. Strict losses additionally require both controls."""
    eligible=int(all(r["baseline_success"] and r["reached"] for r in (base,loaded)))
    loss=int(eligible and base["any"] and not loaded["any"])
    reverse=int(eligible and loaded["any"] and not base["any"])
    ready=int(bool(loaded["confirmed"] and eligible))
    row=dict(seed=base["seed"],hz=base["hz"],station=base["station"],second_n=base["second_n"],
             both_controls=eligible,confirmed=ready,loss=loss,reverse=reverse,
             all_commands=int(all(x["input_patterns"]==x["pose_patterns"]==4 for x in (base,loaded))),
             clean_control=base["baseline_success"],
             strict_loss=loss*loaded["physical_zero"],strict_reverse=reverse*base["physical_zero"],
             confirmed_loss=loss*ready,untouched=base["k"],after_first=loaded["k"],
             lost_k=base["k"]-loaded["k"],lost_any=base["any"]-loaded["any"],
             prior_shift_m=loaded["shift_m"],prior_tilt_deg=loaded["body_deg"],
             delay_s=loaded["elapsed_before_s"],first_control=loaded["baseline_success"],
             early_control=prepared["baseline_success"],sham_control=clean["baseline_success"])
    for cmd in RESPONSES:
        row["lost_"+cmd]=base[cmd]-loaded[cmd]
    for action in MOVES:
        early=prepared[action+"_hold"]
        late=loaded[action+"_tighten"]
        keep=loaded[action+"_hold"]
        ordinary=base[action+"_hold"]
        early_clean=clean[action+"_hold"]
        late_clean=base[action+"_tighten"]
        row.update({action+"_after_first":early,action+"_after_second":late,action+"_hold":keep,
                    action+"_control":ordinary,action+"_sham_early":early_clean,action+"_sham_late":late_clean,
                    action+"_timing":early-late,action+"_sham_timing":early_clean-late_clean,
                    action+"_interaction":early-late-early_clean+late_clean,
                    action+"_early_vs_hold":early-keep,action+"_late_vs_hold":late-keep})
    row.update(prepared_any=prepared["any"],rescue=int(loss and prepared["any"]),
               newly_lost=int(loaded["any"] and not prepared["any"]),
               extra_control_loss=int(loaded["baseline_success"] and not prepared["baseline_success"]))
    return row


def contrasts(scores,*,sensitivity=False,primary_only=False,blocks=None):
    planned=roster() if blocks is None else blocks
    ix={(r["seed"],r["hz"],r["station"],r["second_n"],r["first_n"],r["hand"]):r for r in scores}
    cells=[("late",100)] if (sensitivity or primary_only) else [(k,f) for k in SITES for f in LOADS]
    check(len(ix)==len(scores)==len(planned)*len(cells)*4,"score matrix")
    return [contrast(*(ix[s,h,site,force,f,hand] for f,hand in
                         ((0,"ordinary"),(100,"ordinary"),(100,"early"),(0,"early"))))
            for s,h in planned for site,force in cells]


def paired_reports(rows,field,bound=1,predicate=lambda r:True):
    return compare({(r["seed"],r["hz"]):r[field] for r in rows if predicate(r)},SEEDS,bound)


def event_counts(v):
    g=grouped(v,"seed")
    out={k:sum(r[k] for r in v) for k in ("both_controls","confirmed","all_commands","clean_control","first_control","early_control",
          "sham_control","rescue","newly_lost","extra_control_loss","prepared_any")}
    for name in ("loss","reverse","strict_loss","strict_reverse","confirmed_loss"):
        out[name]=sum(r[name] for r in v)
        out[name+"_either"]=sum(any(r[name] for r in pair) for pair in g.values())
        out[name+"_both"]=sum(len(pair)==2 and all(r[name] for r in pair) for pair in g.values())
    for action in MOVES:
        for kind in ("after_first","after_second","hold","control","sham_early","sham_late"):
            k=action+"_"+kind
            out[k]=sum(r[k] for r in v)
    out["terminal_example_ids"]=[f's{r["seed"]}-{r["hz"]}' for r in v if r["loss"]]
    out.update(delay_s=describe(r["delay_s"] for r in v),
               prior_shift_m=describe(r["prior_shift_m"] for r in v),
               prior_tilt_deg=describe(r["prior_tilt_deg"] for r in v),
               no_prior_k=describe(r["untouched"] for r in v),prior_k=describe(r["after_first"] for r in v))
    return out


def evaluation(v):
    check(len(v)==len(roster()),"unpaired evaluation")
    key={x:1 for x in ("lost_any",*("lost_"+k for k in RESPONSES))}
    key.update(lost_k=4)
    for movement in MOVES:
        for effect in ("timing","sham_timing","interaction","early_vs_hold","late_vs_hold"):
            key[movement+"_"+effect]=2 if effect=="interaction" else 1
    result={k:paired_reports(v,k,bound) for k,bound in key.items()}
    result.update(controls_only=paired_reports(v,"lost_k",4,lambda r:r["both_controls"]),
        confirmed_only=paired_reports(v,"lost_k",4,lambda r:r["confirmed"]),
        timing_controls_only=paired_reports(v,"continue_timing",1,lambda r:r["first_control"] and r["early_control"]),
        counts=event_counts(v),by_rate={str(h):event_counts([r for r in v if r["hz"]==h]) for h in RATES})
    result["by_rate_agreement"]={}
    for k in ("lost_k","continue_timing"):
        prod=[pair[0][k]*pair[1][k] for pair in grouped(v,"seed").values()]
        result["by_rate_agreement"][k]=dict(opposed=sum(z<0 for z in prod),
            same_direction=sum(z>0 for z in prod),any_tie=sum(z==0 for z in prod))
    return result


def results(starts,histories,stations,trials,*,sensitivity=False,primary_only=False):
    scores=score(starts,histories,stations,trials,sensitivity=sensitivity,primary_only=primary_only)
    pairs=contrasts(scores,sensitivity=sensitivity,primary_only=primary_only)
    out=dict(protocol_sha256=script_hash("protocol-15.md" if sensitivity else PLAN),
             n_starts=len(starts),n_histories=len(histories),
             n_stations=len(stations),n_trials=len(trials),pickup=dict(Counter(r["outcome"] for r in starts)),
             pre_tile=sum(z["tile_before"] for z in starts),histories=diagnostics(histories),
             trials=diagnostics(trials),short_pulses=sum(r["pulse_ticks"]<PUSH_TICKS for r in histories+trials),
             after_second=dict(Counter(r["outcome"] for r in trials)),support=sum(r["supported"] for r in stations),
             persisted_then_failed=sum(r["sustained_s"] is not None and not r["success"] for r in trials),
             controls={},milestones={},exposures={},position_effect={})
    for (f,hand),v in grouped(histories,"first_n","hand").items():
        out["controls"][str(f)+"-"+hand]=dict(outcomes=dict(Counter(r["outcome"] for r in v)),
                 elapsed_s=describe(r["elapsed_s"] for r in v if r["success"]),diagnostics=diagnostics(v))
    for (f,hand,site),v in grouped(stations,"first_n","hand","station").items():
        item={k:describe(r[k] for r in v) for k in ("delay_s","left_n","right_n","body_deg","crate_deg")}
        item.update(shift_m=describe(max(r["left_m"],r["right_m"]) for r in v))
        out["milestones"][f"{f}-{hand}-{site}"]=item
    for (site,force),v in grouped(pairs,"station","second_n").items():
        out["exposures"][f"{site}-{force}"]=evaluation(v)
    ix={(r["seed"],r["hz"],r["station"],r["second_n"]):r for r in pairs}
    for f in (() if (sensitivity or primary_only) else LOADS):
        out["position_effect"][str(f)]={k:compare(
          {(s,h):ix[s,h,"late",f][k]-ix[s,h,"early",f][k] for s,h in roster()},SEEDS,bound)
          for k,bound in (("lost_k",8),("continue_timing",2),("lost_any",2))}
    costs={}
    no_second={r["id"]:r for r in histories}
    for first in INITIAL:
        eligible=[]
        gains={}
        for s,h in roster():
            a,b=(no_second.get(history_name(s,h,first,hand)) for hand in HANDS)
            gains[s,h]=(b["success"]-a["success"]) if a and b else 0
            if a and b and a["success"] and b["success"]:
                eligible.append(b["elapsed_s"]-a["elapsed_s"])
        costs[str(first)]=dict(completion=compare(gains,SEEDS,1),time_s=describe(eligible))
    out["control_costs"]=costs
    return out,scores,pairs


def build(scope="full"):
    from repeat_evidence import assemble
    which={"sensitivity":scope=="handles","primary_only":scope=="primary"}
    prefix={"handles":"grip-repeat","primary":"repeat-primary","full":"repeat"}[scope]
    inputs=assemble(**which)
    out,scores,pairs=results(*inputs,**which)
    for label,rows in zip(FILES,inputs,strict=True):
        file=DATA/f"{prefix}-{label}.csv"
        export_csv(file,rows)
        check(load(file)==rows,("round trip",label))
    export_csv(DATA/f"{prefix}-scores.csv",scores)
    export_csv(DATA/f"{prefix}-contrasts.csv",pairs)
    export(DATA/f"{prefix}-summary.json",out)
    v=out["exposures"]["late-100"]
    print(v["lost_k"]["overall"],v["continue_timing"]["overall"],v["counts"])


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("scope",choices=("full","primary","handles"),default="full",nargs="?")
    build(**vars(cli.parse_args()))
