"""Run exact no-push replay gates or qualify a pre-impact line choice."""
from __future__ import annotations

import argparse
import math
from pathlib import Path
import time

from controls import line_command
from run_parent import (BASE, MARKS, MATERIALS, Trace, name, physical_digest,
                        save_checkpoint, utc)
from verify_parents import (RecoveryCheckpoint, build, model_hash, np, parent,
                            read, require, restore, sha, step, versions, write)


def validated(out, ident):
    folder = out / "parents" / ident
    info = read(folder / "manifest.json")
    _, original, _ = parent(info["hz"])
    require(info["id"] == ident == name(info["hz"], info["material"], info["seed"])
            and info["status"] == "complete" and info["outcome"] == "completed"
            and info["pickup"]["handoff_qualified"] and all(info["placement"].values())
            and info["elapsed_s"] <= 900 and info["sampled_max_loads"][3] == 0,
            "parent eligibility failed")
    require(info["engine_sources"] == original["sources"] and info["software"] == versions(),
            "model or engine version changed")
    for file, digest in info["runner"].items():
        require(sha(BASE/file) == digest, f"parent runner changed: {file}")
    sim, layout = build(info["hz"], info["mu"])
    require(model_hash(sim) == info["model"] and layout == read(folder/"layout.json"),
            "rebuilt parent model mismatch")
    return folder, info, sim


def load_mark(sim, folder, info, mark):
    cp = RecoveryCheckpoint.load(folder / mark)
    reference = info["checkpoints"][mark]
    require(cp.digest == reference["digest"] and physical_digest(cp) == reference["physical_digest"],
            "checkpoint not bound to its parent")
    state, mission = restore(sim, cp)
    require(model_hash(sim) == info["model"], "physics changed on restore")
    return cp, state, mission


def gate(out, ident, mode, protocol):
    """One replay with chained digest-checked restores at every decision point."""
    t0 = time.monotonic()
    folder, info, sim = validated(out, ident)
    offset = -.10 if mode == "avoid" else 0.
    target = out / "gates" / ident / mode
    target.mkdir(exist_ok=False, parents=True)
    result = dict(parent=ident, model=info["model"], parent_sha256=sha(folder/"manifest.json"),
                  runner={f: sha(BASE/f) for f in ("gates.py", "controls.py")},
                  protocol=protocol.name, protocol_sha256=sha(protocol), start=utc(),
                  mode=mode, offset=offset, checks={}, checkpoints={}, status="running")
    write(target/"gate.json", result)
    if mode == "replay":
        alt = target.parent / "avoid"
        ref = read(alt/"gate.json")
        require(ref["status"] == "complete" and ref["outcome"] == "completed"
                and ref["parent_sha256"] == result["parent_sha256"] and ref["runner"] == result["runner"],
                "alternative not ready")
        folder, info = alt, ref
        result["alternative_sha256"] = sha(alt/"gate.json")
    first = "near" if mode == "replay" else "approach"
    cp, state, mission = load_mark(sim, folder, info, first)
    result["first"] = cp.digest
    trace = Trace(sim)
    max_loads = np.zeros(4)
    checks = {r["tick"]: k for k, r in info["checkpoints"].items()
              if k != first and r["tick"] > sim._tick} if not offset else {}
    result["checkpoints"][first] = info["checkpoints"][first]
    print(ident, mode, "from", first, flush=True)
    for i in range(45000):
        if sim.data.time-state["pick"]["start"] >= 900:
            break
        mission.update()
        pre = bool(offset and "near" not in result["checkpoints"])
        if pre:
            rot = sim.data.xmat[sim._base].reshape(3, 3)
            yaw = math.atan2(rot[1, 0], rot[0, 0])
            require(mission.state["route_index"] == 5, "unexpected pre-impact segment")
            sim.policy.command[:] = line_command(float(sim.data.xpos[sim._base, 0]), yaw,
                                                 sim.policy.command, offset)
        step(sim)
        if pre or i % 2 == 0:
            _, loads = trace.sample(mission.state["phase"], mission.state["route_index"])
            max_loads = np.maximum(max_loads, loads)
        if pre and sim.data.xpos[sim._base, 1] > MARKS["near"]:
            result["checkpoints"]["near"] = save_checkpoint(sim, state, target, "near")
            result["approach_loads"] = max_loads.tolist()
            print(ident, mode, "reached", result["checkpoints"]["near"], flush=True)
        if sim._tick in checks:
            label = checks[sim._tick]
            current = RecoveryCheckpoint.capture(sim, state)
            ref = info["checkpoints"][label]
            require(current.digest == ref["digest"], f"trajectory mismatch at {label}")
            result["checks"][label] = current.digest
            result["checkpoints"][label] = ref
            print(ident, mode, label, "exact", flush=True)
            if label != "terminal":
                cp, state, mission = load_mark(sim, folder, info, label)
        if mission.state["finished"]:
            break
    outcome = mission.state["outcome"] or "task_timeout"
    if offset:
        result["checkpoints"]["terminal"] = save_checkpoint(sim, state, target, "terminal")
    else:
        require(outcome == "completed" and "terminal" in result["checks"]
                and len(result["checks"]) == len(checks), "missing replay comparison")
    require(max_loads[3] == 0 and model_hash(sim) == info["model"], "model changed")
    result.update(trace.save(target), status="complete", outcome=outcome, finish=utc(),
                  elapsed_s=sim.data.time-state["pick"]["start"], sampled_max_loads=max_loads.tolist(),
                  wall_s=round(time.monotonic()-t0, 3))
    write(target/"gate.json", result)
    print(ident, mode, outcome, result["elapsed_s"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("ident")
    p.add_argument("mode", choices=["nominal", "avoid", "replay"])
    p.add_argument("--protocol", type=Path, default=BASE/"protocol-01.md")
    gate(**vars(p.parse_args()))
