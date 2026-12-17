"""Bounded one-shot execution of either the development or the locked reserve experiment."""
from __future__ import annotations

import argparse
import datetime
import fcntl
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

from controls import ACTIONS
from diagnostics import check, read, sha
from preparation import CANDIDATES,DEV,LINES,PULSES,RATES,TEST

CODE=Path(__file__).resolve().parent
PROTOCOL=CODE/"protocol-06.md"


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def plan(out,mode):
    """Order prerequisites first, then complete pairs, then the next start."""
    jobs=[]
    selected=None
    if mode=="test":
        lock=read(out/"choice.json")
        selected=lock["selection"]
        check(selected in CANDIDATES and lock["protocol_sha256"]==sha(PROTOCOL)
              and lock["source_sha256"]==sha(CODE/"preparation.py"),"invalid choice")
    else:
        check(mode=="development","phase")
    for seed in (TEST if selected else DEV):
        for hz in RATES:
            ident=f"s{seed}-{hz}-low"
            parent="parent-"+ident
            jobs.append((parent,(),out/"parents"/ident/"manifest.json",
                         (CODE/"run_parent.py",hz,"low",seed,out,"--protocol",PROTOCOL)))
            lines=("ordinary",selected) if selected else LINES
            for line in lines:
                jobs.append((f"gate-{ident}-{line}",(parent,),out/"choices"/ident/line/"gate.json",
                            (CODE/"prepare_trials.py",out,ident,line)))
            for impulse in (PULSES if selected else (36,)):
                options=(*lines,"reactive") if selected=="grip" and impulse==36 else lines
                for action in ACTIONS:
                    for line in options:
                        owner="ordinary" if line=="reactive" else line
                        uid=f"{ident}-{line}-near-{impulse:+d}-{action}"
                        jobs.append((uid,(f"gate-{ident}-{owner}",),out/"forks"/uid/"summary.json",
                                     (CODE/"prepare_trials.py",out,ident,line,
                                      "--impulse",impulse,"--action",action)))
    ids=[j[0] for j in jobs]
    check(len(set(ids))==len(ids),"duplicate job")
    check(len(ids)==(300 if not selected else len(TEST)*2*(33+5*(selected=="grip"))),"bad matrix size")
    return jobs


def other_workers(root,children):
    n=0
    prefix=(str(root)+"/").encode()
    mine={p.pid for p,fp in children.values()}
    for f in Path("/proc").glob("[0-9]*/cmdline"):
        if int(f.parent.name) in mine:
            continue
        try:
            args=f.read_bytes().split(b"\0")
        except OSError:
            continue
        if b"python" in args[0] and any(arg.startswith(prefix) and arg.endswith(
                   (b"/timing.py",b"/run_parent.py",b"/fork.py",b"/delayed.py",b"/prepare_trials.py",
                    b"/arm_trials.py")) for arg in args[1:4]):
            n+=1
    return n


def run(out,mode,max_jobs,total):
    logs=out/"logs"
    logs.mkdir(parents=True,exist_ok=True)
    lock=(logs/"reserve.lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    jobs=plan(out,mode)
    protocol_hash=sha(PROTOCOL)
    files=("prepare_trials.py","preparation.py","controls.py","fork.py","contact.py",
           "run_parent.py","gates.py","verify_parents.py")
    ledger=dict(protocol_sha256=protocol_hash,jobs={n:deps for n,deps,p,args in jobs},
                sources={f:sha(CODE/f) for f in files})
    text=json.dumps(ledger,sort_keys=True,indent=1)+"\n"
    file=out/(mode+"-plan.json")
    if file.exists():
        check(file.read_text()==text,"plan changed")
    else:
        file.write_text(text)
    done=set()
    rejected=set()
    skipped={}
    errors={}
    children={}
    print(now(),mode,len(jobs),"planned",protocol_hash,flush=True)
    while len(done)+len(skipped)+len(errors)<len(jobs):
        for name,(p,fp) in list(children.items()):
            rc=p.poll()
            if rc is not None:
                fp.close()
                del children[name]
                if rc:
                    errors[name]=f"exit {rc}"
                    print(now(),name,errors[name],flush=True)
        if errors:
            if not children:
                raise RuntimeError(f"review errors {errors}")
            time.sleep(2)
            continue
        if shutil.disk_usage(out).free<6*1024**3:
            if not children:
                raise RuntimeError("less than 6 GiB available")
            time.sleep(10)
            continue
        free=min(max_jobs,total-other_workers(out.parent,children))-len(children)
        for name,deps,record,args in jobs:
            if name in done or name in children or name in skipped:
                continue
            if any(x in rejected or x in skipped for x in deps):
                skipped[name]="ineligible prerequisite"
                continue
            if not done.issuperset(deps):
                continue
            if record.exists():
                r=read(record)
                if r["status"]!="complete" or r["protocol_sha256"]!=protocol_hash:
                    errors[name]="review incomplete or unbound record"
                    break
                if name.startswith(("parent-","gate-")) and r["outcome"]!="completed":
                    rejected.add(name)
                done.add(name)
                print(now(),name,r["outcome"],r["wall_s"],len(done),flush=True)
                continue
            if free<=0:
                continue
            log=logs/(name+".log")
            if record.parent.exists() or log.exists():
                errors[name]="prior output needs review"
                break
            fp=log.open("x")
            p=subprocess.Popen([sys.executable,"-u",*map(str,args)],stdout=fp,
                               stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
            children[name]=(p,fp)
            print(now(),"begin",name,p.pid,flush=True)
            free-=1
        if len(done)+len(skipped)+len(errors)<len(jobs):
            time.sleep(2.5)
    print(now(),len(done),"completed",sorted(rejected),"unqualified",len(skipped),"skipped",errors,flush=True)
    if errors:
        sys.exit(1)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out",type=Path)
    ap.add_argument("mode",choices=("development","test"))
    ap.add_argument("--max-jobs",type=int,choices=range(1,11),default=9)
    ap.add_argument("--total",type=int,choices=range(1,13),default=11)
    a=ap.parse_args()
    run(a.out.resolve(),a.mode,a.max_jobs,a.total)
