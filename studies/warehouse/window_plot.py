"""Show the complete time probe on the selected carry without interpolating between tests."""
from pathlib import Path
import csv
import numpy as np

from controls import ACTIONS
from arm_design import TICKS
from evidence import DATA,WEB,check,read,export_csv


def window():
    with (DATA/"interrupt-times.csv").open() as f:
        table=list(csv.DictReader(f))
    with (DATA/"delayed-actions.csv").open() as f:
        later=list(csv.DictReader(f))
    with (DATA/"delayed-states.csv").open() as f:
        states=list(csv.DictReader(f))
    state=next(x for x in states if x["history"]=="lateral_negative" and x["mark"]=="resumed")
    result=[]
    for grip in ("unchanged","flexion"):
        members=[x for x in table if x["grip"]==grip]
        check([round(float(x["after_push_s"])*50) for x in members]==list(TICKS),"timing")
        for row in members:
            result.append(dict(grip=grip,decision_s=float(row["after_push_s"]),k=int(row["k"]),
                               **{a:row[a] for a in ACTIONS}))
        delayed=[x for x in later if x["history"]=="lateral_negative" and x["mark"]=="resumed" and x["grip"]==grip]
        check(len(delayed)==5 and len({x["pre_response"] for x in delayed})==1,"delayed controls")
        result.append(dict(grip=grip,decision_s=round(float(state["after_push_s"])+.2,2),
                           k=sum(int(x["success"]) for x in delayed),**{x["action"]:x["outcome"] for x in delayed}))
    check(all(row["k"]==sum(row[a]=="completed" for a in ACTIONS) for row in result),"outcomes")
    return result


def plot(rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    paper="#FAFAF6"
    ink="#132E39"
    gray="#415A67"
    teal="#006859"
    rust="#AD4020"
    cmap={"completed":teal,"payload_dropped":"#F7D5C4","robot_fell":"#CFD9E2",
          "task_timeout":"#EADFB8","placement_failed":"#ECD8EC"}
    symbol=dict(completed="✓",payload_dropped="D",robot_fell="F",task_timeout="T",placement_failed="M")
    plt.rcParams.update({"font.family":"DejaVu Sans","text.color":ink,"svg.fonttype":"none",
                         "svg.hashsalt":"window-study"})
    fig=plt.figure(figsize=(13,7.15),facecolor=paper)
    fig.text(.046,.933,"BEYOND RECOVERY     /     ONE SIMULATED CARRY                                  ORIGINAL TILE CONTACTS",
             color=teal,size=11,fontweight="bold")
    fig.text(.044,.845,"When did a change of grip still help?",fontfamily="DejaVu Serif",size=25.5)
    fig.text(.046,.785,"Each column starts from the same saved history. Columns are equally spaced. Read the labels for elapsed time since the push.",
             size=11.2,color=gray)
    ax=fig.add_axes([.042,.135,.924,.605])
    ax.axis("off")
    ax.set_xlim(-2.9,16.25)
    ax.set_ylim(0,15.65)
    ax.add_patch(Rectangle((12.94,.13),3.08,15.4,color="#F4E6CC"))
    for j,(grip,label) in enumerate((("unchanged","Original grip"),("flexion","More flexion"))):
        block=[x for x in rows if x["grip"]==grip]
        y=13.7-7.25*j
        ax.text(-2.76,y+.28,label,fontsize=11.5,fontweight="bold",color=teal,va="center")
        for k,command in enumerate(("Continue","Stop","Backstep","Body +Y","Body −Y")):
            ax.text(-2.7,y-.69-k,command,fontsize=10.7,va="center")
        for i,r in enumerate(block):
            if j==0:
                ax.text(i+.47,14.94,f"{r['decision_s']:g}",fontsize=9.9,ha="center",va="center",
                        color=rust if i>=13 else gray,fontweight="bold" if i>=13 else "normal")
            ax.text(i+.47,y+.24,str(r["k"]),fontsize=11.8,fontweight="bold",ha="center",va="center")
            for k,a in enumerate(ACTIONS):
                outcome=r[a]
                ax.add_patch(Rectangle((i,y-1.14-k),.94,.9,fc=cmap[outcome]))
                ax.text(i+.47,y-.69-k,symbol[outcome],fontsize=10.7,ha="center",va="center",
                        color="white" if outcome=="completed" else ink)
    ax.text(-2.76,14.94,"Decision time (s)",fontsize=10.7,color=gray,va="center")
    fig.text(.046,.099,"✓  Delivered       D  Drop       F  Fall       T  Timeout       M  Missed placement        Bold counts give deliveries out of five.",
             fontsize=10.9,color=gray)
    fig.text(.046,.049,"The last three tests begin at first progress, confirmation after one second and the first later response. The original carry involved a trapped toe.",
             fontsize=10.1,color=gray)
    for ext in ("svg","png"):
        fig.savefig(WEB/f"figures/response-window.{ext}",dpi=143,metadata={"Date":None} if ext=="svg" else {})
    plt.close(fig)


if __name__=="__main__":
    records=window()
    export_csv(DATA/"response-window.csv",records)
    plot(records)
