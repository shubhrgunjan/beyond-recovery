"""Fixed replication on firm support of the original held-out action choices."""
from preparation import RATES, TEST

PLAN="protocol-12.md"
LINES=("ordinary","pace")
FILES=("transfer_design.py","transfer_trials.py","support_trials.py","support_model.py",
       "support_design.py","prepare_trials.py","preparation.py","verify_parents.py","run_parent.py",
       "fork.py","contact.py","floor_audit.py","controls.py")


def roster():
    return [(s,h,line) for s in TEST for h in RATES for line in LINES]


def parent(s,h):
    return f"s{s}-{h}-low"


def name(s,h,line):
    return f"{parent(s,h)}-{line}"


def uid(s,h,line,action=None):
    return f'{name(s,h,line)}-near-{"+36" if action else "+0"}-{action or "continue"}'
