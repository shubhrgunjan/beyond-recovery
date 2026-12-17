"""Descriptive checks for interpreting the prospectively paired measurements.

These additional breakdowns were chosen during data collection. Only protocol 04
and the previously declared addendum define the primary and planned tests.
"""
from __future__ import annotations

from collections import Counter
from itertools import combinations
from statistics import mean
import numpy as np

from analysis import (ACTIONS, DATA, MATERIALS, OUTCOMES, RATES, SEEDS, banks, check,
                      describe, export, export_csv, grouped, load_csv, paired, read)
from evidence import script_hash


def direction(v,mu,rule):
    fixed=rule[mu]["all"]["action"]
    commands={}
    for a in ACTIONS:
        n=sum(bool(r["continue"]) for r in v)
        with_room=[r for r in v if r["k"] and not r["continue"]]
        rescued=sum(r[a] for r in with_room)
        sacrificed=sum(not r[a] and r["continue"] for r in v)
        check(n+rescued-sacrificed==sum(r[a] for r in v),"response decomposition")
        commands[a]=dict(delivered=n+rescued-sacrificed,rescued=rescued,forfeited=sacrificed)
    return dict(n=len(v),ordinary=sum(r["continue"] for r in v),no_options=sum(r["k"]==0 for r in v),
                rescue_possible=sum(r["k"]>0 and not r["continue"] for r in v),fixed_action=fixed,
                fixed=commands[fixed],commands=commands,
                sole_success={a:sum(r["k"]==1 and r[a] for r in v) for a in ACTIONS},
                histogram=[sum(r["k"]==j for r in v) for j in range(6)],
                same_outcome={a+" & "+b:sum(r[a]==r[b] for r in v) for a,b in combinations(ACTIONS,2)})


def summarize(rows,rule):
    # Compute a second set of summaries without relying on any figure labels or PDF.
    b=banks(rows)
    near=[r for r in b if r["mark"]=="near"]
    out=dict(actions={},groups={},by_rate={},pair_outcomes={},sensitivity={})
    for mu in MATERIALS:
        out["actions"][mu]=direction([r for r in near if r["material"]==mu],mu,rule)
    for (mu,mark),v in grouped(rows,"material","mark").items():
        d=Counter(r["outcome"] for r in v)
        out["groups"][f"{mu}_{mark}"]=dict(n=len(v),states=len(v)//5,
             outcomes={k:d[k] for k in OUTCOMES},contact_12s={k:sum(r[k+"_s"] is not None for r in v)
                    for k in ("tile","wall","shelf")},
             physical_failures=d["payload_dropped"]+d["robot_fell"],
             successes_after_fall=sum(r["success"] and r["first_fall_s"] is not None for r in v),
             sustained_then_failed=sum(r["sustained_s"] is not None and not r["success"] for r in v))
    pairings=grouped([r for r in rows if r["mark"]=="near"],"seed","hz","action")
    matched=[]
    for key,v in sorted(pairings.items()):
        if len(v)!=2:
            continue
        a,b=sorted(v,key=lambda r:r["material"])
        check((a["material"],b["material"])==("dry","low") and a["physics"]==b["physics"],key)
        matched.append((a,b))
    for k in OUTCOMES:
        out["pair_outcomes"][k]=dict(Counter(b["outcome"] for a,b in matched if a["outcome"]==k))
    for rate in RATES:
        pairs=[(a,b) for a,b in matched if a["hz"]==rate]
        out["by_rate"][str(rate)]=dict(n=len(pairs),dry_only=sum(a["success"]>b["success"] for a,b in pairs),
            low_only=sum(a["success"]<b["success"] for a,b in pairs),
            equal=sum(a["success"]==b["success"] for a,b in pairs))
    records=[]
    for (seed,hz),v in sorted(grouped(near,"seed","hz").items()):
        if len(v)!=2:
            continue
        dry,low=sorted(v,key=lambda r:r["material"])
        summary=dict(seed=seed,hz=hz,dry_k=dry["k"],low_k=low["k"],dry_minus_low=dry["k"]-low["k"])
        # The most pessimistic credit allocation to deadlines and placements for
        # the hypothesized contrast gives all such low-traction cases a success.
        for m,cell in (("dry",dry),("low",low)):
            summary[m+"_administrative"]=sum(cell[a+"_label"] in ("placement_failed","task_timeout")
                                             for a in ACTIONS)
        summary["lower_delivery_diff"]=summary["dry_minus_low"]-summary["low_administrative"]
        summary["upper_delivery_diff"]=summary["dry_minus_low"]+summary["dry_administrative"]
        summary["both_relaxed"]=summary["lower_delivery_diff"]+summary["dry_administrative"]
        records.append(summary)
    balanced=[v for v in grouped(records,"seed").values() if len(v)==2]
    for metric in ("lower_delivery_diff","upper_delivery_diff","both_relaxed"):
        out["sensitivity"][metric]=paired([mean(r[metric] for r in v) for v in balanced],planned=len(SEEDS))
    out["direction_by_seed"]=dict(
        both_positive=sum(min(r["dry_minus_low"] for r in v)>0 for v in balanced),
        both_negative=sum(max(r["dry_minus_low"] for r in v)<0 for v in balanced),
        opposite=sum(min(r["dry_minus_low"] for r in v)<0<max(r["dry_minus_low"] for r in v)
                     for v in balanced),
        tied_either=sum(any(r["dry_minus_low"]==0 for r in v) for v in balanced))
    return out,records


def plot(rows):
    """Show all response counts, including numerical reversals and route controls."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap,BoundaryNorm
    from matplotlib.patches import Rectangle
    paper="#FAFAF6"
    ink="#132E39"
    gray="#415A67"
    teal="#006859"
    rust="#AD4020"
    plt.rcParams.update({"font.family":"DejaVu Sans","axes.spines.top":False,
        "axes.spines.right":False,"axes.spines.left":False,"axes.spines.bottom":False,
        "xtick.color":ink,"ytick.color":gray,"text.color":ink,"axes.labelcolor":gray,
        "svg.fonttype":"none","svg.hashsalt":"warehouse-20-starts"})
    fig=plt.figure(figsize=(12.6,7.5),facecolor=paper)
    fig.text(.055,.932,"BEYOND RECOVERY    /    FRESH STARTS                                20 STARTS    •    TWO INTEGRATION RATES",
             color=teal,size=11,fontweight="bold")
    fig.text(.052,.838,"Which commands can still deliver?",fontfamily="DejaVu Serif",size=26)
    fig.text(.055,.785,"Each number counts successful responses out of five. Compare the two middle rows within each block.",
             size=12,color=gray)
    b=banks(rows)
    ix={(r["seed"],r["hz"],r["material"],r["mark"]):r for r in b}
    palette=["#AD4020","#F7D5C4","#F0E9D8","#D0E7DD","#7EBFAC","#006859"]
    labels=["Before  ·  low","Near  ·  low","Near  ·  dry","Past  ·  low"]
    pairs=[("low","approach"),("low","near"),("dry","near"),("low","past")]
    for j,hz in enumerate(RATES):
        top=.674-j*.307
        ax=fig.add_axes([.205,top-.183,.745,.183],facecolor=paper)
        ax.set_xlim(-.5,19.5)
        ax.set_ylim(3.5,-.5)
        ax.tick_params(length=0,pad=6)
        ax.set_yticks(range(4),labels=labels,size=10.5)
        ax.set_xticks(range(20),labels=SEEDS,size=9.6)
        ax.xaxis.tick_top()
        fig.text(.055,top+.021,f"{hz:,} Hz",size=12,fontweight="bold",color=teal)
        for col,seed in enumerate(SEEDS):
            for row,(mu,mark) in enumerate(pairs):
                cell=ix.get((seed,hz,mu,mark))
                n=cell["k"] if cell else None
                fill=palette[n] if n is not None else "#E3E9EA"
                ax.add_patch(Rectangle((col-.5,row-.5),1.,1.,facecolor=fill,edgecolor=paper,lw=2.1))
                s=str(n) if n is not None else "–"
                if n==0 and not cell["physical_zero"]:
                    s="0*"
                ax.text(col,row,s,ha="center",va="center",size=10.6,fontweight="bold",
                        color="white" if n in (0,5) else ink)
        ax.axhline(.5,color=ink,lw=1.0)
        ax.axhline(2.5,color=ink,lw=1.0)
    fig.text(.055,.111,"A column is the same starting perturbation at both rates. The gait can differ between rates. Dry and low share the near state within a rate.",
             color=gray,size=10.1)
    fig.text(.055,.065,"0 means all five ended in a fall or a drop. 0* includes another reason. A dash marks an unavailable comparison.",color=gray,size=10.1)
    from evidence import WEB
    fig.savefig(WEB/"figures"/"paired-starts.png",dpi=155)
    fig.savefig(WEB/"figures"/"paired-starts.svg",metadata={"Date":None})
    plt.close(fig)


if __name__=="__main__":
    v=load_csv(DATA/"replication.csv")
    result,recs=summarize(v,read(DATA/"timing-summary.json")["rules"])
    export(DATA/"replication-details.json",result)
    export_csv(DATA/"replication-sensitivity.csv",recs)
    plot(v)
    print(result["direction_by_seed"])
