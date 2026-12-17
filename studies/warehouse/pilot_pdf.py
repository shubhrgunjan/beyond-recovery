"""Build an illustrated, offline warehouse checkpoint (run checkpoint.py first)."""
from pathlib import Path

from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.utils import simpleSplit

from checkpoint import ROOT, MEDIA, EVIDENCE, COLUMNS, LABELS, K, SYMBOL, gather, read

INK="#132E39"
MUTED="#435965"
SEA="#006859"
RUST="#A23619"
LINE="#CBD9D9"
PALE="#E6F3EE"
PAPER="#FAFAF6"
W,H=612,832
L=40
R=W-L
WIDTH=R-L
fonts = Path("/usr/share/fonts/truetype/dejavu")
for short, name in (("Title","Serif"),("Text","Sans"),("Bold","Sans-Bold"),("Mono","SansMono")):
    fm.registerFont(TTFont(short, str(fonts/f"DejaVu{name}.ttf")))


class Sheet:
    def __init__(self, output):
        output.parent.mkdir(parents=True, exist_ok=True)
        self.c = Canvas(str(output), pagesize=(W,H), invariant=1)
        self.c.setTitle("Beyond Recovery | When the robot arrives empty-handed")
        self.c.setAuthor("Beyond Recovery / Warehouse study")

    def box(self, x, y, w, h, color):
        self.c.setFillColor(HexColor(color))
        self.c.rect(x,H-y-h,w,h,fill=1,stroke=0)

    def text(self,x,y,s,size=10,font="Text",color=INK,align="left"):
        self.c.setFont(font,size)
        self.c.setFillColor(HexColor(color))
        method={"left":self.c.drawString,"right":self.c.drawRightString,
                "center":self.c.drawCentredString}[align]
        sw=fm.stringWidth(s,font,size)
        assert (sw <= WIDTH+.01) and (x+sw <= R+.1 if align=="left" else True), (x,sw,s)
        method(x,H-y,s)

    def para(self, y, s, size=11.1, leading=16.1, x=L, w=WIDTH, color=MUTED, font="Text"):
        for line in simpleSplit(s,font,size,w):
            self.text(x,y,line,size,font,color)
            y+=leading
        return y

    def page(self, number, section):
        if number>1:
            self.c.showPage()
        self.box(0,0,W,H,PAPER)
        self.box(L,29,11,11,SEA)
        self.text(L+18,39,"BEYOND RECOVERY    /    WAREHOUSE",9.3,"Bold",SEA)
        self.text(R,39,section,9.3,"Mono",MUTED,"right")
        self.box(L,53,WIDTH,.7,LINE)
        self.box(L,787,WIDTH,.7,LINE)
        self.text(L,806,"Pilot simulation   /   Foot penetration under tiles found later. See contact audit.",9.3,"Bold",RUST)
        self.text(R,806,f"0{number}   /   03",9,"Mono",MUTED,"right")

    def image(self, file, top):
        h=WIDTH*620/1280
        self.c.drawImage(str(MEDIA/file), L,H-top-h,width=WIDTH,height=h)
        return top+h

    def heading(self,y,s):
        self.text(L,y,s,13.3,"Bold")

    def block(self,y,h,kicker,s):
        self.box(L,y,WIDTH,h,PALE)
        self.box(L,y,3,h,SEA)
        self.text(L+14,y+20,kicker,10.3,"Bold",SEA)
        end=self.para(y+38,s,10.5,14.4,L+14,WIDTH-28,INK)
        assert end - 6 <= y+h, (end, y+h, s)

    def caps(self,y,s):
        self.text(L,y,s,9.5,"Bold",SEA)


def build(out=ROOT/"output/pdf/beyond-recovery-pilot.pdf"):
    banks,crossed,case=gather()
    assert read(EVIDENCE/"archive.json")["reference_counts"]["completed"]==357
    assert read(EVIDENCE/"clock.json")["inferred_onset_ms"]=={"200":96,"220":192}
    assert all(read(EVIDENCE/f"parity-{hz}-near_hazard.json")["verified"] for hz in banks)
    p=Sheet(out)
    p.page(1,"01   /   THE DELIVERY")
    p.text(L,94,"The robot arrived empty-handed",27,"Title")
    y=p.para(125,"One simulated delivery, one push, two commands. Asked to stop for two seconds, the robot lost its crate at a shelf and later walked to dispatch alone. Asked to continue, it placed the crate successfully.",12.1,17.3,color=INK)
    assert y<195
    y=p.image("pair-62.jpg",190)
    p.para(y+16,"62 seconds after impact. The left robot has lost contact with the crate. The right still carries it. The cameras follow each robot. Three outer walls are hidden for visibility.",9.4,13.1)
    p.heading(507,"What changed after the push?")
    for i,(a,b) in enumerate([("After 5 s","The crate was still close to the pelvis in both runs, 27 cm and 25 cm."),
          ("After 55 s","In the stop run, the last hand load above 1 N came at 55.28 s. The crate stayed high enough to evade the drop detector."),
          ("At the end","The stop run ended with a placement failure and a 10.99 m gap. The continue run ended with a stable release and a 0.26 m gap.")]):
        yy=[533,560,605][i]
        p.text(L,yy,a,10.5,"Bold",SEA)
        p.para(yy,b,10.5,14.6,L+88,WIDTH-88)
    p.block(654,87,"The question worth keeping","Which choices made before a disturbance leave the robot with ways to finish the delivery? Tracking the robot alone misses the cargo. Even taking a few good steps with the crate can give a false signal of recovery.")
    p.para(759,"Illustrative case selected after inspection. Dry tiles, shifted approach, 1,600 Hz. Distances are horizontal. Both simulations share the same state through the 200 ms push.",9.0,12)
    p.page(2,"02   /   THE EXPERIMENT")
    p.text(L,94,"Where the options disappeared",27,"Title")
    y=p.para(121,"We replayed one uninterrupted delivery from three points in the same aisle. At 1,600 Hz on low traction, all five responses worked before the tiles, none worked near them and all five worked past them. At 800 Hz, three still worked near them.")
    p.caps(190,"DELIVERIES OUT OF FIVE     /     FULL OUTCOMES BY COMMAND")
    columns=[226,294,355,413,469,540]
    p.box(L,204,WIDTH,24,INK)
    p.text(L+8,220,"Tiles / location",9,"Bold","#FFFFFF")
    for x,t in zip(columns,[*COLUMNS,"Total"]):
        p.text(x,220,t,9,"Bold","#FFFFFF","center")
    y=228
    for rate in (800,1600):
        p.box(L,y,WIDTH,21,"#DFE9EA")
        p.text(L+8,y+14,f"{rate:,} Hz  /  physics integration",9.3,"Bold")
        y+=21
        for i,(label,group) in enumerate(zip(LABELS,banks[rate])):
            if i%2==0:
                p.box(L,y,WIDTH,20,"#F0F2F0")
            p.text(L+8,y+14,label,9.6,"Bold" if i==1 else "Text")
            for x,r in zip(columns,group):
                ok=r["outcome"]=="completed"
                if not ok:
                    p.box(x-25,y+1,50,18,"#FBE5D9")
                p.text(x,y+14,SYMBOL[r["outcome"]],9.2,"Text" if ok else "Bold",SEA if ok else RUST,"center")
            p.text(columns[-1],y+14,f"{K(group)} / 5",9.8,"Bold",INK,"center")
            y+=20
    y=p.para(y+15,"OK = placed. Miss = placement failed. Fall and Drop are terminal task labels. Shifted rows use the near marker. Each row replays one state, so the five commands are dependent.",9.3,12.4)
    p.heading(575,"The first preventive move failed")
    y=p.para(597,"Aiming 10 cm farther from the tiles before the push bought no extra successful responses on low traction. The count went from three to two at 800 Hz and stayed at zero at 1,600 Hz. The shifted route still delivered without a push.",10.7,15.1)
    p.block(660,82,"A count alone hides which command survives","On dry tiles the count stayed at four at both rates. Continuing changed from a fall to a delivery on the shifted line. The failure moved to +Y at 800 Hz and to stopping at 1,600 Hz. A controller still has to choose the right response.")
    p.para(759,"The three triggers are the first crossings of y = 13.80, 14.27 and 16.20 m. Each is a separate fork of the ordinary route. The robot never has to survive three consecutive pushes.",9,12)
    p.page(3,"03   /   THE LIMITS")
    p.text(L,94,"How much can we trust the zero?",26,"Title")
    p.para(123,"We took each saved low-traction state at the near marker and ran it at both timesteps. All unpushed controls finished. In one direction the same starting state gave a different answer under a different numerical integration step.",11.2,16)
    p.caps(192,"SUCCESSFUL RESPONSES  /  LOW TRACTION, ORDINARY LINE")
    for i,vals in enumerate([("Saved state","Run at 800 Hz","Run at 1,600 Hz"),("800 Hz","3 / 5","3 / 5"),("1,600 Hz","3 / 5","0 / 5")]):
        y=204+i*25
        p.box(L,y,WIDTH,25,[INK,"#EFF1EF","#E1EBEB"][i])
        for x,t in zip([L+10,259,430],vals):
            p.text(x,y+17,t,10,"Bold",("#FFFFFF" if not i else RUST if t=="0 / 5" else INK))
    p.para(301,"The zero depends on the starting state and the integration rate. It rules out these five commands under one simulation setting. Other responses could work.",10.9,15.4)
    p.heading(359,"Early progress can give false reassurance")
    p.para(382,"Three of the five failures in the zero row first met our progress test. In the continue run at 800 Hz, the robot advanced 0.5 m with both hands loaded at 1.70 s, crossed the fall threshold at 2.52 s and dropped the crate at 4.20 s.",10.9,15.4)
    p.heading(450,"Why we rebuilt the comparison")
    p.para(473,"The earlier archive had 357 deliveries in 360 disturbed runs. Its three misses failed only the 1 cm inset rule. The older timer also started 192 of 288 commanded responses 20 ms late. In two later replay checks a second floor vanished on restore even though the saved state digest matched.",10.7,15)
    p.para(547,"The new runs use one active floor, integer control ticks and exact unpushed replay to the terminal state. Within each rate, both materials produced identical ordinary motion. The same controller carried a free 2 kg crate along a 47.25 m route with a 900 s deadline and a 3 s stable release.",10.7,15)
    p.block(615,90,"Next decision  /  repeat on 20 fresh starts","The paired test asks whether the lower-friction tiles reduce the number of successful commands across new starts and push times. We compare the results at both rates and count complete losses separately. This pilot alone cannot validate a preventive policy.")
    p.para(725,"Protocol 01-02. G1-43 with GEAR-WBC and simulator-state arm control. Eight tiles, sliding coefficients 0.10 and 1.00. A world +X force of 180 N acts on the pelvis for 0.20 s. Stop requests zero velocity for 2 s. Back and side commands request 0.10 m/s for 1.5 s, then zero for 1.5 s. This is an uncalibrated simulation stress test.",8.9,12.2)
    p.c.save()
    print(out)


if __name__ == "__main__":
    build()
