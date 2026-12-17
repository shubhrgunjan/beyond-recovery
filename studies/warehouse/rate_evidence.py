"""Check that only the integration timestep changed, not any pre-split history."""
from __future__ import annotations

from functools import lru_cache

from controls import ACTIONS, force
from evidence import (CODE, OUTCOMES, RAW, check, read, script_hash, sha, verify_stamp)
from integrity import follow_checks, native, validate_fork
from rate_design import INPUTS, PROTOCOL, alias, code, histories, matrix, name, opposite


def verify_transfer(r,p,cp,gate_path,target):
    d=r["design"]
    uid=r["id"]
    hz=p["hz"]
    check(d["runner"]=={f:script_hash(f) for f in INPUTS},(uid,"inputs"))
    for key in ("native_equal","controller_equal","task_equal","model_equal_except_dt"):
        check(d[key] is True,(uid,key))
    check(r["gate_sha256"]==sha(gate_path) and r["model"]==target["model"]
          and r["clock_s"]==cp["task_s"] and d["original_model"]==p["model"]
          and d["original_parent"]==p["id"] and d["original_checkpoint"]==cp["digest"]
          and d["original_physics"]==cp["physical_digest"] and d["original_hz"]==hz
          and d["target_hz"]==target["hz"]==opposite(hz) and d["original_tick"]==cp["tick"]
          and d["target_tick"]*hz==d["original_tick"]*opposite(hz)
          and d["target_tick"]%(opposite(hz)//50)==0,(uid,"transfer"))
    outcome(r)


def outcome(r):
    check(r["outcome"] in OUTCOMES and r["terminal"]["task_s"]==r["elapsed_s"]>r["clock_s"],
          (r["id"],"outcome"))
    if r["outcome"]=="completed":
        check(r["placement"] and all(r["placement"].values()) and r["elapsed_s"]<=900,
              (r["id"],"placement"))


def delayed(base=RAW,*,partial=False,verify_files=True):
    rows=[]
    parent=read(base/"parents"/name(1,1600,"dry")/"manifest.json")
    target=read(base/"parents"/name(1,800,"dry")/"manifest.json")
    for h,m,grip,action in histories():
        uid="--".join((h,m,grip,action))
        path=base/"rate"/"delayed"/uid/"summary.json"
        if partial and (not path.exists() or read(path)["status"]!="complete"):
            continue
        gatefile=base/"delayed"/"gates"/h/"gate.json"
        original=base/"delayed"/"trials"/uid/"summary.json"
        old=read(original)
        cp=read(gatefile)["checkpoints"][m]
        r=read(path)
        verify_stamp(r,PROTOCOL,uid)
        verify_stamp(old,"protocol-05.md",uid)
        verify_transfer(r,parent,cp,gatefile,target)
        check((r["first"],r["mark"],r["grip"],r["action"])==(h,m,grip,action)
              and r["id"]==uid and r["control_sha256"]==sha(original)
              and r["delay_s"]==.20 and r["additional_impulse_ns"]==0
              and old["checkpoint"]==cp["digest"] and
              abs(r["duration_s"]+r["clock_s"]-r["elapsed_s"])<1e-6,(uid,"follow-up"))
        if verify_files:
            follow_checks(path.parent,r)
        rows.append(dict(id=uid,history=h,mark=m,grip=grip,action=action,outcome=r["outcome"],
                         success=int(r["outcome"]=="completed"),duration_s=r["duration_s"],
                         original_outcome=old["outcome"],original_duration_s=old["duration_s"],
                         original_checkpoint=cp["digest"],checkpoint=r["checkpoint"],
                         pre_response=r["pre_response"],terminal=r["terminal"]["digest"],
                         summary_sha256=sha(path),original_sha256=sha(original),
                         trace_sha256=r["trace_sha256"]))
    return rows


def near(base=RAW,*,partial=False,verify_files=True):
    rows=[]
    controls=[]
    for seed,hz,material in matrix():
        origin=name(seed,hz,material)
        root=base/"rate"/"forks"
        zero=root/code(seed,hz,material)/"summary.json"
        if partial and (not zero.exists() or read(zero)["status"]!="complete"):
            continue
        original=base/"parents"/origin/"manifest.json"
        parent=read(original)
        other=read(base/"parents"/name(seed,opposite(hz),material)/"manifest.json")
        verify_stamp(parent,"protocol-04.md",origin)
        verify_stamp(other,"protocol-04.md",origin)
        gf=base/"timing"/origin/"gate.json"
        g=read(gf)
        verify_stamp(g,"protocol-04.md",origin)
        check(g["parent_sha256"]==sha(original)
              and g["verified_terminal"]==parent["checkpoints"]["terminal"]["digest"],"source gate")
        cp=g["checkpoints"]["near"]
        if verify_files:
            native(gf.parent/"near",cp)
        partner=base/"timing"/name(seed,hz,"low" if material=="dry" else "dry")/"gate.json"
        check(read(partner)["checkpoints"]["near"]["physical_digest"]==cp["physical_digest"],
              (origin,"paired surfaces"))
        ok=False
        for a in (None,*ACTIONS):
            uid=code(seed,hz,material,a)
            p=root/uid/"summary.json"
            if a and not ok:
                check(not p.exists(),(uid,"unqualified"))
                continue
            if partial and (not p.exists() or read(p)["status"]!="complete"):
                continue
            r=read(p)
            verify_stamp(r,PROTOCOL,uid)
            verify_transfer(r,parent,cp,gf,other)
            impulse=36 if a else 0
            d=r["design"]
            check(r["id"]==uid and r["seed"]==seed and r["hz"]==opposite(hz)
                  and r["material"]==material and r["line"]=="nominal" and r["mark"]=="near"
                  and r["parent"]==alias(seed,hz,material) and r["xyz"]==cp["xyz"]
                  and r["velocity"][:2]==cp["speed_xy"] and r["physics"]==d["target_physics"]
                  and d["partner_gate"]==sha(partner) and r["action"]==(a or "continue")
                  and r["impulse"]==impulse and r["applied_ns"]==[impulse,0,0]
                  and r["duration_ticks"]==10 and tuple(r["force_n"])==force(impulse)
                  and r["sampled_max_loads"][3]==0
                  and r["contact_12s"]["inactive_floor"]["first_s"] is None,(uid,"design"))
            if verify_files:
                validate_fork(p.parent,r)
            datum=dict(id=uid,seed=seed,source_hz=hz,hz=opposite(hz),material=material,action=a or "continue",
                       outcome=r["outcome"],success=int(r["outcome"]=="completed"),clock_s=r["clock_s"],
                       elapsed_s=r["elapsed_s"],source_physics=cp["physical_digest"],physics=r["physics"],
                       checkpoint=r["checkpoint"],pre_response=r["pre_response"],
                       terminal=r["terminal"]["digest"],summary_sha256=sha(p),trace_sha256=r["trace_sha256"],
                       contacts_sha256=r["contacts_sha256"])
            if a is None:
                control=r
                ok=r["outcome"]=="completed"
                controls.append(datum)
            else:
                check(r["checkpoint"]==control["checkpoint"] and
                      d==dict(control["design"],zero_sha256=sha(zero)),(uid,"zero control"))
                rows.append(datum)
    return controls,rows
