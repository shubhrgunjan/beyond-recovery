"""Render motion-free views of recorded grip states on Thor, using the native model."""
from __future__ import annotations
import argparse
import math
from pathlib import Path

from PIL import Image, ImageDraw
from replay import Scene, font
from delayed import FIRST, TARGETS
from gates import load_mark
from verify_parents import build, model_hash, mujoco, np, read, require, sha, write

ANGLES=[(180,-18,1.22), (135,-15,1.2),(-135,-15,1.2),(-120,-38,1.2),
        (150,-52,1.12),(-155,-46,1.12),(180,-65,1.15),(180,-6,1.20)]


def poses(out):
    snapshot=read(out/"delayed/contact-snapshots.json")
    sim,layout=build(1600,1.)
    h=model_hash(sim)
    frames={}
    for first in FIRST:
        folder=out/"delayed/gates"/first
        gate=read(folder/"gate.json")
        require(gate["status"]=="complete" and h==gate["model"],"wrong gate")
        for mark in TARGETS:
            cp,state,mission=load_mark(sim,folder,gate,mark)
            require(cp.digest==snapshot[first][mark]["digest"],"bad pose")
            mujoco.mj_forward(sim.model,sim.data)
            rot=sim.data.xmat[sim._base].reshape(3,3)
            angle=math.degrees(math.atan2(rot[1,0],rot[0,0]))
            center=sim.data.qpos[50:53].copy()
            center+=rot@np.array([-.05,0.,.025])
            frames[first,mark]=(sim.data.qpos.copy(),center,angle)
    for side in ("left","right"):
        for j in range(3):
            sim.model.geom(f"cargo_{side}_handle_{j}").rgba[:]=[.08,.82,.76,1.]
    return Scene(sim.model),frames,snapshot


def capture(scene,frame,i):
    pose,center,yaw=frame
    offset,elevation,distance=ANGLES[i]
    return scene.render(pose,center,offset+yaw,elevation,distance)


def sheet(scene,frames,dest):
    paper=Image.new("RGB",(4*280,4*210))
    for j,first in enumerate(FIRST):
        for i,_ in enumerate(ANGLES):
            photo=capture(scene,frames[first,"corner"],i).resize((280,210))
            ImageDraw.Draw(photo).text((6,6),str(i),font=font(18,True),fill="white")
            paper.paste(photo,((i%4)*280,(2*j+i//4)*210))
    paper.save(dest/"grip-preview.jpg",quality=93)


def comparison(scene,frames,data,dest):
    paper=Image.new("RGB",(1680,1122),"#0D202D")
    draw=ImageDraw.Draw(paper)
    draw.text((26,21),"Matched route progress, different grasp",font=font(35,True),fill="white")
    draw.text((1650,32),"HANDLES SHOWN IN TURQUOISE",font=font(19,True),anchor="ra",fill="#83E6D6")
    for col,(name,caption) in enumerate(zip(TARGETS,["After progress resumed","Before the turn","After the turn"])):
        draw.text((col*560+280,77),caption+"   /   "+f"{TARGETS[name][0]:.2f} m",
                  font=font(22,True),fill="#C8DDE8",anchor="ma")
    for row,first in enumerate(FIRST):
        color=("#FFB479","#83E6D6")[row]
        title=("Original response    /    negative body Y","Original response    /    continue")[row]
        y=120+row*470
        draw.rectangle((0,y,1680,y+41),fill="#183448")
        draw.text((24,y+7),title,font=font(21,True),fill=color)
        for col,mark in enumerate(TARGETS):
            r=data[first][mark]
            # The camera is defined in the same pelvis-yaw frame for both histories.
            img=capture(scene,frames[first,mark],0).resize((560,420),Image.Resampling.LANCZOS)
            paper.paste(img,(col*560,y+42))
            draw.rectangle((col*560,y+415,(col+1)*560,y+461),fill="#112937")
            draw.text((col*560+18,y+424),f"+{r['after_push_s']:.2f} s",font=font(20,True),fill=color)
            draw.text(((col+1)*560-18,y+425),f"Handle shift   {max(r['shift_m'])*1000:.1f} mm",
                      font=font(20,True),anchor="ra",fill="white")
            if col:
                draw.line((col*560,y+42,col*560,y+462),fill="#0D202D",width=3)
    draw.text((24,1072),"Shift is the larger change in handle position relative to its palm since before the push. Times are measured from push onset.",
              font=font(20),fill="#D2E2EB")
    image=dest/"grip-comparison.jpg"
    paper.save(image,quality=95,subsampling=0)
    write(dest/"grip-comparison.json",dict(sha256=sha(image),poses={
       a:{k:data[a][k]["digest"] for k in TARGETS} for a in FIRST},
       notes="Pose replay only. The three outer walls are hidden and handle color highlighted for display.",
       script_sha256=sha(__file__),view=ANGLES[0]))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    p.add_argument("--view",type=int)
    args=p.parse_args()
    dest=args.out/"grip-views"
    dest.mkdir(exist_ok=True)
    scene,frames,data=poses(args.out)
    try:
        if args.view is None:
            sheet(scene,frames,dest)
        elif args.view==0:
            comparison(scene,frames,data,dest)
        else:
            for (first,mark),frame in frames.items():
                capture(scene,frame,args.view).save(dest/f"{first}-{mark}.jpg",quality=96)
    finally:
        scene.close()
