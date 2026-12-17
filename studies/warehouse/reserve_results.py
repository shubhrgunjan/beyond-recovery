"""Reproduce the prospective approach selection and paired evaluation (protocol 06)."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
from statistics import mean

from analysis import describe, grouped, paired
from controls import ACTIONS
from diagnostics import check, read, sha
from evidence import DATA, OUTCOMES, RAW, export, export_csv, script_hash
from preparation import CANDIDATES, DEV, LINES, PULSES, RATES, TEST, select, trigger
from reserve_evidence import PROTOCOL, assemble

BASE = RAW/"reserve"
STRING_COLUMNS = {"id","line","action","parent_outcome","outcome","approach","physics",
                  "model","terminal","pre_response"}
INTEGER_COLUMNS = {"seed","hz","impulse","success"}
METRICS = ("k","continue","stop","any")


def load(path):
    def decode(k,v):
        if not v:
            return None
        if k in STRING_COLUMNS or k.endswith("_sha256"):
            return v
        if v in ("True","False"):
            return v=="True"
        return int(v) if k in INTEGER_COLUMNS else float(v)
    with path.open(newline="",encoding="utf-8") as f:
        return [{k:decode(k,v) for k,v in row.items()} for row in csv.DictReader(f)]


def score(setups,observations,selected=None):
    """K is effective K. No fabricated action rows for a rejected unpushed trial."""
    seeds = TEST if selected else DEV
    lines = ("ordinary",selected) if selected else LINES
    settings = {(r["seed"],r["hz"],r["line"]):r for r in setups}
    expected = {(s,h,l) for s in seeds for h in RATES for l in lines}
    check(set(settings)==expected and len(settings)==len(setups), "missing or duplicate approach")
    by_action = grouped(observations,"seed","hz","line","impulse")
    result = []
    for seed in seeds:
        for hz in RATES:
            ref = settings[seed,hz,"ordinary"]
            for impulse in (PULSES if selected else (36,)):
                kinds = (*lines,"reactive") if selected=="grip" and impulse==36 else lines
                for line in kinds:
                    source = "ordinary" if line=="reactive" else line
                    g = settings[seed,hz,source]
                    key = seed,hz,line,impulse
                    check(g["target_y"]==trigger(seed) and g["parent_sha256"]==ref["parent_sha256"]
                          and g["approach"]==ref["approach"] and g["model"]==ref["model"],
                          (key,"different approach"))
                    ok = g["qualified"]
                    check(ok==(g["outcome"]=="completed")==g["exact_replay"],(key,"eligibility"))
                    rows = by_action.pop(key,[])
                    values = {r["action"]:r["success"] for r in rows}
                    status = Counter(r["outcome"] for r in rows)
                    if ok:
                        check(set(values)==set(ACTIONS) and len(rows)==len(ACTIONS), (key,"actions"))
                        check(len({r["pre_response"] for r in rows})==1 and
                              all(r["physics"]==g["physics"] and r["gate_sha256"]==g["gate_sha256"]
                                  and r["outcome"] in OUTCOMES and
                                  r["success"]==int(r["outcome"]=="completed") for r in rows),
                              (key,"different states or wrong label"))
                        if line=="reactive":
                            ordinary = next(r for r in reversed(result)
                                            if r["line"]=="ordinary" and r["impulse"]==impulse)
                            check(ordinary["pre_response"]==rows[0]["pre_response"],
                                  (key,"reactive command before response"))
                    else:
                        check(not rows,(key,"ineligible"))
                    k = sum(values.values())
                    result.append(dict(seed=seed,hz=hz,line=line,impulse=impulse,qualified=ok,
                        time_s=g["time_s"],clock_s=g["clock_s"],x_m=g["x_m"],y_m=g["y_m"],
                        vx=g["vx"],vy=g["vy"],pre_response=rows[0]["pre_response"] if ok else None,
                        n=len(rows),k=k,any=int(k>0),
                        physical_zero=bool(ok and status["robot_fell"]+status["payload_dropped"]==5),
                        **{a:values.get(a,0) for a in ACTIONS},
                        **{name:status[name] for name in OUTCOMES}))
    check(not by_action,"out-of-plan action groups")
    return result


def common(rows):
    """One entry per start at both integration rates, or just one specified rate."""
    size = len({r["hz"] for r in rows})
    out = []
    for (seed,),v in sorted(grouped(rows,"seed").items()):
        if len(v)!=size:
            continue
        check(len({r["hz"] for r in v})==size,(seed,"duplicate rate"))
        d = dict(seed=seed)
        for metric in METRICS:
            d[metric] = mean(r[metric] for r in v)
        d["any_both"] = int(all(r["any"] for r in v))
        d["any_either"] = int(any(r["any"] for r in v))
        d["common_command"] = int(any(all(r[a] for r in v) for a in ACTIONS))
        d["physical_zero_both"] = int(all(r["physical_zero"] for r in v))
        d["physical_zero_either"] = int(any(r["physical_zero"] for r in v))
        out.append(d)
    return out


def profile(rows):
    v = common(rows)
    return dict(seeds=len(v),states=len(rows),qualified=sum(r["qualified"] for r in rows),
        n_actions=sum(r["n"] for r in rows),k=describe(r["k"] for r in v),
        outcomes={k:sum(r[k] for r in rows) for k in OUTCOMES},
        k_histogram=[sum(r["k"]==k for r in rows) for k in range(6)],
        commands={a:sum(r[a] for r in rows) for a in ACTIONS},
        any=sum(r["any"] for r in rows),physical_zero=sum(r["physical_zero"] for r in rows),
        across_rates={k:sum(r[k] for r in v) for k in ("any_both","any_either","common_command",
                                                          "physical_zero_both","physical_zero_either")})


def compare(rows,alternative,baseline,impulse):
    pairs = []
    for (seed,hz),group in sorted(grouped(rows,"seed","hz").items()):
        ix = {r["line"]:r for r in group if r["impulse"]==impulse}
        if alternative not in ix or baseline not in ix:
            continue
        a,b = ix[alternative],ix[baseline]
        ok = a["qualified"] and b["qualified"]
        d = dict(seed=seed,hz=hz,impulse=impulse,alternative=alternative,baseline=baseline,
                 jointly_qualified=ok,alternative_k=a["k"],baseline_k=b["k"],
                 strict_gain=int(b["physical_zero"] and a["any"]),
                 strict_loss=int(a["physical_zero"] and b["any"]))
        for k in METRICS:
            d[k] = a[k]-b[k]
        for k in ("x_m","y_m","clock_s","time_s","vx","vy"):
            d[k] = a[k]-b[k] if ok else None
        pairs.append(d)
    return pairs


def differences(pairs,planned,expected_rates):
    whole = []
    for (seed,),v in sorted(grouped(pairs,"seed").items()):
        check(len({r["hz"] for r in v})==len(v)<=expected_rates,(seed,"bad rate"))
        if len(v)!=expected_rates:
            continue
        row = dict(seed=seed,jointly_qualified=all(r["jointly_qualified"] for r in v),
                   rate_reversal=int(min(r["k"] for r in v)<0<max(r["k"] for r in v)))
        for k in METRICS:
            row[k] = mean(r[k] for r in v)
        for k in ("strict_gain","strict_loss"):
            row[k+"_both"] = int(all(r[k] for r in v))
            row[k+"_either"] = int(any(r[k] for r in v))
        whole.append(row)
    out = {k:paired([r[k] for r in whole],planned=planned,bound=5 if k=="k" else 1) for k in METRICS}
    out.update(qualified_only=paired([r["k"] for r in whole if r["jointly_qualified"]]),
               qualified_rate_pairs=sum(r["jointly_qualified"] for r in pairs),
               conditional_pair_k=describe(r["k"] for r in pairs if r["jointly_qualified"]),
               absolute_y_mismatch_m=describe(abs(r["y_m"]) for r in pairs if r["jointly_qualified"]),
               movement={k:describe(r[k] for r in pairs) for k in ("x_m","y_m","clock_s","time_s","vx","vy")})
    for k in ("rate_reversal","strict_gain_both","strict_gain_either","strict_loss_both","strict_loss_either"):
        out[k] = sum(r[k] for r in whole)
    return out


def summarize(setups,rows,selected=None):
    out = dict(selection=selected, starts=len(TEST if selected else DEV),
               attempted_setups=len(setups),exact=sum(r["exact_replay"] for r in setups),
               gate_outcomes=dict(Counter(r["outcome"] for r in setups)),
               parent_outcomes=dict(Counter(r["parent_outcome"] for r in setups if r["line"]=="ordinary")),
               profiles={},contrasts={})
    for (line,impulse),v in grouped(rows,"line","impulse").items():
        out["profiles"][f"{line}_{impulse}"] = dict(pooled=profile(v),**{
            str(h):profile([r for r in v if r["hz"]==h]) for h in RATES})
    comparisons = [(a,"ordinary",36) for a in CANDIDATES] if not selected else [
                   (selected,"ordinary",pulse) for pulse in PULSES]
    if selected=="grip":
        comparisons += [("reactive","ordinary",36),("grip","reactive",36)]
    pair_rows = []
    for a,b,pulse in comparisons:
        matches = compare(rows,a,b,pulse)
        pair_rows.extend(matches)
        out["contrasts"][f"{a}_minus_{b}_{pulse}"] = dict(
            balanced=differences(matches,out["starts"],2),**{
            str(h):differences([r for r in matches if r["hz"]==h],out["starts"],1) for h in RATES})
    return pair_rows,out


def lock_choice(base,target,rows):
    """Only a verified, complete development matrix can be locked for the first time."""
    obj = dict(**select(rows),protocol_sha256=script_hash(PROTOCOL),source_sha256=script_hash("preparation.py"),
               plan_sha256=sha(base/"development-plan.json"),
               evidence={f:sha(target/f) for f in ("development-actions.csv","development-setups.csv",
                                                   "development-scores.csv")})
    raw = (json.dumps(obj,sort_keys=True,allow_nan=False,indent=2)+"\n").encode()
    for file in (base/"choice.json",target/"choice.json"):
        if file.exists():
            check(file.read_bytes()==raw,(file,"selection changed"))
        else:
            with file.open("xb") as fp:
                fp.write(raw)
    return obj


def build(mode, *, base=BASE, target=DATA, verify_files=False, lock=False):
    check(not lock or (mode=="development" and verify_files),"lock requires verified development runs")
    test = mode=="test"
    selected = None
    if test:
        check(sha(base/"choice.json")==sha(target/"choice.json"),"wrong test choice")
        choice = read(target/"choice.json")
        check(all(sha(target/k)==v for k,v in choice["evidence"].items()),"changed selection evidence")
        recomputed = select(score(load(target/"development-setups.csv"),load(target/"development-actions.csv")))
        check(all(choice[k]==v for k,v in recomputed.items()),"bad development selection")
        selected = choice["selection"]
        check(selected in CANDIDATES,"no eligible approach")
    setups,obs = assemble(base,mode,verify_files=verify_files)
    rows = score(setups,obs,selected)
    pairs,summary = summarize(setups,rows,selected)
    exported = {}
    for part,records in (("actions",obs),("setups",setups),("scores",rows),("contrasts",pairs)):
        file = target/f"{mode}-{part}.csv"
        export_csv(file,records)
        exported[file.name] = sha(file)
        if part in ("actions","setups"):
            check(load(file)==records,(part,"round trip changed data"))
    summary.update(evidence=exported,protocol_sha256=script_hash(PROTOCOL),
                   plan_sha256=sha(base/(mode+"-plan.json")))
    if not test:
        summary["selection_rule"] = select(rows)
        if lock:
            lock_choice(base,target,rows)
    else:
        summary["selection_sha256"] = sha(base/"choice.json")
    export(target/(mode+"-summary.json"),summary)
    return summary


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode",choices=("development","test"))
    ap.add_argument("--verify-files",action="store_true")
    ap.add_argument("--lock",action="store_true")
    a=ap.parse_args()
    out = build(**vars(a))
    print(out["gate_outcomes"],out.get("selection_rule",out["selection"]))
    for label,data in out["contrasts"].items():
        print(label, data["balanced"]["k"])
