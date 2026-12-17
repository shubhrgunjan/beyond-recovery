"""Execute an explicit matrix of verified forks. Does not redo existing cases."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

from controls import ACTIONS
from fork import identifier
from run_parent import BASE, name, utc
from verify_parents import read, require, sha, write


def execute(out, cells, jobs, label, protocol):
    require(1 <= jobs <= 10, "invalid worker count")
    planned = {identifier(*c):c for c in cells}
    require(len(cells) == len(planned), "duplicate cell")
    (out/"logs").mkdir(exist_ok=True, parents=True)
    ledger = out/"plans"/f"{label}.json"
    design = dict(protocol=protocol.name, digest=sha(protocol), cases=list(planned))
    if ledger.exists():
        previous = read(ledger)
        require(all(previous[k] == v for k,v in design.items()), "cannot revise an existing plan")
    else:
        write(ledger, dict(start=utc(), **design))

    def one(key):
        dest = out/"forks"/key
        if dest.exists():
            rec = read(dest/"summary.json")
            require(rec["id"] == key and rec["status"] == "complete"
                    and rec["protocol_sha256"] == design["digest"], "prior case needs review")
            print("reused", key, flush=True)
            return 0
        args = [sys.executable, "-u", str(BASE/"fork.py"), str(out),
                *map(str, planned[key]), "--protocol", str(protocol)]
        logfile = out/"logs"/(key+".log")
        with logfile.open("w") as stream:
            cmd = subprocess.run(args, stdout=stream, stderr=subprocess.STDOUT)
        print(logfile.read_text()[-750:], end="", flush=True)
        return cmd.returncode

    print(utc(), label, len(cells), "planned", flush=True)
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        codes = list(pool.map(one, planned))
    require(not any(codes), "one or more technical errors, review logs")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("label")
    p.add_argument("--protocol", type=Path, default=BASE/"protocol-01.md")
    p.add_argument("--seeds", type=int, nargs="+", default=[1])
    p.add_argument("--rates", type=int, nargs="+", required=True)
    p.add_argument("--impulses", type=float, nargs="+", default=[36.])
    p.add_argument("--conditions", nargs="+", required=True,
                   help="material/line/mark, e.g. low/nominal/near")
    p.add_argument("--actions", nargs="+", choices=ACTIONS, default=ACTIONS)
    p.add_argument("--jobs", type=int, default=4)
    args = p.parse_args()
    cells = []
    for seed in args.seeds:
        for hz in args.rates:
            for impulse in args.impulses:
                for condition in args.conditions:
                    material, line, mark = condition.split("/")
                    ident = name(hz, material, seed)
                    for action in args.actions:
                        cells.append((ident, line, mark, impulse, action))
    execute(args.out, cells, args.jobs, args.label, args.protocol)


if __name__ == "__main__":
    main()
