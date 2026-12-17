"""Offline checks on native states and requested inputs. Does not import the engine."""
from __future__ import annotations

from hashlib import sha256
import json

import numpy as np

from controls import PUSH_TICKS, end_tick, force, override
from diagnostics import check, read, sha


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def native(folder, mark):
    """Recompute the engine's checkpoint digest, including solver and controller state.

    JSON on disk is already in the engine's encoded form. Compare a second digest
    with only the planned material change and static model identity removed.
    """
    meta = read(folder / "recovery-checkpoint.json")
    check(meta.pop("format_version") == 1 and meta["robot_id"] == "unitree_g1_43", folder)
    checksum = meta.pop("digest")
    h = sha256()
    with np.load(folder / "recovery-checkpoint.npz", allow_pickle=False) as fields:
        for key in ("native_state", "geom_friction"):
            a = np.ascontiguousarray(fields[key])
            for item in (key.encode(), a.dtype.str.encode(), canonical(list(a.shape))):
                h.update(item + b"\0")
            h.update(a.tobytes())
            if key == "native_state":
                physical = sha256(a.tobytes())
                # MuJoCo's integration state begins with time and generalized positions.
                if "xyz" in mark:
                    check(np.array_equal(a[1:4], mark["xyz"]), (folder, "position"))
                if "task_s" in mark:
                    elapsed = a[0] - meta["task_state"]["pick"]["start"]
                    check(elapsed == mark["task_s"], (folder, "clock"))
    h.update(canonical(meta))
    check(h.hexdigest() == checksum == mark["digest"], (folder, "checkpoint"))
    if "tick" in mark:
        check(meta["simulator"]["tick"] == mark["tick"], (folder, "tick"))
    if "physical_digest" in mark:
        for key in ("controller", "policy", "simulator", "policy_identity"):
            physical.update(canonical(meta[key]))
        for key in ("pick", "mission"):
            record = dict(meta["task_state"][key])
            record["parameters"] = {k:v for k,v in record["parameters"].items() if k != "wet_mu"}
            physical.update(canonical(record))
        check(physical.hexdigest() == mark["physical_digest"], (folder, "physical state"))
    return meta


def validate_trace(folder, record):
    check(sha(folder/"trace.npz") == record["trace_sha256"], (folder, "trace checksum"))
    for name, mark in record.get("checkpoints", {}).items():
        native(folder/name, mark)


def validate_fork(folder, record):
    """Check the saved impulse and all issued movement overrides, even for early failures."""
    validate_trace(folder, record)
    check(sha(folder/"contacts.npz") == record["contacts_sha256"], (folder, "contacts checksum"))
    meta = native(folder/"terminal", record["terminal"])
    mission = meta["task_state"]["mission"]
    if record["outcome"] != "task_timeout":
        check(mission["finished"] and mission["outcome"] == record["outcome"], (folder, "outcome"))
    else:
        check(record["elapsed_s"] >= 900 - 1e-7, (folder, "premature timeout"))
    with np.load(folder/"trace.npz",allow_pickle=False) as t:
        times = t["time"].ravel()
        check(len(times) == record["samples"] and len(times) >= PUSH_TICKS + 1 and
              np.all(np.diff(times) > 0), (folder, "sample clock"))
        applied = np.zeros_like(t["applied"])
        applied[1:PUSH_TICKS+1] = force(record["impulse"])
        check(np.array_equal(applied,t["applied"]), (folder, "force trace"))
        command = t["command"]
        n = min(len(times)-1, end_tick(record["action"]))
        req = [override(i,record["action"]) for i in range(PUSH_TICKS,n)]
        if req:
            check(np.array_equal(command[PUSH_TICKS+1:n+1], np.asarray(req,dtype=command.dtype)),
                  (folder, "response command trace"))
        start = record["clock_s"] + meta["task_state"]["pick"]["start"]
        check(np.allclose(times[:n+1],start+np.arange(n+1)*.02,
                          atol=np.spacing(times[n]),rtol=0), (folder, "policy ticks"))


def follow_checks(folder, record, delay=10):
    """Verify controls after a second decision. The previous force can appear at sample zero."""
    validate_trace(folder,record)
    terminal = native(folder/"terminal",record["terminal"])
    m = terminal["task_state"]["mission"]
    check((m["finished"] and m["outcome"]==record["outcome"]) or
          (record["outcome"]=="task_timeout" and record["elapsed_s"]>=900-1.e-7),(folder,"final state"))
    with np.load(folder/"trace.npz",allow_pickle=False) as trace:
        check(not trace["applied"][1:].any(),(folder,"new force"))
        commands = trace["command"]
        times = trace["time"].ravel()
        n = min(len(commands)-1,delay+end_tick_count(record["action"]))
        check(n>=delay and len(times)==record["samples"] and
              np.allclose(times[:n+1],record["clock_s"]+terminal["task_state"]["pick"]["start"]+
                          np.arange(n+1)*.02,atol=np.spacing(times[n]),rtol=0), (folder,"clock"))
        for j in range(delay,n):
            wanted = override(j-delay+PUSH_TICKS,record["action"])
            check(np.array_equal(commands[j+1], np.asarray(wanted,dtype=commands.dtype)),
                  (folder,"override",j))
        targets = trace["target"]
        # The 14 arm and 14 finger targets are contiguous at the end of the G1-43 control vector.
        i = min(delay+50,len(targets)-1)
        check(targets.shape[1]==43 and not np.ptp(targets[:delay+1,15:],axis=0).any(),
              (folder,"early upper-body edit"))
        if record["grip"]=="unchanged":
            check(not np.ptp(targets[:i+1,29:],axis=0).any(),(folder,"changed fingers"))
        elif i>delay:
            check(np.any(targets[i,29:]!=targets[delay,29:]),(folder,"no flexion"))
        if not record.get("changes"):
            check(not np.ptp(targets[:i+1,15:29],axis=0).any(),(folder,"unexpected arm change"))
            return
        for side,start in (("left",15),("right",22)):
            edit=record["changes"][side]
            ids=edit["ids"]
            check(ids==list(range(start,start+7)),(folder,"arm indices"))
            begin=np.asarray(edit["start"])
            offset=np.asarray(edit["offset"])
            check(np.linalg.norm(edit["requested_world_m"])<=.06000001 and
                  np.max(np.abs(offset))<=.18000001 and
                  (begin+offset>=np.asarray(edit["lower"])-1e-7).all() and
                  (begin+offset<=np.asarray(edit["upper"])+1e-7).all(), (folder,"arm bounds"))
            fraction=np.arange(0,i-delay+1)[:,None]/50
            expected=begin+offset*fraction**2*(3-2*fraction)
            check(np.allclose(targets[delay:i+1,ids],expected,atol=1e-6,rtol=0),(folder,"arm ramp"))


def end_tick_count(action):
    return end_tick(action)-PUSH_TICKS
