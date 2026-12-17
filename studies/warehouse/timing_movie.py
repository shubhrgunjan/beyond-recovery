"""Synchronized recording of the same intervention issued one second apart."""
from __future__ import annotations

import argparse
from math import degrees
from pathlib import Path
import subprocess

from PIL import Image,ImageDraw

from late_movie import AMBER,BOLD,INK,NUM,PRIMARY,ROSE,SECONDARY,SMALL,TEAL,TINY
from replay import Scene,FPS
from verify_parents import build,model_hash,np,read,require,sha,write

TRIALS=("t2468--none--flexion--continue","t2518--none--flexion--continue")
FIELDS=("qpos","qvel","ctrl","command","target","load")
CUTS=((0.,4.,1.),(4.,12.,2.),(12.,36.,4.),(36.,43.,2.),(43.,45.36,1.))
PLACEMENT=(154.,174.08,4.)
PREVIEW=(0.,2.,10.,21.,30.,42.,45.36,154.,163.,174.08)


def recorded(folder,m):
    r=read(folder/"summary.json")
    require(r["status"]=="complete" and r["id"]==folder.name and r["model"]==m
            and sha(folder/"trace.npz")==r["trace_sha256"],"source")
    with np.load(folder/"trace.npz") as f:
        times=np.rint((f["time"].ravel().astype(float)-f["time"][0,0])*50).astype(int)
        tr={k:f[k].astype(float) for k in FIELDS}
    require(times[-1]==round((r["elapsed_s"]-r["clock_s"])*50),"sampled endpoint")
    tr["t"]=times
    return r,tr


def smooth(x,w):
    return np.convolve(np.pad(x,(w,w),mode="edge"),np.ones(w*2+1)/(w*2+1),mode="valid")


def prepare(out):
    sim,layout=build(1600,1.)
    m=model_hash(sim)
    original,base=recorded(out/"forks"/PRIMARY,m)
    raw=[recorded(out/"interrupt"/"trials"/trial,m) for trial in TRIALS]
    refs=[]
    motion=[]
    for j,(r,tr) in enumerate(raw):
        start=2468+50*j
        require(r["action"]=="continue" and r["grip"]=="flexion" and
                r["after_push_s"]==start/50 and r["delay_s"]==0 and
                abs(r["clock_s"]-original["clock_s"]-start/50)<1.e-6 and
                r["outcome"]==("payload_dropped" if j else "completed"), "condition")
        ix=np.flatnonzero(base["t"]==start).item()
        require(all(np.array_equal(tr[k][0],base[k][ix]) for k in FIELDS if k!="load"),"starting pose")
        before=(base["t"]>=2468)&(base["t"]<start)
        for k in FIELDS:
            tr[k]=np.concatenate((base[k][before],tr[k]))
        tr["t"]=np.concatenate((base["t"][before]-2468,tr["t"]+j*50))
        pose=tr["qpos"]
        yaw=np.unwrap(np.arctan2(2*(pose[:,3]*pose[:,6]+pose[:,4]*pose[:,5]),
                                 1.-2*(pose[:,5]**2+pose[:,6]**2)))
        tr["yaw"]=np.rad2deg(smooth(yaw,6))
        tr["xy"]=np.column_stack([smooth(pose[:,k],5) for k in (0,1)])
        refs.append(r)
        motion.append(tr)
    require(np.array_equal(motion[0]["qpos"][0],motion[1]["qpos"][0]),"common start")
    for s in range(26):
        a,b=[int(np.flatnonzero(tr["t"]==(s+50*j)).item()) for j,tr in enumerate(motion)]
        require(np.array_equal(motion[0]["target"][a,29:],motion[1]["target"][b,29:]),"different ramps")
    for side in ("left","right"):
        for j in range(3):
            sim.model.geom(f"cargo_{side}_handle_{j}").rgba[:]=[.08,.82,.76,1.]
    return Scene(sim.model),[original,*refs],motion


def panel(scene,tr,time,mode):
    i=int(np.argmin(abs(tr["t"]-round(time*50))))
    q=tr["qpos"][i]
    x,y=tr["xy"][i]
    yaw=tr["yaw"][i]
    dist=2.4
    if mode==0:
        az,el=180+yaw,-17
        center=[x,y,.95]
    elif mode==1:
        az,el=-135+yaw,-17
        center=[x,y,.81]
    elif mode==2:
        az,el=155+yaw,-20
        center=[x,y,.81]
    elif mode==3:
        az,el=22,-18
        center=[x+.07,y+.07,.77]
        dist=2.85
    else:
        az,el=-57,-21
        center=[x+.20,y,.76]
        dist=2.9
    im=scene.render(q,center,az,el,dist)
    w,a,b,c=q[53:57]
    tilt=degrees(np.arccos(np.clip(1.-2*(a*a+b*b)/(w*w+a*a+b*b+c*c),-1.,1.)))
    # Derive height from the displayed pose, including at the first restored sample.
    # Logged contact data elsewhere refer to the preceding solver substep.
    body=scene.model.body("cargo_box").id
    size=scene.model.geom_size[scene.model.body_geomadr[body]]
    bottom=scene.d.xpos[body,2]-abs(scene.d.xmat[body].reshape(3,3)[2])@size
    return im,i,tr["t"][i]/50,tilt,float(bottom)


def preview(scene,tracks,folder):
    out=Image.new("RGB",(10*160,len(PREVIEW)*120),INK)
    for i,t in enumerate(PREVIEW):
        for mode in range(5):
            for j,tr in enumerate(tracks):
                im,*_=panel(scene,tr,t,mode)
                im=im.resize((160,120),Image.Resampling.LANCZOS)
                ImageDraw.Draw(im).text((2,3),f"{t:g}s  {mode}",font=TINY,fill="white",stroke_width=2,stroke_fill=INK)
                out.paste(im,((mode*2+j)*160,i*120))
    out.save(folder/"preview.jpg",quality=90)


def timeline():
    for start,end,speed in (*CUTS,PLACEMENT):
        for frame in range(round((end-start)*FPS/speed)):
            yield start+frame*speed/FPS,speed,1
        if end==CUTS[-1][1]:
            yield end,0,round(1.6*FPS)
    yield PLACEMENT[1],0,2*FPS


def headline(t):
    if t<1.:
        return "One damaged grasp. Two decisions.", "white"
    if t<4.:
        return "The second grip change starts one second later.", "white"
    if t<36.:
        return "Both robots are still carrying the crate.", "white"
    if t<45.36:
        return "On the right, the crate tilts and slips.", AMBER
    if t<PLACEMENT[0]:
        return "The later intervention ends in a drop.", ROSE
    if t<PLACEMENT[1]:
        return "Jump ahead to the delivery table on the left.", TEAL
    return "The earlier intervention delivers the crate.", TEAL


def movie(scene,refs,tracks,folder):
    require([x["t"][-1]/50 for x in tracks]==[PLACEMENT[1],CUTS[-1][1]],"wrong final times")
    dest=folder/"one-second.mp4"
    cmd=["ffmpeg","-hide_banner","-loglevel","error","-y","-f","rawvideo","-pix_fmt","rgb24",
         "-s","1280x720","-r",str(FPS),"-i","-","-an","-vcodec","libx264","-threads","1",
         "-preset","veryfast","-pix_fmt","yuv420p","-crf","18","-movflags","+faststart",str(dest)]
    frames=[]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as writer:
        for t,speed,repeats in timeline():
            frameset=[panel(scene,tr,t,2 if t<4 else 1) for tr in tracks]
            now=frameset[0][2]
            require(frameset[1][2]==min(now,45.36),"unsynchronized")
            im=Image.new("RGB",(1280,720),INK)
            pen=ImageDraw.Draw(im)
            label,color=headline(now)
            pen.text((25,17),label,font=BOLD,fill=color)
            speed_label=f"{speed:g}× speed" if speed else "Frame held"
            pen.text((1253,18),f"+{now:.2f} s   /   {speed_label}",font=NUM,fill="white",anchor="ra")
            for j,(picture,idx,stamp,tilt,height) in enumerate(frameset):
                ox=640*j
                col=AMBER if j else TEAL
                subtitle="Wait 1 s" if j else "Start now"
                status="Ordinary grip" if stamp<j else "Tightening grip" if stamp<j+.5 else "Carrying"
                if stamp==45.36 and j:
                    status="Dropped   /   +45.36 s held" if now>stamp else "Dropped"
                    col=ROSE
                elif stamp==174.08:
                    status="Stable placement"
                elif stamp>=154.:
                    status="At the table"
                pen.text((ox+25,65),subtitle,font=NUM,fill=col)
                pen.text((ox+615,65),status,font=NUM,anchor="ra",fill=col)
                pen.line((ox,100,ox+640,100),fill=col,width=4)
                im.paste(picture,(ox,102))
                for xpos,key,value in ((25,"CRATE TILT",f"{tilt:.1f}°"),(320,"CRATE BOTTOM",f"{height:.2f} m")):
                    pen.text((ox+xpos,597),key,font=TINY,fill=SECONDARY)
                    pen.text((ox+xpos,620),value,font=BOLD,fill="white")
            pen.line((639,60,639,654),fill=INK,width=3)
            pen.line((25,663,1254,663),fill="#37515E",width=1)
            pen.text((25,679),"BEYOND RECOVERY    /    SIMULATION",font=TINY,fill=SECONDARY)
            pen.text((1253,678),"One selected case. A tile contact error preceded the grasp damage.",
                     font=SMALL,fill=SECONDARY,anchor="ra")
            if now in (0,1,34.08,44,45.36,154,174.08):
                im.save(folder/f"pair-{now:g}.jpg",quality=94)
            raw=im.tobytes()
            for _ in range(repeats):
                writer.stdin.write(raw)
                frames.append((len(frames),speed,*(v for frame in frameset for v in frame[1:])))
    require(writer.returncode==0,"movie failed")
    file=folder/"frames.npz"
    np.savez_compressed(file,frames=frames)
    write(folder/"video.json",dict(file=dest.name,sha256=sha(dest),frames=len(frames),fps=FPS,
          sources={r["id"]:r["trace_sha256"] for r in refs},script_sha256=sha(__file__),
          frame_sha256=sha(file),schedule=[*CUTS,PLACEMENT],holds_s=[1.6,2.],
          columns=["frame","rate",*(side+"_"+key for side in ("left","right") for key in
                   ("index","time_s","tilt_deg","bottom_m"))],
          notes="Both clocks begin at first progress. The right follows the original until +1 s. Nearest recorded poses. Camera smoothing only. Three walls hidden and handles colored for display."))
    print(dest,len(frames),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    p.add_argument("--preview",action="store_true")
    a=p.parse_args()
    dest=a.out/"timing-movie"
    dest.mkdir(exist_ok=True)
    view,refs,tracks=prepare(a.out)
    try:
        if a.preview:
            preview(view,tracks,dest)
        else:
            movie(view,refs,tracks,dest)
    finally:
        view.close()
