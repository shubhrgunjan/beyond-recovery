"""Fit the locked predictor and rank unpushed approaches. Does not load any holdout outcomes."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import tempfile
import numpy as np

from analysis import banks,grouped,load_csv
from controls import ACTIONS
from evidence import DATA,RAW,check,export,export_csv,ident,read,script_hash,sha,verify_stamp
from forecast_model import FEATURES,PROTOCOL,choose,fit,score
from integrity import native
from preparation import CANDIDATES,DEV,RATES,TEST,trigger

GRID=tuple(trigger(s) for s in DEV)
FILES=("forecast.py","forecast_model.py","forecast_trials.py","preparation.py",
       "prepare_trials.py","gates.py","verify_parents.py","controls.py","run_parent.py")
MODEL="forecast-model.json"
TRAINING="forecast-training.csv"
STATES="forecast-states.csv"
CHOICES="forecast-choices.csv"
LOCK="forecast-lock.json"


def training(base=RAW,target=DATA):
    outcomes=banks(load_csv(target/"replication.csv"))
    lookup={(r["seed"],r["hz"]):r for r in outcomes if r["mark"]=="near" and r["material"]=="low"}
    rows=[]
    for key in sorted(lookup):
        seed,hz=key
        r=lookup[key]
        uid=ident(seed,hz,"low")
        f=base/"forecast"/"training"/(uid+".json")
        features=read(f)
        verify_stamp(features,PROTOCOL,uid)
        gate=base/"timing"/uid/"gate.json"
        g=read(gate)
        cp=g["checkpoints"]["near"]
        native(gate.parent/"near",cp)
        check(features["id"]==uid and (features["seed"],features["hz"])==key
              and features["mark"]=="near" and features["material"]=="low" and
              features["gate_sha256"]==sha(gate) and features["model"]==g["model"] and
              features["physics"]==r["physics"]==cp["physical_digest"]
              and features["checkpoint"]==cp["digest"],(uid,"training mismatch"))
        x=features["features"]
        check(x["lateral_position"]==r["x_m"]+1.3 and x["lateral_speed"]==r["vx"]
              and x["forward_speed"]==r["vy"],"feature identity")
        rows.append({**{k:r[k] for k in ("seed","hz","material","mark","physics","k",*ACTIONS)},
                     **{k:x[k] for k in FEATURES},"features_sha256":sha(f)})
    return rows


def unseen_inputs(base,selected):
    """Read nominal predictions only. No file in choices/ or forks/ is an input."""
    roots=base/"forecast"/"test"
    lock=sha(base/"reserve"/"choice.json")
    for s in TEST:
        for h in RATES:
            uid=ident(s,h,"low")
            source=roots/(uid+".json")
            g=read(source)
            verify_stamp(g,PROTOCOL,uid)
            folder=base/"reserve"/"parents"/uid
            pf=folder/"manifest.json"
            p=read(pf)
            verify_stamp(p,"protocol-06.md",uid)
            check(g["id"]==p["id"]==uid and g["seed"]==p["seed"]==s and g["hz"]==p["hz"]==h
                  and g["model"]==p["model"] and g["parent_sha256"]==sha(pf)
                  and g["selection_sha256"]==lock,(uid,"forecast lineage"))
            qualified=p["outcome"]=="completed"
            if qualified:
                check([r["line"] for r in g["options"]]==["ordinary",selected],(uid,"approaches"))
                native(folder/"approach",p["checkpoints"]["approach"])
            else:
                check(g["options"]==[],"unexpected forecasts after failed prerequisite")
            for pos,line in enumerate(("ordinary",selected)):
                if qualified:
                    profile=g["options"][pos]
                    opt=profile["predictions"]
                    check(profile["approach"]==p["checkpoints"]["approach"]["digest"]
                          and tuple(d["threshold"] for d in opt)==GRID,"wrong forecast grid")
                else:
                    opt=[dict(threshold=y,available=False) for y in GRID]
                for point in opt:
                    ok=point["available"]
                    x=point.get("features",{})
                    if ok:
                        check(0<=point["progress"]-point["threshold"]<.010 and set(x)==set(FEATURES)
                              and abs(point["clock_s"]-p["checkpoints"]["approach"]["task_s"]-
                                      point["prediction_horizon_s"])<1e-6, (uid,"exposure"))
                    yield dict(seed=s,hz=h,line=line,threshold=point["threshold"],available=ok,
                              parent_sha256=sha(pf),source_sha256=sha(source),finish=g["finish"],
                              **{k:point.get(k) for k in ("progress","prediction_horizon_s","clock_s","checkpoint","physics")},
                              **{k:x.get(k) for k in FEATURES})


def predictions(states,model,selected):
    check(selected in CANDIDATES,"alternative")
    grouped_rows=grouped(states,"seed","hz","line")
    check(len(states)==576 and len(grouped_rows)==96,"forecast design")
    decisions=[]
    forecasts=[]
    for s in TEST:
        for h in RATES:
            options=[]
            for line in ("ordinary",selected):
                v=grouped_rows[s,h,line]
                check(tuple(r["threshold"] for r in v)==GRID,"unknown or missing threshold")
                options.append(v)
                for r in v:
                    if r["available"]:
                        d=score(model,r)
                    else:
                        d=dict(predicted_k=0.,response=None,outside_features=None,
                               max_abs_standardized=None,**{"score_"+a:0. for a in ACTIONS})
                    forecasts.append(dict(r,**d))
            check(len({r["parent_sha256"] for v in options for r in v})==1,
                  "plans do not start at the same place")
            decisions.append(dict(seed=s,hz=h,alternative=selected,**choose(model,*options,selected)))
    return forecasts,decisions


def install(path,contents):
    if path.exists():
        check(path.read_bytes()==contents,(path,"locked file differs"))
        return
    path.parent.mkdir(exist_ok=True,parents=True)
    with path.open("xb") as handle:
        handle.write(contents)


def train(base=RAW,target=DATA):
    rows=training(base,target)
    model=fit(rows)
    with tempfile.TemporaryDirectory() as p:
        p=Path(p)
        export_csv(p/TRAINING,rows)
        export(p/MODEL,dict(specification=script_hash(PROTOCOL),model=model,
              replication_sha256=sha(target/"replication.csv"),inputs_sha256=sha(p/TRAINING),
              source_sha256=script_hash("forecast_model.py")))
        for f in (TRAINING,MODEL):
            install(target/f,(p/f).read_bytes())
    return model


def freeze(base=RAW,target=DATA):
    check(sha(target/"choice.json")==sha(base/"reserve"/"choice.json"),"development lock")
    selected=read(target/"choice.json")["selection"]
    if not (target/LOCK).exists():
        check(not (base/"reserve"/"test-plan.json").exists() and
              not any((base/"reserve"/"choices").glob("s3*")) and
              not any((base/"reserve"/"forks").glob("s3*")),"test already opened")
    model=train(base,target)
    states=list(unseen_inputs(base,selected))
    forecasts,decisions=predictions(states,model,selected)
    with tempfile.TemporaryDirectory() as p:
        p=Path(p)
        for f,rows in ((STATES,forecasts),(CHOICES,decisions)):
            export_csv(p/f,rows)
            install(target/f,(p/f).read_bytes())
        files=(TRAINING,MODEL,STATES,CHOICES,"choice.json","replication.csv")
        meta=dict(design=script_hash(PROTOCOL),runner={f:script_hash(f) for f in FILES},
                  evidence={f:sha(target/f) for f in files},selection=selected,
                  last_forecast=max(r["finish"] for r in states),
                  n_approaches=len(decisions),n_forecasts=len(forecasts),
                  n_selected=sum(r["choice"]==selected for r in decisions))
        export(p/LOCK,meta)
        for root in (base/"forecast",target):
            install(root/LOCK,(p/LOCK).read_bytes())
    return meta


def load(path):
    def get(k,v):
        if not v:
            return None
        if k.endswith("_sha256") or k in ("material","mark","line","finish","checkpoint",
                                          "physics","choice","response","alternative"):
            return v
        if k in (*ACTIONS,"hz","seed","k","outside_features"):
            return int(v)
        if k=="available":
            check(v in ("True","False"),k)
            return v=="True"
        return float(v)
    with path.open(newline="",encoding="utf8") as f:
        return [{k:get(k,v) for k,v in r.items()} for r in csv.DictReader(f)]


def portable(target=DATA):
    meta=read(target/LOCK)
    check(meta["design"]==script_hash(PROTOCOL) and
          all(script_hash(k)==v for k,v in meta["runner"].items()) and
          all(sha(target/k)==v for k,v in meta["evidence"].items()),"forecast commitment")
    training_rows=load(target/TRAINING)
    original={(r["seed"],r["hz"]):r for r in banks(load_csv(target/"replication.csv"))
              if r["material"]=="low" and r["mark"]=="near"}
    for r in training_rows:
        source=original[r["seed"],r["hz"]]
        check(all(source[k]==r[k] for k in (*ACTIONS,"physics","k")),"forecast labels")
    locked_model=read(target/MODEL)
    expected=fit(training_rows)
    model=locked_model["model"]
    for key,wanted in expected.items():
        if key in ("weights","mean","scale","intercept","min","max"):
            check(np.allclose(model[key],wanted,rtol=1e-10,atol=1e-12),(key,"ridge coefficients"))
        else:
            check(model[key]==wanted,(key,"model"))
    states=load(target/STATES)
    options=load(target/CHOICES)
    # Discard every predicted field before recomputing. Only pre-incident observations are inputs.
    cols={"predicted_k","response","outside_features","max_abs_standardized",*("score_"+a for a in ACTIONS)}
    plain=[{k:value for k,value in r.items() if k not in cols} for r in states]
    recalculated,decisions=predictions(plain,model,meta["selection"])
    for values,refs in ((recalculated,states),(decisions,options)):
        for row,ref in zip(values,refs,strict=True):
            check(set(row)==set(ref),"changed forecast columns")
            for k,v in row.items():
                check(v==ref[k] or (isinstance(v,float) and abs(v-ref[k])<1e-10),(k,"forecast value"))
    return model,meta,states,options


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("train","freeze","check"))
    a=p.parse_args()
    if a.mode=="train":
        m=train()
        print(m["n_train"],m["fixed"],m["mean_k"])
    else:
        if a.mode=="freeze":
            freeze()
        _,meta,_,options=portable()
        print(len(options),"choices",meta["selection"],meta["n_selected"],"selected",sha(DATA/LOCK))
