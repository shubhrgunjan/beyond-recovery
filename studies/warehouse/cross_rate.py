"""Cross initial states with physics timesteps without changing controller phase."""
from __future__ import annotations

import argparse
import copy
from pathlib import Path

import fork
from controls import ACTIONS
from run_parent import BASE, name
from verify_parents import (RecoveryCheckpoint, build, model_hash, np, read,
                            require, restore, sha)
from twinbench_engine.recovery_checkpoint import _canonical_json, _model_fingerprint


def transfer(out, from_hz, action, impulse):
    ident = name(from_hz, "low", 1)
    to_hz = 1600 if from_hz == 800 else 800
    alias = f"{ident}-to{to_hz}"
    protocol = BASE/"protocol-02.md"
    info, original, cp, _, _, gate = fork.source(out, ident, "nominal", "near")
    sim, layout = build(to_hz)
    require(sim._decim == to_hz//50 and cp.simulator["tick"] % (from_hz//50) == 0,
            "unaligned control boundary")
    # Against the original full binary, not just the reduced checkpoint hash.
    sim.model.opt.timestep = 1/from_hz
    require(model_hash(sim) == info["model"], "unexpected compiled model difference")
    sim.model.opt.timestep = 1/to_hz
    target = read(out/"parents"/name(to_hz, "low", 1)/"manifest.json")["model"]
    require(model_hash(sim) == target, "target binary mismatch")
    src = copy.deepcopy(cp)
    src.simulator["tick"] = cp.simulator["tick"] * to_hz // from_hz
    src.model_fingerprint = _model_fingerprint(sim.model)
    # Task metadata keeps the source world's original configuration for provenance.
    # The target physics step is declared separately and bound by model SHA-256.
    state, mission = restore(sim, src)
    now = RecoveryCheckpoint.capture(sim, state)
    require(np.array_equal(cp.native_state, now.native_state)
            and np.array_equal(cp.geom_friction, now.geom_friction)
            and cp.simulator["tick"]*to_hz == sim._tick*from_hz
            and sim._tick % sim._decim == 0 and model_hash(sim) == target,
            "state or model changed")
    for attr in ("controller", "policy", "policy_identity", "task_state"):
        require(_canonical_json(getattr(cp, attr)) == _canonical_json(getattr(now, attr)),
                f"changed {attr}")
    require(_canonical_json(dict(cp.simulator, tick=sim._tick)) == _canonical_json(now.simulator),
            "simulation state changed")
    details = dict(original_parent=ident, original_hz=from_hz, target_hz=to_hz,
                   original_checkpoint=cp.digest, original_model=info["model"],
                   original_tick=original._tick, target_tick=sim._tick,
                   native_equal=True, controller_equal=True, task_equal=True,
                   model_equal_except_dt=True, adapter_sha256=sha(__file__))
    if impulse:
        zero_id = fork.identifier(alias, "nominal", "near", 0, "continue")
        path = out/"forks"/zero_id/"summary.json"
        proof = read(path)
        require(proof["status"] == "complete" and proof["outcome"] == "completed"
                and proof["checkpoint"] == now.digest and proof["model"] == target
                and proof["design"] == details and proof["protocol_sha256"] == sha(protocol),
                "no successful transfer control")
        details["zero_sha256"] = sha(path)
    else:
        require(action == "continue", "zero-push control must be ordinary continuation")
    prepared = (dict(info, hz=to_hz, model=target), sim, now, state, mission, gate)
    fork.run(out, alias, "nominal", "near", impulse, action, protocol,
             prepared=prepared, design=details)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("from_hz", type=int, choices=[800, 1600])
    p.add_argument("action", choices=ACTIONS)
    p.add_argument("impulse", type=int, choices=[0, 36])
    transfer(**vars(p.parse_args()))
