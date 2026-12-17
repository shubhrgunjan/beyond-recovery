"""Compact force-direction evidence. No simulator required to verify the released table."""
from __future__ import annotations

import argparse
from collections import Counter
from statistics import mean

import numpy as np

from analysis import describe, grouped, load_csv
from evidence import DATA,RAW,WEB,check,export,export_csv,read,script_hash,sha

SIGNALS=("steps","first_s","last_s","opposed_steps","inverted_steps","shared_up_steps",
         "opposed_ns","first_opposed_s","max_penetration_m","peak_n","normal_ns",
         "signed_vertical_ns","balance_error_n")
SOURCES=("low-nominal-near-+36-continue","dry-nominal-near-+36-continue",
         "dry-nominal-near-04-+36-lateral_negative","dry-nominal-near-04-+36-continue")
SERIES=("t_s","sphere_z_m","floor_z_n","underside_z_n","external_z_n","constraint_z_n",
        "all_spheres_opposed_n")


def one(x,detail=False):
    uid=x["id"]
    f=RAW/"floor-audit"/("detail" if detail else "early")/(uid+".json")
    record=read(f)
    check(record["id"]==uid and record["script_sha256"]==script_hash("floor_audit.py")
          and record["protocol_sha256"]==script_hash("protocol-10.md")
          and record["summary_sha256"]==x["summary_sha256"] and record["full"] is detail,
          (uid,"force replay evidence"))
    n=x["hz"]
    a=record["measurements"]
    check((a is None)==(x["tile_s"] is None),"unexpected tile")
    if a is not None:
        check(abs(a["first_s"]-x["tile_s"])<1e-12 and a["steps"]==(round((a["last_s"]-a["first_s"])*n)+1)
              and 0<=a["opposed_steps"]<=a["inverted_steps"]<=a["steps"]
              and 0<=a["shared_up_steps"]<=a["steps"] and a["balance_error_n"]<1e-5
              and (a["opposed_steps"]>0)==(a["example"] is not None)
              and (detail or a["steps"]==n//5), (uid,"window"))
    r={key:x[key] for key in ("id","seed","hz","material","mark","action","success","outcome")}
    r.update({k:a[k] if a else None for k in SIGNALS})
    r.update(verified_frames=record["verified_frames"],verified_contacts=record["verified_contacts"],
             summary_sha256=x["summary_sha256"],replay_sha256=sha(f))
    return r,record["series"]


def stats(rows):
    events=[x for x in rows if x["opposed_steps"]]
    per_seed=grouped(rows,"seed")
    return dict(n=len(rows),loaded=sum(r["steps"] is not None for r in rows),
        inverted=sum(bool(r["inverted_steps"]) for r in rows),opposed=len(events),
        shared_up=sum(bool(r["shared_up_steps"]) for r in rows),
        net_down=sum((r["signed_vertical_ns"] or 0)<0 for r in rows),
        opposed_duration_ms=describe(x["opposed_steps"]*1000/x["hz"] for x in events),
        pressure_duration_per_seed=describe(sum((r["opposed_steps"] or 0)/r["hz"] for r in v)/len(v)
                                            for v in per_seed.values()),
        n_seeds=len(per_seed),seeds_affected=len({r["seed"] for r in events}),
        completed_if_opposed=sum(r["success"] for r in events),
        completed_total=sum(r["success"] for r in rows),
        n_contact_matches=sum(r["verified_contacts"] for r in rows),
        n_frame_matches=sum(r["verified_frames"] for r in rows),
        max_balance_error_n=max(r["balance_error_n"] or 0. for r in rows))


def summarize(rows):
    d={"all":stats(rows)}
    for (n,mat),g in sorted(grouped(rows,"hz","material").items()):
        d[f"{n}_{mat}"]=stats(g)
    pairs=Counter()
    for xy in grouped(rows,"seed","hz","mark","action").values():
        dry,low=sorted(xy,key=lambda r:r["material"])
        check((dry["material"],low["material"])==("dry","low"),"unmatched")
        flag=("both" if dry["opposed_steps"] and low["opposed_steps"] else
              "dry" if dry["opposed_steps"] else "low" if low["opposed_steps"] else "neither")
        pairs[flag]+=1
    return dict(groups=d,paired_opposition={k:pairs[k] for k in ("neither","dry","low","both")})


def picture(data):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle
    from matplotlib.ticker import FuncFormatter
    paper="#FAFAF6"
    ink="#132E39"
    gray="#415A67"
    teal="#006859"
    rust="#AD4020"
    plt.rcParams.update({"font.family":"DejaVu Sans","axes.spines.top":False,
        "axes.spines.right":False,"axes.spines.left":False,"axes.spines.bottom":False,
        "xtick.color":ink,"ytick.color":gray,"text.color":ink,"axes.labelcolor":gray,
        "svg.fonttype":"none","svg.hashsalt":"warehouse-loads"})
    t,z,up,down,ext,check_z,_=np.array(data).T
    i=int(np.flatnonzero(t==.6).item())
    check(abs(up[i]-933.19)<.01 and abs(down[i]+836.61)<.01 and abs(ext[i]-check_z[i])<1e-5,
          "illustrated sample")
    fig=plt.figure(figsize=(12.6,6.85),facecolor=paper)
    fig.text(.048,.922,"BEYOND RECOVERY     /     CONTACT AUDIT                                      1,600 Hz    •    LOW TRACTION",
             size=11,color=teal,fontweight="bold")
    fig.text(.045,.818,"The floor and tile squeezed the same toe",fontfamily="DejaVu Serif",size=26)
    fig.text(.047,.757,"One contact sphere on the right foot, 0.60 seconds after push onset. Upward force is positive.",
             color=gray,size=12.4)
    ax=fig.add_axes([.079,.212,.518,.463],facecolor=paper)
    ax.set_ylim(-1110,1160)
    ax.set_xlim(.44,.71)
    ax.set_yticks([-1000,-500,0,500,1000])
    ax.set_yticklabels(["−1,000","−500","0","+500","+1,000"])
    ax.tick_params(length=0,pad=8,labelsize=10)
    ax.set_xticks([.45,.50,.55,.60,.65,.70])
    ax.xaxis.set_major_formatter(FuncFormatter(lambda x,_:f"{x:.2f}"))
    ax.set_xlabel("Seconds after push onset",labelpad=10,size=11)
    ax.grid(axis="y",color="#D6DFDD",lw=.85)
    ax.axhline(0,color=gray,lw=.95)
    ax.axvline(.6,color=ink,lw=1.1,linestyle=(0,(2,3)))
    ax.plot(t,up,color=teal,lw=2.25)
    ax.plot(t,down,color=rust,lw=2.25)
    for f,c in ((up,teal),(down,rust)):
        ax.plot(.6,f[i],marker="o",ms=7,mec=paper,markeredgewidth=1.0,color=c)
    ax.text(.541,695,"Floor on toe",color=teal,size=11,fontweight="bold",ha="center")
    ax.text(.541,-594,"Underside on toe",color=rust,size=11,fontweight="bold",ha="center")
    fig.text(.046,.7,"Vertical force (N)",size=10.5,color=gray)
    ax=fig.add_axes([.642,.175,.332,.525],facecolor=paper)
    ax.set_aspect("equal")
    ax.set_xlim(-7.8,23)
    ax.set_ylim(-13.8,13)
    ax.axis("off")
    ax.fill_between([-7.5,5],0,10,color="#DCE5E5")
    ax.hlines([0,10],-7.5,5,color=gray,lw=1.5)
    ax.text(-1.25,7.05,"10 mm tile",ha="center",color=ink,size=11,fontweight="bold")
    ax.text(6.25,0,"Plane at 0 mm",color=gray,size=10.9,va="center")
    center=z[i]*1000
    ax.add_patch(Circle((-1.25,center),5,ec=ink,fc="#F4E2CD",lw=1.5))
    ax.plot(-1.25,center,marker="o",color=ink,ms=4.5)
    ax.annotate(f"Center {center:.2f} mm",(-1.25,center),(6.2,-5.1),color=ink,size=10.8,
                arrowprops=dict(arrowstyle="-",color=ink,lw=.8))
    for xy,tail,c in [((-3.3,3.4),(-3.3,-4.1),teal),((1.0,-8.8),(1.0,-2.0),rust)]:
        ax.annotate("",xy,tail,arrowprops=dict(arrowstyle="-|>",lw=2.6,color=c,mutation_scale=15))
    ax.text(6.25,6.9,f"Floor    +{up[i]:.0f} N",color=teal,size=11,fontweight="bold")
    ax.text(6.25,3.7,f"Tile       {down[i]:.0f} N",color=rust,size=11,fontweight="bold")
    ax.text(-1.25,-12.15,"5 mm radius",size=10.3,color=gray,ha="center")
    fig.text(.047,.05,"The force traces show two selected reactions. The drawing uses the recorded heights and sphere radius. Arrows indicate direction.",
             size=10.2,color=gray)
    for suffix in ("svg","png"):
        fig.savefig(WEB/f"figures/toe-forces.{suffix}",dpi=160,metadata={"Date":None} if suffix=="svg" else {})
    plt.close(fig)


def build(mode):
    data=[x for x in load_csv(DATA/f"{mode}.csv") if x["mark"].startswith("near")]
    check(len(data)==(140 if mode=="timing" else 400),mode)
    rows=[one(x)[0] for x in data]
    result=summarize(rows)
    export_csv(DATA/f"{mode}-floor.csv",rows)
    export(DATA/f"{mode}-floor.json",result)
    if mode=="timing":
        idx={x["id"]:x for x in data}
        detail=[one(idx["s001-1600-"+key],True) for key in SOURCES]
        export_csv(DATA/"floor-examples.csv",[x[0] for x in detail])
        series=detail[0][1]
        samples=[dict(zip(SERIES,line,strict=True)) for line in series if line[0]<=.72]
        export_csv(DATA/"toe-forces.csv",samples)
        picture([list(x.values()) for x in samples])
    print(mode,result["groups"]["all"],result["paired_opposition"])


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode",choices=("timing","replication"))
    build(**vars(ap.parse_args()))
