"""Export runtime, model and candidate identities without copying pretrained assets."""
from __future__ import annotations

import importlib.metadata
from pathlib import Path
import sys

from evidence import CODE, RAW, WEB, check, export, read, sha


def summarize(base=RAW):
    settings={}
    shared={}
    for hz in (800,1600):
        for material in ("low","dry"):
            uid=f"s001-{hz}-{material}"
            parent=read(base/"parents"/uid/"manifest.json")
            p=parent["policy_identity"]
            policy={k:p[k] for k in ("class","name","onnx_sha256","spec_sha256")}
            policy["checkpoints"]={k:v["sha256"] for k,v in p["checkpoints"].items()}
            for key,value in (("engine_sources",parent["engine_sources"]),("policy",policy),
                              ("software",parent["software"]),("collision_masks",parent["collision_masks"])):
                check(shared.setdefault(key,value)==value,(uid,key))
            settings[f"{hz}_{material}"]=dict(model=parent["model"],floor=parent["floor"],
                                               parameters=parent["parameters"])
    versions={p:importlib.metadata.version(p) for p in ("numpy","matplotlib","reportlab","Pillow","pytest","pypdf")}
    return dict(simulator=shared,models=settings,offline=dict(python=sys.version.split()[0],packages=versions),
                plans={p.name:sha(p) for p in sorted(CODE.glob("*.md")) if p.name!="README.md"})


if __name__=="__main__":
    result=summarize()
    export(WEB/"evidence/environment.json",result)
