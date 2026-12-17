"""Simulator-free checks for the warehouse study and its exported evidence."""
from __future__ import annotations

from copy import deepcopy
import csv
import hashlib
import json
import math
from pathlib import Path
import sys

import numpy as np
import pytest

HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE/"studies/warehouse"))

from analysis import (banks, contrasts, fit_from_timing, load_csv, near_pairs, paired,
                      progress, sign_test, stage3)
from campaign import build_plan
from controls import (ACTIONS, PUSH_TICKS, RATE, STEP, end_tick, force, line_command,
                      override, resumed, route_m)
from diagnostics import arc, first
from evidence import DATA, MATERIALS, RATES, SEEDS, STRIDE, WEB, compare_dry_low, offset
from grasp import warn
from preparation import CANDIDATES,DEV,LINES,TEST,closure,pace,select,trigger
from reserve_batch import plan

ROUTE=[[-1.3,0.],[-1.3,6.],[5.9,6.],[5.9,12.],[-1.3,12.],[-1.3,17.2],[5.9,17.2],[5.9,24.],[6.18,24.]]


def test_force_and_commands_at_both_cadences():
    for hz in RATES:
        n=hz*PUSH_TICKS//RATE
        assert n in (160,320)
        for target in (36.,-36.,30.,0.):
            assert np.allclose(np.array(force(target))*n/hz,[target,0.,0.])
    for bad in (float("nan"),float("inf"),41,-41):
        with pytest.raises(ValueError):
            force(bad)
    for action in ACTIONS:
        values=[override(t,action) for t in range(164)]
        assert values[:10]==[None]*10
        assert values[end_tick(action):]==[None]*(164-end_tick(action))
        if action in STEP:
            assert values[10:85]==[STEP[action]]*75
            assert values[85:160]==[(0,0,0)]*75
        elif action=="stop":
            assert values[10:110]==[(0,0,0)]*100
        else:
            assert values==[None]*164
    with pytest.raises(ValueError):
        override(1,"imaginary")


def test_steering_keeps_world_frame_and_timing():
    for yaw in np.linspace(1.38,1.74,11):
        c,s=math.cos(yaw),math.sin(yaw)
        rot=np.array([[c,-s],[s,c]])
        nominal=(*tuple(rot.T@np.array([.012,.18])),.01)
        shifted=line_command(-1.3,yaw,nominal,-.1)
        assert np.allclose(rot@shifted[:2],[-.09,.18])
        slowed=pace(yaw,nominal)
        assert np.allclose(rot@slowed[:2],[.012,.1])
        assert shifted[2]==slowed[2]==nominal[2]
    assert closure(-1)==.65 and closure(24)==closure(400)==.90
    assert np.allclose(np.diff([closure(i) for i in range(-1,25)]),.01)


def test_qualifier_boundaries_and_minimum_duration():
    args=[110,"stop",.5,19.99,.5001,False,1.0001]
    assert resumed(*args)
    for i,failure in ((0,109),(2,.4999),(3,20.),(4,.5),(5,True),(6,1.)):
        modified=args.copy()
        modified[i]=failure
        assert not resumed(*modified)
    x=np.r_[np.arange(0,601)/50,np.arange(602,760,2)/50]
    a=(x>=11.40)&(x<=12.40)
    assert first(x,a,1.)==pytest.approx(12.40)
    a[x==11.8]=False
    assert first(x,a,1.) is None
    assert first(x,x>=12.8,1.)==pytest.approx(13.8)
    assert first(x,x>30)==None
    assert not warn(np.zeros((2,3)),np.array([[.04,0.,0.],[0.,.01,0.]]))
    assert warn(np.zeros((2,3)),np.array([[0.,0.,0.],[.03,.03,0.]]))


def test_route_geometry_agrees_in_monitor_and_live_scoring():
    rng=np.random.default_rng(122)
    samples=rng.uniform([-2.,-.5],[7.,26.],size=(200,2))
    indices=rng.integers(0,len(ROUTE),len(samples))
    online=np.array([route_m(x,i,ROUTE) for x,i in zip(samples,indices)])
    assert np.allclose(online,arc(samples,indices,ROUTE))
    assert route_m([6.18,24.],8,ROUTE)==pytest.approx(47.25)
    assert route_m([-1.3,14.27],5,ROUTE)==pytest.approx(30.04)
    assert route_m([-.67,17.2],6,ROUTE)==pytest.approx(33.6)


def test_plan_counts_deterministic_progress_and_dependencies(tmp_path):
    jobs=build_plan(tmp_path)
    assert len(jobs)==960
    assert len([j for j in jobs if len(j.requires)==2])==400
    assert len([j for j in jobs if j.label.startswith("gate-")])==80
    assert all(0<=offset(seed)<28 for seed in SEEDS)
    assert offset(100)==24 and offset(112)==0
    assert not set(SEEDS)&(set(DEV)|set(TEST))
    assert not set(DEV)&set(TEST)
    for i in range(4):
        assert sorted(map(trigger,TEST[i*6:i*6+6]))==list(map(trigger,DEV))
    assert len(plan(tmp_path,"development"))==300
    with pytest.raises(ValueError):
        trigger(1)


def test_selection_priorities_and_feasibility():
    v=[dict(seed=s,hz=h,line=a,qualified=True,k=3,stop=0,time_s=470.) for s in DEV for h in RATES for a in LINES]
    assert select(v)["selection"]==CANDIDATES[0]
    next(d for d in v if d["line"]=="grip")["stop"]=1
    assert select(v)["selection"]=="grip"
    for d in v:
        if d["line"]=="grip":
            d["k"]=4 if d["hz"]==1600 else 2
        elif d["line"]=="pace":
            d["time_s"]=468.
    assert select(v)["selection"]=="pace"
    for d in v:
        if d["line"] in CANDIDATES and d["seed"]==200:
            d["qualified"]=False
    assert select(v)["selection"] is None
    with pytest.raises(ValueError):
        select(v[:-1])


def test_paired_statistics_use_starts_not_the_number_of_actions():
    assert sign_test([1,-2,0])==dict(positive=1,negative=1,tied=1,sign_p=1.)
    assert sign_test([1]*5+[0])["sign_p"]==.0625
    assert sign_test([0,0])["sign_p"]==1
    assert paired([1,2],planned=3)["identification_bounds"]==pytest.approx([-2/3,8/3])
    assert paired([],planned=20)["identification_bounds"]==[-5.,5.]
    assert paired([2]*20)["ci95"]==[2.,2.]
    ts=[]
    for hz in RATES:
        for marker,mu,k in [("near","low",0 if hz==800 else 2),("near","dry",4),
                            ("approach","low",4),("past","low",5)]:
            ts.append(dict(seed=100,hz=hz,mark=marker,material=mu,k=k,offset_ticks=24,
                           physics=str(hz),physical_zero=k==0,**{"continue":int(k>0)}))
    rates,seeds=contrasts(ts)
    assert [v['dry_minus_low'] for v in rates]==[4,2]
    assert len(seeds)==1 and seeds[0]["dry_minus_low"]==3
    assert seeds[0]["strict_loss_both"]==0 and seeds[0]["strict_loss_either"]==1
    assert seeds[0]["local_dip"]==3.5
    _,missing=contrasts(ts[:-4])
    assert missing[0]["dry_minus_low"] is None


def test_checked_in_timing_table_roundtrips():
    rows=load_csv(DATA/"timing.csv")
    assert len(rows)==len({r["id"] for r in rows})==140
    b,p,s=stage3(rows)
    out=json.loads((DATA/"timing-summary.json").read_text())
    assert all(v==out[k] for k,v in s.items())
    assert all(v["same_contact"] and v["same_prefix"] for v in p)
    assert len(b)==28 and len(p)==70
    assert set((r["hz"],r["material"],r["offset_ticks"]) for r in b)=={
        (h,m,j) for h in RATES for m in MATERIALS for j in STRIDE}
    assert sum(r['success'] for r in rows if r['material']=='low')==33
    assert sum(r['success'] for r in rows if r['material']=='dry')==56
    assert s["progress"]["sustained_s"]["false_positive"]==9
    assert s["progress"]["sustained_s"]["false_negative"]==1
    with pytest.raises(ValueError):
        banks(rows[:-1])
    with pytest.raises(ValueError):
        banks([*rows,rows[0]])
    bad=deepcopy(b)
    bad[0]["seed"]=100
    with pytest.raises(ValueError):
        fit_from_timing(bad)
    low,high=[[r for r in rows if r["hz"]==800 and r["material"]==m and r["mark"]=="near"]
              for m in MATERIALS]
    assert compare_dry_low(low,high)
    low[0]["physics"]="invalid"
    with pytest.raises(ValueError):
        compare_dry_low(low,high)


def test_pilot_and_case_match_saved_sources():
    evidence=WEB/"evidence"
    with (evidence/"pilot.csv").open() as f:
        p=list(csv.DictReader(f))
    assert len(p)==70
    assert len({r["id"] for r in p}&{r["id"] for r in load_csv(DATA/"timing.csv")})==20
    assert sum(r["outcome"]=="completed" and r["protocol"]=="protocol-01.md" for r in p)==41
    a=json.loads((DATA/"delayed-loss.json").read_text())
    assert a["drop_s"]-a["resumed_s"]==pytest.approx(32.84)
    assert a["progress_after_resume_m"]==pytest.approx(3.60,abs=.001)
    assert a["max_body_tilt_after_resume_deg"]<9.1
    assert a["first_fall_s"] is None
    for meta,media in (("video.json","stopped-and-continued.mp4"),("grip-comparison.json","grip-comparison.jpg")):
        rec=json.loads((WEB/"media"/meta).read_text())
        assert hashlib.sha256((WEB/"media"/media).read_bytes()).hexdigest()==rec["sha256"]


def synthetic_reserve(selected=None):
    """Tiny deterministic outcomes with the exact planned number of independent starts."""
    from preparation import PULSES
    setups,obs=[],[]
    for seed in TEST if selected else DEV:
        for hz in RATES:
            for line in ("ordinary",selected) if selected else LINES:
                s=dict(seed=seed,hz=hz,line=line,target_y=trigger(seed),parent_sha256=f"p{seed}{hz}",
                       approach="start",model="model",physics=line,gate_sha256=line,
                       qualified=True,exact_replay=True,outcome="completed",parent_outcome="completed",
                       time_s=471.,clock_s=299.,x_m=1.,y_m=trigger(seed),vx=-.03,vy=.15)
                setups.append(s)
                for impulse in PULSES if selected else (36,):
                    variants=(line,"reactive") if line=="ordinary" and selected=="grip" and impulse==36 else (line,)
                    for kind in variants:
                        for i,action in enumerate(ACTIONS):
                            success=i<{"ordinary":1,"reactive":2,"pace":4,"grip":3,"clearance":0}[kind]
                            obs.append(dict(seed=seed,hz=hz,line=kind,impulse=impulse,action=action,
                                            success=int(success),outcome="completed" if success else "robot_fell",
                                            physics=line,gate_sha256=line,pre_response=f"{line}{impulse}"))
    return setups,obs


def test_reserve_selection_is_immutable_and_handles_rejections(tmp_path):
    from reserve_results import score, summarize, lock_choice
    setups,obs=synthetic_reserve()
    rows=score(setups,obs)
    assert len(rows)==48 and select(rows)["selection"]=="pace"
    pairs,results=summarize(setups,rows)
    assert len(pairs)==36 and results["exact"]==48
    eff=results["contrasts"]["pace_minus_ordinary_36"]["balanced"]
    assert eff["k"]["n"]==6 and eff["k"]["mean"]==3 and eff["stop"]["mean"]==1
    outputs=tmp_path/"outputs"
    outputs.mkdir()
    (tmp_path/"development-plan.json").write_text("{}")
    for name in ("setups","actions","scores"):
        (outputs/f"development-{name}.csv").write_text("test")
    lock_choice(tmp_path,outputs,rows)
    original=(tmp_path/"choice.json").read_bytes()
    assert (outputs/"choice.json").read_bytes()==original
    bad=next(r for r in setups if r["line"]=="pace")
    bad.update(outcome="payload_dropped",qualified=False,exact_replay=False)
    with pytest.raises(ValueError):
        score(setups,obs)
    eligible=[r for r in obs if any(r[k]!=bad[k] for k in ("seed","hz","line"))]
    rows=score(setups,eligible)
    assert select(rows)["selection"]=="grip"
    rejected=next(r for r in rows if not r["qualified"])
    assert rejected["n"]==rejected["k"]==0 and not rejected["physical_zero"]
    with pytest.raises(ValueError):
        lock_choice(tmp_path,outputs,rows)
    assert (tmp_path/"choice.json").read_bytes()==original


def test_reserve_comparisons_include_reactive_and_detect_invalid_lineage():
    from reserve_results import score,summarize,differences
    setups,obs=synthetic_reserve("grip")
    scores=score(setups,obs,"grip")
    assert len(scores)==336 and len(obs)==1680
    pairs,s=summarize(setups,scores,"grip")
    assert len(s["contrasts"])==5
    result=s["contrasts"]["grip_minus_reactive_36"]["balanced"]
    assert result["k"]["n"]==24 and result["k"]["mean"]==1
    assert result["stop"]["mean"]==result["any"]["mean"]==0
    assert s["profiles"]["grip_36"]["pooled"]["across_rates"]["common_command"]==24
    removed=differences(pairs[1:48],24,2)
    assert removed["k"]["n"]==23 and removed["k"]["missing"]==1
    assert removed["k"]["identification_bounds"]==pytest.approx([(46-5)/24,(46+5)/24])
    for changed in (obs[:-1],obs+obs[:1]):
        with pytest.raises(ValueError):
            score(setups,changed,"grip")
    for r in obs:
        if r["line"]=="reactive":
            r["pre_response"]="already edited"
    with pytest.raises(ValueError,match="reactive"):
        score(setups,obs,"grip")


def test_timing_interrupt_schedule_and_bounded_arm_corrections():
    from arm_design import TICKS,arm_fraction,commands,joint_change,roster,timed
    assert len(set(roster()))==205 and len(set(roster(True)))==210
    assert set(roster(True))-set(roster())=={("t0010","none","unchanged",a) for a in ACTIONS}
    assert len(TICKS)==15 and TICKS[-1]==2518
    assert commands("resumed",9,"stop") is None and commands("resumed",10,"stop")==override(10,"stop")
    assert commands(timed(30),0,"backstep")==(-.1,0.,0.)
    assert commands(timed(30),150,"backstep") is None
    assert arm_fraction(-1)==0 and arm_fraction(24)==.5 and arm_fraction(49)==arm_fraction(50)==1
    # Two scale factors, a bounded translation, and actual target limits.
    jp=np.eye(3,7)*.15
    args=(np.array([.1,0,0]),np.eye(3),jp,np.zeros_like(jp),np.zeros(7),-np.ones(7),np.ones(7))
    req,cmd=joint_change(*args,1.)
    assert np.linalg.norm(req)==pytest.approx(.06) and np.max(cmd)==pytest.approx(.18)
    assert joint_change(*args,.5)[0][0]==pytest.approx(.05)
    assert joint_change(*args[:-1],np.full(7,.07),1.)[1][0]==pytest.approx(.07)
    with pytest.raises(ValueError):
        joint_change(*args[:-1],np.full(7,-3.),1.)


def test_material_and_integration_disagreements_are_computed_on_same_state():
    from rate_design import matrix,histories,code,opposite
    from rate_results import cells,differences
    assert len(set(histories()))==60 and len(set(matrix()))==80
    controls,original,switched=[],[],[]
    for seed,h,m in matrix():
        data=dict(seed=seed,source_hz=h,material=m,clock_s=300.,
                  source_physics=f"start{seed}{h}",checkpoint=f"other{seed}{h}{m}")
        controls.append(dict(**data,id=code(seed,h,m),hz=opposite(h),success=1,outcome="completed",
                             physics=f"target{seed}{h}"))
        for a in ACTIONS:
            for hz in RATES:
                # Dry succeeds at both rates. Low at 1,600 Hz only. Exactly half
                # of the matched surface and numerical pairs should flip.
                ok=int(m=="dry" or hz==1600)
                same=hz==h
                rec=dict(**data,action=a,success=ok,hz=hz,mark="near",
                         outcome="completed" if ok else "payload_dropped",pre_response=f"end{seed}{h}{hz}",
                         physics=f"start{seed}{h}" if same else f"target{seed}{h}")
                (original if same else switched).append(rec)
    result,tables=differences(cells(original,controls,switched))
    assert len(tables["histories"])==40 and len(tables["seeds"])==20
    assert result["effects"]["material_effect"]["mean"]==result["effects"]["step_effect"]["mean"]==2.5
    assert result["effects"]["interaction"]["mean"]==-5
    assert result["effects"]["robust_effect"]["mean"]==5
    assert result["effects"]["excess_flip"]["mean"]==0
    assert result["changes"]["dry_only"]==result["changes"]["only1600"]==200
    assert result["history_counts"]["strict_both"]==0 and result["history_counts"]["strict_either"]==40
    with pytest.raises(ValueError):
        cells(original,controls,switched[:-1])
    with pytest.raises(ValueError):
        cells(original,controls[:-1],switched)
    tampered=deepcopy(switched)
    tampered[1]["source_physics"]="different history"
    with pytest.raises(ValueError):
        cells(original,controls,tampered)
    missing=deepcopy(controls)
    missing[0].update(success=0,outcome="robot_fell")
    result,tables=differences(cells(original,missing,switched[5:]))
    assert result["matched_seeds"]==19
    assert result["effects"]["interaction"]["identification_bounds"]==[-5.25,-4.25]


def test_each_integration_rate_gets_its_own_paired_decision_statistics():
    from analysis import rule_stats
    v=[dict(seed=i,hz=h,ordinary=0,fixed=1,split=1,any=1,fixed_abs_error=.4,split_abs_error=.1)
       for i in SEEDS for h in RATES]
    result=rule_stats(v)
    assert result["fixed_minus_ordinary"]["n"]==len(SEEDS)
    assert result["fixed_minus_ordinary"]["mean"]==1
    subset=[r for r in v if r["hz"]==800]
    assert rule_stats(subset,(800,))["fixed_minus_ordinary"]["n"]==len(SEEDS)
    assert rule_stats(subset)["fixed_minus_ordinary"]["n"]==0
    with pytest.raises(ValueError,match="duplicate decision"):
        rule_stats(v+v[:1])


def test_portable_timing_and_replay_checks():
    from verify_release import verify
    verify("timing")


def test_delayed_history_is_a_matched_case_and_35_seconds_is_an_optimistic_cutoff():
    from verify_release import delayed_check
    delayed_check()
    record=json.loads((DATA/"delayed-audit.json").read_text())
    assert record["verified_checkpoints"]==6 and record["trace_and_terminal_checks"]==60
    assert max(record["matched_progress_m"].values())<.0018
    assert record["distinct_terminal_digests"]==56
    snap=record["retention"]
    assert snap["latest_original_drop_s"]<35<snap["earliest_flexion_drop_s"]
    assert len(snap["observations"])==5
    assert all(r["bottom_m"]>.8 and max(r["left_n"],r["right_n"])>1 and
               r["body_deg"]<8 and not r["support"] for r in snap["observations"])
    s=json.loads((DATA/"delayed-summary.json").read_text())
    assert s["successes"]=={"lateral_negative":0,"continue":30}
    values=s["counts"]["lateral_negative"]
    assert [values[m]["paired_drop_delay_s"]["mean"] for m in ("resumed","straight","corner")]==pytest.approx([11.372,5.26,-.016])


def test_forecast_uses_initial_state_only_and_one_decision_per_whole_grid():
    from forecast_model import FEATURES,fit,score,choose,vector
    from forecast import GRID,predictions
    from forecast_results import evaluate,scorecard
    from reserve_results import score as action_counts
    from preparation import PULSES
    x=vector(np.array([-1.30,2.,.7]),np.zeros(3),np.array([-1.4,2.,0]),
             np.array([-1.2,2.1,.05]),np.eye(3))
    assert x["stride_y"]==pytest.approx(.1) and x["stride_z"]==.05
    assert x["heading_x"]==1 and x["up_x"]==0
    rows=[]
    for seed in SEEDS:
        for hz in RATES:
            label=seed%2
            rows.append(dict(seed=seed,hz=hz,mark="near",material="low",k=5*label,
                **{key:label for key in FEATURES},**{a:label for a in ACTIONS}))
    model=fit(rows)
    assert model["n_train"]==40 and model["fixed"]=="continue"
    assert model["mean_k"]==2.5
    above={k:1. for k in FEATURES}
    below={k:0. for k in FEATURES}
    assert 4.8<score(model,above)["predicted_k"]<=5
    assert score(model,below)["predicted_k"]<.2
    assert score(model,above)==score(model,dict(above,seed=347,hz=1600,target_y=3.,k=0))
    with pytest.raises(ValueError):
        fit(rows[:-1])
    with pytest.raises(ValueError):
        fit([*rows[1:],dict(rows[0],seed=311)])
    assert choose(model,[above]*6,[above]*6,"pace")["choice"]=="ordinary"
    assert choose(model,[below]*6,[above]*6,"pace")["choice"]=="pace"
    # These counterfactual plans disagree at the actual push, but the better
    # mean across all six exposures must still be chosen.
    setups,obs=synthetic_reserve("pace")
    states=[]
    for g in setups:
        for y in GRID:
            exciting=(y==trigger(g["seed"]))==(g["line"]=="ordinary")
            states.append(dict(seed=g["seed"],hz=g["hz"],line=g["line"],threshold=y,available=True,
                physics=g["physics"],clock_s=g["clock_s"],progress=y,parent_sha256=g["parent_sha256"],
                **(above if exciting else below)))
    inputs,decisions=predictions(states,model,"pace")
    assert len(inputs)==576 and len(decisions)==48 and all(d["choice"]=="pace" for d in decisions)
    with pytest.raises(ValueError):
        predictions(states[:-1],model,"pace")
    meta=dict(selection="pace",design="synthetic")
    scores=action_counts(setups,obs,"pace")
    v=evaluate(model,meta,inputs,decisions,setups,scores)
    result=scorecard(v,model,meta)
    assert len(v)==144 and len(result["tests"])==len(PULSES)
    primary=result["tests"]["36"]["balanced"]
    assert primary["delta_to_alternative"]["mean"]==0
    assert primary["delta_to_ordinary"]["mean"]==3
    assert primary["delta_to_ordinary"]["n"]==24
    assert primary["n_selected"]==48
    bad=deepcopy(inputs)
    next(r for r in bad if r["threshold"]==trigger(r["seed"]))["physics"]="unexpected"
    with pytest.raises(ValueError,match="forecast did not match"):
        evaluate(model,meta,bad,decisions,setups,scores)


def test_primary_queue_covers_both_contact_models_once_without_reassigning_starts():
    from decision_trials import schedule
    from repeat_design import roster,SEEDS,threshold,SITES
    jobs=[job for p in range(14) for job in schedule(p,14)]
    assert len(jobs)==len(set(jobs))==len(roster())
    assert sorted((s,h) for s,h,_ in jobs)==roster()
    assert sorted((s,h) for s,h,running in jobs if running)==[(400,800),(400,1600)]
    for site in ("first",*SITES):
        offsets=sorted(threshold(s,site) for s in SEEDS[:6])
        assert len(set(offsets))==6 and np.allclose(np.diff(offsets),.07/6)
        for i in range(6,len(SEEDS),6):
            assert sorted(threshold(s,site) for s in SEEDS[i:i+6])==offsets
    with pytest.raises(ValueError):
        schedule(0,13)


def test_development_choice_and_commanded_timing_are_locked():
    from evidence import read
    from load_checks import load,targets,ORDINARY
    from load_design import activation,wrench,choice
    import load_results
    original=read(DATA/"load-choice.json")
    controls,rows=[load(DATA/f"load-development-{k}.csv") for k in ("controls","actions")]
    assert load_results.setting(controls,rows)==original
    assert original["load_n"]==120 and sum(x["success"] for x in rows)==69
    assert wrench(100)==(0.,0.,-100.,0.,-13.,0.)
    with pytest.raises(ValueError):
        choice(rows[:-1]+rows[:1])
    with pytest.raises(ValueError,match="ineligible"):
        choice([dict(r,hand="immediate") for r in rows])
    assert choice([dict(r,success=1) for r in rows])["load_n"] is None
    for key,at in (("immediate",10),("delayed",60)):
        assert activation(key)==at
        profile=np.array([closure(k-at-1) for k in range(100)])
        targets(profile[:,None]*ORDINARY/.65,.65,at)
        with pytest.raises(ValueError):
            targets(profile[:,None]*ORDINARY/.65,.65,at-1)


def simulated_option_bank(s,h,first,hand,k,*,control=1,physical=1,patterns=None):
    """An artificial command outcome vector for testing the analysis only."""
    from repeat_results import RESPONSES
    from repeat_design import responses
    commands=[a+"_"+b for a,b in responses(hand)]
    assert 0<=k<=len(commands)
    n=patterns if patterns is not None else len(commands)
    return dict(seed=s,hz=h,first_n=first,hand=hand,station="late",second_n=100,k=k,any=int(k>0),
                physical_zero=int(k==0 and physical),baseline_success=control,reached=1,confirmed=1,
                elapsed_before_s=20.,shift_m=.02,body_deg=4.,input_patterns=n,pose_patterns=n,
                **{key:(int(commands.index(key)<k) if key in commands else None) for key in RESPONSES})


def test_loss_is_conditional_on_a_deliverable_first_history_with_reversals_visible():
    from repeat_results import contrast
    base=simulated_option_bank(400,800,0,"ordinary",4)
    hurt=simulated_option_bank(400,800,100,"ordinary",0)
    early=simulated_option_bank(400,800,100,"early",2)
    sham=simulated_option_bank(400,800,0,"early",2)
    pair=contrast(base,hurt,early,sham)
    assert pair["both_controls"]==pair["loss"]==pair["strict_loss"]==pair["rescue"]==1
    assert pair["lost_k"]==4 and pair["continue_timing"]==1 and not pair["continue_sham_timing"]
    unqualified=contrast(base,dict(hurt,baseline_success=0),early,sham)
    assert unqualified["lost_k"]==4 and not (unqualified["both_controls"] or unqualified["loss"])
    placement=contrast(base,dict(hurt,physical_zero=0),early,sham)
    assert placement["loss"]==1 and placement["strict_loss"]==0
    reverse=contrast(hurt,base,early,sham)
    assert reverse["lost_k"]==-4 and reverse["reverse"]==1 and reverse["loss"]==0


def test_decision_distinguishes_problem_fix_and_ceiling():
    from repeat_results import contrast
    from repeat_design import roster
    from decision_results import evaluate, classify, analysis
    def artificial(k,p):
        return [contrast(simulated_option_bank(s,h,0,"ordinary",4),
                         simulated_option_bank(s,h,100,"ordinary",k),
                         simulated_option_bank(s,h,100,"early",p),
                         simulated_option_bank(s,h,0,"early",2)) for s,h in roster()]
    flat=evaluate(artificial(4,2),range(400,424))
    drop=evaluate(artificial(0,2),range(400,424))
    weak=evaluate(artificial(0,0),range(400,424))
    assert flat["loss"]["overall"]["n"]==24 and flat["loss"]["overall"]["mean"]==0
    assert flat["zero_losses_upper95_if_iid"]==pytest.approx(1-.05**(1/24))
    assert flat["counts"]["table"][4][4]==48 and drop["counts"]["table"][4][0]==48
    assert classify([flat,flat],24)==("below_project_threshold","hold")
    assert classify([flat,drop],24)==("sensitive_to_contact_model","hold")
    assert classify([drop,drop],17)==("insufficient_coverage","hold")
    assert classify([drop,weak],24)==("supported","no_case_for_early_grip")
    assert classify([drop,drop],24)==("supported","prototype")
    data=artificial(0,2)
    one_rate_only=[dict(r,both_controls=int(r["hz"]==800),loss=int(r["hz"]==800)) for r in data]
    result,table=analysis(one_rate_only,data)
    assert len(table)==24 and result["original"]["loss"]["overall"]["n"]==0
    assert result["common_starts"]==[] and result["problem"]=="insufficient_coverage"
    with pytest.raises(ValueError,match="coverage"):
        analysis(data[1:]+data[-1:],data)
    short,_=analysis(data[:12],data[:12],seeds=tuple(range(400,406)))
    assert short["action"]=="hold" and short["problem"]=="interim"


def test_pulse_validation_distinguishes_early_and_late_moments():
    from repeat_results import validate_force
    from repeat_design import wrench
    src=dict(pulse_ticks=10,pulse_fz_ns=-20.,pulse_mx_nms=-2.6,pulse_my_nms=0.,success=1,
             outcome="completed",elapsed_s=450.,clock_s=320.,duration_s=130.,id="synthetic")
    assert wrench("late",100)[3:5]==(-13.,0.)
    assert wrench("early",100)[3:5]==(0.,-13.)
    validate_force(src,"late",100)
    with pytest.raises(ValueError):
        validate_force(src,"early",100)
    with pytest.raises(ValueError):
        validate_force(dict(src,pulse_ticks=9),"late",100)


def test_early_orientation_signal_has_a_direction_and_excludes_the_early_drop():
    from orientation import angles,flags,study
    from verify_release import load_calibration
    load_calibration()
    c=math.cos(math.pi/8)
    s=math.sin(math.pi/8)
    forward=angles([c,0,s,0])
    opposite=angles([c,0,-s,0])
    assert forward==pytest.approx(angles([-c,0,-s,0]))
    assert forward[1:]==pytest.approx([-45,45]) and opposite[1:]==pytest.approx([45,45])
    assert flags(forward[0],forward[2],.04)==dict(slope=1,unsigned=1,displacement=0,never=0)
    assert flags(-.5,30,.04)["slope"]==0
    output=study("calibration")
    assert len(output["early_failures"])==1 and output["counts"]["n"]==11
    assert output["counts"]["slope"]["warned_failure"]==2
    assert [output["counts"][k]["false_alarm"] for k in ("slope","unsigned","displacement")]==[0,4,5]
