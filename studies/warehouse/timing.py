"""Restore the state on either side of an archived spatial trigger, or at a fixed offset."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import time

from controls import ACTIONS
import fork
from gates import load_mark, validated
from run_parent import BASE, Trace, save_checkpoint, utc
from verify_parents import (RecoveryCheckpoint, model_hash, np, read, require,
                            restore, sha, step, write)

DEVELOPMENT = "protocol-03.md"
REPLICATION = "protocol-04.md"
STRIDE = tuple(range(-12, 13, 4))


def timing_offset(seed):
    raw = hashlib.sha256(f"br-phase-v1/{seed}".encode("ascii")).digest()[:8]
    return int.from_bytes(raw, "big") % 28


def requested(info):
    seed = info["seed"]
    if seed == 1:
        return {f"near{n:+03d}": ("near", n) for n in STRIDE if n != 0}
    require(100 <= seed <= 119, "outside study")
    markers = ("near",) if info["material"] == "dry" else ("approach", "near", "past")
    return {m: (m, timing_offset(seed)) for m in markers}


def prepare(out, ident):
    t0 = time.monotonic()
    folder, info, sim = validated(out, ident)
    pilot = info["seed"] == 1
    protocol = BASE / (DEVELOPMENT if pilot else REPLICATION)
    if not pilot:
        require(info["protocol_sha256"] == sha(protocol), "parent protocol mismatch")
    target = out / "timing" / ident
    target.mkdir(parents=True, exist_ok=False)
    result = dict(parent=ident, model=info["model"], parent_sha256=sha(folder/"manifest.json"),
                  runner={f: sha(BASE/f) for f in ("gates.py", "timing.py", "controls.py")},
                  protocol=protocol.name, protocol_sha256=sha(protocol), start=utc(),
                  checks={}, checkpoints={}, status="running", planned=requested(info))
    write(target/"gate.json", result)
    refs = info["checkpoints"]
    schedule = {refs[m]["tick"]+n*sim._decim: label
                for label, (m,n) in result["planned"].items()}
    original = {r["tick"]: mark for mark, r in refs.items()}
    end = refs["terminal"]["tick"]
    if pilot:
        basegate = out/"gates"/ident/"nominal/gate.json"
        proof = read(basegate)
        require(proof["status"] == "complete" and proof["parent_sha256"] == result["parent_sha256"]
                and proof["checks"]["terminal"] == refs["terminal"]["digest"]
                and proof["checks"]["past"] == refs["past"]["digest"], "missing pilot parity")
        result["suffix_sha256"] = sha(basegate)
        end = refs["past"]["tick"]
    cp, state, mission = load_mark(sim, folder, info, "approach")
    trace = Trace(sim)
    max_loads = np.zeros(4)
    print(ident, "gate", result["planned"], flush=True)
    while True:
        tick = sim._tick
        if tick in original:
            label = original[tick]
            current = RecoveryCheckpoint.capture(sim, state)
            require(current.digest == refs[label]["digest"], f"unaligned at {label}")
            result["checks"][label] = current.digest
        if tick in schedule:
            label = schedule[tick]
            require(mission.state["phase"] == "carry" and mission.state["route_index"] == 5,
                    "timed fork reached wrong route segment")
            result["checkpoints"][label] = save_checkpoint(sim, state, target, label)
            cp, state, mission = load_mark(sim, target, result, label)
        if tick == end:
            break
        require(tick < end and not mission.state["finished"], "unexpected terminal tick")
        mission.update()
        step(sim)
        if sim._tick % (2*sim._decim) == 0:
            _, loads = trace.sample(mission.state["phase"], mission.state["route_index"])
            max_loads = np.maximum(max_loads, loads)
    require(set(result["checkpoints"]) == set(result["planned"])
            and max_loads[3] == 0 and model_hash(sim) == info["model"], "incomplete replay")
    if not pilot:
        require(mission.state["outcome"] == "completed" and "terminal" in result["checks"],
                "zero continuation failed")
    result.update(trace.save(target), status="complete", verified_terminal=refs["terminal"]["digest"],
                  direct_terminal=not pilot, sampled_max_loads=max_loads.tolist(), finish=utc(),
                  wall_s=round(time.monotonic()-t0, 3))
    write(target/"gate.json", result)
    print(ident, "exact replay", result["wall_s"], flush=True)


def run(out, ident, mark, action):
    folder, info, sim = validated(out, ident)
    seed = info["seed"]
    gatefile = out/"timing"/ident/"gate.json"
    gate = read(gatefile)
    protocol = BASE / (DEVELOPMENT if seed == 1 else REPLICATION)
    require(gate["status"] == "complete" and gate["parent_sha256"] == sha(folder/"manifest.json")
            and gate["model"] == info["model"] and gate["protocol_sha256"] == sha(protocol)
            and gate["verified_terminal"] == info["checkpoints"]["terminal"]["digest"]
            and tuple(gate["planned"][mark]) == requested(info)[mark], "timing gate mismatch")
    for filename, expected in gate["runner"].items():
        require(sha(BASE/filename) == expected, "gate code changed")
    origin, shift = gate["planned"][mark]
    cp, state, mission = load_mark(sim, gatefile.parent, gate, mark)
    require(sim._tick == info["checkpoints"][origin]["tick"] + shift*sim._decim,
            "timing offset error")
    details = dict(original_mark=origin, shift_ticks=shift, adapter_sha256=sha(__file__))
    if origin == "near":
        partner = ident.replace("-dry", "-low") if info["material"] == "dry" else ident.replace("-low", "-dry")
        pairpath = out/"timing"/partner/"gate.json"
        pair = read(pairpath)
        require(pair["status"] == "complete" and pair["parent"] == partner
                and pair["protocol_sha256"] == gate["protocol_sha256"]
                and pair["checkpoints"][mark]["physical_digest"] == gate["checkpoints"][mark]["physical_digest"],
                "unmatched pre-intervention material state")
        details["partner_sha256"] = sha(pairpath)
    prepared = (info, sim, cp, state, mission, sha(gatefile))
    fork.run(out, ident, "nominal", mark, 36, action, protocol, prepared=prepared, design=details)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("ident")
    p.add_argument("--mark")
    p.add_argument("--action", choices=ACTIONS)
    a = p.parse_args()
    if a.mark is None and a.action is None:
        prepare(a.out, a.ident)
    elif a.mark is not None and a.action is not None:
        run(a.out, a.ident, a.mark, a.action)
    else:
        p.error("specify both --mark and --action, or neither for replay qualification")
