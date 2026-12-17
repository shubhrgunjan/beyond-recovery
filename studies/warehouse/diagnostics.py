"""Measure saved trajectories on Thor. This never steps the simulator or changes an outcome."""
from __future__ import annotations

import argparse
import hashlib
import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from controls import RATE, end_tick


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def check(ok, message):
    if not ok:
        raise ValueError(message)


def arc(xy, index, route):
    """Vectorized nearest point on this or either adjacent path segment."""
    vertices=np.array([[.07,0.],*route], dtype=float)
    edges=np.diff(vertices,axis=0)
    lengths=np.linalg.norm(edges,axis=1)
    directions=edges/lengths[:,None]
    along=np.clip(((xy[:,None,:]-vertices[None,:-1,:])*directions[None,:,:]).sum(-1),0,lengths)
    foot=vertices[None,:-1,:]+along[:,:,None]*directions[None,:,:]
    eligible=np.abs(index[:,None]-np.arange(len(edges))[None,:])<=1
    dist=np.where(eligible,np.linalg.norm(foot-xy[:,None,:],axis=-1),np.inf)
    closest=dist.argmin(axis=1)
    return (np.r_[0.,lengths.cumsum()[:-1]]+along)[np.arange(len(index)),closest]


def first(time, mask, duration=0.):
    """Time a minimum-duration run is confirmed. Endpoints are both included."""
    mask=np.asarray(mask,bool)
    if not mask.any():
        return None
    starts=np.flatnonzero(mask & ~np.r_[False,mask[:-1]])
    ends=np.flatnonzero(mask & ~np.r_[mask[1:],False])
    for i,j in zip(starts,ends):
        if time[j]-time[i]>=duration-1e-8:
            return float(time[np.searchsorted(time,time[i]+duration-1e-8)])
    return None


def cargo(summary, trace, route, terminal_qpos):
    t=trace["time"][:,0].astype(float)
    ticks=np.rint((t-t[0])*RATE).astype(int)
    time=ticks/RATE
    gap=summary["elapsed_s"]-summary["clock_s"]-time[-1]
    # Deadline is detected at the next loop head. After 12 s the trace samples
    # every other policy tick, so a timeout may end 20 ms after the last sample.
    exact=abs(gap)<1e-4
    check(exact or (summary["outcome"]=="task_timeout" and abs(gap-1/RATE)<1e-4
                    and time[-1]>=12),"wrong endpoint")
    check(np.all((np.diff(ticks)>0)&(np.diff(ticks)<=2)) and
          np.all(np.diff(ticks[ticks<=12*RATE])==1),"irregular trace")
    check(np.max(abs((t-t[0])-time))<1e-4,"misaligned clock")
    q=trace["qpos"].astype(float)
    check(q.shape[1]==57 and np.array_equal(terminal_qpos[:3],summary["terminal"]["xyz"])
          and (not exact or np.array_equal(q[-1],terminal_qpos.astype(np.float32))),
          "unexpected pelvis or crate indices")
    hands=trace["load"][:,:2]
    bottom,supported,tilt,_=trace["load"][:,2:].T
    phases=trace["phases"][trace["phase"][:,0].astype(int)]
    carrying=phases=="carry"
    sep=np.linalg.norm(q[:,:2]-q[:,50:52],axis=1)
    travel=arc(q[:,:2],trace["phase"][:,1],route)-summary["initial_arc"]
    eligible=(ticks>=end_tick(summary["action"])) & (travel>=.5) & (tilt<20) & (bottom>.5)
    eligible &= (supported==0) & (hands.min(axis=1)>1)
    progress=first(time,eligible)
    check(progress==summary["resumed_s"], f"progress mismatch {progress} / {summary['resumed_s']}")
    lost=(sep>.55)&(hands.max(axis=1)<=1)&carrying
    last=np.flatnonzero(hands.max(axis=1)>1)
    empty=(summary["outcome"]=="placement_failed" and
           np.linalg.norm(terminal_qpos[:2]-route[-1])<=.40 and sep[-1]>1.)
    return dict(progress_s=progress, sustained_s=first(time,eligible&carrying,1.),
                separated_s=first(time,lost,.5), empty_arrival=bool(empty),
                trace_end_gap_s=0. if exact else 1/RATE,
                final_separation_m=float(np.linalg.norm(terminal_qpos[:2]-terminal_qpos[50:52])),
                max_carry_separation_m=float(max(sep[carrying])),
                last_hand_s=None if not len(last) else float(time[last[-1]]),
                end_hand_max_n=float(max(hands[-1])),last_carry_s=float(time[carrying][-1]))


@lru_cache(maxsize=8)
def robot(hz,mu,expected):
    from verify_parents import build,model_hash
    sim,layout=build(hz,mu)
    check(model_hash(sim)==expected,"wrong kinematic model")
    check(int(sim.model.jnt_qposadr[sim.model.body("cargo_box").jntadr[0]])==50,"wrong crate address")
    return sim,layout["route"]


def ankle(rows,trace,sim,mujoco,hz):
    """Fixed-window lateral displacement, even if the foot leaves the surface."""
    out=dict(first_foot=None,foot_t=None,foot_x=None,foot_y=None,foot_dx_m=None,
             foot_support_fraction=None,foot_end_support=None,foot_top_fraction=None,
             foot_contact_vx_m_s=None)
    if not len(rows):
        return out
    i=int(rows[0,4])
    name=sim.model.body(i).name
    t0=rows[0,0]
    out.update(first_foot=name,foot_t=float(t0),foot_x=float(rows[0,9]),foot_y=float(rows[0,10]))
    if not name.endswith("_ankle_roll_link"):
        return out
    a=int(round(t0*RATE))
    b=a+RATE//5
    if b>=len(trace["qpos"]) or b>12*RATE:
        return out
    def pose(j):
        sim.data.qpos[:]=trace["qpos"][j]
        mujoco.mj_kinematics(sim.model,sim.data)
        return float(sim.data.xpos[i,0])
    x_start=pose(a)
    x_end=pose(b)
    f=rows[rows[:,4]==i]
    substep=np.rint(f[:,0]*hz).astype(int)
    begin=int(round(t0*hz))
    active=np.unique(substep[(substep>=begin)&(substep<begin+hz//5)])
    out.update(foot_dx_m=x_end-x_start,foot_support_fraction=float(len(active)/(hz//5)),
               foot_end_support=bool(np.any(substep==begin+hz//5-1)))
    # Instantaneous velocity of recorded contact points on top of a tile. The
    # 50 Hz pose is pre-integration for the same MuJoCo substep as the contact.
    jac=np.empty((3,sim.model.nv))
    speeds=[]
    top_hits=0
    for j in range(a,b+1):
        current=f[substep==j*(hz//RATE)]
        if not len(current):
            continue
        pose(j)
        mujoco.mj_comPos(sim.model,sim.data)
        v=[]
        w=[]
        for hit in current:
            gid=int(hit[2])
            top=sim.model.geom_pos[gid,2]+sim.model.geom_size[gid,2]
            if abs(top-hit[11])>.002:
                continue
            mujoco.mj_jac(sim.model,sim.data,jac,None,hit[9:12],i)
            v.append(float(jac[0]@trace["qvel"][j]))
            w.append(hit[6])
        if v:
            top_hits+=1
            speeds.append(float(np.average(v,weights=w)))
    out["foot_top_fraction"]=top_hits/(b-a+1)
    out["foot_contact_vx_m_s"]=None if not speeds else float(np.mean(speeds))
    return out


def contact(summary,trace,rows,sim):
    import mujoco
    tile=rows[rows[:,1]==0]
    check((float(tile[0,0]) if len(tile) else None)==summary["contact_12s"]["tile"]["first_s"],
          "wrong contact data")
    if len(tile):
        check(np.allclose(tile[:,5],sim.model.geom_friction[tile[:,2].astype(int),0],rtol=0,atol=1e-12),
              "material mismatch")
    out=ankle(tile,trace,sim,mujoco,summary["hz"])
    stop=summary["first_fall_s"]
    j=None if not len(rows) else rows[:,6].argmax()
    before=rows if stop is None else rows[rows[:,0]<stop-1e-7]
    out.update(peak_n=0 if j is None else float(rows[j,6]),
               peak_t=None if j is None else float(rows[j,0]),
               pre_threshold_peak_n=0 if not len(before) else float(max(before[:,6])))
    return out


def prefix(trace,d):
    t=d["foot_t"]
    stop=12 if t is None else min(12,t)
    last=int(np.floor(stop*RATE+1e-7))
    h=hashlib.sha256()
    for key in ("qpos","qvel","ctrl","target","command"):
        h.update(trace[key][:last+1].tobytes())
    return h.hexdigest()


def measure(folder,output):
    sf=folder/"summary.json"
    s=read(sf)
    if s["status"]!="complete":
        return False
    dest=output/(s["id"]+".json")
    if dest.exists():
        r=read(dest)
        check(r["summary_sha256"]==sha(sf) and r["script_sha256"]==SCRIPT_SHA,"stale analysis")
        return False
    check(s["id"]==folder.name and sha(folder/"trace.npz")==s["trace_sha256"] and
          sha(folder/"contacts.npz")==s["contacts_sha256"],"file integrity")
    from verify_parents import RecoveryCheckpoint
    cp=RecoveryCheckpoint.load(folder/"terminal")
    check(cp.digest==s["terminal"]["digest"],"terminal checkpoint mismatch")
    sim,route=robot(s["hz"],float(cp.task_state["mission"]["parameters"]["wet_mu"]),s["model"])
    with np.load(folder/"trace.npz") as f:
        trace={k:f[k] for k in ("qpos","qvel","time","phase","phases","load","target","ctrl","command")}
    with np.load(folder/"contacts.npz") as f:
        rows=f["rows"]
    # Confirm terminal position from the exact native checkpoint even for a
    # half-sample timeout. Do not fabricate an extra row in the recorded trace.
    from verify_parents import NATIVE_STATE, mujoco
    terminal_data=mujoco.MjData(sim.model)
    mujoco.mj_setState(sim.model,terminal_data,cp.native_state,NATIVE_STATE)
    d=cargo(s,trace,route,terminal_data.qpos)
    d.update(contact(s,trace,rows,sim))
    d.update(id=s["id"], summary_sha256=sha(sf), script_sha256=SCRIPT_SHA,
             pre_tile_trace=prefix(trace,d))
    temp=dest.with_suffix(".tmp")
    temp.write_text(json.dumps(d,allow_nan=False,sort_keys=True)+"\n")
    temp.replace(dest)
    return True


SCRIPT_SHA=sha(Path(__file__))


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out",type=Path)
    ap.add_argument("--pattern",default="*")
    ap.add_argument("--dest",default="diagnostics-v2")
    args=ap.parse_args()
    target=args.out/args.dest
    target.mkdir(exist_ok=True)
    n=0
    for file in sorted((args.out/"forks").glob(args.pattern+"/summary.json")):
        try:
            n+=int(measure(file.parent,target))
        except Exception:
            print("error",file.parent.name,flush=True)
            raise
    print(n,"new trace diagnostics",len(list(target.glob("*.json"))),"total")
