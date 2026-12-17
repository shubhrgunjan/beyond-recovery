"""Physical transfer and intervention checks for the contact sensitivity study."""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from controls import PUSH_TICKS, RATE
from evidence import RAW, check, read, script_hash, sha, verify_stamp
from grip_design import FILES, IMP, ORIGINAL_IMP, ORIGINAL_REF, PLAN, REF, SETTINGS, single
from integrity import native
from load_checks import sensor_check, targets, trace_check
from load_design import activation, label, wrench
from repeat_design import start_name
from support_results import model

ROOT=RAW/"grip"
PARTS=[f"cargo_{side}_handle_{i}" for side in ("left","right") for i in range(3)]


def header(r,s,h,ident,mode,setting):
    verify_stamp(r,PLAN,ident)
    hz=2400-h if setting=="rate" else h
    check((s,h,hz,mode,setting,ident)==tuple(r[k] for k in
          ("seed","source_hz","hz","mode","setting","id")) and setting in SETTINGS and
          r["finish"]>=r["start"] and r["runner"]=={f:script_hash(f) for f in FILES},(ident,"provenance"))
    conf=r["config"]
    changed=setting=="handles"
    model(conf["support"],"firm")
    check(conf["source_hz"]==h and conf["hz"]==hz and conf["setting"]==setting and
          conf["original_model"]!=conf["model"]==r["model"] and
          conf["support"]["model"]==(conf["original_model"] if changed else conf["model"]) and
          conf["geom_ids"]==list(range(223,229)) and conf["parts"]==PARTS and
          conf["solimp"]==list(IMP if changed else ORIGINAL_IMP) and
          conf["solref"]==list(REF if changed else ORIGINAL_REF),(ident,"contact change"))


def verify_transfer(source,dest,original,g,mark):
    """Recover both native states. Only the static model and an equivalent tick may differ."""
    source_item=original["checkpoints"][mark]
    item=g["checkpoints"][mark]
    h,hz=g["source_hz"],g["hz"]
    check(g["source"]==source.name and g["projection"]==mark and g["eligible"] and
          g["source_sha256"]==sha(source/"gate.json") and original["support"]["model"]==g["config"]["original_model"]
          and g["original"]==source_item["digest"]!=item["digest"] and source_item["tick"]==g["original_tick"]
          and g["original_physics"]==source_item["physical_digest"] and source_item["tick"]*hz==item["tick"]*h
          and item["tick"]%(hz//RATE)==0 and source_item["task_s"]==item["task_s"] and
          source_item["xyz"]==item["xyz"] and (h!=hz or g["original_physics"]==item["physical_digest"]),
          (dest,"input condition"))
    old=native(source/mark,source_item)
    new=native(dest/mark,item)
    check(old.pop("model_fingerprint")!=new.pop("model_fingerprint"),"static identity")
    old["simulator"]["tick"]=item["tick"]
    check(old==new,(dest,"policy, controller, task, or simulation state changed"))
    with np.load(source/mark/"recovery-checkpoint.npz") as a, np.load(dest/mark/"recovery-checkpoint.npz") as b:
        check(all(np.array_equal(a[k],b[k]) for k in ("native_state","geom_friction")),
              (dest,"solver state or friction"))
    check(g["snapshot"]["finger_target"]==new["controller"]["target"]["data"][-14:] and
          g["snapshot"]["body_xyz"]==item["xyz"],"new contact view")
    return item


@lru_cache(None)
def repeat_start(s,h):
    import repeat_evidence as base
    original,row=base.start(s,h)
    if not original["eligible"]:
        return original,dict(row,source_sha256=row["gate_sha256"])
    source=base.ROOT/"starts"/start_name(s,h)
    folder=ROOT/"repeat"/"starts"/(source.name+"-handles")
    g=read(folder/"gate.json")
    header(g,s,h,folder.name,"repeat","handles")
    item=verify_transfer(source,folder,original,g,"first")
    base.cp_view(folder,"first",item,g["snapshot"],s,"ordinary")
    check(all(g["snapshot"][k]==original["snapshot"][k] for k in
              ("crate_xyz","crate_deg","vectors","finger_target","bottom_m")),"different starting grasp")
    return g,dict(row,gate_sha256=sha(folder/"gate.json"),reference=None,exposure=item["digest"],
                  physics=item["physical_digest"],model=g["model"],source_sha256=row["gate_sha256"])


@lru_cache(None)
def single_start(mode,s,h,setting,hand):
    import load_results
    lock=sha(load_results.ROOT/"choice.json") if mode=="test" else None
    reference=load_results.gate(s,h,hand,lock)
    source=load_results.ROOT/"gates"/label(s,h,hand)
    original=read(source/"gate.json")
    if not reference["qualified"]:
        return None
    folder=ROOT/mode/"starts"/(source.name+"-"+setting)
    g=read(folder/"gate.json")
    header(g,s,h,folder.name,mode,setting)
    verify_transfer(source,folder,original,g,"exposure")
    targets(np.array([g["snapshot"]["finger_target"]]),.90 if hand=="anticipate" else .65)
    return g


def measure(mode,s,h,setting,hand,force):
    from repeat_evidence import saved_efforts
    origin="anticipate" if hand=="anticipate" else "ordinary"
    name=single(s,h,setting,hand,force)
    root=ROOT/mode
    g=single_start(mode,s,h,setting,origin)
    source=root/"starts"/g["id"]
    folder=root/"trials"/name
    path=folder/"summary.json"
    r=read(path)
    header(r,s,h,name,mode,setting)
    item=g["checkpoints"]["exposure"]
    ramp=activation(hand)
    check(r["load_n"]==force and r["config"]==g["config"] and r["hand"]==hand
          and r["ramp_tick"]==ramp and r["grip"]==("tighten" if ramp is not None else "hold") and
          r["station"]=="exposure" and r["first_n"] is None and r["move"]=="continue"
          and r["source"]==g["id"]==r["history"] and r["gate_sha256"]==sha(source/"gate.json")
          and r["clock_s"]==item["task_s"] and r["physics"]==item["physical_digest"]
          and r["exposure"]==item["digest"] and r["goal_wrench"]==list(wrench(force))
          and r["terminal"]["tick"]==item["tick"]+round(r["duration_s"]*g["hz"]),"load transfer")
    tr=trace_check(folder,r,source,"exposure",base=.90 if hand=="anticipate" else .65,ramp=ramp)
    saved_efforts(folder,r)
    sensors=sensor_check(folder,r,wrench(force),cut=tr["threshold_s"],verified=r)
    return dict(**{k:r[k] for k in ("id","seed","source_hz","hz","setting","hand","load_n","move","grip",
                    "model","clock_s","physics","exposure","after_load","outcome","elapsed_s","duration_s",
                    "progress_s","pulse_ticks","gate_sha256","sensor_sha256","trace_sha256","actuator_sha256")},
                terminal=r["terminal"]["physical_digest"],success=int(r["outcome"]=="completed"),
                original=g["original"],original_model=g["config"]["original_model"],
                source_sha256=g["source_sha256"],summary_sha256=sha(path),**tr,**sensors)
