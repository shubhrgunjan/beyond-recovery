"""Render recorded body and cargo motion side by side on Thor. No physics steps."""
from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path
from math import atan2, degrees
import subprocess

from PIL import Image,ImageDraw
from grasp import handle_vectors
from replay import Scene, font, W, H, FPS
from verify_parents import build, model_hash, mujoco, np, read, require, sha, write

PRIMARY="s001-1600-dry-nominal-near-04-+36-lateral_negative"
INK="#0D202D"
SECONDARY="#A9C0D0"
TEAL="#83E6D6"
AMBER="#FFB479"
ROSE="#FF8176"
BOLD=font(24,True)
NUM=font(20,True)
SMALL=font(17)
TINY=font(15,True)
STOPS=(0.,1.6,3.2,10.,25.,40.,45.,50.36,53.,62.,70.,76.,78.,81.8,82.2)
CUTS=((0.,4.,1),(4.,40.,12),(40.,46.,2),(46.,54.,1),(54.,78.,4),(78.,81.,1),(81.,82.2,.5))


def load(out):
    sim,layout=build(1600,1.)
    folder=out/"forks"/PRIMARY
    r=read(folder/"summary.json")
    d=read(out/"diagnostics-v2"/(PRIMARY+".json"))
    require(r["model"]==model_hash(sim) and sha(folder/"trace.npz")==r["trace_sha256"]
            and r["status"]=="complete" and d["summary_sha256"]==sha(folder/"summary.json")
            and r["outcome"]=="payload_dropped" and d["sustained_s"]==50.36,
            "wrong trace")
    with np.load(folder/"trace.npz") as f:
        trace={k:f[k].astype(float) for k in ("time","qpos","load","contact_loads")}
    trace["seconds"]=np.rint((trace["time"][:,0]-trace["time"][0,0])*50)/50
    require(trace["seconds"][-1]==82.2,"wrong duration")
    for side in ("left","right"):
        for j in range(3):
            sim.model.geom(f"cargo_{side}_handle_{j}").rgba[:]=[.08,.82,.76,1.]
    scene=Scene(sim.model)
    m=sim.model
    trace["pelvis"]=sim._base
    sim.data.qpos[:]=trace["qpos"][0]
    mujoco.mj_forward(m,sim.data)
    trace["reference"]=handle_vectors(m,sim.data)
    # Smooth camera focus only. Robot, cargo and all measurements use recorded samples.
    def smooth(x,w):
        a=np.pad(x,(w,w),mode="edge")
        return np.convolve(a,np.ones(w*2+1)/(w*2+1),mode="valid")
    pose=trace["qpos"]
    yaw=np.unwrap(np.arctan2(2*(pose[:,3]*pose[:,6]+pose[:,4]*pose[:,5]),
                             1-2*(pose[:,5]**2+pose[:,6]**2)))
    trace["yaw"]=np.rad2deg(smooth(yaw,6))
    trace["focus"]=np.column_stack([smooth(pose[:,j],5) for j in (0,1,50,51,52)])
    return scene,r,trace


def frame(scene,tr,t,view=0):
    i=int(np.argmin(abs(tr["seconds"]-t)))
    pose=tr["qpos"][i]
    x,y,bx,by,bz=tr["focus"][i]
    yaw=tr["yaw"][i]
    follow=[x+.06,y+.08,.75]
    if t<46.:
        center=[-.93,14.86,.73]
        az,el,dist=(6,-16,3.)
    elif t<68:
        center=follow
        az,el,dist=(24,-18,2.85)
    else:
        center=follow
        az,el,dist=(24.-69.*min(1.,(t-68.)/6.),-18.,2.85)
    if view==1:
        az,el,dist=(0,-20,3.0)
    elif view==2:
        az,el,dist=(-110,-20,3.2)
    elif view==3:
        az,el,dist=(55,-22,3.0)
    body=scene.render(pose,center,az,el,dist)
    ang=np.deg2rad(yaw)
    focus=np.array([bx-.05*np.cos(ang),by-.05*np.sin(ang),max(.48,bz+.025)])
    az,el,dist=((180,-18,1.25),(145,-24,1.4),(-140,-21,1.3),(180,-60,1.45))[view]
    if view==0 and 1.8<=t<45.:
        az,el,dist=-140,-21,1.42
    close=scene.render(pose,focus,az+yaw,el,dist)
    d=handle_vectors(scene.model,scene.d)
    shift=float(1000*np.linalg.norm(d-tr["reference"],axis=1).max())
    return body,close,i,shift


def preview(scene,tr,out):
    test=Image.new("RGB",(8*180,len(STOPS)*135),INK)
    for row,t in enumerate(STOPS):
        for mode in range(4):
            a,b,idx,change=frame(scene,tr,t,mode)
            for j,f in enumerate((a,b)):
                snap=f.resize((180,135),Image.Resampling.LANCZOS)
                if j==0:
                    ImageDraw.Draw(snap).text((6,4),f"{t:g}s  {mode}",fill="white",font=TINY,stroke_width=2,stroke_fill=INK)
                test.paste(snap,((mode*2+j)*180,row*135))
    test.save(out/"late-preview.jpg",quality=90)


def timeline():
    for start,end,speed in CUTS:
        for i in range(round((end-start)*FPS/speed)):
            yield start+i*speed/FPS,speed
    yield 82.2,0


def labels(t):
    if t<.2:
        return "A 200 ms push starts",AMBER
    if t<1.7:
        return "The robot receives a sideways command",AMBER
    if t<3.2:
        return "It is commanded to stop",AMBER
    if t<40:
        return "The robot is caught beside the shelf",AMBER
    if t<44.8:
        return "The robot rises again",AMBER
    if t<49.36:
        return "It clears the shelf and walks",TEAL
    if t<50.36:
        return "The first progress check passes",TEAL
    if t<54:
        return "A full second of progress is confirmed",TEAL
    if t<69:
        return "The robot walks with a displaced grasp",AMBER
    if t<81.4:
        return "It turns while the crate tilts farther",AMBER
    if t<82.2:
        return "The crate slips away",ROSE
    return "The delivery fails 32.84 s after progress resumed",ROSE


def movie(scene,r,tr,out):
    dest=out/"beyond-recovery-delayed-drop.mp4"
    cmd=["ffmpeg","-hide_banner","-loglevel","error","-y","-f","rawvideo","-pix_fmt","rgb24",
         "-s","1280x720","-r",str(FPS),"-i","-","-an","-vcodec","libx264","-threads","1",
         "-preset","veryfast","-pix_fmt","yuv420p","-crf","18","-movflags","+faststart",str(dest)]
    frames=[]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as writer:
        for n,(t,speed) in enumerate(timeline()):
            a,b,i,shift=frame(scene,tr,t)
            t=tr["seconds"][i]
            im=Image.new("RGB",(1280,720),INK)
            pen=ImageDraw.Draw(im)
            label,color=labels(t)
            pen.text((26,18),label,font=BOLD,fill=color)
            pen.text((1250,20),f"+{t:.2f} s   /   "+(f"{speed:g}× speed" if speed else "Final state"),
                     anchor="ra",font=NUM,fill="white")
            im.paste(a,(0,65))
            im.paste(b,(640,65))
            pen.line([(639,65),(639,545)],fill=INK,width=3)
            tilt=tr["load"][i,4]
            bottom=tr["load"][i,2]
            w,x,y,z=tr["qpos"][i,53:57]
            crate=degrees(np.arccos(np.clip(1.-2*(x*x+y*y)/(w*w+x*x+y*y+z*z),-1.,1.)))
            for ox,text,value,col in ((28,"PELVIS TILT",f"{tilt:.1f}°",TEAL),
                                      (329,"CRATE BOTTOM",f"{bottom:.2f} m","white"),
                                      (666,"CRATE TILT",f"{crate:.1f}°","white"),
                                      (975,"HANDLE SHIFT",f"{shift:.0f} mm",AMBER)):
                pen.text((ox,567),text,font=TINY,fill=SECONDARY)
                pen.text((ox,590),value,font=BOLD,fill=col)
            x0=28
            x1=1250
            pos=lambda sec:round(x0+(x1-x0)*sec/82.2)
            pen.line((x0,646,x1,646),fill="#455E70",width=6)
            pen.line((x0,646,pos(t),646),fill=color,width=6)
            for sec,name,anchor in [(0,"Push", "la"),(44.76,"Shelf contact ends","ra"),
                                    (50.36,"Sustained progress","la"),(82.2,"Crate drops","ra")]:
                x=pos(sec)
                pen.line((x,637,x,654),fill="white",width=2)
                pen.text((x,658),name,font=SMALL,anchor=anchor,fill=SECONDARY)
            pen.text((28,691),"BEYOND RECOVERY    /    RECORDED SIMULATION",font=TINY,fill=SECONDARY)
            pen.text((1250,690),"Handle shift is the larger change relative to the two palms since push onset.",
                     font=SMALL,anchor="ra",fill=SECONDARY)
            if t in (0,4,50.36,78,82.2):
                im.save(out/f"late-{t:g}.jpg",quality=94)
            raw=im.tobytes()
            for _ in range(2*FPS if speed==0 else 1):
                writer.stdin.write(raw)
                frames.append((len(frames),i,t,speed,shift,tilt,crate))
    require(writer.returncode==0,"movie failed")
    frame_file=out/"late-frames.npz"
    np.savez_compressed(frame_file,frames=frames)
    write(out/"late-video.json",dict(file=dest.name,sha256=sha(dest),frames=len(frames),fps=FPS,
          source_run=r["id"],trace_sha256=r["trace_sha256"],script_sha256=sha(__file__),
          frame_sha256=sha(frame_file),schedule=CUTS,hold_s=2,
          notes="Nearest sampled poses. Time labels use the policy clock. Camera smoothing only. Three outer walls hidden, turquoise handles for display."))
    print(dest,len(frames),flush=True)


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    p.add_argument("--preview",action="store_true")
    a=p.parse_args()
    dest=a.out/"late-video"
    dest.mkdir(exist_ok=True)
    scene,r,t=load(a.out)
    try:
        if a.preview:
            preview(scene,t,dest)
        else:
            movie(scene,r,t,dest)
    finally:
        scene.close()
