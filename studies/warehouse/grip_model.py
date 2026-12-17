"""Construct the handle-only change in a separate simulator and preserve native clocks."""
from __future__ import annotations

import copy
from functools import lru_cache

from grip_design import REF,IMP,ORIGINAL_REF,ORIGINAL_IMP,SETTINGS
from run_parent import physical_digest
from support_model import compile_evidence
from verify_parents import RecoveryCheckpoint,build,model_hash,np,require,restore
from twinbench_engine.recovery_checkpoint import _canonical_json,_model_fingerprint


@lru_cache(maxsize=4)
def configured(source_hz,setting):
    require(setting in SETTINGS and source_hz in (800,1600),"sensitivity specification")
    hz=2400-source_hz if setting=="rate" else source_hz
    sim,layout=build(hz,.1)
    support=compile_evidence(sim,layout["wet_contact"]["geom_ids"],"firm")
    m=sim.model
    parts=[f"cargo_{side}_handle_{i}" for side in ("left","right") for i in range(3)]
    ids=np.array([m.geom(n).id for n in parts])
    require((m.geom_bodyid[ids]==m.body("cargo_box").id).all() and
            np.array_equal(m.geom_solref[ids],np.tile(ORIGINAL_REF,(6,1))) and
            np.array_equal(m.geom_solimp[ids],np.tile(ORIGINAL_IMP,(6,1))) and
            (m.geom_priority[ids]==2).all() and (m.geom_friction[ids,0]==.9).all(),"handle geometry")
    ref=m.geom_solref.copy()
    imp=m.geom_solimp.copy()
    m.opt.timestep=1/source_hz
    old=model_hash(sim)
    m.opt.timestep=1/hz
    if setting=="handles":
        m.geom_solref[ids]=REF
        m.geom_solimp[ids]=IMP
    new=model_hash(sim)
    require(new!=old and sim._decim==hz//50 and sim.policy.rate_hz==50,"simulation change")
    # A round trip with just the changed fields restored must reproduce the original binary.
    m.geom_solref[:]=ref
    m.geom_solimp[:]=imp
    m.opt.timestep=1/source_hz
    require(model_hash(sim)==old,"baseline hash")
    m.opt.timestep=1/hz
    if setting=="handles":
        m.geom_solref[ids]=REF
        m.geom_solimp[ids]=IMP
    require(model_hash(sim)==new,"variant hash")
    info=dict(hz=hz,source_hz=source_hz,setting=setting,model=new,original_model=old,support=support,
              parts=parts,geom_ids=ids.tolist(),solref=m.geom_solref[ids[0]].tolist(),
              solimp=m.geom_solimp[ids[0]].tolist())
    return sim,info


def transfer(cp,old,source_hz,setting):
    sim,info=configured(source_hz,setting)
    hz=info["hz"]
    require(old==info["original_model"] and sim.model.opt.timestep==1/hz and
            cp.simulator["tick"]%(source_hz//50)==0 and
            np.array_equal(sim.model.geom_friction,cp.geom_friction),"source state or timestep")
    q=copy.deepcopy(cp)
    q.model_fingerprint=_model_fingerprint(sim.model)
    q.simulator["tick"]=cp.simulator["tick"]*hz//source_hz
    state,mission=restore(sim,q)
    new=RecoveryCheckpoint.capture(sim,state)
    require(new.digest==q.digest and np.array_equal(new.native_state,cp.native_state)
            and np.array_equal(new.geom_friction,cp.geom_friction)
            and cp.simulator["tick"]*hz==new.simulator["tick"]*source_hz
            and new.simulator["tick"]==sim._tick and sim._tick%sim._decim==0,"clock or state")
    for key in ("controller","policy","task_state","policy_identity"):
        require(_canonical_json(getattr(cp,key))==_canonical_json(getattr(new,key)),key)
    require(_canonical_json(dict(cp.simulator,tick=sim._tick))==_canonical_json(new.simulator)
            and (setting=="rate" or physical_digest(new)==physical_digest(cp)),"physical state")
    return sim,info,new,state,mission
