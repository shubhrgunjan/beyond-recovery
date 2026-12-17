"""On the simulation host, bind predictions before any candidate gate or test response starts."""
from datetime import datetime,timezone
from pathlib import Path
import json
import sys

from diagnostics import check,read,sha


def issue(out):
    reserve=out/"reserve"
    f=out/"forecast"
    lock=f/"forecast-lock.json"
    metadata=read(lock)
    check(metadata["evidence"]["choice.json"]==sha(reserve/"choice.json")
          and metadata["design"]==sha(Path(__file__).with_name("protocol-09.md")),"wrong decision")
    check(not any((reserve/"choices").glob("s3*")) and not any((reserve/"forks").glob("s3*"))
          and not (reserve/"test-plan.json").exists(),"test outcomes or plans already present")
    parents=sorted((reserve/"parents").glob("s3*/manifest.json"))
    predictions=sorted((f/"test").glob("s3*.json"))
    check(len(parents)==len(predictions)==48 and
          all(read(p)["status"]=="complete" for p in parents+predictions),"missing inputs")
    now=datetime.now(timezone.utc).isoformat()
    check(max(read(p)["finish"] for p in predictions)==metadata["last_forecast"]<=now,"prediction time")
    receipt=dict(time=now,test_absent=True,lock_sha256=sha(lock),script_sha256=sha(Path(__file__)),
                 predictions={p.stem:sha(p) for p in predictions})
    with (f/"receipt.json").open("x") as fp:
        json.dump(receipt,fp,sort_keys=True,indent=2)
        fp.write("\n")
    print(now,sha(lock),len(predictions))


if __name__=="__main__":
    issue(Path(sys.argv[1]))
