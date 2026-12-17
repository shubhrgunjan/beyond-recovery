"""Reproduce forces from native states, with the sign of each surface reaction."""
from __future__ import annotations

import argparse
from functools import lru_cache
from pathlib import Path

from contact import Contacts
from controls import ACTIONS, PUSH_TICKS, RATE, force, override
from run_parent import BASE, Trace, physical_digest
from verify_parents import (RecoveryCheckpoint, build, model_hash, mujoco, np,
                            read, require, restore, sha, write)


class Balance:
    def __init__(self,sim,tiles):
        self.m=m=sim.model
        self.d=sim.data
        self.tiles=tiles
        self.floor=int(sim._floor[0])
        self.spheres={g for g in range(m.ngeom) if m.geom_type[g]==mujoco.mjtGeom.mjGEOM_SPHERE
                      and m.body(m.geom_bodyid[g]).name.endswith("_ankle_roll_link")}
        require(len(self.spheres)==8 and all(m.geom_size[k,0]==.005 for k in self.spheres),"sole model")
        self.hz=round(1/m.opt.timestep)
        self.f=np.zeros(6)
        self.roots=m.body_rootid[m.geom_bodyid]
        self.moving={sim._base,m.body("cargo_box").id}
        self.q=np.array([int(m.body(r).dofadr[0]) for r in sorted(self.moving)])
        require(self.q.tolist()==[0,49] and m.nv==55,"free joints")
        self.foot_time=[]
        self.fz=[]
        self.example=None

    def sample(self,t,detail=False):
        m,d=self.m,self.d
        total=np.zeros(3)
        plane={}
        up=set()
        down={}
        deepest=highest=force_sum=vertical=0.
        for k,(a,b) in enumerate(d.contact.geom):
            ma,mb=self.roots[a] in self.moving,self.roots[b] in self.moving
            if ma==mb:
                continue
            c=d.contact[k]
            mujoco.mj_contactForce(m,d,k,self.f)
            # MuJoCo gives force on geom 2. Orient all loads onto the moving body.
            env,body,sign=(b,a,-1.) if ma else (a,b,1.)
            f=sign*(self.f[:3]@c.frame.reshape(3,3))
            total+=f
            if self.f[0]<=.001 or body not in self.spheres:
                continue
            normal_z=sign*c.frame[2]
            if env==self.floor and normal_z>.9:
                plane[body]=float(f[2])
            if env in self.tiles:
                deepest=max(deepest,-c.dist)
                highest=max(highest,self.f[0])
                force_sum+=self.f[0]
                vertical+=f[2]
                if normal_z<-.9:
                    down[body]=(int(env),float(f[2]))
                elif normal_z>.9:
                    up.add(body)
        check=d.qfrc_constraint[:3]+d.qfrc_constraint[49:52]
        err=float(np.max(np.abs(total-check)))
        require(err<1.e-5,f"reaction sum mismatch {err} at {t}")
        same=plane.keys()&down.keys()
        both=plane.keys()&up
        pinch=0.
        for geom in sorted(same):
            tile,z=down[geom]
            level=min(-z,plane[geom])
            pinch+=level
            if self.example is None or self.example["opposed_n"]<level:
                self.example=dict(t_s=t,tile=tile,sphere=int(geom),center_z_m=float(d.geom_xpos[geom,2]),
                                  tile_z_n=z,floor_z_n=plane[geom],opposed_n=level)
        self.foot_time.append((t,bool(same),bool(down),bool(both),pinch,deepest,highest,force_sum,vertical,err))
        if detail:
            self.fz.append([t,d.geom_xpos[145,2],plane.get(145,0.),down.get(145,(None,0.))[1],
                            total[2],check[2],pinch])

    def describe(self):
        if not self.foot_time:
            return None
        t,opp,rev,both,pinch,dist,peak,normal,up,err=np.array(self.foot_time).T
        return dict(steps=len(t),first_s=t[0],last_s=t[-1],opposed_steps=int(opp.sum()),
                    inverted_steps=int(rev.sum()),shared_up_steps=int(both.sum()),
                    opposed_ns=pinch.sum()/self.hz,first_opposed_s=t[opp>0][0] if opp.any() else None,
                    max_penetration_m=dist.max(),peak_n=peak.max(),normal_ns=normal.sum()/self.hz,
                    signed_vertical_ns=up.sum()/self.hz,balance_error_n=err.max(),example=self.example)


def original(out,r):
    pilot=r["seed"]==1 and r["mark"]=="near"
    root=out/("parents" if pilot else "timing")/r["parent"]
    cp=RecoveryCheckpoint.load(root/r["mark"])
    require(cp.digest==r["checkpoint"] and physical_digest(cp)==r["physics"],"state binding")
    return cp


@lru_cache(maxsize=4)
def world(hz,material):
    sim,_=build(hz,.1 if material=="low" else 1.)
    return sim,model_hash(sim)


def measure(out,folder,full=False):
    r=read(folder/"summary.json")
    uid=folder.name
    require(r["status"]=="complete" and r["id"]==uid and r["impulse"]==36 and
            r["line"]=="nominal" and r["mark"].startswith("near"),"wrong trial")
    target=out/"floor-audit"/("detail" if full else "early")/(uid+".json")
    metadata=dict(id=uid,summary_sha256=sha(folder/"summary.json"),script_sha256=sha(__file__),
                  protocol_sha256=sha(BASE/"protocol-10.md"),full=full)
    if target.exists():
        prev=read(target)
        require(all(prev[k]==v for k,v in metadata.items()),"stale output")
        return
    hz=r["hz"]
    sim,digest=world(hz,r["material"])
    cp=original(out,r)
    require(digest==r["model"] and sha(folder/"trace.npz")==r["trace_sha256"] and
            sha(folder/"contacts.npz")==r["contacts_sha256"],"input mismatch")
    state,mission=restore(sim,cp)
    tfirst=r["contact_12s"]["tile"]["first_s"]
    tr=Trace(sim)
    obs=Contacts(sim,sim._tick,tr,.1 if r["material"]=="low" else 1.)
    meter=Balance(sim,tr.tiles)
    begin=round(tfirst*hz) if tfirst is not None else 12*hz
    stop=min(12*hz,round((r["elapsed_s"]-r["clock_s"])*hz))
    if not full:
        stop=min(stop,begin+hz//5)
    vector=np.array(force(36))
    sim._push=(vector.copy(),(PUSH_TICKS*sim._decim-.5)/hz)
    tr.sample("carry",5)
    n=0
    for i in range((stop+sim._decim-1)//sim._decim):
        mission.update()
        command=override(i,r["action"])
        if command is not None:
            sim.policy.command[:]=command
        for j in range(sim._decim):
            if n>=stop:
                break
            sim.step(1)
            obs.observe()
            if n>=begin:
                meter.sample(n/hz,detail=full)
            n+=1
        if n%sim._decim==0:
            tr.sample(mission.state["phase"],mission.state["route_index"])
        if i+1==PUSH_TICKS:
            require(physical_digest(RecoveryCheckpoint.capture(sim,state))==r["pre_response"],"pulse mismatch")
    require(n==stop and not sim.last_fault,"replay stopped")
    with np.load(folder/"trace.npz") as source:
        for k,key in enumerate(tr.names):
            values=np.stack([row[k] for row in tr.samples])
            require(np.array_equal(values,source[key][:len(values)]),f"trace {key}")
    with np.load(folder/"contacts.npz") as source:
        rows=source["rows"]
    rows=rows[np.rint(rows[:,0]*hz)<stop]
    require(np.array_equal(rows,np.asarray(obs.hits).reshape(-1,12)),"substep history")
    metadata.update(steps=stop,verified_frames=len(tr.samples),verified_contacts=len(rows),
                    measurements=meter.describe(),series=meter.fz if full else None)
    write(target,metadata)
    print(uid,0 if not meter.foot_time else metadata["measurements"]["opposed_steps"],flush=True)


def run(out,mode):
    if mode=="examples":
        for mat,mark,action in (("low","near","continue"),("dry","near","continue"),
                                ("dry","near-04","lateral_negative"),("dry","near-04","continue")):
            measure(out,out/"forks"/f"s001-1600-{mat}-nominal-{mark}-+36-{action}",True)
        return
    for seed in ([1] if mode=="timing" else range(100,120)):
        for hz in (800,1600):
            for material in ("dry","low"):
                for n in (range(-12,13,4) if seed==1 else [0]):
                    mark="near"+(f"{n:+03d}" if n else "")
                    for action in ACTIONS:
                        key=f"s{seed:03d}-{hz}-{material}-nominal-{mark}-+36-{action}"
                        folder=out/"forks"/key
                        if (folder/"summary.json").exists() and read(folder/"summary.json")["status"]=="complete":
                            measure(out,folder)
    print("finished available",mode,flush=True)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out",type=Path)
    ap.add_argument("mode",choices=("examples","timing","replication"))
    run(**vars(ap.parse_args()))
