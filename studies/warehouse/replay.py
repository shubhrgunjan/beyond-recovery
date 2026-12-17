"""Render recorded poses without simulation steps. Only changes the display camera."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw, ImageFont

from verify_parents import build, model_hash, mujoco, np, read, require, sha, write

BASE = "s001-1600-dry-avoid-near-+36-"
W, H, FPS = 640, 480, 25


def font(size, bold=False):
    variant = "-Bold" if bold else ""
    return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans"+variant+".ttf", size)


def get(out, suffix, model):
    p = out / "forks" / (BASE + suffix)
    summary = read(p/"summary.json")
    require(summary["status"] == "complete" and summary["model"] == model
            and summary["trace_sha256"] == sha(p/"trace.npz"), "wrong replay source")
    data = dict(np.load(p/"trace.npz", allow_pickle=False))
    data["seconds"] = data["time"][:, 0].astype(float) - data["time"][0, 0]
    return data, summary


def frame_at(trace, t):
    return int(np.argmin(np.abs(trace["seconds"] - t)))


class Scene:
    def __init__(self, model):
        self.model = m = model
        m.vis.global_.offwidth = 1280
        m.vis.global_.offheight = 720
        m.vis.map.znear = .025/m.stat.extent
        m.vis.map.zfar = 150/m.stat.extent
        m.vis.headlight.ambient[:] = [.5,.5,.5]
        m.vis.headlight.diffuse[:] = [.62,.62,.62]
        m.vis.quality.offsamples = 2
        # Cutaway for the camera only. Never used in a physics step.
        for name in ("west", "north", "east"):
            m.geom("warehouse_"+name+"_wall").rgba[3] = 0
        m.geom("floor_tilt_plane").rgba[3] = 0
        self.d = mujoco.MjData(m)
        self.r = mujoco.Renderer(m, height=H, width=W)
        self.opt = mujoco.MjvOption()
        self.opt.geomgroup[3] = False

    def render(self, qpos, center, angle, elev, distance):
        self.d.qpos[:] = qpos
        mujoco.mj_forward(self.model, self.d)
        cam = mujoco.MjvCamera()
        cam.type = mujoco.mjtCamera.mjCAMERA_FREE
        cam.lookat[:] = center
        cam.distance = distance
        cam.azimuth = angle
        cam.elevation = elev
        self.r.update_scene(self.d, camera=cam, scene_option=self.opt)
        self.r.scene.flags[mujoco.mjtRndFlag.mjRND_SHADOW] = False
        self.r.scene.flags[mujoco.mjtRndFlag.mjRND_REFLECTION] = False
        return Image.fromarray(self.r.render())

    def close(self):
        self.r.close()


def preview(scene, data, dest):
    test = Image.new("RGB",(4*320,4*240))
    for i,t in enumerate([0., 5., 62., 110.]):
        pose = data["qpos"][frame_at(data,t)]
        for j,a in enumerate([-35, 0, 30, 65]):
            frame = scene.render(pose, [-.92,14.94,.77], a, -21, 2.75)
            test.paste(frame.resize((320,240)),(j*320,i*240))
    test.save(dest/"preview.jpg",quality=90)


def render_pair(scene, left, right, lsum, rsum, dest):
    movie = dest/"stopped-and-continued.mp4"
    command = ["ffmpeg","-hide_banner","-loglevel","error","-y","-f","rawvideo",
               "-vcodec","rawvideo","-pix_fmt","rgb24","-s","1280x620","-r",str(FPS),
               "-i","-","-an","-vcodec","libx264","-threads","2","-preset","veryfast",
               "-pix_fmt","yuv420p","-crf","19","-movflags","+faststart",str(movie)]
    title, small, stamp = font(23, True), font(17), font(19, True)
    frames = []
    # Both panels always show the same relative time except for the explicitly
    # marked end-state hold. No state interpolation and no simulated resets.
    for start, duration, speed in [(0.,6.,1), (52.,18.,2), (162.,14.,2)]:
        for i in range(round(duration*FPS/speed)):
            frames.append((start+i*speed/FPS,speed))
    frames.append((None,0))
    events = []
    with subprocess.Popen(command, stdin=subprocess.PIPE) as enc:
        for n,(t,speed) in enumerate(frames):
            canvas = Image.new("RGB",(W*2,620),(13,27,39))
            pen = ImageDraw.Draw(canvas)
            sides = ((left,"STOP  2 s", "#ffbd8b"),(right,"CONTINUE", "#79e2cc"))
            for j,(tr,label,color) in enumerate(sides):
                index = -1 if t is None else frame_at(tr,t)
                actual = float(tr["seconds"][index])
                qpos = tr["qpos"][index]
                if t is None or t >= 160:
                    center = [qpos[0]+.18,qpos[1],.78]
                    angle, elev, dist = -65,-20,2.95
                elif j == 0 or t <= 6:
                    center = [-.93,14.92,.75]
                    angle, elev, dist = 6,-16,3.0
                else:
                    center = [qpos[0]+.04,qpos[1],.78]
                    angle, elev, dist = -57,-23,2.75
                pixels = scene.render(qpos, center, angle, elev, dist)
                canvas.paste(pixels,(W*j,58))
                pen.text((W*j+21,16),label,font=title,fill=color)
                pen.text((W*j+W-22,20),f"+{actual:.2f} s",font=stamp,anchor="ra",fill="white")
                sep = float(np.linalg.norm(qpos[:2]-qpos[50:52]))
                hands = int((tr["load"][index,:2] > 1).sum())
                pen.text((W*j+21,551),f"Crate distance   {sep:.2f} m      Hands above 1 N   {hands}/2",
                         font=stamp,fill="white")
                if t is None:
                    msg = ("Mission ended without the crate" if j == 0 else "Delivery verified")
                else:
                    msg = "Recorded poses     " + str(speed) + "× speed     Time since push"
                pen.text((W*j+21,584),msg,font=small,fill=color)
                events.append((n,j,index,actual))
            pen.line([(639,0),(639,620)],fill="#162938",width=3)
            if t in (0., 4., 62., 68., 174.) or t is None:
                tag = str(int(t)) if t is not None else "end"
                canvas.save(dest/("pair-"+tag+".jpg"),quality=92)
            raw = canvas.tobytes()
            for k in range(3*FPS if t is None else 1):
                enc.stdin.write(raw)
    require(enc.returncode == 0, "video encoding failed")
    np.savez_compressed(dest/"frames.npz", index=np.array(events))
    write(dest/"video.json", dict(file=movie.name, sha256=sha(movie), original_runs=[lsum["id"],rsum["id"]],
        trace_hashes=[lsum["trace_sha256"],rsum["trace_sha256"]], source=sha(__file__),
        times="0–6 s 1x, 52–70 s 2x, 162–176 s 2x, final states held 3 s",
        notes="Nearest saved qpos at 25 fps. West, north and east walls hidden for display only. Horizontal pelvis-to-crate distance."))
    print(movie, flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--preview", action="store_true")
    args = p.parse_args()
    dest = args.out/"replay"
    dest.mkdir(exist_ok=True)
    sim, _ = build(1600, 1.)
    model = model_hash(sim)
    left, lsum = get(args.out, "stop", model)
    right, rsum = get(args.out, "continue", model)
    require(lsum["checkpoint"] == rsum["checkpoint"] and lsum["pre_response"] == rsum["pre_response"],
            "unmatched intervention")
    scene = Scene(sim.model)
    try:
        if args.preview:
            preview(scene, left, dest)
        else:
            render_pair(scene, left, right, lsum, rsum, dest)
    finally:
        scene.close()


if __name__ == "__main__":
    main()
