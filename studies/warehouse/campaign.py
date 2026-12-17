"""Run the frozen finite set of stage 4 jobs, respecting prerequisites and a shared CPU budget.

Call from the TwinBench engine using the same Python environment as run_parent.py.
An independent parent launch may own some seeds. Such parents are read-only here.
No writes to the engine, no task retry or replacement. Review any interrupted record.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

from controls import ACTIONS

BASE = Path(__file__).resolve().parent
PROTOCOL = BASE/"protocol-04.md"
RATES = (800, 1600)
SEEDS = range(100, 120)
MATERIALS = ("low","dry")


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class Job:
    label: str
    path: Path
    args: tuple
    requires: tuple = ()
    external: bool = False


def build_plan(out, external=()):
    plan = []
    for seed in SEEDS:
        group = []
        gates = []
        branches = []
        for hz in RATES:
            names = [f"s{seed}-{hz}-{mu}" for mu in MATERIALS]
            for ident, mu in zip(names,MATERIALS):
                group.append(Job("parent-"+ident,out/"parents"/ident/"manifest.json",
                         (BASE/"run_parent.py",hz,mu,seed,out,"--protocol",PROTOCOL),(), seed in external))
                gates.append(Job("gate-"+ident,out/"timing"/ident/"gate.json",
                         (BASE/"timing.py",out,ident),("parent-"+ident,)))
            for mark in ("near","approach","past"):
                required = tuple("gate-"+n for n in names) if mark=="near" else ("gate-"+names[0],)
                for action in ACTIONS:
                    for ident in (names if mark=="near" else names[:1]):
                        uid = f"{ident}-nominal-{mark}-+36-{action}"
                        branches.append(Job(uid,out/"forks"/uid/"summary.json",
                           (BASE/"timing.py",out,ident,"--mark",mark,"--action",action),required))
        plan.extend([*group,*gates,*branches])
    assert len(plan)==960 and len(set(j.label for j in plan))==len(plan)
    return plan


def running_jobs(out):
    # Read only script paths to count this study's other workers, e.g. the timing survey.
    count=0
    root=str(out).encode()+b"/"
    for p in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            args=p.read_bytes().split(b"\x00")
        except OSError:
            continue
        if b"python" in args[0] and any(a.startswith(root) and a.endswith(
                (b"/run_parent.py",b"/timing.py",b"/fork.py",b"/gates.py",b"/cross_rate.py"))
                for a in args[1:4]):
            count+=1
    return count


def run(out, external, limit):
    plan=build_plan(out,external)
    (out/"logs").mkdir(parents=True,exist_ok=True)
    (out/"plans").mkdir(parents=True,exist_ok=True)
    guard=(out/"logs"/"replication.lock").open("a")
    fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
    digest=hashlib.sha256(PROTOCOL.read_bytes()).hexdigest()
    ledger=out/"plans"/"replication.json"
    definition=dict(jobs={job.label:job.requires for job in plan},protocol_hash=digest)
    contents=json.dumps(definition,indent=1,sort_keys=True)+"\n"
    if ledger.exists() and contents!=ledger.read_text():
        raise ValueError("replication plan changed")
    if not ledger.exists():
        ledger.write_text(contents)
    completed=set()
    blocked={}
    children={}
    checked={}
    print(utc(), "study",digest, "jobs",len(plan),"max",limit,flush=True)
    while len(completed)+len(blocked)<len(plan):
        for key,(child,log) in list(children.items()):
            rc=child.poll()
            if rc is not None:
                log.close()
                del children[key]
                if rc:
                    blocked[key]=f"exit code {rc}"
                    print(utc(),key,blocked[key],flush=True)
        capacity=limit-max(len(children),running_jobs(out))
        space=shutil.disk_usage(out).free>6*1024**3
        if not space and not children:
            raise RuntimeError("less than 6 GiB of free working space")
        for j in plan:
            k=j.label
            if k in completed or k in children or k in blocked:
                continue
            if any(dep in blocked for dep in j.requires):
                blocked[k]="missing prerequisite"
                continue
            if not completed.issuperset(j.requires):
                continue
            if j.path.exists():
                rec=json.loads(j.path.read_text())
                if rec["status"]!="complete":
                    if j.external:
                        continue
                    blocked[k]="prior incomplete job, review required"
                elif rec["protocol_sha256"]!=digest:
                    raise RuntimeError("protocol mismatch: "+k)
                elif k.startswith("parent-") and rec["outcome"]!="completed":
                    blocked[k]=rec["outcome"]
                else:
                    completed.add(k)
                    if k.startswith("gate-"):
                        checked[k]=rec["checkpoints"]["near"]["physical_digest"]
                    print(utc(),k,rec.get("outcome","exact"),rec.get("wall_s"),len(completed),flush=True)
                continue
            if j.external or capacity<=0 or not space:
                continue
            if len(j.requires)==2 and len({checked[d] for d in j.requires})!=1:
                blocked[k]="mismatched physical state"
                continue
            logpath=out/"logs"/("replica-"+k+".log")
            if logpath.exists() or j.path.parent.exists():
                blocked[k]="existing output, review required"
                continue
            log=logpath.open("x")
            args=[sys.executable,"-u",*map(str,j.args)]
            child=subprocess.Popen(args,stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
            children[k]=(child,log)
            print(utc(),"begin",k,child.pid,flush=True)
            capacity-=1
        if len(completed)+len(blocked)<len(plan):
            time.sleep(2)
    print(utc(),"complete",len(completed),"blocked",len(blocked),json.dumps(blocked),flush=True)
    if blocked:
        sys.exit(1)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out",type=Path)
    cli.add_argument("--external-parents",type=int,nargs="*",default=[])
    cli.add_argument("--max-workers",type=int,choices=range(1,11),default=8)
    a=cli.parse_args()
    run(a.out.resolve(),a.external_parents,a.max_workers)
