"""Verify and condense the first 72 load calibration runs and the contact-pair inspection."""
from __future__ import annotations

from collections import Counter
import numpy as np

from evidence import DATA,RAW,WEB,check,export_csv,read,script_hash,sha
from load_checks import load
from load_design import LEVELS
from load_results import setting,summary


def calibration():
    controls=load(DATA/"load-development-controls.csv")
    rows=load(DATA/"load-development-actions.csv")
    decision=setting(controls,rows)
    check(decision==read(DATA/"load-choice.json") and
          summary("development",controls,rows,decision)[0]==read(DATA/"load-development-summary.json"),
          "load calibration")
    rows_by_id={r["id"]:r for r in rows}
    data=[]
    for r in rows:
        if r["load_n"] not in (100,120):
            continue
        name=r["id"]
        path=RAW/"load"/"overlap"/(name+".json")
        q=read(path)
        peak=q["peak"]
        check(q["summary_sha256"]==r["summary_sha256"] and q["sensor_sha256"]==r["sensor_sha256"]
              and q["script_sha256"]==script_hash("load_overlap.py") and q["id"]==name
              and q["seed"]==r["seed"] and q["hz"]==r["hz"] and q["level"]==r["load_n"]
              and peak["depth_m"]==r["depth_m"],"contact pair")
        with np.load(RAW/"load"/"trials"/name/"sensors.npz") as f:
            d=f["rows"]
        check(d[d[:,7].argmax(),0]==q["time_s"] and np.count_nonzero(d[:,7]>.005)/r["hz"]==q["over_5mm_s"],
              "contact duration")
        tr=RAW/"load"/"trials"/name/"trace.npz"
        check(sha(tr)==r["trace_sha256"],"outcome trace")
        with np.load(tr) as f:
            end=f["load"][-1]
            w,x,y,z=f["qpos"][-1,53:57].astype(float)
            tilt=float(np.rad2deg(np.arccos(np.clip(1.-2*(x*x+y*y)/(w*w+x*x+y*y+z*z),-1.,1.))))
        data.append(dict(id=name,seed=r["seed"],hz=r["hz"],load_n=r["load_n"],outcome=r["outcome"],
            peak_s=q["time_s"],depth_mm=peak["depth_m"]*1000,over_5mm_s=q["over_5mm_s"],
            cargo=peak["cargo"],partner=peak["partner"],partner_n=peak["normal_n"],
            body_end_deg=float(end[4]),crate_end_deg=tilt,left_end_n=float(end[0]),right_end_n=float(end[1]),
            summary_sha256=q["summary_sha256"],replay_sha256=sha(path)))
    check(len(data)==24 and len(set(x["id"] for x in data))==24,"sensitivity subset")
    return data


if __name__=="__main__":
    rows=calibration()
    export_csv(DATA/"load-overlap.csv",rows)
    for x in rows:
        if x["outcome"]!="completed":
            print(x)
