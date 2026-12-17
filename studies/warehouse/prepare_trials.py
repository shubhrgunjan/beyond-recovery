"""Native experiments with decisions taken strictly before a disturbance. See protocol 06."""
from __future__ import annotations

import argparse
from pathlib import Path
import math
import time

from controls import ACTIONS, PUSH_TICKS, line_command
import fork
from gates import load_mark, validated
from preparation import CANDIDATES, DEV, END_Y, LINES, PULSES, TEST, closure, pace, trigger
from run_parent import BASE, Trace, save_checkpoint, utc
from verify_parents import RecoveryCheckpoint, model_hash, np, read, require, sha, step, write
from twinbench_engine.cargo import set_hand_closure

PROTOCOL=BASE/"protocol-06.md"


def runner():
    return {s:sha(BASE/s) for s in ("prepare_trials.py","preparation.py","fork.py",
                                    "controls.py","run_parent.py","gates.py","contact.py","verify_parents.py")}


def check_selection(out,seed,line):
    require(seed in DEV or seed in TEST,"undeclared seed")
    if seed in DEV:
        require(line in LINES,"unknown approach")
        return None
    path=out/"choice.json"
    decision=read(path)
    selected=decision["selection"]
    require(selected in CANDIDATES and decision["protocol_sha256"]==sha(PROTOCOL)
            and decision["source_sha256"]==sha(BASE/"preparation.py"),"bad holdout lock")
    require(line in ("ordinary",selected) or (line=="reactive" and selected=="grip"),
            "alternative not selected")
    return sha(path)


def modify(sim,mode,i):
    if mode=="grip":
        set_hand_closure(sim,closure(i))
    if mode in ("clearance","pace"):
        rot=sim.data.xmat[sim._base].reshape(3,3)
        yaw=math.atan2(rot[1,0],rot[0,0])
        original=sim.policy.command.copy()
        if mode=="clearance":
            cmd=line_command(float(sim.data.xpos[sim._base,0]),yaw,original,-.10)
        else:
            cmd=pace(yaw,original)
        sim.policy.command[:]=cmd


def qualify(out,ident,line):
    start=time.monotonic()
    source,p,sim=validated(out,ident)
    seed=p["seed"]
    lock=check_selection(out,seed,line)
    require(p["protocol_sha256"]==sha(PROTOCOL) and p["material"]=="low" and line in LINES,
            "wrong parent")
    base=out/"choices"/ident/line
    base.mkdir(parents=True,exist_ok=False)
    file=base/"gate.json"
    cp,state,mission=load_mark(sim,source,p,"approach")
    y=trigger(seed)
    rec=dict(parent=ident,seed=seed,hz=p["hz"],line=line,start=utc(),status="running",
             protocol=PROTOCOL.name,protocol_sha256=sha(PROTOCOL),runner=runner(),
             parent_sha256=sha(source/"manifest.json"),selection_sha256=lock,model=p["model"],
             checkpoints={},target_y=y,approach=cp.digest,approach_task_s=p["checkpoints"]["approach"]["task_s"])
    write(file,rec)
    trace=Trace(sim)
    surfaces=np.zeros(4)
    initial=None
    done=False
    outcome="task_timeout"
    for i in range(45000):
        if sim.data.time-state["pick"]["start"]>=900:
            break
        pre=not done
        mission.update()
        if pre and not mission.state["finished"]:
            require(mission.state["phase"]=="carry" and mission.state["route_index"]==5,
                    "left intervention aisle")
            modify(sim,line,i)
        step(sim)
        if pre and sim.data.qpos[1]>=END_Y:
            done=True
            rec["intervention_end_s"]=sim.data.time-state["pick"]["start"]
            rec["intervention_steps"]=i+1
            rec["intervention_end_y"]=float(sim.data.qpos[1])
            require(sim.data.qpos[1]<y,"intervention ended after onset")
        if initial is None or i%2==0 or mission.state["finished"]:
            obj,loads=trace.sample(mission.state["phase"],mission.state["route_index"])
            surfaces=np.maximum(surfaces,loads)
        if initial is None and sim.data.qpos[1]>=y and not mission.state["finished"]:
            require(done and mission.state["phase"]=="carry" and
                    mission.state["route_index"]==5 and sim.data.qpos[1]-y<.010,
                    "missed trigger")
            initial=save_checkpoint(sim,state,base,"near")
            rec["checkpoints"]["near"]=initial
            rec.update(approach_loads=surfaces.tolist(),initial_hand_n=obj["hand_normal_force_n"],
                       onset_qpos=sim.data.qpos.tolist(),target_at_onset=sim.ctl.target.tolist(),
                       onset_phase=mission.state["phase"])
        if mission.state["finished"]:
            outcome=mission.state["outcome"]
            break
    terminal=save_checkpoint(sim,state,base,"terminal")
    rec["checkpoints"]["terminal"]=terminal
    rec.update(trace.save(base),outcome=outcome,elapsed_s=terminal["task_s"],
               placement=mission.state.get("placement",{}).get("criteria"),
               sampled_max_loads=surfaces.tolist(),exact_replay=False)
    require(model_hash(sim)==p["model"] and surfaces[3]==0,"model integrity")
    if line=="ordinary":
        require(terminal["digest"]==p["checkpoints"]["terminal"]["digest"],"ordinary suffix mismatch")
    if outcome=="completed":
        require(initial is not None and all(rec["placement"].values()) and terminal["task_s"]<=900,
                "invalid qualification")
        if line=="ordinary":
            # The independent pickup-to-delivery run provides the uninterrupted reference.
            rec["terminal_reference"]=p["checkpoints"]["terminal"]["digest"]
        else:
            rec["terminal_reference"]=terminal["digest"]
        # Replay from the exact stored checkpoint, without another approach intervention.
        cp,state,mission=load_mark(sim,base,rec,"near")
        while sim._tick<terminal["tick"]:
            require(not mission.state["finished"],"replay ended early")
            mission.update()
            step(sim)
        reproduced=RecoveryCheckpoint.capture(sim,state).digest
        require(reproduced==rec["terminal_reference"] and model_hash(sim)==p["model"] and
                mission.state["outcome"]=="completed","alternative continuation mismatch")
        rec.update(exact_replay=True,replayed_terminal=reproduced)
    rec.update(status="complete",finish=utc(),wall_s=round(time.monotonic()-start,3))
    write(file,rec)
    print(ident,line,outcome,rec["elapsed_s"],rec["wall_s"],flush=True)


class AfterPush:
    """Optional reactive control for a selected Grip intervention."""
    def __init__(self,mission,sim):
        self.mission=mission
        self.sim=sim
        self.state=mission.state
        self.i=0

    def update(self):
        self.mission.update()
        if self.i>=PUSH_TICKS and self.state["phase"]=="carry":
            set_hand_closure(self.sim,closure(self.i-PUSH_TICKS))
        self.i+=1


def trial(out,ident,line,impulse,action):
    source,p,sim=validated(out,ident)
    seed=p["seed"]
    lock=check_selection(out,seed,line)
    require(impulse in PULSES and (impulse==36 or (seed in TEST and line!="reactive")),
            "unplanned pulse")
    origin="ordinary" if line=="reactive" else line
    folder=out/"choices"/ident/origin
    file=folder/"gate.json"
    g=read(file)
    require(g["status"]=="complete" and g["outcome"]=="completed" and g["exact_replay"]
            and g["line"]==origin and g["target_y"]==trigger(seed) and
            g["replayed_terminal"]==g["checkpoints"]["terminal"]["digest"]
            and g["selection_sha256"]==lock and g["runner"]==runner() and g["model"]==p["model"]
            and g["parent_sha256"]==sha(source/"manifest.json") and
            g["protocol_sha256"]==p["protocol_sha256"]==sha(PROTOCOL),"failed preparation gate")
    cp,state,mission=load_mark(sim,folder,g,"near")
    if line=="reactive":
        mission=AfterPush(mission,sim)
    details=dict(selection_sha256=lock,approach=g["approach"],target_y=g["target_y"],
                 origin=origin,adapter_sha256=sha(__file__),preparation_sha256=sha(BASE/"preparation.py"))
    prepared=(p,sim,cp,state,mission,sha(file))
    fork.run(out,ident,line,"near",impulse,action,PROTOCOL,prepared=prepared,design=details)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out",type=Path)
    ap.add_argument("ident")
    ap.add_argument("line",choices=(*LINES,"reactive"))
    ap.add_argument("--impulse",type=int,choices=PULSES)
    ap.add_argument("--action",choices=ACTIONS)
    args=ap.parse_args()
    if args.impulse is None and args.action is None:
        qualify(args.out,args.ident,args.line)
    elif args.impulse is not None and args.action is not None:
        trial(**vars(args))
    else:
        ap.error("specify both the response and impulse for a trial")
