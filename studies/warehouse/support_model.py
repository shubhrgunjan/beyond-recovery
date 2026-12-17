"""Change only the buried support and (in firm) the eight tile contact parameters."""
from __future__ import annotations

import copy
from functools import lru_cache

from run_parent import physical_digest
from verify_parents import (RecoveryCheckpoint, build, masks, model_hash, mujoco,
                            np, require, restore)
from twinbench_engine.recovery_checkpoint import _model_fingerprint

SETTINGS=("deep","firm")
BOTTOM=-.10
FIRM_REF=(.004,1.)
FIRM_IMP=(.97,.995,.001,.5,2.)


def compile_evidence(sim,tiles,setting):
    require(setting in SETTINGS and sim.data.time==0 and len(tiles)==8,"support setting")
    original=model_hash(sim)
    old=sim.model
    ids=np.asarray(tiles,dtype=int)
    top=old.geom_pos[ids,2]+old.geom_size[ids,2]
    require(np.all(old.geom_pos[ids,2]==old.geom_size[ids,2]) and
            np.all(old.geom_type[ids]==mujoco.mjtGeom.mjGEOM_BOX)
            and np.all(old.geom_bodyid[ids]==0),"unexpected layer")
    gmap={g.name:g for g in sim.spec.geoms if g.name and g.name.startswith("warehouse_rough_1_")}
    require(len(gmap)==8,"tile set")
    for i,h in zip(ids,top,strict=True):
        g=gmap[old.geom(i).name]
        g.pos[2]=(h+BOTTOM)/2
        g.size[2]=(h-BOTTOM)/2
        if setting=="firm":
            g.solref=FIRM_REF
            g.solimp=FIRM_IMP
    # Compile the entire collision acceleration structure, never edit a stale BVH.
    m=sim.spec.compile()
    require(m.names==old.names and m.nbody==old.nbody and m.ngeom==old.ngeom and
            m.nv==old.nv and m.nu==old.nu and m.na==old.na,"model topology changed")
    m.geom_friction[:]=old.geom_friction
    m.dof_damping[:]=old.dof_damping
    m.geom_contype[sim._tilt_geom]=m.geom_conaffinity[sim._tilt_geom]=0
    require(np.allclose(m.geom_pos[ids,2]+m.geom_size[ids,2],top,rtol=0,atol=1.e-15)
            and np.allclose(m.geom_pos[ids,2]-m.geom_size[ids,2],BOTTOM,rtol=0,atol=1.e-15),
            "top or bottom")
    for key in ("geom_pos","geom_size","geom_solref","geom_solimp"):
        expected=getattr(old,key).copy()
        if key=="geom_pos":
            expected[ids,2]=(top+BOTTOM)/2
        if key=="geom_size":
            expected[ids,2]=(top-BOTTOM)/2
        if setting=="firm" and key=="geom_solref":
            expected[ids]=FIRM_REF
        if setting=="firm" and key=="geom_solimp":
            expected[ids]=FIRM_IMP
        require(np.array_equal(getattr(m,key),expected),key)
    for key in ("geom_quat","geom_bodyid","geom_contype","geom_conaffinity","geom_type",
                "geom_condim","geom_priority","geom_friction","geom_margin","geom_gap",
                "body_mass","body_inertia","dof_damping","geom_solmix","body_pos","body_quat",
                "site_pos","site_quat","mesh_vert","mesh_face","cam_pos","cam_quat",
                "jnt_pos","jnt_range","actuator_gainprm","actuator_biasprm","actuator_gear"):
        require(np.array_equal(getattr(old,key),getattr(m,key)),key)
    # Check the engine fingerprint with the three intentional field differences removed.
    for key in ("geom_size","geom_solref","geom_solimp"):
        getattr(old,key)[ids]=getattr(m,key)[ids]
    require(_model_fingerprint(old)==_model_fingerprint(m),"unintended dynamics change")
    expected_masks=masks(sim)
    cadence=sim.ctl.apply
    sim.model=m
    sim.data=mujoco.MjData(m)
    sim._bind()
    require(np.array_equal(masks(sim),expected_masks) and sim.ctl.apply==cadence and
            sim.model.opt.timestep==1/(sim._decim*50) and sim.ctl.upper_gravity_compensation,
            "clock or floor change")
    return dict(setting=setting,original_model=original,model=model_hash(sim),
                tile_ids=ids.tolist(),top_m=top.tolist(),bottom_m=BOTTOM,
                solref=m.geom_solref[ids[0]].tolist(),solimp=m.geom_solimp[ids[0]].tolist())


@lru_cache(maxsize=4)
def corrected(hz,material,setting):
    sim,layout=build(hz,.1 if material=="low" else 1.)
    evidence=compile_evidence(sim,layout["wet_contact"]["geom_ids"],setting)
    return sim,evidence


def move(cp,sim,evidence,original):
    """Transfer a full state from a verified original, with no time advancement."""
    require(evidence["original_model"]==original and model_hash(sim)==evidence["model"]
            and np.array_equal(sim.model.geom_friction,cp.geom_friction),"incorrect source model")
    changed=copy.deepcopy(cp)
    changed.model_fingerprint=_model_fingerprint(sim.model)
    state,mission=restore(sim,changed)
    after=RecoveryCheckpoint.capture(sim,state)
    require(changed.digest==after.digest and cp.native_state.tobytes()==after.native_state.tobytes()
            and physical_digest(cp)==physical_digest(after),"state change on transfer")
    return after,state,mission
