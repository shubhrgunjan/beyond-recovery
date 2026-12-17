"""Audit the lineage of each warehouse observation and export compact, portable records.

Run here, offline, against the transmitted manifests and diagnostics. No simulator import.
"""
from __future__ import annotations

import csv
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import numpy as np

from controls import ACTIONS
from diagnostics import check, read, sha
from integrity import validate_fork, validate_trace

CODE = Path(__file__).resolve().parent
ROOT = CODE.parents[1]
RAW = ROOT/"artifacts/warehouse"
WEB = ROOT/"reports/warehouse"
DATA = WEB/"data"
RATES = (800,1600)
MATERIALS = ("low","dry")
STRIDE = (-12,-8,-4,0,4,8,12)
SEEDS = tuple(range(100,120))
MARKS = ("approach","near","past")
PILOT_FORK = "219165d22b4d2544c92f8bef0753000cec2fc60127fb70ed6fbca90298aece28"
OUTCOMES = ("completed","robot_fell","payload_dropped","placement_failed","task_timeout")


def offset(seed):
    raw=hashlib.sha256(b"br-phase-v1/"+str(seed).encode("ascii")).digest()
    return int.from_bytes(raw[:8],"big")%28


def export_csv(path, rows):
    check(bool(rows),"no rows")
    path.parent.mkdir(exist_ok=True,parents=True)
    with path.open("w", newline="",encoding="utf-8") as fp:
        writer=csv.DictWriter(fp,fieldnames=tuple(rows[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def export(path,value):
    path.parent.mkdir(exist_ok=True,parents=True)
    path.write_text(json.dumps(value,allow_nan=False,sort_keys=True,indent=2)+"\n")


@lru_cache(None)
def script_hash(name):
    return sha(CODE/name)


def verify_stamp(record,design,experiment):
    check(record["status"]=="complete" and record["protocol"]==design and
          record["protocol_sha256"]==script_hash(design),f"{experiment} design")
    for file,digest in record["runner"].items():
        expected=PILOT_FORK if file=="fork.py" and design=="protocol-01.md" else script_hash(file)
        check(expected==digest,(experiment,"source",file))


def ident(seed,hz,mu):
    return f"s{seed:03d}-{hz}-{mu}"


def parent_info(root,seed,hz,mu):
    name=ident(seed,hz,mu)
    pf=root/"parents"/name/"manifest.json"
    p=read(pf)
    check(p["id"]==name and p["seed"]==seed and p["material"]==mu and p["hz"]==hz,
          ("parent id",name))
    verify_stamp(p,"protocol-01.md" if seed==1 else "protocol-04.md",name)
    rng=np.random.default_rng(seed)
    check(np.array_equal(rng.normal(0,.002,2),p["xy"]) and rng.normal(0,.004)==p["yaw"],
          ("initial condition",name))
    check(p["route_m"]==47.25 and p["deadline_s"]==900 and p["parameters"]["mass"]==2
          and p["parameters"]["physics_dt"]==1/hz and p["mu"]==(.1 if mu=="low" else 1.)
          and p["parameters"]["wet_mu"]==p["mu"] and p["sampled_max_loads"][3]==0,
          ("parent design",name))
    ok=p["outcome"]=="completed"
    row=dict(id=name,seed=seed,hz=hz,material=mu,mu=p["mu"],outcome=p["outcome"],
             elapsed_s=p["elapsed_s"],lift_ok=p.get("pickup",{}).get("handoff_qualified",False),
             placement_ok=bool(p.get("placement")) and all(p["placement"].values()),
             parent_sha256=sha(pf),trace_sha256=p["trace_sha256"],model=p["model"],
             protocol_sha256=p["protocol_sha256"],gate_sha256=None,terminal=None,
             exact_replay=False,near_physics=None,offset_ticks=0 if seed==1 else offset(seed))
    if not ok:
        return row,p,None
    check(row["lift_ok"] and row["placement_ok"] and p["elapsed_s"]<=900,
          ("parent eligibility",name))
    terminal=p["checkpoints"]["terminal"]["digest"]
    row["terminal"]=terminal
    gf=root/"timing"/name/"gate.json"
    if not gf.exists() or read(gf)["status"]!="complete":
        return row,p,None
    g=read(gf)
    verify_stamp(g,"protocol-03.md" if seed==1 else "protocol-04.md",name)
    check(g["model"]==p["model"] and g["parent_sha256"]==sha(pf) and
          g["parent"]==name and g["verified_terminal"]==terminal and
          g["direct_terminal"]==(seed!=1) and g["sampled_max_loads"][3]==0,
          ("gate lineage",name))
    labels=list(MARKS)
    if seed==1:
        base=root/"gates"/name/"nominal/gate.json"
        original=read(base)
        verify_stamp(original,"protocol-01.md",name)
        check(g["suffix_sha256"]==sha(base) and original["parent_sha256"]==sha(pf)
              and original["checks"]["terminal"]==terminal and
              original["checks"]["past"]==p["checkpoints"]["past"]["digest"],"missing suffix")
        expected={f"near{j:+03d}":["near",j] for j in STRIDE if j}
        row["near_physics"]=p["checkpoints"]["near"]["physical_digest"]
    else:
        labels+=["terminal"]
        expected={m:[m,offset(seed)] for m in (MARKS if mu=="low" else ("near",))}
        row["near_physics"]=g["checkpoints"]["near"]["physical_digest"]
    check(g["planned"]==expected and set(g["checkpoints"])==set(expected),("wrong markers",name))
    for marker in labels:
        check(g["checks"][marker]==p["checkpoints"][marker]["digest"],("replay",name,marker))
    for marker,(base,j) in expected.items():
        chk=g["checkpoints"][marker]
        source=p["checkpoints"][base]
        check(chk["tick"]-source["tick"]==j*(hz//50) and
              abs(chk["task_s"]-source["task_s"]-j/50)<1e-6,("shift",name,marker))
    row.update(gate_sha256=sha(gf),exact_replay=True)
    return row,p,g


def observe(root,meta,p,g,mark,action,*,verify_files=False):
    name=meta["id"]
    uid=f"{name}-nominal-{mark}-+36-{action}"
    folder=root/"forks"/uid
    sf=folder/"summary.json"
    diag=root/"diagnostics-v2"/(uid+".json")
    check(sf.is_file(),("missing branch",uid))
    r=read(sf)
    original=p["seed"]==1 and mark=="near"
    design="protocol-01.md" if original else g["protocol"]
    verify_stamp(r,design,uid)
    if original:
        gate_path=root/"gates"/name/"nominal/gate.json"
        cp=p["checkpoints"][mark]
        shift=0
    else:
        gate_path=root/"timing"/name/"gate.json"
        cp=g["checkpoints"][mark]
        base,shift=g["planned"][mark]
        extra=r["design"]
        check(extra["shift_ticks"]==shift and extra["original_mark"]==base and
              extra["adapter_sha256"]==script_hash("timing.py"),("shift adapter",uid))
        if base=="near":
            other="dry" if p["material"]=="low" else "low"
            gf=root/"timing"/ident(p["seed"],p["hz"],other)/"gate.json"
            check(extra["partner_sha256"]==sha(gf),("partner",uid))
    check(r["id"]==uid and r["parent"]==name and r["model"]==p["model"] and
          r["action"]==action and r["mark"]==mark and r["line"]=="nominal" and
          r["hz"]==p["hz"] and r["seed"]==p["seed"] and r["material"]==p["material"],
          ("identity",uid))
    check(r["gate_sha256"]==sha(gate_path) and r["checkpoint"]==cp["digest"] and
          r["physics"]==cp["physical_digest"] and r["xyz"]==cp["xyz"] and
          r["velocity"][:2]==cp["speed_xy"] and r["clock_s"]==cp["task_s"],
          ("state",uid))
    check(r["applied_ns"]==[36,0,0] and r["impulse"]==36 and
          r["force_n"]==[180,0,0] and r["duration_ticks"]==10 and
          r["sampled_max_loads"][3]==0 and r["contact_12s"]["inactive_floor"]["first_s"] is None,
          ("force or floor",uid))
    success=r["outcome"]=="completed"
    check(r["outcome"] in OUTCOMES and r["elapsed_s"]>r["clock_s"] and
          r["terminal"]["task_s"]==r["elapsed_s"],("outcome",uid))
    if success:
        check(bool(r["placement"]) and all(r["placement"].values()) and r["elapsed_s"]<=900,
              ("placement",uid))
    d=read(diag)
    check(d["id"]==uid and d["summary_sha256"]==sha(sf) and
          d["script_sha256"]==script_hash("diagnostics.py") and d["progress_s"]==r["resumed_s"],
          ("diagnostics",uid))
    if verify_files:
        validate_fork(folder,r)
    contact=r["contact_12s"]
    data=dict(id=uid,seed=r["seed"],hz=r["hz"],material=r["material"],line=r["line"],
              mark=mark,offset_ticks=shift,action=action,outcome=r["outcome"],success=int(success),
              clock_s=r["clock_s"],elapsed_s=r["elapsed_s"],x_m=r["xyz"][0],y_m=r["xyz"][1],
              vx=r["velocity"][0],vy=r["velocity"][1],first_fall_s=r["first_fall_s"],
              shelf_s=contact["shelf"]["first_s"],wall_s=contact["wall"]["first_s"],
              tile_s=contact["tile"]["first_s"],protocol=r["protocol"],physics=r["physics"],
              pre_response=r["pre_response"],gate_sha256=r["gate_sha256"],
              trace_sha256=r["trace_sha256"],contacts_sha256=r["contacts_sha256"],
              terminal=r["terminal"]["digest"])
    data.update(d)
    return data


def validate_bank(rows):
    check(tuple(r["action"] for r in rows)==ACTIONS,"missing or duplicate responses")
    for key in ("physics","pre_response","gate_sha256","mark","seed","hz","material","offset_ticks"):
        check(len({r[key] for r in rows})==1,("different within bank",rows[0]["id"],key))
    return rows


def compare_dry_low(low,dry):
    for a,b in zip(low,dry,strict=True):
        for k in ("seed","hz","mark","offset_ticks","physics","action","x_m","y_m","vx","vy","clock_s"):
            check(a[k]==b[k],("mismatched materials",a["id"],k))
        # A differing state after the push is possible only after friction is engaged.
        if a["tile_s"] is None or a["tile_s"]>=.2:
            check(a["pre_response"]==b["pre_response"],("post-pulse state",a["id"]))
    return True


def assemble(root,mode,*,verify_files=False,partial=False):
    """Do not silently drop a protocol violation, incomplete record or individual failed action."""
    check(mode in ("timing","replication"),"unknown stage")
    development=mode=="timing"
    seeds=(1,) if development else SEEDS
    parents,rows,missing=[],[],[]
    for seed in seeds:
        for hz in RATES:
            active={}
            for mu in MATERIALS:
                uid=ident(seed,hz,mu)
                pf=root/"parents"/uid/"manifest.json"
                if partial and (not pf.exists() or read(pf)["status"]!="complete"):
                    missing.append([uid,"parent pending"])
                    continue
                meta,p,g=parent_info(root,seed,hz,mu)
                parents.append(meta)
                if verify_files:
                    validate_trace(pf.parent,p)
                if not meta["exact_replay"]:
                    reason=meta["outcome"] if meta["outcome"]!="completed" else "gate incomplete"
                    missing.append([uid,reason])
                    continue
                if verify_files:
                    validate_trace(root/"timing"/uid,g)
                active[mu]=(meta,p,g)
            if len(active)==2:
                ma,mb=[r[0] for r in active.values()]
                check(ma["near_physics"]==mb["near_physics"],("different pre-push state",seed,hz))
            pairs={}
            for mu,(meta,p,g) in active.items():
                if development:
                    markers=tuple("near" if j==0 else f"near{j:+03d}" for j in STRIDE)
                else:
                    markers=MARKS if mu=="low" else ("near",)
                for mark in markers:
                    uid=meta["id"]
                    if partial or len(active)<2:
                        counts=sum((root/"diagnostics-v2"/f"{uid}-nominal-{mark}-+36-{a}.json").exists()
                                   for a in ACTIONS)
                        if counts!=5:
                            missing.append([uid,mark,f"{counts}/5 diagnostics present"])
                            continue
                    bank=validate_bank([observe(root,meta,p,g,mark,a,verify_files=verify_files)
                                        for a in ACTIONS])
                    rows.extend(bank)
                    if mark.startswith("near"):
                        pairs[mu,mark]=bank
            for (mu,mark),bank in pairs.items():
                if mu=="low" and ("dry",mark) in pairs:
                    compare_dry_low(bank,pairs["dry",mark])
    check(len(rows)==len({r["id"] for r in rows}),"duplicate action id")
    if not missing:
        check(len(rows)==(140 if development else 800),"wrong design size")
    return parents,rows,missing
