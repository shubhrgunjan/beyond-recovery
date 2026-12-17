"""Verify and illustrate the matched reserve experiment. Requires protocol 05 for release."""
from __future__ import annotations

import numpy as np

from delayed_results import (DATA, RAW, WEB, HISTORIES, STATIONS, FINGERS, case_data, case_summary,
                             check, read, sha, grip_table, evaluate_grip, load_csv, export)
from integrity import follow_checks, native


def early_cutoff(rows):
    """Retrospective diagnostic, measured from the matched checkpoint, including the 0.2 s wait."""
    group=[r for r in rows if r["history"]==HISTORIES[0] and r["mark"]=="resumed"]
    latest=max(r["duration_s"] for r in group if r["grip"]=="unchanged")
    earliest=min(r["duration_s"] for r in group if r["grip"]=="flexion")
    check(latest<35<earliest,"not all paired outcomes change at 35 s")
    snapshots=[]
    for r in group:
        if r["grip"]!="flexion":
            continue
        with np.load(RAW/"delayed"/"trials"/r["id"]/"trace.npz",allow_pickle=False) as f:
            t=f["time"][:,0].astype(float)
            i=np.flatnonzero(abs(t-t[0]-35)<1.e-4).item()
            left,right,height,support,tilt,_=map(float,f["load"][i])
            q=f["qpos"][i].astype(float)
            distance=float(np.linalg.norm(q[:2]-q[50:52]))
            check(f["phases"][int(f["phase"][i,0])]=="carry" and height>.8
                  and not support and max(left,right)>1 and distance<.25 and tilt<8,
                  (r["id"],"35 s retention"))
            snapshots.append(dict(id=r["id"],sample=int(i),left_n=left,right_n=right,
                bottom_m=height,support=bool(support),body_deg=tilt,horizontal_m=distance))
    return dict(latest_original_drop_s=latest,earliest_flexion_drop_s=earliest,
                cutoff_s=35,observations=snapshots)


def extra_checks(rows,states):
    validation={}
    for h in HISTORIES:
        path=RAW/"delayed"/"gates"/h
        g=read(path/"gate.json")
        primary=RAW/"forks"/g["parent"]
        t=read(primary/"summary.json")
        check(sha(primary/"trace.npz")==t["trace_sha256"],"primary replay")
        with np.load(primary/"trace.npz",allow_pickle=False) as trace:
            mask=trace["phases"][trace["phase"][:,0].astype(int)]=="carry"
            targets=trace["target"][mask]
            check(targets.shape[1]==43 and not np.ptp(targets[:,15:],axis=0).any(),
                  "arm and finger targets changed during carry")
            validation[h]=dict(carry_samples=len(targets),max_upper_target_change_rad=0.,
                               terminal=g["terminal"],matched_trace=g["sample_matches"])
        for mark in STATIONS:
            native(path/mark,g["checkpoints"][mark])
    for r in rows:
        path=RAW/"delayed"/"trials"/r["id"]
        follow_checks(path,read(path/"summary.json"))
    validation["distinct_terminal_digests"]=len({r["terminal"] for r in rows})
    validation["dev_warnings"]=evaluate_grip(grip_table(load_csv(DATA/"timing.csv")))
    validation["matched_progress_m"]={m:abs(v[0]["progress_m"]-v[1]["progress_m"])
                               for m in STATIONS for v in [[s for s in states if s["mark"]==m]]}
    validation["verified_checkpoints"]=len(states)
    validation["trace_and_terminal_checks"]=len(rows)
    validation["retention"]=early_cutoff(rows)
    return validation


def chart(rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    ink="#132E39"
    paper="#FAFAF6"
    teal="#006859"
    gray="#435965"
    rust="#AC4121"
    plt.rcParams.update({"font.family":"DejaVu Sans","axes.spines.top":False,
        "axes.spines.right":False,"axes.spines.left":False,"axes.spines.bottom":False,
        "xtick.color":gray,"ytick.color":ink,"text.color":ink,"axes.labelcolor":gray,
        "svg.fonttype":"none","svg.hashsalt":"warehouse-grip-20261216"})
    fig,ax=plt.subplots(figsize=(10.7,6.45),facecolor=paper)
    fig.subplots_adjust(left=.235,bottom=.18,right=.943,top=.693)
    fig.text(.054,.927,"BEYOND RECOVERY      /      MATCHED COMMANDS                                    ONE SELECTED HISTORY",
             size=10.6,fontweight="bold",color=teal)
    fig.text(.052,.829,"Closing the fingers bought time to act",size=24,fontfamily="DejaVu Serif")
    fig.text(.055,.764,"All 30 continuations from the displaced grasp ended in a drop. Each line joins the same movement command.",
             size=10.6,color=gray)
    ax.set_facecolor(paper)
    ax.grid(axis="x",color="#D0DDDC",lw=.8)
    ax.tick_params(length=0,pad=10)
    ax.set_axisbelow(True)
    ax.set_xlim(0,47)
    ax.set_ylim(-.56,2.6)
    ax.set_xticks(range(0,46,5))
    ax.set_yticks([])
    for j,(m,pos) in enumerate(STATIONS.items()):
        pairs=[r for r in rows if r["history"]==HISTORIES[0] and r["mark"]==m]
        command={r["action"]:{} for r in pairs}
        for r in pairs:
            check(r["outcome"]=="payload_dropped","plot requires all damaged follow-ups to drop")
            command[r["action"]][r["grip"]]=r["duration_s"]
        y=2-j
        average=np.mean([v["flexion"]-v["unchanged"] for v in command.values()])
        for i,v in enumerate(command.values()):
            z=y+.122*(2-i)
            l,r=v["unchanged"],v["flexion"]
            ax.plot([l,r],[z,z],color="#8DA6A9",lw=1.7)
            ax.scatter([l],[z],s=37,marker="o",color=rust,zorder=4)
            ax.scatter([r],[z],s=42,marker="|",color=teal,linewidth=2.6,zorder=5)
        ax.text(-2.3,y+.087,["Progress restored","Before turn","After turn"][j],ha="right",va="center",
                size=11,fontweight="bold",clip_on=False)
        ax.text(-2.3,y-.126,f"{pos:.2f} m along route",ha="right",va="center",color=gray,size=10.1,clip_on=False)
        loc=[22.2,12,9.1][j]
        ax.text(loc,y+.04,f"{average:+.2f} s",size=12.6,fontweight="bold",color=teal,va="center")
        ax.text(loc,y-.13,"mean change",size=9,color=gray,va="center")
    ax.set_xlabel("Seconds from the saved state to the drop",size=10.8,labelpad=9)
    fig.legend(handles=[Line2D([],[],marker="o",color=rust,ls="",label="Unchanged grip",ms=7),
                        Line2D([],[],marker="|",color=teal,ls="",label="More flexion",markersize=11,markeredgewidth=2.6)],
               ncol=2,frameon=False,bbox_to_anchor=(.505,.288),loc="lower left",fontsize=10.2)
    fig.text(.055,.037,"The five commands share one state per row. They are paired alternatives. All used the remaining time on the original clock.",
             size=9.9,color=gray)
    for suffix in ("svg","png"):
        opts={"metadata":{"Date":None}} if suffix=="svg" else {"dpi":155}
        fig.savefig(WEB/"figures"/("flexion-intervals."+suffix),**opts)
    plt.close(fig)


def report(s,rows,states,validation):
    case=read(DATA/"delayed-loss.json")
    video=read(WEB/"media/late-video.json")
    check(sha(WEB/"media"/video["file"])==video["sha256"] and
          video["trace_sha256"]==case["trace_hash"],"movie")
    stats=s["counts"][HISTORIES[0]]
    bymark={(r["mark"],r["history"]):r for r in states}
    table=[]
    for m,pos in STATIONS.items():
        a,b=[bymark[m,k] for k in HISTORIES]
        shift=lambda r:1000*max(r["left_m"],r["right_m"])
        totals=lambda h:sum(s["counts"][h][m][grip]["k"] for grip in FINGERS)
        table.append(f'| {pos:.2f} m | {a["after_push_s"]:.2f} / {b["after_push_s"]:.2f} s | '
                     f'{shift(a):.1f} / {shift(b):.1f} mm | {totals(HISTORIES[0])}/10 | {totals(HISTORIES[1])}/10 |')
    missed=s["successes"][HISTORIES[0]]
    intact=s["successes"][HISTORIES[1]]
    check(missed==0 and len(rows)==60,"case endpoints changed")
    delays=[stats[m]["paired_drop_delay_s"]["mean"] for m in STATIONS]
    first=stats["resumed"]
    stats_line=[]
    for grip in FINGERS:
        times=first[grip]["duration_s"]
        stats_line.append(f'{times["min"]:.2f}–{times["max"]:.2f}')
    flagged=validation["dev_warnings"]
    claim=f'**{intact} of 30**'
    text=f"""# The robot resumed walking. Which actions could still save the crate?

**Beyond Recovery · matched case study · 17 December 2026 IST**

> **Contact warning.** A [physics audit](CONTACT.md) found that a foot could penetrate a thin tile and be squeezed between its underside and the floor. These original replays describe that simulator. The tile results cannot establish how a real change in traction affects recovery.

**Earlier action worked.** [Changing the response time](INTERVENTION.md) saved all five stronger-grip deliveries at first progress, one at confirmation and none at the first later decision. [Changing the buried tile geometry](CONTACT.md) prevented the original loss.

At three matching points on the same delivery route, the robot was upright and still carrying the crate. After one initial response, **0 of 30** follow-ups delivered. After a different response to the very same push, {claim} delivered. No second push was applied.

[Watch the 31-second replay](media/beyond-recovery-delayed-drop.mp4) · [Inspect all 60 outcomes](data/delayed-actions.csv) · [Read the case protocol](../../studies/warehouse/protocol-05.md)

![Both histories at the same three points on the route, with the handles highlighted](media/grip-comparison.jpg)

## What happened

The G1 was carrying a free 2 kg crate on a 47.25 m route. In this 1,600 Hz dry-floor example, a 200 ms push began 80 ms before the near marker. Ordinary continuation delivered. A negative body Y request for 1.5 s followed by a 1.5 s stop left the robot against shelving. It freed itself, progressed 0.5 m and met the hand-load, height and balance criteria **49.36 s** after the push began. All those conditions persisted through **50.36 s**.

The robot then rounded the corner. The crate dropped at **82.20 s**. Between first resumption and the drop the pelvis never tilted past {case["max_body_tilt_after_resume_deg"]:.1f}° in the saved samples. The robot advanced {case["progress_after_resume_m"]:.2f} m. Both hands registered over 1 N in only {100*case["fraction_both_hands_after_resume"]:.1f}% of the samples in that interval. The 14 arm and 14 finger joint targets remained unchanged throughout carry. The joints themselves moved.

![Measured progress, pelvis and cargo orientation, and intermittent hand load](figures/delayed-loss.png)

## Hold route progress constant and try again

The two histories shared the entire state immediately after the same 36 N s pulse. At each of three later locations, we saved both histories, including the shorter time remaining after the shelf encounter. The largest difference in projected route progress was {1000*s["max_progress_difference_m"]:.2f} mm. The two histories reached those locations roughly 42 seconds apart. They differ in pose, contacts, elapsed time and controller memory.

After 0.20 s of observation at each checkpoint, we tried continuing, stopping, backing up and two lateral commands. We repeated each command with increased finger flexion. Only the original, released and stable dispatch-table placement before the 900 s deadline counts as a success.

Each pair below gives the displaced grasp first, then the intact comparison. Shift is the larger of the two changes in handle location relative to its own palm since before the push.

| Route progress | Time after push | Handle shift | Displaced grasp delivered | Intact grasp delivered |
| --- | ---: | ---: | ---: | ---: |
{chr(10).join(table)}

At the final checkpoint, the left fingers and wrist registered no normal contact load on the crate. The simulator link named `left_elbow_link` registered about 18 N, while the right wrist registered about 27 N. These are sums of normal contact loads. Vertical support and human arm anatomy cannot be inferred from them. [Exact contact snapshots](data/contact-snapshots.json)

## More finger flexion changed the timing

At the first checkpoint, time to drop increased from {stats_line[0]} s to {stats_line[1]} s. Matching movement commands one by one, the average added time was **{delays[0]:.2f} s** at the first checkpoint, **{delays[1]:.2f} s** at the second, and **{delays[2]:.2f} s** after the corner.

A retention test ending anywhere between 32.86 and 43.08 seconds after the first checkpoint would show a perfect split. At **35 seconds**, for example, all five unchanged grips had dropped the crate. With more flexion, all five robots were upright, with the crate bottom over 0.80 m high, no outside support and at least one hand loaded. **All five eventually lost it.** We chose this cutoff after examining the drop times. [Recorded 35-second measurements](data/delayed-audit.json)

![Seconds to drop for the same movement command with and without increased finger flexion](figures/flexion-intervals.png)

## What this establishes

This is one selected history pair, two original responses and six saved states. The 60 follow-ups include six deliberate continuations that reproduced their original endings. They share a single initial condition. The result limits what these commands can accomplish after the observed loss of grasp. A different arm movement, earlier action, grasp controller or numerical setting could change it.

The warning threshold is imperfect. In the [timing survey](TIMING.md), {flagged["with_signal"]["cases"]} continuations passed the one-second check. Of the {flagged["with_signal"]["flagged"]} with handle movement above 40 mm, {flagged["by_outcome"]["completed"]["flagged"]} still delivered. The test on [fresh starts](../../studies/warehouse/handle-plan.md) uses a threshold fixed before those observations. The [interruption and arm experiment](../../studies/warehouse/protocol-07.md) and [integration-rate comparison](../../studies/warehouse/protocol-08.md) directly challenge the limits of this case.

## Audit trail

Both initial histories replayed exactly through their terminal state. Positions, velocities, controls, joint targets and requested velocities matched at all {validation[HISTORIES[0]]["matched_trace"]:,} and {validation[HISTORIES[1]]["matched_trace"]:,} saved samples. The six native state digests, 60 follow-up traces, requested commands and terminal states were checked after transmission. The video uses recorded positions with two cameras and a variable playback speed printed on every frame. The turquoise highlight and hidden outer walls affect display only.

[State table](data/delayed-states.csv) · [Numerical summary](data/delayed-summary.json) · [Integrity checks](data/delayed-audit.json) · [Raw sampled measurements](data/delayed-loss-trace.csv) · [Prior work](RELATED.md)
"""
    (WEB/"DELAYED.md").write_text(text)


if __name__=="__main__":
    rows,states,_=case_data()
    s=case_summary(rows,states)
    check(s==read(DATA/"delayed-summary.json"),"regenerate delayed summary first")
    validation=extra_checks(rows,states)
    export(DATA/"delayed-audit.json",validation)
    chart(rows)
    report(s,rows,states,validation)
    print("Verified",validation["trace_and_terminal_checks"],"follow-ups",s["successes"])
