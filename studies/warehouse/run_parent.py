"""Qualify a fresh single-floor mission and save its checkpoints on Thor."""
from __future__ import annotations

import argparse
import datetime
import hashlib
import time
from pathlib import Path

from verify_parents import (ENGINE, RecoveryCheckpoint, build, masks, model_hash,
                            mujoco, np, parent, require, sha, step, versions, write)
from twinbench_engine.cargo import BimanualIK, object_state
from twinbench_engine.cargo_metrics import score_lift_handoff
from twinbench_engine.cargo_mission import BimanualPick, WarehouseMission
from twinbench_engine.recovery_checkpoint import _canonical_json

MATERIALS = {"low": .1, "dry": 1.}
MARKS = {"approach": 13.8, "near": 14.27, "past": 16.2}
BASE = Path(__file__).resolve().parent


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def name(hz, material, seed):
    return f"s{seed:03d}-{hz}-{material}"


def physical_digest(cp):
    """Compare across materials without counting the deliberate scene change."""
    h = hashlib.sha256(cp.native_state.tobytes())
    for field in ("controller", "policy", "simulator", "policy_identity"):
        h.update(_canonical_json(getattr(cp, field)))
    for key in ("pick", "mission"):
        task = dict(cp.task_state[key])
        task["parameters"] = {k:v for k,v in task["parameters"].items() if k != "wet_mu"}
        h.update(_canonical_json(task))
    return h.hexdigest()


def save_checkpoint(sim, state, folder, mark):
    cp = RecoveryCheckpoint.capture(sim, state)
    cp.save(folder / mark)
    return dict(digest=cp.digest, physical_digest=physical_digest(cp), tick=sim._tick,
                xyz=sim.data.qpos[:3].tolist(), speed_xy=sim.data.qvel[:2].tolist(),
                command=sim.policy.command.tolist(), task_s=sim.data.time-state["pick"]["start"])


class Trace:
    """Store a sampled trace for replay, never use this lossy trace to branch."""

    def __init__(self, sim):
        self.samples = []
        self.names = ["qpos", "qvel", "ctrl", "actuator_force", "target", "command",
                      "load", "phase", "time", "applied", "contact_loads"]
        self.phases = []
        self.sim = sim
        self.tiles = {g for g in range(sim.model.ngeom)
                      if sim.model.geom(g).name.startswith("warehouse_rough_1_")}
        self.walls = {g for g in range(sim.model.ngeom)
                      if sim.model.geom(g).name.endswith("_wall")}
        self.shelves = {g for g in range(sim.model.ngeom)
                        if sim.model.geom(g).name.startswith(
                            ("warehouse_shelf_", "warehouse_post_", "warehouse_stock_"))}
        self.groups = [self.tiles, self.walls, self.shelves, {sim._tilt_geom}]
        self.by_id = {g:i for i, group in enumerate(self.groups) for g in group}
        self.body = sim.model.body("cargo_box").id

    def sample(self, phase, index):
        s = self.sim
        obj = object_state(s)
        h = [obj["hand_normal_force_n"][side] for side in ("left", "right")]
        loads = np.zeros(4)
        for i, (a, b) in enumerate(s.data.contact.geom):
            category = self.by_id.get(a, self.by_id.get(b))
            if category is not None:
                f = np.zeros(6)
                mujoco.mj_contactForce(s.model, s.data, i, f)
                loads[category] += f[0]
        if phase not in self.phases:
            self.phases.append(phase)
        row = [s.data.qpos, s.data.qvel, s.data.ctrl, s.data.actuator_force, s.ctl.target,
               s.policy.command, [*h, obj["bottom_height_m"], bool(obj["support_contacts"]),
                                  s.base_tilt_deg(), s.base_height()],
               [self.phases.index(phase), index], [s.data.time],
               s.data.xfrc_applied[s._base, :3], loads]
        self.samples.append(tuple(np.asarray(x, dtype=np.float32).copy() for x in row))
        return obj, loads

    def save(self, folder):
        path = folder / "trace.npz"
        np.savez(path, **dict(zip(self.names, map(np.stack, zip(*self.samples)))), phases=self.phases)
        return dict(trace_sha256=sha(path), samples=len(self.samples))


def run(hz, material, seed, out, protocol):
    start = time.monotonic()
    _, manifest, _ = parent(hz)
    mu = MATERIALS[material]
    ident = name(hz, material, seed)
    folder = out / "parents" / ident
    folder.mkdir(parents=True, exist_ok=False)
    sim, layout = build(hz, mu)
    parameters = dict(manifest["parameters"], wet_mu=mu)
    rng = np.random.default_rng(seed)
    xy = rng.normal(0, .002, 2)
    yaw = float(rng.normal(0, .004))
    sim.data.qpos[:2] += xy
    sim.data.qpos[3:7] = [np.cos(yaw / 2), 0, 0, np.sin(yaw / 2)]
    mujoco.mj_forward(sim.model, sim.data)
    sim._check_clear("cargo_box")
    info = dict(id=ident, seed=seed, hz=hz, material=material, mu=mu, start=utc(),
                protocol=protocol.name, protocol_sha256=sha(protocol), software=versions(),
                engine_sources=manifest["sources"], parameters=parameters,
                runner={f: sha(BASE / f) for f in ("verify_parents.py", "run_parent.py")},
                xy=xy.tolist(), yaw=yaw, route_m=layout["route_length_m"], deadline_s=900.,
                model=model_hash(sim), floor=layout["floor"], checkpoints={}, status="running",
                collision_masks=hashlib.sha256(masks(sim).tobytes()).hexdigest())
    write(folder / "manifest.json", info)
    write(folder / "layout.json", layout)
    print(ident, "begin", info["model"], flush=True)
    sim.step(3*hz)
    require(not sim.last_fault, "initialization fault")
    ik = BimanualIK(sim)
    pick = BimanualPick(sim, ik, parameters)
    mission = None
    trace = Trace(sim)
    pick_rows = []
    outcome = "task_timeout"
    max_load = np.zeros(4)
    for i in range(45000):
        if mission is None:
            pick.update()
            if sim.data.time - pick.state["start"] >= parameters["seconds"]:
                gate = score_lift_handoff(pick_rows)
                info["pickup"] = gate
                if not gate["handoff_qualified"]:
                    outcome = "pickup_unqualified"
                    break
                mission = WarehouseMission(sim, ik, pick.state)
                state = dict(pick=pick.state, mission=mission.state, layout=layout)
        else:
            mission.update()
        step(sim)
        if i % 2 == 0:
            obj, loads = trace.sample(mission.state["phase"] if mission else pick.state["phase"],
                                      mission.state["route_index"] if mission else -1)
            max_load = np.maximum(max_load, loads)
            if mission is None:
                pick_rows.append(dict(t=sim.data.time, object=obj, tilt_deg=sim.base_tilt_deg()))
        if i % 2500 == 0:
            print(ident, round(i/50.), sim.data.qpos[:3].round(3), flush=True)
        if mission is None:
            continue
        if mission.state["phase"] == "carry" and mission.state["route_index"] == 5:
            for label, y in MARKS.items():
                if label not in info["checkpoints"] and sim.data.xpos[sim._base, 1] > y:
                    info["checkpoints"][label] = save_checkpoint(sim, state, folder, label)
                    print(ident, label, info["checkpoints"][label]["xyz"], flush=True)
        if mission.state["finished"]:
            outcome = mission.state["outcome"]
            break

    if mission is not None:
        info["checkpoints"]["terminal"] = save_checkpoint(sim, state, folder, "terminal")
        info["placement"] = mission.state.get("placement", {}).get("criteria")
        info["policy_identity"] = RecoveryCheckpoint.load(folder/"terminal").policy_identity
    require(max_load[3] == 0 and model_hash(sim) == info["model"], "floor or model changed")
    info.update(trace.save(folder), status="complete", outcome=outcome,
                sampled_max_loads=max_load.tolist(), elapsed_s=sim.data.time-pick.state["start"],
                wall_s=round(time.monotonic()-start, 3), finish=utc())
    write(folder/"manifest.json", info)
    print(ident, outcome, info["elapsed_s"], info["wall_s"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hz", type=int, choices=(800, 1600))
    parser.add_argument("material", choices=MATERIALS)
    parser.add_argument("seed", type=int)
    parser.add_argument("out", type=Path)
    parser.add_argument("--protocol", type=Path, default=BASE/"protocol-01.md")
    run(**vars(parser.parse_args()))
