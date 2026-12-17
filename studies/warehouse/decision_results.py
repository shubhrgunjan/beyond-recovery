"""Compare complete matched two-jolt experiments with the stated project decision."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from statistics import mean

from analysis import grouped, paired
from evidence import DATA, check, export, export_csv, read, script_hash, sha
from load_checks import compare, load
from repeat_design import RATES, SEEDS, roster
import repeat_results as rr

MIN_OPTIONS=.5
MIN_GAIN=.10
MIN_COMMON=18
MODELS=("repeat-primary","grip-repeat")


def switches(rows,key):
    change=Counter(int(r[key]>0)-int(r[key]<0) for r in rows)
    return dict(positive=change[1],negative=change[-1],same=change[0])


def transition_matrix(rows):
    matrix=[[0]*5 for _ in range(5)]
    for r in rows:
        matrix[r["untouched"]][r["after_first"]]+=1
    return matrix


def totals(rows):
    safe=[r for r in rows if r["both_controls"]]
    picked=[v for v in rows if v["first_control"] and v["early_control"]]
    by=grouped(safe,"seed")
    return dict(n=len(rows),eligible=len(safe),fully_distinct=sum(r["all_commands"] for r in safe),
                verified_progress=sum(r["confirmed"] for r in safe),before=sum(r["untouched"] for r in safe),
                after=sum(r["after_first"] for r in safe),possible=4*len(safe),table=transition_matrix(safe),
                option_changes=switches(safe,"lost_k"),last_option=switches(safe,"lost_any"),
                losses_both_rates=sum(len(v)==2 and all(r["loss"] for r in v) for v in by.values()),
                gains_both_rates=sum(len(v)==2 and all(r["reverse"] for r in v) for v in by.values()),
                **{key:sum(r[key] for r in rows) for key in ("strict_loss","strict_reverse","clean_control",
                   "first_control","early_control","sham_control","continue_after_first","continue_after_second",
                   "continue_hold","continue_control","continue_sham_early","continue_sham_late",
                   "rescue","newly_lost","extra_control_loss")},
                by_response={k:switches(safe,"lost_"+k) for k in rr.RESPONSES},
                timing_changes=switches(rows,"continue_timing"),timing_qualifying=switches(picked,"continue_timing"),
                without_first=switches(rows,"continue_sham_timing"))


def strong(est,minimum):
    z=est["overall"]
    return bool(z["n"] and z["mean"]>=minimum and z["ci95"][0]>0 and
                all(est[str(h)]["n"] and est[str(h)]["mean"]>0 for h in RATES))


def classify(summaries,common):
    """Translate the stated milestones literally, keeping the problem separate from the fix."""
    check(len(summaries)==2,"two contact models required")
    if common<MIN_COMMON:
        return "insufficient_coverage","hold"
    supported=[strong(v["loss"],MIN_OPTIONS) for v in summaries]
    if not any(supported):
        small=all(v["loss"]["overall"]["ci95"][1]<MIN_OPTIONS for v in summaries)
        return ("below_project_threshold" if small else "uncertain"),"hold"
    if not all(supported):
        return "sensitive_to_contact_model","hold"
    if any(v["unconditional"]["overall"]["mean"]<0 for v in summaries):
        return "reversal_with_all_starts","hold"
    if any(v["counts"]["fully_distinct"]!=v["counts"]["eligible"] for v in summaries):
        return "check_response_overlap","hold"
    if not all(strong(v["timing"],MIN_GAIN) for v in summaries):
        return "supported","no_case_for_early_grip"
    if any(v["counts"]["extra_control_loss"] for v in summaries):
        return "supported","weigh_normal_trips"
    if any(v["interaction"]["overall"]["mean"]<=0 or
           v["sham"]["overall"]["mean"]>=MIN_GAIN for v in summaries):
        return "supported","compare_constant_grip_first"
    return "supported","prototype"


def evaluate(rows,seeds):
    """Each contributing start must supply both rates for an overall estimate."""
    check(len(rows)==len(seeds)*2 and {(r["seed"],r["hz"]) for r in rows}==
          {(s,h) for s in seeds for h in RATES},"decision coverage")
    def estimate(key,limit=1,where=lambda r:True):
        return compare({(r["seed"],r["hz"]):r[key] for r in rows if where(r)},seeds,limit)
    both=lambda r:bool(r["both_controls"])
    result=dict(counts=totals(rows),by_rate={str(h):totals([r for r in rows if r["hz"]==h]) for h in RATES},
                loss=estimate("lost_k",4,both),unconditional=estimate("lost_k",4),
                last_option=estimate("lost_any",1,both),timing=estimate("continue_timing"),
                sham=estimate("continue_sham_timing"),interaction=estimate("continue_interaction",2),
                timing_when_eligible=estimate("continue_timing",1,both),
                by_response={k:estimate("lost_"+k,1,both) for k in rr.RESPONSES})
    all_eligible=[v for v in grouped(rows,"seed").values() if all(both(r) for r in v)]
    samples=[mean(r["lost_k"] for r in pair) for pair in all_eligible]
    # The ordinary percentile bootstrap has zero spread for constant samples. Report an
    # additional binomial sensitivity bound if not a single loss is seen, under iid starts.
    unseen=len(samples) and all(r["lost_k"]<=0 for pair in all_eligible for r in pair)
    result["zero_losses_upper95_if_iid"]=1-.05**(1/len(samples)) if unseen else None
    result["leave_one_start_out"]=[mean(samples[:i]+samples[i+1:]) for i in range(len(samples))] if len(samples)>1 else []
    return result


def match(starts,changed):
    a={r["id"]:r for r in starts}
    b={r["id"]:r for r in changed}
    check(len(a)==len(starts)==len(changed)==len(b) and a.keys()==b.keys(),"unpaired contact model")
    for name,x in a.items():
        y=b[name]
        check(all(x[k]==y[k] for k in ("seed","hz","outcome","qualified","physics","clock_s","threshold",
               "tile_before","x_m","y_m","parent_sha256","trace_sha256")) and
              x["gate_sha256"]==y["source_sha256"] and (not x["qualified"] or
              (x["model"]!=y["model"] and x["exposure"]!=y["exposure"] and y["reference"] is None)),
              (name,"sensitivity origin"))


def analysis(original,changed,seeds=SEEDS):
    check(len(seeds)>0 and set(seeds)<=set(SEEDS) and len(set(seeds))==len(seeds),"start labels")
    q=[evaluate(rows,seeds) for rows in (original,changed)]
    first,second=[{(r["seed"],r["hz"]):r for r in rows} for rows in (original,changed)]
    common=[s for s in seeds if all(bank[s,h]["both_controls"] for h in RATES for bank in (first,second))]
    controls=[r for r in first if first[r]["both_controls"] and second[r]["both_controls"]]
    joint=[]
    for seed in seeds:
        item=dict(seed=seed,all_controls=int(seed in common))
        for prefix,bank in (("original",first),("firmer",second)):
            for hz in RATES:
                r=bank[seed,hz]
                for key in ("both_controls","untouched","after_first","lost_k","loss","reverse",
                            "continue_after_first","continue_after_second","continue_timing"):
                    item[f"{prefix}_{hz}_{key}"]=r[key]
            for key in ("lost_k","continue_timing"):
                good=key!="lost_k" or all(bank[seed,h]["both_controls"] for h in RATES)
                item[f"{prefix}_{key}"]=mean(bank[seed,h][key] for h in RATES) if good else None
        joint.append(item)
    status=classify(q,len(common)) if list(seeds)==list(SEEDS) else ("interim","hold")
    out=dict(decision_sha256=script_hash("decision.md"),planned=len(SEEDS),observed=len(seeds),
             common_starts=common,common_rate_pairs=len(controls),problem=status[0],action=status[1],
             original=q[0],firmer=q[1],at_both_settings={},paired_sensitivity={})
    for field in ("loss","reverse","strict_loss","strict_reverse"):
        out["at_both_settings"][field]=dict(
              rate_pairs=sum(first[i][field] and second[i][field] for i in controls),
              starts_at_both_rates=[s for s in common if all(b[s,h][field] for h in RATES for b in (first,second))])
    for key,limit in (("lost_k",4),("continue_timing",1)):
        sample=common if key=="lost_k" else seeds
        out["paired_sensitivity"][key]=dict(
            difference=compare({(s,h):second[s,h][key]-first[s,h][key] for s in sample for h in RATES},seeds,limit*2),
            original=paired([mean(first[s,h][key] for h in RATES) for s in sample],planned=len(seeds),bound=limit),
            firmer=paired([mean(second[s,h][key] for h in RATES) for s in sample],planned=len(seeds),bound=limit))
    return out,joint


def interim(n):
    """Run with complete consecutive seeds only. Do not write provisional results into the release."""
    from repeat_evidence import assemble
    check(0<n<len(SEEDS),"use the full release commands for the final analysis")
    seeds=SEEDS[:n]
    blocks=[(s,h) for s,h in roster() if s in seeds]
    rows=[]
    orig=[]
    for sensitivity in (False,True):
        inputs=assemble(sensitivity=sensitivity,primary_only=True,starts_and_rates=blocks)
        if sensitivity:
            match(orig,inputs[0])
        else:
            orig=inputs[0]
        opts=dict(primary_only=True,sensitivity=sensitivity,blocks=blocks)
        scores=rr.score(*inputs,**opts)
        rows.append(rr.contrasts(scores,**opts))
    return analysis(*rows,seeds=seeds)


def portable(scope):
    from verify_release import match_rows,as_json
    prefix={"primary":MODELS[0],"handles":MODELS[1],"full":"repeat"}[scope]
    inputs=[load(DATA/f"{prefix}-{label}.csv") for label in rr.FILES]
    opts=dict(sensitivity=scope=="handles",primary_only=scope=="primary")
    report,scores,pairs=rr.results(*inputs,**opts)
    check(read(DATA/f"{prefix}-summary.json")==as_json(report),(prefix,"outcome summary"))
    match_rows(DATA/f"{prefix}-scores.csv",scores)
    match_rows(DATA/f"{prefix}-contrasts.csv",pairs)
    if scope=="full":
        for label,rows in zip((*rr.FILES,"scores","contrasts"),(*inputs,scores,pairs),strict=True):
            subset=[r for r in rows if (label in ("starts","histories","stations") or
                    (r["station"]=="late" and r.get("second_n",r.get("load_n"))==100))]
            match_rows(DATA/f"repeat-primary-{label}.csv",subset)
    return inputs[0],pairs


def build(write):
    a,x=portable("primary")
    b,y=portable("handles")
    match(a,b)
    report,rows=analysis(x,y)
    report["input_files"]={f.name:sha(f) for name in MODELS for f in DATA.glob(name+"-*.csv")}
    path=DATA/"decision-summary.json"
    table=DATA/"decision-starts.csv"
    if write:
        export(path,report)
        export_csv(table,rows)
    from verify_release import match_rows,as_json
    check(read(path)==as_json(report),"decision summary")
    match_rows(table,rows)
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--interim",type=int)
    a=p.parse_args()
    out=interim(a.interim)[0] if a.interim is not None else build(True)
    print(out["problem"],out["action"],len(out["common_starts"]))
    for model in ("original","firmer"):
        r=out[model]
        print(model,json.dumps(dict(loss=r["loss"]["overall"],timing=r["timing"]["overall"],counts=r["counts"])))
