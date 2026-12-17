"""Frozen regression and decision rules for protocol 09. Inputs contain no incident timing label."""
from __future__ import annotations

import numpy as np

from controls import ACTIONS
from diagnostics import check

FEATURES=("lateral_position","lateral_speed","forward_speed","pelvis_offset",
          "stride_y","stride_z","up_x","heading_x")
PENALTY=10.
PROTOCOL="protocol-09.md"


def vector(qpos,qvel,left,right,rotation):
    return dict(zip(FEATURES,map(float,[
        qpos[0]+1.30,qvel[0],qvel[1],qpos[0]-(left[0]+right[0])/2,
        right[1]-left[1],right[2]-left[2],rotation[0,2],rotation[0,0]])))


def features(rows):
    a=np.array([[r[k] for k in FEATURES] for r in rows],dtype=float)
    check(a.shape==(len(rows),len(FEATURES)) and len(rows)>0 and np.isfinite(a).all(),"invalid state")
    return a


def fit(rows):
    check(len(rows)==40 and {(r["seed"],r["hz"]) for r in rows}==
          {(s,h) for s in range(100,120) for h in (800,1600)} and
          all(r["material"]=="low" and r["mark"]=="near" for r in rows),"training population")
    x=features(rows)
    y=np.array([[r[a] for a in ACTIONS] for r in rows],dtype=float)
    check(np.isin(y,[0.,1.]).all() and np.array_equal(y.sum(axis=1),[r["k"] for r in rows]),
          "training labels")
    center=x.mean(axis=0)
    scale=x.std(axis=0)
    scale[scale<1e-6]=1.
    z=(x-center)/scale
    average=y.mean(axis=0)
    beta=np.linalg.solve(z.T@z+PENALTY*np.eye(len(FEATURES)),z.T@(y-average))
    return dict(features=list(FEATURES),actions=list(ACTIONS),mean=center.tolist(),scale=scale.tolist(),
                intercept=average.tolist(),penalty=PENALTY,weights=beta.tolist(),n_train=len(rows),
                min=x.min(axis=0).tolist(),max=x.max(axis=0).tolist(),
                mean_k=float(y.sum(axis=1).mean()),fixed=ACTIONS[int(average.argmax())])


def score(model,row):
    check(model["features"]==list(FEATURES) and model["actions"]==list(ACTIONS)
          and model["penalty"]==PENALTY,"changed specification")
    x=features([row])[0]
    z=(x-np.asarray(model["mean"]))/np.asarray(model["scale"])
    fitted=z@np.asarray(model["weights"])+np.asarray(model["intercept"])
    clipped=np.clip(fitted,0.,1.)
    return dict(predicted_k=float(clipped.sum()),response=ACTIONS[int(clipped.argmax())],
                outside_features=int(np.count_nonzero((x<model["min"]) | (x>model["max"]))),
                max_abs_standardized=float(np.abs(z).max()),**{f"score_{a}":float(v) for a,v in zip(ACTIONS,clipped)})


def choose(model,ordinary,alternative,selected):
    """Average over a complete unlabelled grid. No seed, chosen exposure or rate is used."""
    check(len(ordinary)==len(alternative)==6,"incomplete exposure grid")
    def value(states):
        return float(np.mean([score(model,r)["predicted_k"] if r.get("available",True) else 0.
                              for r in states]))
    a,b=value(ordinary),value(alternative)
    return dict(ordinary_estimate=a,alternative_estimate=b,forecast_difference=b-a,
                choice=selected if b>a+1e-9 else "ordinary")
