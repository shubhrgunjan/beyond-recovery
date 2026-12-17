"""Validate protocol 06 from archived native checkpoints through every response.

The primary and sensitivity summaries never pool the five responses as trials.
No simulation or controller import is required.
"""
from __future__ import annotations

from pathlib import Path
import numpy as np

from controls import ACTIONS, PUSH_TICKS, force
from diagnostics import check, read, sha
from evidence import OUTCOMES, ident, script_hash, verify_stamp
from integrity import validate_trace, validate_fork
from preparation import CANDIDATES, DEV, END_Y, LINES, PULSES, RATES, TEST, trigger
from reserve_batch import plan

PROTOCOL = "protocol-06.md"
SOURCES = ("prepare_trials.py","preparation.py","controls.py","fork.py","contact.py",
           "run_parent.py","gates.py","verify_parents.py")
FORK_SOURCES = ("contact.py", "controls.py", "fork.py")
PARENT_SOURCES = ("verify_parents.py", "run_parent.py")


def sources(names):
    return {file:script_hash(file) for file in names}


def validate_header(r, uid, scripts):
    verify_stamp(r, PROTOCOL, uid)
    check(r["runner"] == sources(scripts), (uid,"missing or unexpected code"))
    check(len(r["sampled_max_loads"]) == 4 and r["sampled_max_loads"][3] == 0,
          (uid, "inactive floor contact"))
    if r["outcome"] == "completed":
        check(0 < r["elapsed_s"] <= 900 and r["placement"] and all(r["placement"].values()),
              (uid, "placement"))


def parent(root, seed, hz, verify_files):
    uid = ident(seed,hz,"low")
    fp = root/"parents"/uid/"manifest.json"
    r = read(fp)
    validate_header(r,uid,PARENT_SOURCES)
    rng = np.random.default_rng(seed)
    check(r["id"]==uid and r["hz"]==hz and r["seed"]==seed and
          np.array_equal(rng.normal(0,.002,2),r["xy"]) and rng.normal(0,.004)==r["yaw"],
          (uid,"start"))
    check(r["material"]=="low" and r["mu"]==r["parameters"]["wet_mu"]==.10
          and r["parameters"]["physics_dt"]==1/hz and r["parameters"]["mass"]==2
          and r["route_m"]==47.25 and r["deadline_s"]==900
          and set(r["floor"])=={"plane","inactive_tilt"}
          and r["floor"]["plane"]!=r["floor"]["inactive_tilt"], (uid,"world"))
    check(r["outcome"] in (*OUTCOMES,"pickup_unqualified"), (uid,"unknown outcome"))
    if r["outcome"]=="completed":
        check(r["pickup"]["handoff_qualified"] and r["checkpoints"]["approach"]["xyz"][1]>=13.79
              and r["checkpoints"]["terminal"]["task_s"]==r["elapsed_s"], (uid,"parent"))
    if verify_files:
        validate_trace(fp.parent,r)
    return r,sha(fp)


def qualify(root, p, parent_digest, line, lock, verify_files):
    uid = p["id"]
    seed,hz = p["seed"],p["hz"]
    approach = p["checkpoints"]["approach"]
    fp = root/"choices"/uid/line/"gate.json"
    g = read(fp)
    validate_header(g,(uid,line),SOURCES)
    check(g["parent"]==uid and (g["seed"],g["hz"],g["line"])==(seed,hz,line)
          and g["approach"]==approach["digest"] and g["approach_task_s"]==approach["task_s"]
          and g["model"]==p["model"] and g["parent_sha256"]==parent_digest
          and g["selection_sha256"]==lock and g["target_y"]==trigger(seed),
          (uid,line,"lineage"))
    term = g["checkpoints"]["terminal"]
    check(term["task_s"]==g["elapsed_s"] and g["outcome"] in OUTCOMES, (uid,line,"outcome"))
    if line=="ordinary":
        check(term == p["checkpoints"]["terminal"],(uid,"uninterrupted suffix"))
    if g["outcome"]=="completed":
        cp = g["checkpoints"]["near"]
        check(g["exact_replay"] and g["replayed_terminal"]==g["terminal_reference"]==term["digest"],
              (uid,line,"terminal replay"))
        check(g["onset_phase"]=="carry" and g["approach_loads"][3]==0 and
              END_Y<=g["intervention_end_y"]<g["target_y"]<=cp["xyz"][1]<g["target_y"]+.010
              and g["onset_qpos"][:3]==cp["xyz"], (uid,line,"progress"))
        check(approach["task_s"]<g["intervention_end_s"]<cp["task_s"]<term["task_s"]
              and abs(g["intervention_end_s"]-approach["task_s"]-g["intervention_steps"]/50)<1e-6
              and abs(cp["task_s"]-approach["task_s"]-(cp["tick"]-approach["tick"])/hz)<1e-6,
              (uid,line,"clock"))
        if line=="grip":
            check(g["intervention_steps"]>=25,(uid,"incomplete finger ramp"))
    else:
        check(not g["exact_replay"],(uid,"invalid exclusion"))
    if verify_files:
        validate_trace(fp.parent,g)
    return g,sha(fp)


def response(root, p, g, gate_digest, line, impulse, action, verify_files):
    uid = f"{p['id']}-{line}-near-{impulse:+d}-{action}"
    fp = root/"forks"/uid/"summary.json"
    r = read(fp)
    cp = g["checkpoints"]["near"]
    validate_header(r,uid,FORK_SOURCES)
    check(r["id"]==uid and r["parent"]==p["id"] and r["model"]==p["model"] and
          r["seed"]==p["seed"] and r["material"]=="low" and r["hz"]==p["hz"] and
          r["line"]==line and r["action"]==action and r["mark"]=="near", (uid,"identity"))
    expected = dict(origin=g["line"],selection_sha256=g["selection_sha256"],
                    target_y=g["target_y"],approach=g["approach"],
                    adapter_sha256=script_hash("prepare_trials.py"),
                    preparation_sha256=script_hash("preparation.py"))
    check(r["design"]==expected and r["gate_sha256"]==gate_digest
          and r["physics"]==cp["physical_digest"] and r["checkpoint"]==cp["digest"]
          and r["xyz"]==cp["xyz"] and r["velocity"][:2]==cp["speed_xy"]
          and r["clock_s"]==cp["task_s"], (uid,"source"))
    check(r["applied_ns"]==[impulse,0,0] and r["impulse"]==impulse and
          tuple(r["force_n"])==force(impulse) and r["duration_ticks"]==PUSH_TICKS and
          r["contact_12s"]["inactive_floor"]["first_s"] is None, (uid,"intervention"))
    check(r["outcome"] in OUTCOMES and r["elapsed_s"]>r["clock_s"] and
          r["elapsed_s"]==r["terminal"]["task_s"], (uid,"outcome"))
    if verify_files:
        validate_fork(fp.parent,r)
    return dict(id=uid,seed=r["seed"],hz=r["hz"],line=line,impulse=impulse,action=action,
                outcome=r["outcome"],success=int(r["outcome"]=="completed"),
                elapsed_s=r["elapsed_s"],resumed_s=r["resumed_s"],first_fall_s=r["first_fall_s"],
                tile_s=r["contact_12s"]["tile"]["first_s"],
                wall_s=r["contact_12s"]["wall"]["first_s"],
                shelf_s=r["contact_12s"]["shelf"]["first_s"],
                physics=r["physics"],pre_response=r["pre_response"],gate_sha256=gate_digest,
                summary_sha256=sha(fp),trace_sha256=r["trace_sha256"],contacts_sha256=r["contacts_sha256"],
                terminal=r["terminal"]["digest"])


def setup(p, parent_digest, line, g, gate_digest):
    cp = g["checkpoints"].get("near") if g else None
    valid = bool(g and g["outcome"]=="completed")
    return dict(seed=p["seed"],hz=p["hz"],line=line,target_y=trigger(p["seed"]),
                parent_outcome=p["outcome"],qualified=valid,
                outcome=g["outcome"] if g else "prerequisite_failed",
                time_s=g["elapsed_s"] if g else None,approach_s=g["approach_task_s"] if g else None,
                end_s=g.get("intervention_end_s") if g else None,clock_s=cp["task_s"] if cp else None,
                x_m=cp["xyz"][0] if cp else None,y_m=cp["xyz"][1] if cp else None,
                vx=cp["speed_xy"][0] if cp else None,vy=cp["speed_xy"][1] if cp else None,
                approach=g["approach"] if g else None,physics=cp["physical_digest"] if cp else None,
                exact_replay=g["exact_replay"] if g else False,model=p["model"],
                parent_sha256=parent_digest,gate_sha256=gate_digest,terminal=g["checkpoints"]["terminal"]["digest"] if g else None)


def assemble(root:Path, mode, *, verify_files=False):
    check(mode in ("development","test"),mode)
    planned = read(root/f"{mode}-plan.json")
    jobs = plan(root, mode)
    check(planned==dict(protocol_sha256=script_hash(PROTOCOL),
                        jobs={n:list(deps) for n,deps,fp,args in jobs},sources=sources(SOURCES)),
          "unexpected job ledger")
    selected = None if mode=="development" else read(root/"choice.json")["selection"]
    check(selected is None or selected in CANDIDATES,"invalid selection")
    lock = sha(root/"choice.json") if selected else None
    lines = ("ordinary",selected) if selected else LINES
    setups = []
    observations = []
    models = {}
    for seed in (TEST if selected else DEV):
        for hz in RATES:
            p,ph = parent(root,seed,hz,verify_files)
            fingerprint = [p[k] for k in ("engine_sources","software","model","parameters","collision_masks","floor")]
            check(models.setdefault(hz,fingerprint)==fingerprint,(seed,hz,"changed environment"))
            for line in lines:
                g,gh = (qualify(root,p,ph,line,lock,verify_files)
                         if p["outcome"]=="completed" else (None,None))
                row = setup(p,ph,line,g,gh)
                setups.append(row)
                for pulse in (PULSES if selected else (36,)):
                    variants = (line,"reactive") if selected=="grip" and pulse==36 and line=="ordinary" else (line,)
                    for variant in variants:
                        for action in ACTIONS:
                            if row["qualified"]:
                                observations.append(response(root,p,g,gh,variant,pulse,action,verify_files))
                            else:
                                key=f"{p['id']}-{variant}-near-{pulse:+d}-{action}"
                                check(not (root/"forks"/key).exists(), (key,"ineligible fork"))
    return setups,observations
