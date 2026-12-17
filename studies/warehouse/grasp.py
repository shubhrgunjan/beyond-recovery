"""Track main crate handles relative to same-side palms. Only kinematic replay of trace samples."""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from diagnostics import check, read, robot, sha

CODE=Path(__file__).resolve().parent
SIDES=("left","right")


def handle_vectors(model,data):
    vectors=[]
    for side in SIDES:
        site=model.site(side+"_palm_ik").id
        bar=model.geom("cargo_"+side+"_handle_0").id
        pos=data.site_xpos[site]
        rotation=data.site_xmat[site].reshape(3,3)
        vectors.append(rotation.T@(data.geom_xpos[bar]-pos))
    return np.stack(vectors)


def delta(before,after):
    return np.linalg.norm(np.asarray(after)-np.asarray(before),axis=1)


def warn(before,after):
    return bool(max(delta(before,after))>.04)


def analyze(out,folder):
    from verify_parents import mujoco,write
    dest=out/"grasp"/(folder.name+".json")
    diagnostic=out/"diagnostics-v2"/dest.name
    if not diagnostic.exists():
        return False
    d=read(diagnostic)
    if dest.exists():
        prev=read(dest)
        check(prev["source"]==d["summary_sha256"] and prev["script"]==sha(Path(__file__)),
              "prior grasp analysis changed")
        return False
    s=read(folder/"summary.json")
    check(s["status"]=="complete" and d["summary_sha256"]==sha(folder/"summary.json") and
          s["id"]==d["id"]==folder.name,"grasp provenance")
    info=dict(id=s["id"],source=d["summary_sha256"],script=sha(Path(__file__)),
              plan=sha(CODE/"handle-plan.md"),t=d["sustained_s"],outcome=s["outcome"],
              seed=s["seed"],hz=s["hz"],action=s["action"],mark=s["mark"],material=s["material"],
              before=None,after=None,left_m=None,right_m=None,warn=None,body_deg=None,
              crate_deg=None,left_n=None,right_n=None,delay_s=None,delayed_drop=False)
    if d["sustained_s"] is not None:
        sec=d["sustained_s"]
        sim,_=robot(s["hz"],.1 if s["material"]=="low" else 1.,s["model"])
        check(sha(folder/"trace.npz")==s["trace_sha256"],"unverified trace")
        with np.load(folder/"trace.npz") as f:
            t=f["time"][:,0].astype(float)
            i=np.argmin(abs((t-t[0])-sec))
            check(abs(t[i]-t[0]-sec)<1e-4,"confirmation sample missing")
            q=f["qpos"]
            load=f["load"][i]
        h=[]
        for j in (0,i):
            sim.data.qpos[:]=q[j]
            # World poses of sites and geoms require the position stage.
            mujoco.mj_fwdPosition(sim.model,sim.data)
            h.append(handle_vectors(sim.model,sim.data))
        tilt=np.rad2deg(np.arccos(np.clip(sim.data.xmat[sim.model.body("cargo_box").id,8],-1,1)))
        dx=delta(*h)
        gap=round(s["elapsed_s"]-s["clock_s"]-sec,4)
        lost=s["outcome"]=="payload_dropped" and gap>=5 and s["first_fall_s"] is None
        info.update(before=h[0].tolist(),after=h[1].tolist(),left_m=float(dx[0]),right_m=float(dx[1]),
                    warn=warn(*h),body_deg=float(load[4]),crate_deg=float(tilt),left_n=float(load[0]),
                    right_n=float(load[1]),delay_s=gap,delayed_drop=lost)
    write(dest,info)
    return True


def native(sim):
    from verify_parents import mujoco
    m=sim.model
    d=sim.data
    mujoco.mj_forward(m,d)
    box=m.body("cargo_box").id
    contacts={}
    for i,c in enumerate(d.contact):
        a,b=c.geom
        first,second=m.geom_bodyid[[a,b]]
        if box not in (first,second):
            continue
        if second==box:
            a,b=b,a
            first,second=second,first
        f=np.zeros(6)
        mujoco.mj_contactForce(m,d,i,f)
        if f[0]<=1e-3:
            continue
        key=(m.geom(int(a)).name or "crate",m.body(int(second)).name or "world")
        contacts[key]=contacts.get(key,0.)+float(f[0])
    return dict(handle_in_palm_m=handle_vectors(m,d).tolist(),body_deg=sim.base_tilt_deg(),
                contacts=[dict(crate_part=a,other=b,normal_n=n) for (a,b),n in sorted(contacts.items())])


def native_gates(out):
    from verify_parents import build,model_hash,write
    from gates import load_mark
    from delayed import FIRST,TARGETS,MARK,PARENT
    sim,layout=build(1600,1.)
    original=out/"timing"/PARENT
    g=read(original/"gate.json")
    check(model_hash(sim)==g["model"],"gate model mismatch")
    cp,_,_=load_mark(sim,original,g,MARK)
    result=dict(pre_push=native(sim),pre_push_digest=cp.digest)
    for a in FIRST:
        folder=out/"delayed"/"gates"/a
        file=folder/"gate.json"
        if not file.exists() or read(file)["status"]!="complete":
            continue
        gate=read(file)
        result[a]={}
        for name in TARGETS:
            cp,_,_=load_mark(sim,folder,gate,name)
            r=native(sim)
            r["digest"]=cp.digest
            r["after_push_s"]=gate["checkpoints"][name]["after_push_s"]
            r["progress_m"]=gate["checkpoints"][name]["progress"]
            r["shift_m"]=delta(result["pre_push"]["handle_in_palm_m"],r["handle_in_palm_m"]).tolist()
            result[a][name]=r
    write(out/"delayed"/"contact-snapshots.json",result)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out",type=Path)
    ap.add_argument("--native",action="store_true")
    args=ap.parse_args()
    if args.native:
        native_gates(args.out)
    else:
        n=0
        for folder in sorted((args.out/"forks").glob("*")):
            n+=int(analyze(args.out,folder))
        print(n,"new handle measurements")
