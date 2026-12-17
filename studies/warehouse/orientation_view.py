"""Render two calibration traces on the native engine without stepping physics."""
from __future__ import annotations

import argparse
from pathlib import Path
import math

from PIL import Image,ImageDraw

from load_design import trial
from replay import Scene,font
from support_model import corrected
from verify_parents import model_hash,np,read,require,sha,write

SEEDS=(201,203)
VIEWS=((90,-5,1.05),(110,-9,1.04),(130,-7,1.02),(-90,-5,1.05),(-110,-9,1.04),(-130,-7,1.02))


def traces(out):
    sim,_=corrected(1600,"low","firm")
    model=model_hash(sim)
    poses={}
    provenance={}
    for s in SEEDS:
        name=trial(s,1600,"ordinary",120,"continue")
        src=out/"load"/"trials"/name
        r=read(src/"summary.json")
        require(r["status"]=="complete" and r["model"]==model and r["trace_sha256"]==sha(src/"trace.npz")
                and r["outcome"]==("completed" if s==201 else "placement_failed"),"wrong example")
        with np.load(src/"trace.npz") as f:
            t=f["time"][:,0].astype(float)
            require(abs(t[600]-t[0]-12)<1.e-4 and f["phases"][int(f["phase"][600,0])]=="carry","frame")
            poses[s]=f["qpos"][[600,-1]].astype(float)
        provenance[name]=dict(trace_sha256=r["trace_sha256"],outcome=r["outcome"],terminal_s=r["duration_s"])
    return Scene(sim.model),poses,provenance


def frame(scene,pose,view):
    yaw,elevation,distance=VIEWS[view]
    return scene.render(pose,pose[50:53],yaw,elevation,distance)


def preview(scene,poses,dest):
    paper=Image.new("RGB",(1440,720),"#163144")
    for i in range(len(VIEWS)):
        for row,q in enumerate([p for s in SEEDS for p in poses[s]]):
            im=frame(scene,q,i).resize((240,180),Image.Resampling.LANCZOS)
            paper.paste(im,(i*240,row*180))
    paper.save(dest/"orientation-draft.jpg",quality=92)


def comparison(scene,poses,sources,dest):
    """Every pose is observed. The small slope diagram is drawn in the gravity frame."""
    paper=Image.new("RGB",(1360,1250),"#0D202D")
    d=ImageDraw.Draw(paper)
    d.text((36,24),"Which end of the crate is higher?",font=font(41,True),fill="white")
    d.text((38,83),"Two different starts   /   Same 120 N load   /   Ordinary grip   /   1,600 Hz",
           font=font(24),fill="#C2D3DF")
    d.text((38,150),"12 seconds after the jolt",font=font(26,True),fill="white")
    d.text((690,150),"At the end of the delivery",font=font(26,True),fill="white")
    for i,s in enumerate(SEEDS):
        y=201+i*485
        color=("#83E6D6","#FFB479")[i]
        name=trial(s,1600,"ordinary",120,"continue")
        for col,which in enumerate((1,2)):
            q=poses[s][col]
            img=frame(scene,q,which)
            paper.paste(img.crop((0,40,640,430)),(36+col*650,y))
        w,x,yy,z=poses[s][0,53:57]
        angle=math.asin(2*(x*z-w*yy)/(w*w+x*x+yy*yy+z*z))
        d.rectangle((36,y+390,1325,y+462),fill="#173346")
        d.text((54,y+412),f"Start {s}",font=font(23,True),fill="white")
        d.text((325,y+410),f"{abs(math.degrees(angle)):.1f}° "+("up" if angle>0 else "down"),
               font=font(25,True),fill=color)
        x0,y0=252,y+426
        dx=round(35*math.cos(angle))
        dy=round(35*math.sin(angle))
        d.line((x0-41,y0,x0+41,y0),fill="#9CB0BB",width=2)
        d.line((x0-dx,y0+dy,x0+dx,y0-dy),fill=color,width=5)
        d.ellipse((x0+dx-6,y0-dy-6,x0+dx+6,y0-dy+6),fill=color)
        d.text((704,y+411),("Upright and released","Left on its side")[i],font=font(24,True),fill=color)
        d.text((1303,y+413),f"{sources[name]['terminal_s']:.2f} s",font=font(22),fill="white",anchor="ra")
    d.text((38,1180),"The dot marks the same end of the box. Angles are measured from horizontal in the simulator.",
           font=font(21),fill="#C2D3DF")
    path=dest/"crate-slope.jpg"
    paper.save(path,quality=94,subsampling=0)
    write(dest/"crate-slope.json",dict(file=path.name,sha256=sha(path),examples=sources,
          script_sha256=sha(__file__),camera_script_sha256=sha(Path(__file__).with_name("replay.py")),
          views=[VIEWS[i] for i in (1,2)],frames=[600,-1],
          notes="Recorded poses. The outer walls are hidden for the camera. Dot shows positive crate X."))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    p.add_argument("--preview",action="store_true")
    args=p.parse_args()
    dest=args.out/"orientation"
    dest.mkdir(exist_ok=True)
    scene,poses,sources=traces(args.out)
    try:
        if args.preview:
            preview(scene,poses,dest)
        else:
            comparison(scene,poses,sources,dest)
    finally:
        scene.close()
