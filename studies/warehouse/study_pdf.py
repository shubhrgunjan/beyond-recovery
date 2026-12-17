"""Illustrated research report. All counts come from audited, portable study tables."""
from __future__ import annotations

from pathlib import Path
import argparse
import csv
import json
from statistics import mean

from PIL import Image
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics as fm

from pilot_pdf import Sheet,INK,MUTED,SEA,RUST,LINE,PALE,PAPER,L,R,W,H,WIDTH
from evidence import DATA,ROOT,WEB,ACTIONS,read,check
from analysis import banks,load_csv,grouped
from verify_release import verify

WHITE="#FFFFFF"
LIGHT="#EDF1F0"
WARM="#F7E5D6"
DARK="#103743"
LABELS=dict(zip(ACTIONS,["Continue","Stop","Backstep","Body +Y","Body -Y"]))
MEDIA=WEB/"media"
FIG=WEB/"figures"
OUTPUT=ROOT/"output/pdf/beyond-recovery-evidence.pdf"


def signed(x,d=2):
    return f"{x:+.{d}f}" if x else f"{x:.{d}f}"


def interval(d,scale=1,digits=2):
    a,b=d["ci95"]
    return f"{a*scale:.{digits}f} to {b*scale:.{digits}f}"


def percent(v,n):
    return f"{100*v/n:.1f}%" if n else "n/a"


class Report(Sheet):
    def __init__(self,path,total):
        super().__init__(path)
        self.total=total
        self.n=0
        self.c.setTitle("Beyond Recovery | Which responses still deliver?")
        self.c.setAuthor("Beyond Recovery | G1 warehouse research")
        self.c.setSubject("Matched simulated deliveries. Evidence and limits of task-conditioned recovery.")

    def section(self,label,heading,lines=None,size=26):
        if self.n:
            self.c.showPage()
        self.n+=1
        self.c.bookmarkPage(f"p{self.n}")
        self.c.addOutlineEntry(heading,f"p{self.n}",level=0)
        self.box(0,0,W,H,PAPER)
        self.box(L,29,11,11,SEA)
        self.text(L+18,39,"BEYOND RECOVERY    /    WAREHOUSE",9.3,"Bold",SEA)
        self.text(R,39,label.upper(),9.1,"Mono",MUTED,"right")
        self.box(L,53,WIDTH,.7,LINE)
        self.text(L,95,heading,size,"Title")
        if lines:
            end=self.para(123,lines,11,15.5)
            check(end<193,("intro too long",self.n,end))
        self.box(L,787,WIDTH,.7,LINE)
        self.text(L,806,"17 DEC 2026    /    G1-43    /    SIMULATION    /    LOCAL STUDY",8.5,"Mono",MUTED)
        self.text(R,806,f"{self.n:02d}   /   {self.total:02d}",9,"Mono",MUTED,"right")

    def photo(self,file,y,x=L,w=WIDTH):
        with Image.open(file) as img:
            height=w*img.height/img.width
        self.c.drawImage(str(file),x,H-y-height,width=w,height=height)
        return y+height

    def note(self,y,h,heading,body,*,warm=False):
        self.box(L,y,WIDTH,h,WARM if warm else PALE)
        self.text(L+13,y+20,heading,10.2,"Bold",RUST if warm else SEA)
        end=self.para(y+40,body,10.3,14.3,L+13,WIDTH-26,INK)
        check(end-6<=y+h,("note",self.n,end-y,h))

    def table(self,y,headers,rows,widths,*,height=23,emphasis=(),size=9.7):
        check(sum(widths)==WIDTH,(headers,sum(widths)))
        for j,record in enumerate([headers,*rows]):
            fill=INK if j==0 else PALE if (j-1) in emphasis else LIGHT if j%2 else PAPER
            self.box(L,y,WIDTH,height,fill)
            x=L
            for col,(width,title) in enumerate(zip(widths,record,strict=True)):
                font="Bold" if not col or not j or (j-1) in emphasis else "Text"
                n=size if j else min(9.1,size)
                check(fm.stringWidth(title,font,n)<width-9,(self.n,"cell width",title,width))
                self.text(x+7 if not col else x+width/2,y+.5*height+.33*n,title,n,font,
                          WHITE if not j else INK, "left" if not col else "center")
                x+=width
            y+=height
        self.box(L,y,WIDTH,.65,LINE)
        return y

    def linked(self,y,heading,source,body,extra=None):
        self.text(L,y,heading,10.3,"Bold",SEA)
        width=fm.stringWidth(heading,"Bold",10.3)
        self.c.linkURL(source,(L,H-y-3,L+width,H-y+10),relative=0,thickness=0)
        if extra:
            self.text(L+width+10,y,extra,9.0,"Text",MUTED)
        return self.para(y+16,body,10.15,14.1)

    def save(self):
        check(self.n==self.total,"page count")
        self.c.save()


def support(p):
    main=read(DATA/"firm-replication.json")
    timing=read(DATA/"firm-timing.json")
    later=read(DATA/"firm-follow.json")
    rates=main["all"]
    check(main["qualified"]==main["controls"]==80 and rates["n"]==rates["completed"]==rates["loaded"]==400
          and not rates["opposed"] and main["balanced"]["difference"]["tied"]==20 and
          all(v["same_contact_time"]==v["same_prefix"]==200 for v in main["groups"].values())
          and timing["all"]["completed"]==140 and later["same_traces"]==later["same_terminal"]==58
          and not later["switched"],"support totals")
    p.section("20 paired starts   /   Finding","The floor changed the result",
        "A simulated humanoid carrying a 2 kg crate appeared to lose recovery options on low traction. We found a toe trapped under a tile, changed how eight tiles supported the foot and repeated every command from the same saved states.")
    p.box(L,187,WIDTH,107,DARK)
    for x,title,n in ((L+16,"Original support",223),(L+193,"Deeper, firmer tiles",400),(L+377,"Failures reversed",177)):
        p.text(x,212,title,10.3,"Bold","#B4E5DA")
        p.text(x,255,f"{n} / {177 if n==177 else 400}",24,"Title",WHITE)
    p.heading(325,"All five responses delivered on both surfaces")
    p.para(347,"Each start was tested at two physics rates. The table gives successful deliveries across 200 commands per surface and the mean number of useful commands out of five. A successful response must end in a released, stable crate on the dispatch table.",10.35,14.2)
    data=[]
    for key,label in (("dry","Dry"),("low","Low traction")):
        v=main["groups"][key]
        data.append((label,str(v["legacy"]),str(v["completed"]),f"{v['legacy']/40:.3f}",
                     f"{v['completed']/40:.3f}"))
    p.table(397,("Surface","Original","Repaired","Original mean","Repaired mean"),data,
            [115,90,86,118,123],height=23,size=10)
    p.para(490,"The original dry advantage averaged 1.475 commands per start. The paired 95% interval was 1.025 to 1.950. On firmer support all 20 starts tied. This ceiling leaves no variation to rank recovery strategies or estimate performance on harder incidents.",10.35,14.5)
    p.heading(561,"The robot still stepped on the tiles")
    p.para(582,"All 80 unpushed controls reproduced the original physical endpoint. All 400 pushed trials matched the original post-push state and first loaded tile contact time. None showed the opposing reactions that had trapped the foot. All 140 trials in a separate timing sweep also delivered.",10.35,14.5)
    p.note(658,104,"What remains worth investigating",
        "Changing the floor after loading an already displaced grasp preserved all 30 drops. The next pages examine that one incident. It motivated a separate test of a transient load on the crate after the robot clears the tiles. The floor experiments alone cannot establish a general loss of recovery.",warm=True)


def opening(p,rep,case):
    with (DATA/"response-window.csv").open() as f:
        rows=list(csv.DictReader(f))
    counts={float(r["decision_s"]):int(r["k"]) for r in rows if r["grip"]=="flexion"}
    check([counts[t] for t in (49.36,50.36,50.78)]==[5,1,0],"headline counts")
    p.section("Selected incident","One second changed the outcome",size=26.5)
    p.para(125,"A simulated humanoid resumed walking with a 2 kg crate after hitting a shelf. Tightening its grip right then saved the delivery with all five movement commands. Waiting one second left just one that worked.",11.35,16.5,color=INK)
    p.photo(MEDIA/"late-50.36.jpg",185)
    p.para(501,"One second after walking resumed, the pelvis was 4.5° from vertical. A handle had moved 77 mm relative to its palm. The image shows the same robot from two angles, with both handles highlighted.",9.4,13.2)
    p.box(L,548,WIDTH,.7,LINE)
    data=[("First progress","49.36 s after the push",49.36),("One second later","Only the stop worked",50.36),
          ("1.42 seconds later","Every command lost the crate",50.78)]
    for j,(cap,body,t) in enumerate(data):
        x=L+180*j
        p.text(x,585,f"{counts[t]} / 5",23,"Title",SEA if not j else RUST)
        p.text(x,606,cap,10.0,"Bold")
        p.para(623,body,9.35,14.2,x,171)
    p.para(652,"These are deliveries from one selected history. Leaving the grip unchanged gave zero at all three times. Without intervention the robot went another 3.60 m after first progress and lost the crate.",9.5,13.5)
    p.note(692,82,"The floor changed the story",
           "A toe had become trapped below a simulated tile. Changing only the depth of the tile bases turned the original drop into a delivery. The later grasp result is conditional on that damaged state. Its frequency in real operation is unknown.",warm=True)


def contacts(p,rep):
    d=read(DATA/"replication-floor.json")["groups"]["all"]
    dry=read(DATA/"firm-timing-dry.json")["groups"]["dry"]
    cases=read(DATA/"support-case.json")
    tested={r["trial"]["setting"]:r["trial"] for r in cases["records"]}
    check(dry["completed"]==70 and not dry["opposed"] and dry["same_prefix"]==70,"dry checks")
    p.section("Contact audit","When the floor trapped a toe",
        "The feet use small spheres to represent sole contacts. A sphere penetrated a thin tile so deeply that the underside pushed down while the floor pushed up. A sum of unsigned contact loads had concealed the opposing forces.")
    end=p.photo(FIG/"toe-forces.png",176)
    check(end<474,"force plot")
    rows=[("Original thin tiles","49.36 s","10.95 s","Dropped"),
          ("Deeper bases",f"{tested['deep']['progress_s']:.2f} s","0 s","Delivered"),
          ("Deeper and firmer",f"{tested['firm']['progress_s']:.2f} s","0 s","Delivered")]
    p.table(478,("Selected dry case","Progress at","Opposition","Delivery"),rows,
            [178,115,116,123],height=21)
    p.para(579,"The chart above illustrates a separate low-traction replay. The table follows the selected dry incident. Opposition counts time in the first 12 s with a toe squeezed between opposing surfaces. The three incident replays shared an identical starting state and push.",9.55,13.35)
    p.heading(639,"How often did the original problem appear?")
    p.para(660,f"Across 20 new starts, {d['opposed']} of {d['n']} near-tile trials had opposing loads within 200 ms of first contact. These included {d['opposed']-d['completed_if_opposed']} of {rep['progress']['failed']} failed deliveries and {d['completed_if_opposed']} successes. Every start was affected. Discarding these trials after observing contact would bias the comparison.",10.0,14.1)
    p.para(727,f"On the single development start, deeper and firmer dry tiles gave {dry['completed']} deliveries in 70 tests, up from {dry['legacy']}. The robot reached first contact identically in all 70. No foot sphere showed opposing loads on this repaired sweep.",9.45,13.0,color=SEA)


def intervention(p):
    arm=read(DATA/"interrupt-summary.json")["arm"]
    rate=read(DATA/"rate-delayed-summary.json")["history"]
    check(all(rate[h]["changed"]==0 for h in rate) and
          sum(g["k"] for g in arm.values())==0 and sum(g["n"] for g in arm.values())==60,"follow-ups")
    p.section("Response timing","A later rescue can still be possible",
        "With extra finger flexion, no command delivered at 12 seconds. At 25 seconds all five did. A zero at one instant cannot establish permanent loss. The sharp change near walking resumption is a local observation on this history.",size=25.5)
    y=p.photo(FIG/"response-window.png",178)
    check(y<481,"window plot")
    p.heading(501,"What the robot could do at the first signs of progress")
    p.para(522,"We replaced the remaining response immediately, without another push. The same five commands were tried with the original grip and with a half-second ramp in finger closure. The stronger grip saved all five at 49.36 s. At 50.36 s it saved only a requested stop. At 50.78 s it saved none.",10.35,14.8)
    p.para(599,"The pelvis tilted less and the larger handle shift fell from 81 to 77 mm over the first second. Both indicators looked better. Neither guaranteed that the same command would still deliver.",10.35,14.8)
    p.note(669,92,"What the extra actions ruled out",
           "After the later checkpoints we also tried 60 bounded arm corrections, each combined with a movement and grip choice. All dropped the crate. Many moved the hand targets without reducing the actual handle error. This leaves untested strategies open.")


def matched(p,case,extra=None):
    p.section("Selected incident","The same place, a different grasp",
        "After the identical 200 ms push on dry tiles, a negative body Y command led into the shelf. Ordinary continuation delivered. We saved both histories at the same route progress, within 1.8 mm. The displaced grasp arrived about 42 seconds later.")
    y=p.photo(MEDIA/"grip-comparison.jpg",175)
    check(y<538,"matched photo")
    p.heading(557,"A longer hold can conceal a lost delivery")
    p.para(578,"At each checkpoint we tried five movement commands, with and without extra finger flexion. No new push followed. At 35 seconds after the earliest checkpoint, all five stronger grips still held the crate and all five unchanged grips had dropped it.",10.4,14.4)
    changes=case["counts"]["lateral_negative"]
    def bounds(d):
        return f"{d['min']:.2f} to {d['max']:.2f}"
    data=[]
    for k,title in (("resumed","After progress"),("straight","Before turn"),("corner","After turn")):
        x=changes[k]
        data.append((title,bounds(x["unchanged"]["duration_s"]),bounds(x["flexion"]["duration_s"]),
                     signed(x["paired_drop_delay_s"]["mean"])))
    p.table(625,("Time to drop, s","Original grip","More flexion","Mean added, s"),
            data,[143,135,128,126],height=21,size=9.4)
    p.para(729,"The 35 s cutoff was chosen after inspection. The extra time disappeared near the corner. All 30 displaced-grasp runs ultimately dropped the crate. All 30 intact comparisons delivered. Replaying the same 60 saved conditions at 800 Hz preserved every outcome.",9.35,13.2)


def grid(p,rows):
    b=banks(rows)
    ix={(r["seed"],r["hz"],r["material"],r["mark"]):r for r in b}
    fills=["#AD4020","#F7D5C4","#F0E9D8","#D0E7DD","#7EBFAC","#006859"]
    x0=136
    step=(R-x0)/20
    for j,hz in enumerate((800,1600)):
        top=198+j*128
        p.text(L,top,f"{hz:,} Hz",10.9,"Bold",SEA)
        for i,seed in enumerate(range(100,120)):
            p.text(x0+(i+.5)*step,top,str(seed),8.25,"Mono",MUTED,"center")
        for order,(label,mu,point) in enumerate((("Before  /  low","low","approach"),("Near  /  low","low","near"),
                                            ("Near  /  dry","dry","near"),("Past  /  low","low","past"))):
            y=top+9+21*order
            p.text(L,y+14,label,9.3,"Bold" if point=="near" else "Text")
            for i,seed in enumerate(range(100,120)):
                entry=ix.get((seed,hz,mu,point))
                val=entry["k"] if entry else None
                p.box(x0+i*step,y,step-1.1,20,fills[val] if entry else LIGHT)
                value="-" if not entry else "0*" if val==0 and not entry["physical_zero"] else str(val)
                p.text(x0+(i+.5)*step-.5,y+14,value,10.0,"Bold",WHITE if val in (0,5) else INK,"center")
    p.para(444,"K counts the successful commands. Every zero here represents five falls or drops. Before and past refer to distinct points on the same undisturbed route. Each test applies a single push.",9.2,13.2)


def replication(p,rep,rows):
    c=rep["contrasts"]
    b=c["balanced"]
    d=b["dry_minus_low"]
    p.section("Original floor   /   20 starts","How many responses still worked?",
        "These results include the original foot contact problem. Each number counts deliveries out of five. The two middle rows in each block share the full starting state. Only the tile friction setting and visual tint differ. Each column is one randomized start.")
    grid(p,rows)
    data=[]
    for key,cap in (("800","800 Hz"),("1600","1,600 Hz"),("balanced","Within start")):
        s=c[key]
        data.append((cap,f"{s['near_dry']['mean']:.3f}",f"{s['near_low']['mean']:.3f}",
               signed(s["dry_minus_low"]["mean"],3),interval(s["dry_minus_low"],digits=3)))
    p.table(486,("Comparison","Dry K","Low K","Dry minus low","95% interval"),data,
            [117,81,80,111,143],height=22,emphasis=(2,))
    p.para(598,f"Average the two differences within each start. Dry did better on {d['positive']} starts. Low traction did better on {d['negative']}. The other start was tied. A two-sided sign test on the untied starts gave p = {d['sign_p']:.6f}.",10.5,14.7)
    p.note(644,82,"A lower count and a complete loss are different claims",
        f"At least one dry delivery versus five physical failures on low traction occurred for {b['strict_loss_either']['count']} of 20 starts at either rate and {b['strict_loss_both']['count']} at both rates. The reverse occurred on {b['strict_reverse_either']['count']} starts at either rate and {b['strict_reverse_both']['count']} at both rates.")
    p.para(747,f"The mean of before and past minus the near count on low traction was {signed(b['local_dip']['mean'])} commands. The paired 95% interval was {interval(b['local_dip'],digits=3)}. These positions differ in more than elapsed time.",9.3,12.6)


def decisions(p,rep,detail,warning):
    p.section("Original floor   /   Decisions","Could the robot choose a response?",
        "A command that succeeds somewhere is useful only if the robot can choose it in time. From a single development start we fixed a two-second stop on low traction and a positive body Y request on dry tiles. Then we tested them on the new starts.")
    rows=[]
    for mu,title in (("low","Low traction"),("dry","Dry tiles")):
        s=rep["decisions"][mu]
        for h,name in (("800","800 Hz"),("1600","1,600 Hz"),("all","Both rates")):
            v=s["pooled"] if h=="all" else s["by_rate"][h]
            rows.append((title+" / "+name,*[str(v[k]) for k in ("n","ordinary","fixed","split","any")]))
    p.table(182,("Near the tiles","States","Continue","Fixed","Velocity","Hindsight"),rows,
        [178,58,78,66,73,79],height=21,emphasis=(2,5),size=9.35)
    p.para(351,"Velocity selects by the sign of lateral speed just before the push. Hindsight credits any successful command, using knowledge of the ending. Each rate contributes 20 states, with the same 20 starts in both.",9.4,13.3)
    y=403
    for mu,title in (("low","Low traction"),("dry","Dry tiles")):
        a=detail["actions"][mu]
        d=rep["decisions"][mu]["pooled"]["fixed_minus_ordinary"]
        p.text(L,y,title,10.4,"Bold",SEA)
        end=p.para(y,f"The fixed action saved {a['fixed']['rescued']} of {a['rescue_possible']} recoverable misses and lost {a['fixed']['forfeited']} ordinary successes. Its net change was {signed(d['mean']*100,1)} percentage points, with a paired interval of {interval(d,100,1)}.",10.2,14.2,L+99,WIDTH-99)
        check(end-y<59,"decision copy")
        y+=58
    s=rep["progress"]
    p.heading(535,"What would an early stopping rule miss?")
    vals=[]
    for k,name in (("progress_s","First progress"),("sustained_s","Confirmed for 1 s")):
        v=s[k]
        vals.append((name,str(v["true_positive"]),str(v["false_positive"]),str(v["false_negative"])))
    p.table(551,("Across all positions","Passed, delivered","Passed, failed","Missed success"),
            vals,[158,132,119,123],height=22,size=9.45)
    w=warning["evaluation"]
    f=w["with_signal"]
    false=w["by_outcome"]["completed"]["flagged"]
    p.note(644,82,"The 40 mm handle warning on 17 later starts",
           f"Of {f['cases']} continuations reaching one-second confirmation, {f['flagged']} triggered the warning. {false} still delivered. No drop met the five-second delay and no-fall criteria. Sensitivity to that type of loss remains unknown.",warm=True)
    p.para(746,"The warning uses the change in handle position relative to the palm. Its threshold came from the selected example. Starts 100 to 102 were excluded from this later diagnostic.",9.35,13.2)


def methods(p,rep,*,final=False):
    s=rep["progress"]
    x=rep["contact"]
    p.section("Study design and limits","What the evidence supports",
        "The test measures continuation under a specific controller, response set and simulated environment. It cannot establish that every possible recovery fails. All tests preserve the original mission clock and the physical crate.",size=26.4)
    p.heading(193,"Task, qualification and comparison")
    y=p.para(214,"The G1-43 uses a frozen GEAR-WBC lower body, privileged arm control and a free 2 kg handled crate. Delivery requires releasing it inside the table boundary with a 1 cm inset and a stable three-second check by 900 s. The five commands are continue, stop, backstep and two lateral requests. Progress requires 0.5 m of advance, little tilt, elevated cargo, both hands loaded and no outside support.",10.45,14.7)
    p.para(y+5,f"{rep['gates']} of {rep['parents']} unpushed controls passed exact replay checks. We applied a 36 N s world X pulse for 200 ms at a preassigned instant, near tiles with friction coefficients 1.00 and 0.10. In {x['same_prefix']} of {x['n']} near pairs the sampled motion agreed before contact. The first loaded foot, time and location agreed in {x['same_contact']}.",10.45,14.7)
    p.heading(387,"Sources of uncertainty")
    p.para(408,f"Initial XY and yaw vary slightly. A paired interval resamples starts 20,000 times with the two integration rates averaged inside each start. Repeated actions do not increase the independent sample size. The first 12 seconds included {s['force_outliers']} runs with peaks above 10 kN on monitored surfaces, {s['force_before_threshold']} before the first fall threshold. Treat impact magnitudes as uncalibrated.",10.45,14.7)
    p.para(500,"The repaired floor combined deeper tile bases and firmer contact. A separate test varies only depth. The biggest monitored tile force on firmer support was 10.86 kN. Results are specific to one simulated environment, one controller and one set of commands.",10.45,14.7)
    p.heading(582,"Research context")
    p.linked(607,"Workhorse, section V-B","https://arxiv.org/pdf/2610.09117#page=7",
        "The ordering of two simulated G1 controllers changes when ranking box transport success instead of falls. Remaining upright is already known to be an incomplete endpoint.")
    p.linked(663,"Robust humanoid contact planning","https://arxiv.org/abs/1909.09233",
        "Lin, Righetti and Berenson plan for alternative contacts under disturbances. The warehouse tests here ask whether a response can also finish carrying and releasing the object.")
    p.linked(719,"Pro-HOI","https://arxiv.org/abs/2603.01126",
        "Prior G1 work addresses slippage detection and regrasping. A displaced-handle warning here is an exploratory diagnostic derived from simulator state.")


def build(path=OUTPUT):
    verify("firm")
    rep=read(DATA/"replication-summary.json")
    case=read(DATA/"delayed-summary.json")
    details=read(DATA/"replication-details.json")
    check(case["successes"]==dict(lateral_negative=0,**{"continue":30}),"check case results")
    check(rep["unique_outcomes"]==800 and not rep["missing"],"check denominators")
    p=Report(path,8)
    support(p)
    opening(p,rep,case)
    contacts(p,rep)
    intervention(p)
    matched(p,case)
    replication(p,rep,load_csv(DATA/"replication.csv"))
    decisions(p,rep,details,read(DATA/"handle-positions-summary.json"))
    methods(p,rep)
    p.save()
    print(path)


if __name__=="__main__":
    build()
