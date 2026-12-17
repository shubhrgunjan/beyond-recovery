"""Extract the long-delayed cargo loss from the timing survey. Produces a trace figure."""
from pathlib import Path
import numpy as np
from evidence import RAW,DATA,WEB,check,read,sha,export,export_csv
from diagnostics import arc

RUN="s001-1600-dry-nominal-near-04-+36-lateral_negative"
CONTROL="s001-1600-dry-nominal-near-04-+36-continue"


def series(name):
    p=RAW/"forks"/name
    s=read(p/"summary.json")
    check(sha(p/"trace.npz")==s["trace_sha256"] and s["id"]==name, "wrong source")
    route=read(RAW/"parents"/s["parent"]/"layout.json")["route"]
    d=read(RAW/"diagnostics-v2"/(name+".json"))
    check(d["summary_sha256"]==sha(p/"summary.json"),"summary mismatch")
    with np.load(p/"trace.npz") as f:
        q=f["qpos"].astype(float)
        t=f["time"][:,0].astype(float)
        sample=np.rint((t-t[0])*50)/50
        load=f["load"].astype(float)
        progress=arc(q[:,:2],f["phase"][:,1],route)
        shelf=f["contact_loads"][:,2].astype(float)
    w,x,y,z=q[:,53:57].T
    tilt=np.rad2deg(np.arccos(np.clip(1.-2*(x*x+y*y)/(w*w+x*x+y*y+z*z),-1.,1.)))
    check(np.all(np.isfinite(tilt)),"crate rotation")
    data=dict(t=sample,x=q[:,0],y=q[:,1],progress=progress,base_tilt=load[:,4],
              crate_tilt=tilt,bottom=load[:,2],left=load[:,0],right=load[:,1],
              both=(load[:,0]>1)&(load[:,1]>1),shelf=shelf)
    return s,d,data


def summarize():
    s,d,x=series(RUN)
    normal,md,y=series(CONTROL)
    check(s["pre_response"]==normal["pre_response"] and s["physics"]==normal["physics"],
          "different push")
    check(s["outcome"]=="payload_dropped" and normal["outcome"]=="completed","bad outcomes")
    rec=d["progress_s"]
    i=np.where(x["t"]==rec)[0].item()
    clean=x["t"]>=rec
    end=x["t"]<d["last_hand_s"]
    summary=dict(id=RUN,other=CONTROL,trace_hash=s["trace_sha256"],resumed_s=rec,
                 sustained_s=d["sustained_s"],first_fall_s=s["first_fall_s"],
                 last_shelf_sample_s=float(max(x["t"][x["shelf"]>1])),
                 last_hand_s=d["last_hand_s"],drop_s=float(x["t"][-1]),
                 progress_after_resume_m=float(x["progress"][-1]-x["progress"][i]),
                 max_body_tilt_after_resume_deg=float(max(x["base_tilt"][clean])),
                 fraction_both_hands_after_resume=float(x["both"][clean&end].mean()),
                 final_body_tilt_deg=float(x["base_tilt"][-1]),final_bottom_m=float(x["bottom"][-1]),
                 other_elapsed_s=normal["elapsed_s"],snapshots=[])
    for t in (0,5,44.76,49.36,50.36,55,60,65,70,75,80,81.8,82.2):
        j=np.argmin(abs(x["t"]-t))
        summary["snapshots"].append({k:round(float(v[j]),5) for k,v in x.items()})
    export(DATA/"delayed-loss.json",summary)
    export_csv(DATA/"delayed-loss-trace.csv",[
      {k:round(float(v[j]),6) for k,v in x.items()} for j in range(len(x["t"]))])
    return summary,x


def chart(summary,x):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    from matplotlib.ticker import MultipleLocator
    ink="#122F39"
    dim="#3F5761"
    green="#006E62"
    rust="#A9401C"
    paper="#FBFBF7"
    plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"text.color":ink,
        "axes.labelcolor":dim,"axes.spines.top":False,"axes.spines.right":False,
        "axes.spines.left":False,"axes.spines.bottom":False,"xtick.color":dim,
        "ytick.color":dim,"svg.fonttype":"none","svg.hashsalt":"warehouse-delayed-case"})
    fig,axes=plt.subplots(3,1,figsize=(11,7.4),sharex=True,
          gridspec_kw=dict(height_ratios=[.92,1.07,.83]),facecolor=paper)
    fig.subplots_adjust(left=.101,right=.942,top=.775,bottom=.16,hspace=.30)
    t=x["t"]
    resume=summary["resumed_s"]
    final=summary["drop_s"]
    fig.text(.067,.945,"BEYOND RECOVERY     /     G1 WAREHOUSE                                    ONE SIMULATED DELIVERY    •    1,600 Hz",
             color=green,size=10,fontweight="bold")
    fig.text(.064,.873,"The crate fell 32.84 seconds after walking resumed",size=23.5,fontfamily="DejaVu Serif")
    fig.text(.067,.83,"The robot advanced another 3.60 m along its route and stayed upright. Its grip became intermittent.",size=12,color=dim)
    for ax in axes:
        ax.set_facecolor(paper)
        ax.axvspan(resume,final,color="#E0F0EB",lw=0,zorder=0)
        ax.set_axisbelow(True)
        ax.grid(axis="y",color="#C4D5D2",lw=.7)
        ax.tick_params(length=0,pad=5)
        ax.axvline(resume,color=green,ls="--",lw=1.)
        ax.axvline(final,color=rust,ls="--",lw=1.)
        ax.set_xlim(0,83)
    a,b,c=axes
    a.plot(t,x["progress"]-x["progress"][0],lw=2.0,color=ink)
    a.plot([resume,final],[.50544,4.10586],"o",color=green,ms=5)
    a.set_ylim(-.5,5.)
    a.set_yticks([0,2,4])
    a.set_title("Route progress since the push  (m)",size=11.5,loc="left",pad=5,fontweight="bold")
    a.text(resume+1,4.2,"49.36 s   Resumed",color=green,va="center",fontsize=10.2)
    a.text(2,2.6,"Contact with shelving",color=dim,size=10.2)
    a.annotate("",(summary["last_shelf_sample_s"],2.69),(22.5,2.69),
               arrowprops={"arrowstyle":"->","color":dim,"lw":.9})
    b.plot(t,x["crate_tilt"],lw=1.65,color=rust,label="Crate")
    b.plot(t,x["base_tilt"],lw=1.6,color=green,label="Robot pelvis")
    b.set_title("Tilt from vertical  (degrees)",size=11.5,loc="left",pad=6,fontweight="bold")
    b.set_ylim(-3,107)
    b.set_yticks([0,30,60,90])
    b.legend(frameon=False,ncol=2,loc="upper left",bbox_to_anchor=(.003,1.045),fontsize=10.4)
    b.text(80,89,"82.20 s   Dropped",ha="right",color=rust,size=10.3)
    # A trailing window uses wall-clock time, not a fixed number of samples.
    right=np.searchsorted(t,t,side="right")
    left=np.searchsorted(t,t-1+1e-8,side="right")
    counts=np.r_[0,x["both"].astype(int).cumsum()]
    pct=100.*(counts[right]-counts[left])/(right-left)
    c.plot(t,pct,color=ink,lw=1.6)
    c.set_yticks([0,50,100])
    c.set_ylim(-4,106)
    c.set_title("Samples with both hands loaded over 1 N in the previous second  (%)",size=11.5,
                loc="left",pad=7,fontweight="bold")
    c.xaxis.set_major_locator(MultipleLocator(10))
    c.set_xlabel("Seconds after the push began",labelpad=6)
    fig.text(.067,.055,"Dry tiles, nominal line, onset 80 ms before the marker, negative body Y response. The ordinary response delivered.",size=10,color=dim)
    fig.text(.067,.028,"Green shading begins at the first loaded 0.5 m of progress. Hand load is a contact measure. This case was selected after inspection.",size=9.6,color=dim)
    dest=WEB/"figures"
    dest.mkdir(exist_ok=True)
    fig.savefig(dest/"delayed-loss.png",dpi=158)
    fig.savefig(dest/"delayed-loss.svg",metadata={"Date":None})
    plt.close(fig)


if __name__=="__main__":
    summary,x=summarize()
    chart(summary,x)
    print({k:v for k,v in summary.items() if k!="snapshots"})
