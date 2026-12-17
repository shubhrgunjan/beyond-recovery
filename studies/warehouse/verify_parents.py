"""Replay the two previously orphaned fixed-world G1-43 missions on TwinBench.

Run in the matching TwinBench engine directory with the original .venv-g1.
Only the supplied results directory is written. Does not modify TwinBench.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time

os.environ.setdefault("MUJOCO_GL", "egl")
ENGINE = Path(os.environ.get("TWINBENCH_ENGINE", ".")).resolve()
sys.path.insert(0, str(ENGINE))

import mujoco
import numpy as np
import onnxruntime
from twinbench_engine.sim import Simulation
from twinbench_engine.cargo import BimanualIK, add_pickup_scene
from twinbench_engine.cargo_mission import WarehouseMission
from twinbench_engine.cargo_refined_benchmark import add_refined_warehouse
from twinbench_engine.recovery_checkpoint import NATIVE_STATE, RecoveryCheckpoint

PARENTS = {800: "0db4d06b18a742b5", 1600: "125487c47b83450e"}
CHECKPOINTS = ("open_loaded_carry", "restricted_rough_approach", "near_hazard")
ARCHIVE = ENGINE / ".cache/cargo-refined-missions"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(Path(path).read_text())


def write(path, value):
    path = Path(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n")
    temp.replace(path)


def versions():
    return dict(mujoco=mujoco.__version__, numpy=np.__version__, python=sys.version.split()[0],
                onnxruntime=onnxruntime.__version__)


def parent(hz):
    folder = ARCHIVE / PARENTS[hz]
    manifest = read(folder / "manifest.json")
    summary = read(folder / "summary.json")
    gate = read(folder / "pickup-gate.json")
    require(manifest["id"] == summary["id"] == folder.name, "parent ID mismatch")
    require(manifest["status"] == "complete" and manifest["baseline_eligible"]
            and manifest["runner"]["resume"] is None and summary["completed"]
            and gate["handoff_qualified"], "parent failed qualification")
    require(manifest["parameters"]["physics_dt"] == 1 / hz and manifest["runner"]["seed"] == 1
            and manifest["runner"]["horizon"] == 900 and summary["route_length_m"] == 47.25
            and manifest["parameters"]["wet_mu"] == .1 and summary["mass_kg"] == 2,
            "unexpected task conditions")
    for key, val in manifest["software"].items():
        require(versions()[key] == val, f"runtime mismatch in {key}")
    for src, digest in manifest["sources"].items():
        require(sha(ENGINE / src) == sha(folder / Path(src).name) == digest,
                f"scientific source mismatch in {src}")
    return folder, manifest, summary


def build(hz, mu=.1, *, archival=False):
    policy = ENGINE / "policies/g1_wbc"
    sim = Simulation(str(ENGINE / "models/unitree_g1_wbc/g1_wbc.xml"),
                     str(policy / "policy.onnx"), str(policy / "policy_spec.json"))
    add_pickup_scene(sim, 2., box_pos=(.34, 0, .85), handles=True)
    layout = add_refined_warehouse(sim, wet_mu=mu, physics_dt=1/hz, hazard_shift_x=-.15)
    require(sim._decim == hz // 50 and sim.policy.rate_hz == 50
            and sim.ctl.delay_steps == 0 and sim.model.opt.timestep == 1 / hz
            and sim.robot_id == "unitree_g1_43" and sim.model.nu == 43,
            "wrong robot or clock")
    require(sim.model.neq == 0, "expected no equality constraints")
    ids = layout["wet_contact"]["geom_ids"]
    require(len(ids) == 8 and np.all(sim.model.geom_friction[ids, 0] == mu)
            and np.all(sim.model.geom_priority[ids] == 3), "tile material mismatch")
    # Compiling the shifted tiles revives the optional tilted floor from
    # the spec. Disable it before t=0, exactly as a flat TwinBench reset does.
    if not archival:
        gid = sim._tilt_geom
        require(gid >= 0 and sim.model.geom(gid).name == "floor_tilt_plane"
                and sim.params == {} and sim.data.time == 0, "unexpected floor setup")
        sim.model.geom_contype[gid] = sim.model.geom_conaffinity[gid] = 0
        require(len(sim._floor) == 1 and sim.model.geom_contype[sim._floor[0]] == 1,
                "expected one active plane")
        layout["floor"] = dict(plane=int(sim._floor[0]), inactive_tilt=int(gid))
        mujoco.mj_forward(sim.model, sim.data)
    sim.ctl.upper_gravity_compensation = True
    sim.mode = "policy"
    return sim, layout


def model_hash(sim):
    # The engine's checkpoint fingerprint alone omits static geometry positions.
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "model.mjb"
        mujoco.mj_saveModel(sim.model, str(path))
        return sha(path)


def masks(sim):
    return np.stack([sim.model.geom_contype, sim.model.geom_conaffinity], axis=1)


def floors(sim, cp):
    mujoco.mj_setState(sim.model, sim.data, cp.native_state, NATIVE_STATE)
    mujoco.mj_forward(sim.model, sim.data)
    result = {}
    for gid in (*sim._floor, sim._tilt_geom):
        loads = []
        for i, contact in enumerate(sim.data.contact):
            if gid in contact.geom:
                force = np.zeros(6)
                mujoco.mj_contactForce(sim.model, sim.data, i, force)
                loads.append(float(force[0]))
        result[sim.model.geom(gid).name] = dict(mask=masks(sim)[gid].tolist(),
                                               contacts=len(loads), normal_n=sum(loads))
    return result


def restore(sim, cp):
    before = masks(sim)
    state = cp.restore(sim)
    require(np.array_equal(before, masks(sim)), "restore changed collision masks")
    require(cp.digest == RecoveryCheckpoint.capture(sim, state).digest, "restore mismatch")
    require(sim._tick % sim._decim == 0 and sim._push is None
            and sim.mode == "policy" and sim.ctl.upper_gravity_compensation,
            "invalid fork phase")
    mission = WarehouseMission(sim, BimanualIK(sim), state["pick"], state=state["mission"])
    return state, mission


def step(sim):
    before = sim.policy.inference_count
    sim.step(sim._decim)
    require(sim.policy.inference_count == before + 1 and not sim.last_fault,
            sim.last_fault or "policy step lost")
    require(np.isfinite(sim.data.qpos).all() and np.isfinite(sim.data.qvel).all()
            and not any(w.number for w in sim.data.warning), "invalid physics step")


def verify(hz, start, output):
    t0 = time.monotonic()
    folder, manifest, summary = parent(hz)
    sim, layout = build(hz, archival=True)
    model = model_hash(sim)
    require(model == summary["model_sha256"] == sha(folder / "scene.mjb"),
            f"scene hash differs from archive, rebuilt {model}")
    cp = RecoveryCheckpoint.load(folder / "checkpoints" / start)
    # Diagnose and reproduce the archive only. Never use this path for
    # new interventions. The archived scene has two coincident floors.
    original = floors(sim, cp)
    before = masks(sim)
    state = cp.restore(sim)
    same = cp.digest == RecoveryCheckpoint.capture(sim, state).digest
    after = masks(sim)
    changed = np.flatnonzero((before != after).any(axis=1)).tolist()
    require(same and changed == [sim._tilt_geom], "unexpected legacy restore")
    diagnostic = dict(changed_geom_ids=changed, original=original, checkpoint_digest_matches=same,
                      restored=floors(sim, cp), restored_mjb_sha256=model_hash(sim))
    # Put back just those two bits, re-evaluate kinematics, then re-install
    # the saved integration state to retain the original warm start.
    sim.model.geom_contype[:], sim.model.geom_conaffinity[:] = before.T
    require(model_hash(sim) == model, "restored archive scene hash mismatch")
    floors(sim, cp)
    mujoco.mj_setState(sim.model, sim.data, cp.native_state, NATIVE_STATE)
    mission = WarehouseMission(sim, BimanualIK(sim), state["pick"], state=state["mission"])
    require(state["layout"] == layout, "reconstructed layout mismatch")
    terminal = RecoveryCheckpoint.load(folder / "checkpoints/terminal")
    checks = {}
    for name in (*CHECKPOINTS, "restricted_rough_exit", "late_open_loaded_carry", "terminal"):
        ref = RecoveryCheckpoint.load(folder / "checkpoints" / name)
        tick = ref.simulator["tick"]
        if tick >= sim._tick:
            checks[tick] = (name, ref)
    result = dict(parent_id=folder.name, hz=hz, start=start, start_digest=cp.digest,
                  seed=1, floor_diagnosis=diagnostic, sha256_mjb=model, versions=versions(), sources=manifest["sources"],
                  verifier_sha256=sha(__file__), identity=cp.policy_identity, parity={})
    print(f"Loaded {folder.name}, {hz} Hz from {start}", flush=True)
    while True:
        if sim._tick in checks:
            name, ref = checks[sim._tick]
            cur = RecoveryCheckpoint.capture(sim, state)
            err = float(np.max(np.abs(cur.native_state - ref.native_state)))
            result["parity"][name] = dict(max_native_error=err, expected=ref.digest, actual=cur.digest,
                                          tick=sim._tick, matches=ref.digest == cur.digest)
            print(f"{name} max native error {err} full digest match {ref.digest == cur.digest}", flush=True)
            require(cur.digest == ref.digest, f"checkpoint mismatch at {name}")
        if mission.state["finished"] or sim._tick >= terminal.simulator["tick"]:
            break
        mission.update()
        step(sim)
    elapsed = float(sim.data.time - state["pick"]["start"])
    require("terminal" in result["parity"] and elapsed == summary["elapsed_s"]
            and mission.state["outcome"] == "completed", "terminal mismatch")
    result.update(elapsed_s=elapsed, outcome=mission.state["outcome"], verified=True,
                  wall_time_s=round(time.monotonic() - t0, 3))
    write(output / f"parity-{hz}-{start}.json", result)
    print("VERIFIED", hz, elapsed, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hz", type=int, choices=PARENTS)
    parser.add_argument("start", choices=CHECKPOINTS)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    verify(args.hz, args.start, args.output)
