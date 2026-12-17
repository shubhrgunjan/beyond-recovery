"""Roll a verified warehouse state forward without changing the mission deadline."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import time

from contact import Contacts
from controls import ACTIONS, PUSH_TICKS, RATE, end_tick, force, override, resumed, route_m
from gates import load_mark, validated
from run_parent import BASE, Trace, physical_digest, save_checkpoint, utc
from verify_parents import (RecoveryCheckpoint, model_hash, np, read,
                            require, sha, step, write)


def source(out, ident, line, mark):
    folder, info, sim = validated(out, ident)
    gates = out/"gates"/ident
    mode = "nominal" if line == "nominal" else "replay"
    gatefile = gates/mode/"gate.json"
    proof = read(gatefile)
    require(proof["parent_sha256"] == sha(folder/"manifest.json")
            and proof["model"] == info["model"] and proof["status"] == "complete"
            and proof["outcome"] == "completed" and "terminal" in proof["checks"]
            and proof["checks"]["terminal"] == proof["checkpoints"]["terminal"]["digest"],
            "missing zero-impulse terminal parity")
    for filename, expected in proof["runner"].items():
        require(sha(BASE/filename) == expected, "gate code mismatch")
    if line == "avoid":
        folder = gates/"avoid"
        require(proof["alternative_sha256"] == sha(folder/"gate.json") and mark == "near",
                "alternate line binding failed")
    cp, state, mission = load_mark(sim, folder, proof, mark)
    require(mission.state["phase"] == "carry" and mission.state["route_index"] == 5,
            "fork outside the study aisle")
    return info, sim, cp, state, mission, sha(gatefile)


def identifier(ident, line, mark, impulse, action):
    return f"{ident}-{line}-{mark}-{impulse:+g}-{action}"


def row_signature(sim):
    d = sim.data
    h = hashlib.sha256()
    for arr in (d.qpos, d.qvel, d.ctrl, sim.policy.command):
        h.update(arr.tobytes())
    return h.hexdigest()


def run(out, ident, line, mark, impulse, action, protocol, *, prepared=None, design=None):
    t0 = time.monotonic()
    info, sim, cp, state, mission, proof = prepared or source(out, ident, line, mark)
    hz = info["hz"]
    origin = sim._tick
    first = sim.data.qpos[:3].copy()
    route = state["layout"]["route"]
    arc = route_m(first[:2], 5, route)
    key = identifier(ident, line, mark, impulse, action)
    folder = out/"forks"/key
    folder.mkdir(parents=True, exist_ok=False)
    vector = np.array(force(impulse))
    result = dict(id=key, parent=ident, seed=info["seed"], hz=hz, material=info["material"],
                  model=info["model"], line=line, mark=mark, impulse=impulse, action=action,
                  status="running", start=utc(), gate_sha256=proof, checkpoint=cp.digest,
                  physics=physical_digest(cp), force_n=vector.tolist(), duration_ticks=PUSH_TICKS,
                  protocol=protocol.name, protocol_sha256=sha(protocol),
                  runner={p: sha(BASE/p) for p in ("fork.py", "contact.py", "controls.py")},
                  xyz=first.tolist(), velocity=sim.data.qvel[:3].tolist(), initial_arc=arc,
                  clock_s=sim.data.time-state["pick"]["start"])
    if design is not None:
        result["design"] = design
    write(folder/"summary.json", result)
    trace = Trace(sim)
    obs = Contacts(sim, origin, trace, info["mu"])
    result["initial_loads"] = trace.sample("carry", 5)[1].tolist()
    # Never let a floating-point remainder add an extra force step.
    nforce = PUSH_TICKS*sim._decim
    sim._push = (vector.copy(), (nforce - .5) / hz)
    applied = np.zeros(3)
    resume = None
    max_tilt = peak_progress = 0.
    min_height = 10.
    min_retention = 10.
    outcome = "task_timeout"
    landmarks = {}
    max_loads = np.zeros(4)
    trace_end = 12 * RATE
    relative_t0 = float(sim.data.time)
    tick = 0
    for i in range(45000):
        if sim.data.time - state["pick"]["start"] >= 900:
            break
        mission.update()
        cmd = override(i, action)
        if cmd is not None:
            sim.policy.command[:] = cmd
        if i < trace_end:
            old_count = sim.policy.inference_count
            for j in range(sim._decim):
                sim.step(1)
                obs.observe()
                if i <= PUSH_TICKS:
                    actual = sim.data.xfrc_applied[sim._base, :3]
                    require(np.array_equal(actual, vector if i < PUSH_TICKS else np.zeros(3)),
                            "wrong substep force")
                    applied += actual
            require(not sim.last_fault and sim.policy.inference_count == old_count + 1
                    and np.isfinite(sim.data.qpos).all() and np.isfinite(sim.data.qvel).all()
                    and not any(w.number for w in sim.data.warning), "event simulation fault")
        else:
            step(sim)
        tick = i+1
        if tick == PUSH_TICKS:
            require(sim._push is None and np.allclose(applied/hz, [impulse,0,0], rtol=0, atol=1e-10),
                    "incorrect net impulse")
            result["applied_ns"] = (applied/hz).tolist()
            result["pre_response"] = physical_digest(RecoveryCheckpoint.capture(sim, state))
        if tick in (PUSH_TICKS, 11, 12, 25, 50, 85, 110, 160, 250, 500, 600):
            landmarks[str(tick)] = dict(xyz=sim.data.qpos[:3].tolist(), hash=row_signature(sim),
                                        command=sim.policy.command.tolist(), tilt=sim.base_tilt_deg())
        if tick <= trace_end or tick % 2 == 0 or mission.state["finished"]:
            obj, loads = trace.sample(mission.state["phase"], mission.state["route_index"])
            max_loads = np.maximum(max_loads, loads)
            height = obj["bottom_height_m"]
            tilt = sim.base_tilt_deg()
            max_tilt = max(max_tilt, tilt)
            min_height = min(min_height, height)
            if mission.state["phase"] == "carry":
                min_retention = min(min_retention, height)
            if resume is None:
                progress = route_m(sim.data.qpos[:2], mission.state["route_index"], route) - arc
                peak_progress = max(peak_progress, progress)
                if resumed(tick, action, progress, tilt, height, obj["support_contacts"],
                           min(obj["hand_normal_force_n"].values())):
                    resume = tick / RATE
        if mission.state["finished"]:
            outcome = mission.state["outcome"]
            break
    require("applied_ns" in result and sim._tick == origin + tick*sim._decim
            and model_hash(sim) == info["model"] and max_loads[3] == 0, "integrity failure")
    elapsed = sim.data.time-state["pick"]["start"]
    if outcome == "completed":
        require(elapsed <= 900 and mission.state["placement"]["qualified_sample"],
                "invalid completion")
    terminal = save_checkpoint(sim, state, folder, "terminal")
    fall = mission.state.get("fall_time")
    result.update(trace.save(folder), terminal=terminal, status="complete", outcome=outcome,
                  elapsed_s=elapsed, resumed_s=resume, peak_progress_before_resumption_m=peak_progress,
                  placement=mission.state.get("placement", {}).get("criteria"), landmarks=landmarks,
                  sampled_max_loads=max_loads.tolist(), peak_tilt=max_tilt,
                  first_fall_s=None if fall is None else fall - relative_t0,
                  min_height=min_height, min_carry_height=min_retention,
                  contact_12s=obs.save(folder), contacts_sha256=sha(folder/"contacts.npz"),
                  finish=utc(), wall_s=round(time.monotonic()-t0, 3))
    write(folder/"summary.json", result)
    print(key, outcome, resume, result["first_fall_s"], result["wall_s"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("ident")
    parser.add_argument("line", choices=("nominal", "avoid"))
    parser.add_argument("mark", choices=("approach", "near", "past"))
    parser.add_argument("impulse", type=float)
    parser.add_argument("action", choices=ACTIONS)
    parser.add_argument("--protocol", type=Path, default=BASE/"protocol-01.md")
    run(**vars(parser.parse_args()))
