"""Rebuild the first checkpoint from the original summary files and paired pose traces."""
from __future__ import annotations
import csv
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from controls import ACTIONS

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "artifacts/warehouse"
WEB = ROOT / "reports/warehouse"
EVIDENCE = WEB / "evidence"
MEDIA = WEB / "media"
CONDS = (("low","nominal","approach"), ("low","nominal","near"),
         ("low","nominal","past"), ("dry","nominal","near"),
         ("low","avoid","near"), ("dry","avoid","near"))
COLUMNS = ("Continue", "Stop", "Back", "+Y", "-Y")
LABELS = ("Low / before", "Low / near", "Low / past", "Dry / near",
          "Low / shifted", "Dry / shifted")
SYMBOL = dict(completed="OK", payload_dropped="Drop", robot_fell="Fall",
              placement_failed="Miss", task_timeout="Time")


def read(p):
    return json.loads(p.read_text())


def sha(p):
    return sha256(p.read_bytes()).hexdigest()


def bank(tag):
    records = []
    for action in ACTIONS:
        path = RAW / "forks" / f"{tag}-+36-{action}" / "summary.json"
        r = read(path)
        assert r["status"] == "complete" and r["id"] == path.parent.name
        assert r["action"] == action and r["applied_ns"] == [36,0,0] and r["duration_ticks"] == 10
        assert r["protocol_sha256"] == sha(Path(__file__).parent/r["protocol"])
        assert r["contact_12s"]["inactive_floor"]["first_s"] is None
        records.append(r)
    for key in ("checkpoint","physics","pre_response","gate_sha256","model"):
        assert len({r[key] for r in records}) == 1, (key, tag)
    return records


def K(records):
    return sum(r["outcome"] == "completed" for r in records)


def paired_video():
    video = read(MEDIA / "video.json")
    assert video["sha256"] == sha(MEDIA/video["file"])
    evidence, first = {}, {}
    for name, digest in zip(video["original_runs"], video["trace_hashes"], strict=True):
        folder = RAW/"forks"/name
        r = read(folder/"summary.json")
        assert sha(folder/"trace.npz") == r["trace_sha256"] == digest
        with np.load(folder/"trace.npz") as tr:
            time = tr["time"][:,0].astype(float)
            time -= time[0]
            q = tr["qpos"]
            h = tr["load"][:,:2]
            sep = np.linalg.norm(q[:,:2]-q[:,50:52], axis=1)
            for k in ("qpos","qvel","ctrl","load"):
                a = tr[k][time < .201]
                assert len(a) == 11 and np.array_equal(first.setdefault(k,a), a)
            data = {}
            for t in [5, 52, 62, 68, -1]:
                j = -1 if t == -1 else np.argmin(abs(time-t))
                data["end" if t == -1 else str(t)] = {
                    "s": round(float(time[j]), 2), "xy_m": round(float(sep[j]), 3),
                    "pelvis_xy": q[j,:2].tolist(), "crate_xy": q[j,50:52].tolist(),
                    "hand_n": h[j].tolist(), "hands_over_1N": int((h[j] > 1).sum())}
            data["last_hand_load_over_1N_s"] = round(float(time[(h>1).any(axis=1)][-1]),2)
            data["outcome"] = r["outcome"]
            evidence[r["action"]] = data
    assert evidence["stop"]["outcome"] == "placement_failed"
    assert evidence["continue"]["outcome"] == "completed"
    return evidence


def gather():
    batches, crossed, controls, rows = {}, {}, [], []
    for hz in (800,1600):
        for material in ("low","dry"):
            uid = f"s001-{hz}-{material}"
            parent = read(RAW/f"parents/{uid}/manifest.json")
            a, b, c = [read(RAW/f"gates/{uid}/{mode}/gate.json")
                       for mode in ("nominal","avoid","replay")]
            assert all(r["status"]=="complete" and r["outcome"]=="completed" for r in (parent,a,b,c))
            assert a["checks"]["terminal"]==parent["checkpoints"]["terminal"]["digest"]
            assert c["checks"]["terminal"]==b["checkpoints"]["terminal"]["digest"]
            controls.append(dict(id=uid, time=parent["elapsed_s"], shifted=b["elapsed_s"],
                                 hash=parent["trace_sha256"], terminal=a["checks"]["terminal"],
                                 shifted_terminal=c["checks"]["terminal"]))
        assert controls[-1]["hash"] == controls[-2]["hash"]
        batches[hz] = [bank(f"s001-{hz}-{mu}-{line}-{mark}") for mu,line,mark in CONDS]
        for u,v in [(1,3),(4,5)]:
            for key in ("physics","pre_response"):
                assert batches[hz][u][0][key] == batches[hz][v][0][key]
        tag = f"s001-{hz}-low-to{2400-hz}-nominal-near"
        zero = read(RAW / f"forks/{tag}-+0-continue/summary.json")
        assert zero["outcome"] == "completed" and zero["applied_ns"] == [0,0,0]
        crossed[hz] = bank(tag)
        for batch in batches[hz]+[crossed[hz]]:
            for r in batch:
                row = {k:r[k] for k in ("id","protocol","seed","hz","material","line","mark",
                    "action","outcome","resumed_s","first_fall_s","clock_s","elapsed_s","physics",
                    "pre_response","trace_sha256","protocol_sha256")}
                row.update(source_hz=hz,x_m=r["xyz"][0],y_m=r["xyz"][1],vx=r["velocity"][0],
                           tile_first_s=r["contact_12s"]["tile"]["first_s"],
                           shelf_first_s=r["contact_12s"]["shelf"]["first_s"])
                rows.append(row)
    assert [list(map(K,batches[h])) for h in batches]==[[5,3,5,4,2,4],[5,0,5,4,0,4]]
    assert list(map(K,crossed.values())) == [3,3]
    assert len(rows)==70 and len({x["id"] for x in rows})==70
    case = paired_video()
    with open(EVIDENCE/"pilot.csv","w", newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (EVIDENCE/"pilot.json").write_text(json.dumps({"controls":controls,"replay":case,
         "source_rates":list(batches), "order":LABELS, "counts":[list(map(K,v)) for v in batches.values()],
         "crossed_counts":list(map(K,crossed.values()))},indent=2)+"\n")
    return batches, crossed, case


if __name__ == "__main__":
    banks, crossed, pair = gather()
    for hz, groups in banks.items():
        for label, g in zip([*LABELS,"Cross-rate"], [*groups,crossed[hz]]):
            print(hz, label, K(g), " ".join(SYMBOL[r["outcome"]] for r in g))
    print({a:(d["62"]["xy_m"], d["end"]["xy_m"]) for a,d in pair.items()})
