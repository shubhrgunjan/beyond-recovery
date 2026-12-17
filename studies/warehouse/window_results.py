"""Check interrupted response banks at 100 ms intervals after the first progress signal."""
from __future__ import annotations

from collections import Counter
import numpy as np

from analysis import grouped
from controls import ACTIONS,RATE
from evidence import (DATA,RAW,WEB,OUTCOMES,check,export,export_csv,read,script_hash,sha,verify_stamp)
from grasp import delta
from integrity import follow_checks,native
from load_checks import load,placed,targets
from rate_evidence import verify_transfer
from support_results import model
from window_design import ANCHORS,PLAN,RATES,SOURCES,SPLITS,reuse,roster,uid

ROOT=RAW/"window"
ORIGIN="s001-1600-dry"
INPUTS=("checkpoint","decision","mark","original","reused","deep_outcome","scale")
INTS=("tick","loaded_steps","index")


def read_rows(path):
    return load(path,fields=INPUTS,ints=INTS)


def gates():
    gf=ROOT/"gates"/"gate.json"
    g=read(gf)
    af=RAW/"interrupt"/"gates"/"gate.json"
    bf=RAW/"delayed"/"gates"/"lateral_negative"/"gate.json"
    df=RAW/"delayed"/"trials"/"lateral_negative--resumed--flexion--continue"/"summary.json"
    a,b,d=read(af),read(bf),read(df)
    parent=RAW/"forks"/a["parent"]/"summary.json"
    orig=read(parent)
    verify_stamp(g,PLAN,"decision grid")
    expected=dict(t2468=a["checkpoints"]["t2468"]["digest"],t2518=a["checkpoints"]["t2518"]["digest"],
                  t2529=b["checkpoints"]["resumed"]["digest"],t2539=d["pre_response"])
    check(g["runner"]=={k:script_hash(k) for k in SOURCES} and g["terminal"]==orig["terminal"]["digest"]
          and g["model"]==orig["model"] and g["primary_sha256"]==a["primary_sha256"]==sha(parent)
          and g["interrupt_sha256"]==sha(af) and g["delayed_sha256"]==sha(bf)
          and g["matched_sha256"]==sha(df) and g["expected"]=={k[1:]:v for k,v in expected.items()}
          and set(g["checkpoints"])=={f"t{k}" for k in SPLITS},"grid anchors")
    rows=[]
    for tick in SPLITS:
        m=f"t{tick}"
        c=g["checkpoints"][m]
        meta=native(gf.parent/m,c)
        targets(np.array([meta["controller"]["target"]["data"][-14:]]))
        check((m not in expected or c["digest"]==expected[m])
              and c["tick_after_push"]==tick and abs(c["task_s"]-orig["clock_s"]-tick/RATE)<1.e-6
              and c["tick"]==a["checkpoints"]["t2468"]["tick"]+(tick-2468)*32
              and np.array_equal(delta(a["reference"],c["handles"]),c["shift_m"]), (m,"start state"))
        rows.append(dict(mark=m,tick=tick,time_s=tick/RATE,delay_s=(tick-2468)/RATE,clock_s=c["task_s"],
                    body_deg=c["body_deg"],crate_deg=c["crate_deg"],left_n=c["hand_n"]["left"],
                    right_n=c["hand_n"]["right"],left_m=c["shift_m"][0],right_m=c["shift_m"][1],
                    bottom_m=c["bottom_m"],progress_m=c["progress_m"],decision=c["digest"],
                    physics=c["physical_digest"],gate_sha256=sha(gf)))
    return rows


def observation(key,deep=False):
    tick,hz,grip,action=key
    name=uid(*key)
    folder=ROOT/("deep" if deep else "trials")/name
    record=folder/"summary.json"
    r=read(record)
    verify_stamp(r,PLAN,name)
    gate=ROOT/"gates"/"gate.json"
    g=read(gate)
    c=g["checkpoints"][f"t{tick}"]
    check(r["runner"]=={f:script_hash(f) for f in SOURCES} and r["gate_sha256"]==sha(gate) and
          r["setting"]==("deep" if deep else "original") and r["id"]==name and
          r["original"]==c["digest"] and r["clock_s"]==c["task_s"] and r["tick_after_push"]==tick and
          r["hz"]==hz and r["grip"]==grip and r["action"]==action and r["additional_impulse_ns"]==0
          and r["delay_s"]==0 and r["outcome"] in OUTCOMES and
          r["elapsed_s"]==r["terminal"]["task_s"] and r["duration_s"]==r["elapsed_s"]-r["clock_s"] and
          (r["first_tile_s"] is None)==(r["loaded_steps"]==0)==(r["peak_tile_n"]==0),"intervention")
    p=read(RAW/"parents"/ORIGIN/"manifest.json")
    to=read(RAW/"parents"/f"s001-{hz}-dry"/"manifest.json")
    terminal=read(folder/"terminal"/"recovery-checkpoint.json")
    placed(terminal,r["outcome"],r["elapsed_s"])
    if deep:
        model(r["support"],"deep")
        check(r["support"]["original_model"]==to["model"] and r["support"]["model"]==r["model"],"deep model")
    else:
        check(r["model"]==to["model"] and r["support"] is None,"native condition")
    if hz==800:
        criteria=terminal["task_state"]["mission"].get("placement",{}).get("criteria")
        verify_transfer(dict(r,design=r["transfer"],model=to["model"],placement=criteria),p,c,gate,to)
        check(r["physics"]==r["transfer"]["target_physics"],"different transferred state")
    else:
        check(r["transfer"] is None and r["physics"]==c["physical_digest"] and
              (deep or r["checkpoint"]==c["digest"]),"native state")
    match=None if deep else reuse(*key)
    if match:
        prior=RAW/match[0]/"trials"/match[1]/"summary.json"
        old=read(prior)
        check(r["prior_sha256"]==sha(prior) and old["id"]==match[1]==r["reused"]
              and old.get("decision",old.get("pre_response"))==c["digest"]
              and old["terminal"]==r["terminal"] and old["outcome"]==r["outcome"],"unchanged endpoint")
    else:
        check(r["reused"] is None,"unexpected reuse")
    follow_checks(folder,r,delay=0)
    with np.load(folder/"trace.npz") as tr:
        targets(tr["target"][:51,29:],start=0 if grip=="flexion" else None)
        check(r["loaded_steps"] or not tr["contact_loads"][1:,0].any(),"substep discrepancy")
        peak=float(tr["contact_loads"][:,2].max())
    extra=observation(key,True) if not deep and r["loaded_steps"] else None
    return dict(**{k:r[k] for k in ("id","setting","hz","grip","action","original","checkpoint","physics",
                "clock_s","outcome","duration_s","elapsed_s","first_tile_s","loaded_steps","peak_tile_n",
                "model","reused","gate_sha256","trace_sha256")},tick=tick,time_s=tick/RATE,
                delay_s=(tick-2468)/RATE,success=int(r["outcome"]=="completed"),
                terminal=r["terminal"]["digest"],peak_sampled_shelf_n=peak,
                prior_sha256=r.get("prior_sha256"),summary_sha256=sha(record),
                deep_outcome=extra["outcome"] if extra else None,deep_sha256=extra["summary_sha256"] if extra else None)


def switches(values):
    """Count adjacent switches only. Zero to nonzero is a direct return of available actions."""
    adjacent=list(zip(values,values[1:]))
    return dict(increases=sum(a<b for a,b in adjacent),decreases=sum(a>b for a,b in adjacent),
                same=sum(a==b for a,b in adjacent),zero_to_positive=sum(a==0 and b>0 for a,b in adjacent),
                positive_to_zero=sum(a>0 and b==0 for a,b in adjacent))


def summarize(gates,rows):
    grid={r["tick"]:r for r in gates}
    check(len(grid)==len(gates)==16 and set(grid)==set(SPLITS),"state roster")
    ix={r["id"]:r for r in rows}
    check(len(ix)==len(rows)==190 and set(ix)=={uid(*key) for key in roster()},"action roster")
    anchors={r["id"]:r for f in ("interrupt-actions.csv","delayed-actions.csv")
             for r in read_rows(DATA/f)}
    for key in roster():
        t,h,k,a=key
        r=ix[uid(*key)]
        c=grid[t]
        match=reuse(*key)
        check((t,h,k,a)==tuple(r[v] for v in ("tick","hz","grip","action")) and r["clock_s"]==c["clock_s"]
              and r["gate_sha256"]==c["gate_sha256"] and r["original"]==c["decision"]
              and r["outcome"] in OUTCOMES and int(r["outcome"]=="completed")==r["success"]
              and r["reused"]==(match[1] if match else None) and r["setting"]=="original" and
              (h!=1600 or (r["checkpoint"]==c["decision"] and r["physics"]==c["physics"])) and
              bool(r["deep_outcome"])==bool(r["loaded_steps"]),"condition")
        if match:
            x=anchors[match[1]]
            check(x["summary_sha256"]==r["prior_sha256"] and x["outcome"]==r["outcome"]
                  and x["terminal"]==r["terminal"],"shared result")
    cells=grouped(rows,"tick","hz")
    check(all(len({(r["checkpoint"],r["physics"],r["model"]) for r in v})==1 for v in cells.values()),
          "decision mismatch")
    table=[]
    for grip in ("flexion","unchanged"):
        for tick in (SPLITS if grip=="flexion" else ANCHORS):
            commands={h:{a:ix[uid(tick,h,grip,a)]["success"] for a in ACTIONS} for h in RATES}
            intersection={a:min(commands[h][a] for h in RATES) for a in ACTIONS}
            union={a:max(commands[h][a] for h in RATES) for a in ACTIONS}
            table.append(dict(tick=tick,grip=grip,time_s=tick/RATE,delay_s=(tick-2468)/RATE,
                     k800=sum(commands[800].values()),k1600=sum(commands[1600].values()),
                     common=sum(intersection.values()),either=sum(union.values()),
                     lost_when_coarser=sum(commands[1600][a]>commands[800][a] for a in ACTIONS),
                     gained_when_coarser=sum(commands[1600][a]<commands[800][a] for a in ACTIONS),
                     **{a:intersection[a] for a in ACTIONS}))
    v=table[:len(SPLITS)]
    result=dict(starts=1,states=len(grid),trials=len(rows),reused=sum(bool(r["reused"]) for r in rows),
                outcomes=dict(Counter(r["outcome"] for r in rows)),earlier=table[0],one_second=table[10],
                last=table[15],tiles=sum(r["loaded_steps"]>0 for r in rows),
                changed_in_deep=[r["id"] for r in rows if r["deep_outcome"] and r["outcome"]!=r["deep_outcome"]],
                sampled_shelf=sum(r["peak_sampled_shelf_n"]>.001 for r in rows),
                lost_when_coarser=sum(r["lost_when_coarser"] for r in v),
                gained_when_coarser=sum(r["gained_when_coarser"] for r in v),
                changes={k:switches([r[k] for r in v]) for k in ("k800","k1600","common",*ACTIONS)},
                success={str(h):sum(r["success"] for r in rows if r["hz"]==h and r["grip"]=="flexion")
                         for h in RATES},common=sum(r["common"] for r in v),
                unchanged=sum(r["success"] for r in rows if r["grip"]=="unchanged"))
    for h in RATES:
        result["changes"][str(h)]={a:switches([ix[uid(k,h,"flexion",a)]["success"] for k in SPLITS])
                                  for a in ACTIONS}
    return table,result


def build():
    states=gates()
    rows=[observation(k) for k in roster()]
    table,result=summarize(states,rows)
    for k,v in (("states",states),("actions",rows),("times",table)):
        f=DATA/f"window-{k}.csv"
        export_csv(f,v)
        if k!="times":
            check(read_rows(f)==v,"timing table round trip")
    export(DATA/"window-summary.json",result)
    print(result)


if __name__=="__main__":
    build()
