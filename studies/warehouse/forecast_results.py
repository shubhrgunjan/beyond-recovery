"""Compare locked forecasts against realized states only after the test is complete."""
from __future__ import annotations

from collections import Counter
from statistics import mean

from analysis import describe,grouped,paired
from evidence import DATA,RAW,check,export,export_csv,read,sha
from forecast import LOCK,portable
from preparation import RATES,TEST,PULSES,trigger
import reserve_results


def evaluate(model,meta,states,choices,setups,scores):
    selected=meta["selection"]
    options={(r["seed"],r["hz"]):r for r in choices}
    inputs={(r["seed"],r["hz"],r["line"],r["threshold"]):r for r in states}
    g={(r["seed"],r["hz"],r["line"]):r for r in setups}
    actual={(r["seed"],r["hz"],r["line"],r["impulse"]):r for r in scores}
    check(len(options)==48 and len(inputs)==576 and len(g)==96 and len(actual)==len(scores),"unmatched choices")
    vals=[]
    for s in TEST:
        for h in RATES:
            f=options[s,h]
            line=f["choice"]
            y=trigger(s)
            ordinary=inputs[s,h,"ordinary",y]
            alt=inputs[s,h,selected,y]
            check(f["alternative"]==selected and line in ("ordinary",selected),"invalid decision")
            for r in (ordinary,alt):
                gate=g[s,h,r["line"]]
                check(r["parent_sha256"]==gate["parent_sha256"],"wrong parent")
                if gate["qualified"]:
                    check(r["available"] and gate["physics"]==r["physics"]
                          and gate["clock_s"]==r["clock_s"] and gate["y_m"]==r["progress"],
                          (s,h,r["line"],"forecast did not match"))
            for pulse in PULSES:
                a=actual[s,h,"ordinary",pulse]
                b=actual[s,h,selected,pulse]
                c=actual[s,h,line,pulse]
                check(c["k"]==a["k"] or c["k"]==b["k"],"non-executable choice")
                row=dict(seed=s,hz=h,impulse=pulse,choice=line,selected=int(line==selected),
                         ordinary=a["k"],alternative=b["k"],chosen=c["k"],oracle=max(a["k"],b["k"]),
                         jointly_qualified=int(a["qualified"] and b["qualified"]),
                         any_ordinary=a["any"],any_selected=b["any"],any_chosen=c["any"],
                         stop_ordinary=a["stop"],stop_alternative=b["stop"],stop_chosen=c["stop"],
                         continue_ordinary=a["continue"],continue_alternative=b["continue"],
                         continue_chosen=c["continue"],forecast_difference=f["forecast_difference"],
                         realized_difference=b["k"]-a["k"])
                if pulse==36:
                    row.update(actual_y=y,estimated_ordinary_k=ordinary["predicted_k"],
                        estimated_alternative_k=alt["predicted_k"],
                        ordinary_features_outside=ordinary["outside_features"],
                        alternative_features_outside=alt["outside_features"],
                        mean_error=abs(a["k"]-model["mean_k"]),
                        state_error=abs(a["k"]-ordinary["predicted_k"]),
                        mean_error_alternative=abs(b["k"]-model["mean_k"]),
                        state_error_alternative=abs(b["k"]-alt["predicted_k"]),
                        fixed_ordinary=a[model["fixed"]],fixed_alternative=b[model["fixed"]],
                        fixed_chosen=c[model["fixed"]],
                        response_ordinary=ordinary["response"],response_alternative=alt["response"],
                        response_chosen=inputs[s,h,line,y]["response"])
                    for target,cell in (("ordinary",a),("alternative",b),("chosen",c)):
                        action=row["response_"+target]
                        row["adapted_"+target]=cell[action] if action else 0
                vals.append(row)
    return vals


def summary(v,hz):
    expected=RATES if hz is None else (hz,)
    groups=grouped(v,"seed")
    eligible=[]
    for (s,),g in sorted(groups.items()):
        check(len(g)==len({r["hz"] for r in g}),"duplicate forecast score")
        if {r["hz"] for r in g}==set(expected):
            eligible.append(g)
    def estimate(x,y,limit):
        return paired([mean(r[x]-r[y] for r in pair) for pair in eligible],
                      planned=len(TEST),bound=limit)
    result=dict(n=len(v),starts=len(eligible),n_selected=sum(r["selected"] for r in v),
        n_qualified=sum(r["jointly_qualified"] for r in v),choices=dict(Counter(r["choice"] for r in v)),
        route_agrees_across_rates=sum(len({r["choice"] for r in p})==1 for p in eligible),
        actual_ties=sum(r["ordinary"]==r["alternative"] for r in v),
        chose_better=sum(r["chosen"]>min(r["ordinary"],r["alternative"]) for r in v),
        chose_worse=sum(r["chosen"]<r["oracle"] for r in v),
        k={k:describe(r[k] for r in v) for k in ("ordinary","alternative","chosen","oracle")},
        delta_to_ordinary=estimate("chosen","ordinary",5),
        delta_to_alternative=estimate("chosen","alternative",5),
        hindsight_gap=estimate("oracle","chosen",5),
        fixed_stop_to_ordinary=estimate("stop_chosen","stop_ordinary",1),
        fixed_stop_to_alternative=estimate("stop_chosen","stop_alternative",1),
        continue_to_ordinary=estimate("continue_chosen","continue_ordinary",1),
        continue_to_alternative=estimate("continue_chosen","continue_alternative",1))
    for prefix in ("stop","continue"):
        result[prefix]={k:sum(r[prefix+"_"+k] for r in v) for k in ("ordinary","alternative","chosen")}
    if v and v[0]["impulse"]==36:
        result.update(ordinary_error_reduction=estimate("mean_error","state_error",5),
                      alternative_error_reduction=estimate("mean_error_alternative","state_error_alternative",5),
                      errors={k:describe(r[k] for r in v) for k in ("state_error","mean_error",
                                 "state_error_alternative","mean_error_alternative")},
                      alternative_outside=sum((r["alternative_features_outside"] or 0)>0 for r in v),
                      ordinary_outside=sum((r["ordinary_features_outside"] or 0)>0 for r in v),
                      responses={k:dict(Counter(r["response_"+k] for r in v if r["response_"+k] is not None))
                                  for k in ("ordinary","alternative","chosen")})
        for prefix in ("fixed","adapted"):
            result[prefix]={k:sum(r[prefix+"_"+k] for r in v) for k in ("ordinary","alternative","chosen")}
        result["response_tests"]={k:estimate("adapted_"+k,"fixed_"+k,1)
                                  for k in ("ordinary","alternative","chosen")}
        result["joint_comparisons"]={k:estimate("adapted_chosen",k,1) for k in
            ("stop_ordinary","stop_alternative","fixed_ordinary","fixed_alternative",
             "adapted_ordinary","adapted_alternative","continue_ordinary")}
    return result


def scorecard(v,model,meta):
    result=dict(approach=meta["selection"],fixed_action=model["fixed"],mean_k=model["mean_k"],
                protocol=meta["design"],tests={})
    for pulse in PULSES:
        obs=[r for r in v if r["impulse"]==pulse]
        check(len(obs)==48,"expected 48 approach pairs")
        result["tests"][str(pulse)]=dict(balanced=summary(obs,None),
              **{str(h):summary([r for r in obs if r["hz"]==h],h) for h in RATES})
    return result


def verify_provenance(meta,states,base=RAW,target=DATA):
    lock=base/"forecast"/LOCK
    receipt=read(base/"forecast"/"receipt.json")
    check(sha(lock)==sha(target/LOCK)==receipt["lock_sha256"] and
          receipt["test_absent"] and receipt["time"]>=meta["last_forecast"],"forecast order")
    candidates=[r for r in states if r["threshold"]==trigger(r["seed"])]
    for r in candidates:
        uid=f's{r["seed"]}-{r["hz"]}-low'
        parent=read(base/"reserve"/"parents"/uid/"manifest.json")
        if parent["outcome"]=="completed":
            gate=read(base/"reserve"/"choices"/uid/r["line"]/"gate.json")
            check(gate["start"]>=receipt["time"],(uid,"test preceded forecast receipt"))
            if gate["outcome"]=="completed":
                check(r["checkpoint"]==gate["checkpoints"]["near"]["digest"],
                      (uid,r["line"],"different state on arrival"))
    return receipt


def build(verify_files=True):
    model,meta,states,options=portable()
    if verify_files:
        receipt=verify_provenance(meta,states)
        export(DATA/"forecast-receipt.json",receipt)
    setups=reserve_results.load(DATA/"test-setups.csv")
    actions=reserve_results.load(DATA/"test-actions.csv")
    scores=reserve_results.score(setups,actions,meta["selection"])
    output=evaluate(model,meta,states,options,setups,scores)
    result=scorecard(output,model,meta)
    result["lock_sha256"]=sha(DATA/LOCK)
    result["receipt_sha256"]=sha(DATA/"forecast-receipt.json")
    if verify_files:
        for p in PULSES:
            export_csv(DATA/f"forecast-evaluation-{p}.csv",[r for r in output if r["impulse"]==p])
        export(DATA/"forecast-summary.json",result)
    return result,output


if __name__=="__main__":
    result,_=build()
    s=result["tests"]["36"]["balanced"]
    print({k:s[k] for k in ("ordinary_error_reduction","delta_to_ordinary","delta_to_alternative")})
