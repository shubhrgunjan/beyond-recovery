"""Recompute the portable report tables without a simulator, network or private run archive."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import json
from pathlib import Path

import numpy as np

import analysis
import arm_results
import delayed_results
import floor_results
import rate_results
import reserve_results
import support_results
from window_plot import window
from evidence import (ACTIONS, CODE, DATA, RAW, ROOT, WEB, check, ident, offset, read, sha, script_hash)
from preparation import select
import replication_details


def as_json(data):
    return json.loads(json.dumps(data,allow_nan=False))


def read_rows(file,*,fields=(),ints=(),bools=()):
    def parse(k,v):
        if not v:
            return None
        if k in fields or k.endswith("_sha256"):
            return v
        if k in bools:
            check(v in ("True","False"),(file,"boolean",k))
            return v=="True"
        return int(v) if k in ints else float(v)
    with file.open(newline="",encoding="utf-8") as fp:
        return [{k:parse(k,v) for k,v in r.items()} for r in csv.DictReader(fp)]


def match_rows(file, rows):
    """Use the same portable text representation as the CSV writer. Preserve row identities."""
    with file.open(newline="",encoding="utf-8") as fp:
        records=list(csv.DictReader(fp))
    check(len(records)==len(rows),(file,"length"))
    for i,(a,b) in enumerate(zip(records,rows,strict=True)):
        check(a=={k:"" if v is None else str(v) for k,v in b.items()},(file,"row",i+1))


def subset(expected,actual,label):
    for key,value in expected.items():
        check(value==actual[key],(label,key))


def verify_sources():
    ref=WEB/"evidence"
    a=read(ref/"archive.json")
    check(a["reference_counts"]==dict(completed=357,disturbed=360,placement_failed=3,resumed=360,
                                       zero=45,zero_completed=45) and a["unique_disturbed_checkpoints"]==9,
          "historical count")
    clock=read(ref/"clock.json")
    check(clock["count"]==len(clock["rows"])==288 and
          dict(Counter(str(r["predicted_ms"]) for r in clock["rows"]))==
          a["response_onset_ms_by_clock"]==clock["inferred_onset_ms"],"clock count")
    with (ref/"pilot.csv").open() as f:
        pilot=list(csv.DictReader(f))
    check(len({r["id"] for r in pilot})==len(pilot)==70,"pilot")
    original=read(ref/"pilot.json")
    conditions=(("low","nominal","approach"),("low","nominal","near"),("low","nominal","past"),
                ("dry","nominal","near"),("low","avoid","near"),("dry","avoid","near"))
    for i,hz in enumerate((800,1600)):
        p=read(ref/f"parity-{hz}-near_hazard.json")
        check(p["verified"] and p["floor_diagnosis"]["changed_geom_ids"]==[216] and
              p["verifier_sha256"]==script_hash("verify_parents.py"),"archived replay")
        for j,condition in enumerate(conditions):
            v=[r for r in pilot if int(r["hz"])==hz and (r["material"],r["line"],r["mark"])==condition
               and r["protocol"]=="protocol-01.md"]
            check(len(v)==5 and sum(r["outcome"]=="completed" for r in v)==original["counts"][i][j],
                  (hz,condition))
        crossed=[r for r in pilot if r["id"].startswith(f"s001-{hz}-low-to")]
        check(len(crossed)==5 and sum(r["outcome"]=="completed" for r in crossed)==original["crossed_counts"][i],
              "pilot crossed")
    for name,source in (("video","replay.py"),("late-video","late_movie.py"),("one-second","timing_movie.py"),
                        ("grip-comparison","grip_view.py")):
        v=read(WEB/"media"/(name+".json"))
        file=v.get("file","grip-comparison.jpg")
        check(sha(WEB/"media"/file)==v["sha256"] and
              v.get("script_sha256",v.get("source"))==script_hash(source),(name,"replay provenance"))
    path=WEB/"media"/"late-frames.npz"
    v=read(WEB/"media/late-video.json")
    with np.load(path,allow_pickle=False) as data:
        index=data["frames"]
        check(v["frame_sha256"]==sha(path) and v["frames"]==len(index)
              and np.array_equal(index[:,0],np.arange(len(index)))
              and (np.diff(index[:,1])>=0).all() and index[-1,2]==82.2,"late movie frame list")
    return {r["id"] for r in pilot}


def replay_data(mode):
    path=DATA/f"{mode}.csv"
    rows=analysis.load_csv(path)
    s=read(DATA/f"{mode}-summary.json")
    check(len(rows)==len({r["id"] for r in rows})==s["unique_outcomes"] and
          sha(path)==s["csv_sha256"] and s["diagnostic_plan"]==script_hash("analysis-addendum.md"),
          mode)
    for design,digest in s["designs"].items():
        check(script_hash(design)==digest,(mode,design))
    meta=read_rows(DATA/f"{mode}-parents.csv",fields={"id","material","model","outcome","terminal","near_physics"},
                   ints={"hz","seed","offset_ticks"},bools={"lift_ok","placement_ok","exact_replay"})
    check(len(meta)==s["parents"] and sum(r["exact_replay"] for r in meta)==s["gates"] and
          dict(Counter(r["outcome"] for r in meta))==s["parent_outcomes"],(mode,"parents"))
    check(all(r["id"]==ident(r["seed"],r["hz"],r["material"]) and
              r["offset_ticks"]==(0 if mode=="timing" else offset(r["seed"])) for r in meta),
          (mode,"identities"))
    if mode=="timing":
        b,pairs,calc=analysis.stage3(rows)
    else:
        development=analysis.load_csv(DATA/"timing.csv")
        rule=analysis.fit_from_timing(analysis.banks(development))
        check(sha(DATA/"timing.csv")==s["training_sha256"],"rule source")
        b,pairs,contrasts,seeds,decisions,calc=analysis.stage4(rows,rule)
        for name,table in (("contrasts",contrasts),("seeds",seeds),("decisions",decisions)):
            match_rows(DATA/f"{mode}-{name}.csv",table)
        detail,raw=replication_details.summarize(rows,rule)
        check(as_json(detail)==read(DATA/"replication-details.json"),"explanatory summary")
        match_rows(DATA/"replication-sensitivity.csv",raw)
    subset(as_json(calc),s,mode)
    match_rows(DATA/f"{mode}-pairs.csv",pairs)
    match_rows(DATA/f"{mode}-banks.csv",b)
    return rows


def force_check(mode,rows):
    fields=("id","material","mark","action","outcome")
    ints=("seed","hz","success","steps","opposed_steps","inverted_steps","shared_up_steps",
          "verified_frames","verified_contacts")
    source={x["id"]:x for x in rows if x["mark"].startswith("near")}
    records=read_rows(DATA/f"{mode}-floor.csv",fields=fields,ints=ints)
    check(len(records)==len(source)==len({x["id"] for x in records}),"contact trial count")
    for x in records:
        r=source[x["id"]]
        check(all(x[k]==r[k] for k in (*fields,"hz","seed","success","summary_sha256")),
              "contact outcome link")
        if x["steps"] is not None:
            check(x["steps"]==x["hz"]//5 and abs(x["first_s"]-r["tile_s"])<1.e-12
                  and 0<=x["opposed_steps"]<=x["inverted_steps"]<=x["steps"]
                  and x["balance_error_n"]<1.e-5,"contact measurements")
        else:
            check(r["tile_s"] is None,"missing loaded window")
    check(floor_results.summarize(records)==read(DATA/f"{mode}-floor.json"),"reaction summary")
    if mode=="timing":
        example=read_rows(DATA/"floor-examples.csv",fields=fields,ints=ints)
        check([x["id"] for x in example]==["s001-1600-"+key for key in floor_results.SOURCES],
              "example identities")
        for x in example:
            check(source[x["id"]]["summary_sha256"]==x["summary_sha256"] and
                  x["balance_error_n"]<1.e-5,"extended replay")
        series=read_rows(DATA/"toe-forces.csv")
        check(all(abs(r["external_z_n"]-r["constraint_z_n"])<1.e-5 for r in series)
              and all(b["t_s"]>a["t_s"] for a,b in zip(series,series[1:])),"force balance")
        sample,=[r for r in series if r["t_s"]==.6]
        check(round(sample["floor_z_n"],2)==933.19 and round(sample["underside_z_n"],2)==-836.61
              and round(1000*sample["sphere_z_m"],2)==-4.62,"illustrated forces")


def delayed_check():
    rows=read_rows(DATA/"delayed-actions.csv",fields={"id","history","mark","grip","action","outcome",
        "checkpoint","pre_response","terminal"},ints={"success"})
    states=read_rows(DATA/"delayed-states.csv",fields={"history","mark"},ints={"n_matched_samples"})
    check(len(rows)==len({r["id"] for r in rows})==60 and len(states)==6,"delayed size")
    check(all(int(r["outcome"]=="completed")==r["success"] for r in rows),"delayed outcome")
    snap=read(DATA/"contact-snapshots.json")
    for s in states:
        gate=snap[s["history"]][s["mark"]]
        check(gate["digest"]==s["state_sha256"] and gate["shift_m"]==[s["left_m"],s["right_m"]],
              (s["mark"],"contact snapshot"))
        v=[r for r in rows if r["checkpoint"]==s["state_sha256"]]
        check(len(v)==10 and len({r["pre_response"] for r in v})==1 and
              {(r["action"],r["grip"]) for r in v}=={(a,g) for a in ACTIONS for g in delayed_results.FINGERS},
              (s["mark"],"response pairing"))
    check(delayed_results.case_summary(rows,states)==read(DATA/"delayed-summary.json"),"follow-ups")
    profile=read(DATA/"delayed-loss.json")
    trace=np.genfromtxt(DATA/"delayed-loss-trace.csv",delimiter=",",names=True)
    t=trace["t"]
    i=np.flatnonzero(t>=profile["resumed_s"])[0]
    check(t[-1]==profile["drop_s"] and t[i]==profile["resumed_s"] and
          abs(trace["progress"][-1]-trace["progress"][i]-profile["progress_after_resume_m"])<2e-6 and
          abs(trace["base_tilt"][i:].max()-profile["max_body_tilt_after_resume_deg"])<2e-6,
          "selected event")


def handle_check(rows):
    table=read_rows(DATA/"handle-positions.csv",fields={"id","action","material","mark","outcome",
                    "script","plan","source"},ints={"seed","hz"},bools={"warn","delayed_drop"})
    ix={r["id"]:r for r in rows}
    check(len(ix)==len(table)==len({r["id"] for r in table}),"handle table length")
    for r in table:
        ref=ix[r["id"]]
        check(ref["sustained_s"]==r["t"] and r["source"]==ref["summary_sha256"] and
              r["outcome"]==ref["outcome"],"handle source")
        if r["t"] is not None:
            check(r["warn"]==(max(r["left_m"],r["right_m"])>.04),"threshold")
        check(r["delayed_drop"]==(r["t"] is not None and r["delay_s"]>=5 and
              r["outcome"]=="payload_dropped" and ref["first_fall_s"] is None),"delay definition")
    groups={"timing":[r for r in table if r["seed"]==1],
            "descriptive":[r for r in table if r["seed"]>=100],
            "evaluation":[r for r in table if r["seed"]>=103]}
    result={name:delayed_results.evaluate_grip(v) for name,v in groups.items()}
    check(result==read(DATA/"handle-positions-summary.json"),"warning validation")


def reserve_check(mode):
    decision=read(DATA/"choice.json")
    s=read(DATA/f"{mode}-summary.json")
    check(all(sha(DATA/k)==v for k,v in s["evidence"].items()),(mode,"input files"))
    setups,obs=(reserve_results.load(DATA/f"{mode}-{label}.csv") for label in ("setups","actions"))
    selected=decision["selection"] if mode=="test" else None
    scores=reserve_results.score(setups,obs,selected)
    table,summary=reserve_results.summarize(setups,scores,selected)
    subset(as_json(summary),s,mode)
    match_rows(DATA/f"{mode}-scores.csv",scores)
    match_rows(DATA/f"{mode}-contrasts.csv",table)
    if selected:
        check(sha(DATA/"choice.json")==s["selection_sha256"],"wrong selection")
    else:
        check(all(sha(DATA/k)==v for k,v in decision["evidence"].items())
              and decision["protocol_sha256"]==script_hash("protocol-06.md")
              and decision["source_sha256"]==script_hash("preparation.py"),"changed design")
        subset(select(scores),decision,"selected intervention")


def interrupts():
    rows=arm_results.from_file(DATA/"interrupt-actions.csv")
    times,arm,summary=arm_results.summarize(rows)
    match_rows(DATA/"interrupt-times.csv",times)
    match_rows(DATA/"interrupt-arms.csv",arm)
    check(summary==read(DATA/"interrupt-summary.json"),"time grid")
    v=read(WEB/"media/one-second.json")
    path=WEB/"media/one-second-frames.npz"
    src={r["id"]:r for r in rows+analysis.load_csv(DATA/"timing.csv")}
    ids=["s001-1600-dry-nominal-near-04-+36-lateral_negative",
         "t2468--none--flexion--continue","t2518--none--flexion--continue"]
    check({k:src[k]["trace_sha256"] for k in ids}==v["sources"] and
          [src[k]["success"] for k in ids]==[0,1,0],"intervention replay sources")
    with np.load(path,allow_pickle=False) as data:
        index=data["frames"]
        check(v["frame_sha256"]==sha(path) and v["frames"]==len(index) and v["fps"]==25 and
              np.array_equal(index[:,0],np.arange(len(index))) and
              np.array_equal(index[:,7],np.minimum(index[:,3],45.36)) and
              np.all(np.diff(index[:,[2,3,6,7]],axis=0)>=0) and
              index[0,3]==0 and index[-1,3]==174.08 and index[-1,7]==45.36 and
              np.array_equal(index[0,4:6],index[0,8:10]),"simultaneous frames")


def rate_check(mode):
    if mode=="delayed":
        rows=rate_results.from_file(DATA/"rate-delayed.csv")
        summary=rate_results.later(rows)
    else:
        controls,actions=(rate_results.from_file(DATA/f"rate-{name}.csv") for name in ("controls","actions"))
        original=analysis.load_csv(DATA/"replication.csv")
        banks=rate_results.cells(original,controls,actions)
        summary,tables=rate_results.differences(banks)
        for name,table in {**tables,"banks":banks}.items():
            match_rows(DATA/f"rate-{name}.csv",table)
        summary["control_outcomes"]=dict(Counter(r["outcome"] for r in controls))
        summary["action_outcomes"]=dict(Counter(r["outcome"] for r in actions))
    subset(as_json(summary),read(DATA/f"rate-{mode}-summary.json"),"rate checks")


def intervention_checks():
    interrupts()
    rate_check("delayed")
    match_rows(DATA/"response-window.csv",window())
    records=support_results.load(DATA/"firm-timing-dry.csv")
    dry,b,_=support_results.table(records,"timing-dry","firm")
    check(dry==read(DATA/"firm-timing-dry.json"),"firm dry sweep")
    match_rows(DATA/"firm-timing-dry-banks.csv",b)
    cases=read(DATA/"support-case.json")
    timing={x["id"]:x for x in analysis.load_csv(DATA/"timing.csv")}
    source=timing[cases["id"]]
    check(cases["protocol_sha256"]==script_hash("protocol-10.md")
          and cases["original_sha256"]==source["summary_sha256"]
          and cases["original_outcome"]==source["outcome"],"support case")
    check([x["trial"]["setting"] for x in cases["records"]]==["firm","deep"],"repair roster")
    for pair in cases["records"]:
        x,c=pair["trial"],pair["control"]
        check(all(x[k]==source[k] for k in ("id","action","physics","pre_response","tile_s"))
              and c["success"]==1 and c["terminal"]==c["reference_terminal"]
              and c["checkpoint"]==x["checkpoint"] and c["model"]==x["model"]
              and min(pair["first_different_sample_s"].values())>x["tile_s"]
              and x["success"] and x["outcome"]=="completed" and not x["opposed"],
              "repair identity and outcome")
        if x["setting"]=="firm":
            check(x in records and c in records,"dry timing results")


def support_check(setting):
    for mode in ("replication","timing"):
        stem=f"{setting}-{mode}"
        rows=support_results.load(DATA/(stem+".csv"))
        rebuilt,banks,pairs=support_results.table(rows,mode,setting)
        check(rebuilt==read(DATA/(stem+".json")),(stem,"recalculation"))
        match_rows(DATA/(stem+"-banks.csv"),banks)
        match_rows(DATA/(stem+"-pairs.csv"),pairs)
        if setting=="firm" and mode=="timing":
            check([r for r in rows if r["material"]=="dry"]==
                  support_results.load(DATA/"firm-timing-dry.csv"),"development replay")
    rows=support_results.load(DATA/f"{setting}-follow.csv")
    check(support_results.follow_table(rows,setting)==read(DATA/f"{setting}-follow.json"),
          (setting,"follow-up outcomes"))


def verify_predictions():
    import forecast
    _,m,states,choices=forecast.portable()
    r=read(DATA/"forecast-receipt.json")
    check(sha(DATA/forecast.LOCK)==r["lock_sha256"] and r["test_absent"] and
          m["last_forecast"]<=r["time"] and r["script_sha256"]==script_hash("forecast_receipt.py")
          and r["predictions"]=={f's{x["seed"]}-{x["hz"]}-low':x["source_sha256"] for x in states}
          and len(states)==576 and len(choices)==48,"prediction order and integrity")


def load_calibration():
    from load_checks import load
    import load_results
    from orientation import study
    controls,actions=[load(DATA/f"load-development-{x}.csv") for x in ("controls","actions")]
    locked=load_results.setting(controls,actions)
    check(locked==read(DATA/"load-choice.json") and
          as_json(load_results.summary("development",controls,actions,locked)[0])==
          read(DATA/"load-development-summary.json"),"development selection")
    a={x["id"]:x for x in actions if x["load_n"] in (100,120)}
    v=load(DATA/"load-overlap.csv",fields=("cargo","partner"))
    check(len(a)==len(v)==24 and a.keys()=={x["id"] for x in v},"overlap selection")
    for r in v:
        src=a[r["id"]]
        check(all(src[k]==r[k] for k in ("seed","hz","load_n","outcome","summary_sha256")) and
              1000*src["depth_m"]==r["depth_mm"] and 0<=r["peak_s"]<min(12,src["duration_s"]),
              "peak contact")
    m=read(WEB/"media"/"crate-slope.json")
    check(m["sha256"]==sha(WEB/"media"/m["file"]) and m["script_sha256"]==script_hash("orientation_view.py")
          and m["camera_script_sha256"]==script_hash("replay.py") and m["frames"]==[600,-1],
          "camera provenance")
    for name,ex in m["examples"].items():
        r=a[name]
        check(ex["outcome"]==r["outcome"] and ex["trace_sha256"]==r["trace_sha256"]
              and ex["terminal_s"]==r["duration_s"],"render source")
    study("calibration")


def verify(end):
    pilot=verify_sources()
    dev=replay_data("timing")
    force_check("timing",dev)
    check(len(pilot&{r["id"] for r in dev})==20,"shared center")
    print("Pilot, replay files and timing survey verified.")
    if end=="timing":return
    delayed_check()
    print("All 60 matched follow-ups verified.")
    if end=="delayed":return
    evaluation=replay_data("replication")
    force_check("replication",evaluation)
    intervention_checks()
    handle_check(dev+evaluation)
    print("Paired replication, rule evaluation and warnings verified.")
    if end=="replication":return
    reserve_check("development")
    if end=="development":return
    support_check("firm")
    verify_predictions()
    print("Repaired support and prospective forecasts verified.")
    if end=="firm":return
    load_calibration()
    print("Single-jolt calibration, selection and orientation checked.")
    if end=="calibration":return
    if end in ("decision","all"):
        import decision_results
        decision_results.build(False)
        print("Primary two-jolt comparison and handle sensitivity verified.")
        if end=="decision":return
    reserve_check("test")
    print("Preventive choice and paired test verified.")
    if end=="test":return
    import forecast_results
    remade,decisions=forecast_results.build(verify_files=False)
    check(as_json(remade)==read(DATA/"forecast-summary.json"),"predictive evaluation")
    for pulse in (36,30,-36):
        match_rows(DATA/f"forecast-evaluation-{pulse}.csv",[d for d in decisions if d["impulse"]==pulse])
    print("Pre-incident forecasts and held-out decisions verified.")
    rate_check("near")
    print("Response timing, arm interventions and numerical transfer verified.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--through",choices=("timing","delayed","replication","development","firm","calibration","decision","test","all"),
                   default="calibration")
    verify(p.parse_args().through)
