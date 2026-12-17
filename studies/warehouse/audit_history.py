"""Recount the older warehouse evidence from manifests, separately by study."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path

from controls import ACTIONS

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT/"reports/cargo-recovery"


def from_cache(name):
    """Map recorded native paths onto this copy of the archive."""
    parts=Path(name).parts
    if ".cache" not in parts or ".." in parts:
        raise ValueError("invalid archived source path")
    return Path(*parts[parts.index(".cache")+1:])


def load(path, expected=None):
    data = path.read_bytes()
    if expected and hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"bad SHA-256 for {path}")
    return json.loads(data)


def check(ok, context):
    if not ok:
        raise ValueError(context)


def timing(hz, t0):
    """Emulate archived sim.py force countdown and floating elapsed comparison."""
    dt = 1/hz
    remaining = .2
    n = 0
    while remaining > 0:
        remaining -= dt
        n += 1
    t = t0
    m = 0
    while t - t0 < .2:
        for _ in range(hz//50):
            t += dt
        m += 1
    return n, m


def audit(raw):
    report = load(ARCHIVE/"report-data.json")
    groups = defaultdict(dict)
    counts = Counter()
    cases = set()
    delay = Counter()
    misses = []
    for rec in report["forks"]:
        rid = rec["id"]
        check(rid not in cases and rec["included_in_counts"], rid)
        cases.add(rid)
        m, s = [load(ARCHIVE/rec["links"][k], rec[k+"_sha256"]) for k in ("manifest", "summary")]
        p = m["protocol"]
        check(m["status"] == "complete" and s["id"] == rid == m["id"]
              and s["parent_checkpoint_digest"] == rec["checkpoint_digest"] == m["parent_checkpoint_digest"]
              and s["recovery"] == rec["action"] == p["recovery"]
              and s["outcome"] == rec["raw_outcome"] == m["outcome"]
              and s["original_mission_completed"] == (s["outcome"] == "completed")
              and s["effective_deadline_s"] == 900 and not s["deadline_control"], rid)
        impulse = s["impulse_magnitude_ns"]
        check(impulse == p["impulse_magnitude_ns"] == rec["impulse_ns"]
              and math.isclose(math.dist(p["world_force_vector_n"], [0,0,0]) * .2, impulse, abs_tol=1e-9),
              "pulse " + rid)
        if not impulse:
            counts["zero"] += 1
            counts["zero_completed"] += int(s["original_mission_completed"])
            continue
        key = (s["parent_checkpoint_digest"], s["impulse_sign_base_local_y"], impulse)
        check(rec["action"] not in groups[key], ("duplicate", key))
        groups[key][rec["action"]] = s["outcome"]
        counts["resumed"] += int(s["first_task_resumption_s_after_fork"] is not None)
        counts["disturbed"] += 1
        counts[s["outcome"]] += 1
        if s["recovery"] != "continue":
            _, n = timing(p["physics_hz"], p["fork_sim_time_s"])
            delay[str(n*20)] += 1
        if s["outcome"] != "completed":
            placement = s["last_trace_sample"]["placement"]
            false = [key for key, value in placement["criteria"].items() if not value]
            misses.append(dict(id=rid, action=s["recovery"], last_failed_criteria=false,
                               inset_m=placement["thresholds"]["footprint_inset_m"]))
    check(all(set(g) == set(ACTIONS) for g in groups.values()), "partial response bank")
    result = dict(index_date=report["generated_utc"], archived_records=len(cases),
                  reference_counts=counts, unique_disturbed_checkpoints=len({k[0] for k in groups}),
                  disturbed_banks=len(groups), response_onset_ms_by_clock=delay, misses=misses,
                  K_histogram=Counter(sum(a == "completed" for a in g.values()) for g in groups.values()))
    material = {}
    for study in report.get("material_studies", []):
        sub = defaultdict(list)
        for case in study["cases"]:
            loc = raw / from_cache(case["source_path"])
            m, s = (load(loc/f) for f in ("manifest.json","summary.json"))
            check(m["id"] == s["id"] == case["run_id"] and m["status"] == "complete"
                  and s["outcome"] == case["outcome"] and case["action"] == s["recovery"]
                  and s["impulse_magnitude_ns"] == case["impulse_ns"]
                  and s["wet_mu"] == case["wet_mu"], loc)
            group = (case["seed"], s["wet_mu"], s["impulse_magnitude_ns"])
            sub[group].append(dict(id=m["id"], outcome=s["outcome"], action=s["recovery"],
                                   resumed=s["first_task_resumption_s_after_fork"] is not None))
        material[study["id"]] = [dict(seed=k[0], mu=k[1], ns=k[2], cases=v,
                                      K=sum(x["outcome"] == "completed" for x in v))
                                 for k,v in sorted(sub.items())]
    result["material"] = material
    sweeps = []
    for b in report.get("resolution_sweep_banks", []):
        actions = {}
        for case in b["runs"]:
            files = {r["label"]: load(ARCHIVE/r["path"], r["sha256"]) for r in case["files"]}
            m, s = files["manifest"], files["summary"]
            check(case["run_id"] == s["id"] == m["id"] and case["outcome"] == s["outcome"]
                  and case["recovery"] == s["recovery"], case["run_id"])
            p = m["protocol"]
            n, response = timing(b["physics_hz"], p["fork_sim_time_s"])
            actions[s["recovery"]] = s["outcome"]
        check(set(actions) == set(ACTIONS), "invalid resolution bank")
        sweeps.append(dict(hz=b["physics_hz"], mu=b["wet_mu"], ns=b["impulse_ns"],
                           K=sum(x=="completed" for x in actions.values()), actions=actions,
                           implied_force_steps=n, implied_response_ms=20*response,
                           implied_ns=b["impulse_ns"] * n / (b["physics_hz"]*.2)))
    result["resolution_sweeps"] = sweeps
    result["clock_note"] = "Timing inferred by replaying the old floating-point timer, not a measured hardware impulse."
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--archive", type=Path, default=ROOT/"artifacts/warehouse/archive")
    cli.add_argument("--output", type=Path, default=ROOT/"reports/warehouse/evidence/archive.json")
    args = cli.parse_args()
    data = audit(args.archive)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(data, sort_keys=True, indent=2)+"\n")
    print({k:v for k,v in data.items() if k not in ("material", "resolution_sweeps")})
