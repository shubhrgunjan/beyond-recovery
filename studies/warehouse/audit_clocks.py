"""Check the archived response timing against the first 7 samples of each trace."""
from collections import Counter
from pathlib import Path
import json
import sys
from audit_history import timing

archive = Path(".cache/cargo-recovery-forks")
index = json.load(open(sys.argv[1]))
rows = []
for r in index:
    folder = archive / r
    m = json.loads((folder / "manifest.json").read_text())
    p = m["protocol"]
    if p["impulse_magnitude_ns"] == 0 or p["recovery"] == "continue":
        continue
    with (folder / "trace.jsonl").open() as f:
        x = [json.loads(next(f)) for _ in range(7)]
    nforce, n = timing(p["physics_hz"], p["fork_sim_time_s"])
    t = [round(y["elapsed_s"] * 1000) for y in x]
    phases = [y["recovery_phase"] for y in x]
    if t != [20,60,100,140,180,220,260] or phases[6] == "continue_policy":
        raise ValueError(f"bad trace timing {r}")
    if (phases[5] == "continue_policy") != (n > 10):
        raise ValueError(f"prediction mismatch {r}")
    rows.append(dict(id=r, predicted_ms=n*20, phase_after_220ms=phases[5],
                     phase_after_260ms=phases[6], checkpoint=m["parent_checkpoint"]))
out = dict(count=len(rows), inferred_onset_ms=Counter(str(x["predicted_ms"]) for x in rows),
           timing_by_checkpoint={c:Counter(str(x["predicted_ms"]) for x in rows if x["checkpoint"] == c)
                                 for c in sorted({x["checkpoint"] for x in rows})}, rows=rows)
Path(sys.argv[2]).write_text(json.dumps(out, sort_keys=True, indent=2)+"\n")
print(out["count"], out["inferred_onset_ms"],out["timing_by_checkpoint"])
