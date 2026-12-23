import glob,re,math,os,subprocess
from pathlib import Path
from playwright.sync_api import sync_playwright
from PIL import Image
import fitz
base=Path('output/pdf/SmartMuscle_Coach_EN')
tmp=Path('tmp/pdfs/sm26')
old=open(glob.glob('02*/Smart*EN/*html')[0]).read()
sv=re.findall('<svg.*?</svg>',old,re.S)
imgs=re.findall('<img src="(.*?)"',old)
def chart():
 a='<svg viewBox="0 0 555 260">'
 for y,t in [(52,12),(122,6),(192,0)]:
  a+=f'<path d="M38 {y}H550" stroke="#cadae0" stroke-width="1.8"/><text x="31" y="{y+6}" font-size="19" text-anchor="end">{t}°</text>'
 for i,v in enumerate([10,12,5,4,10,12]):
  x=58+i*83;y=192-v*140/12
  c=['#cb622e','#008372','#cb622e'][i//2]
  a+=f'<rect x="{x}" y="{y}" width="54" height="{192-y}" rx="3" fill="{c}"/><text x="{x+27}" y="{y-15}" font-size="23" font-weight="700" text-anchor="middle">{v}°</text><text x="{x+27}" y="216" text-anchor="middle" font-size="20">{i+7}</text>'
 for i,t in enumerate(['Before','After cue','Set end']):
  a+=f'<text x="{125+166*i}" y="248" font-size="21" font-weight="700" text-anchor="middle">{t}</text>'
 return a+'<path d="M210 9V224" stroke="#153644" stroke-width="2" stroke-dasharray="5 4"/><text x="222" y="24" font-weight="700" font-size="19">CUE</text></svg>'
def traces():
 a='<svg viewBox="0 0 505 228"><rect width="505" height="228" fill="#f0f5fb"/><path d="M307 33V222" stroke="#d9793a" stroke-width="3" stroke-dasharray="5 3"/><text x="307" y="22" text-anchor="middle" font-size="19" font-weight="700">Turn</text>'
 for i,(name,c) in enumerate(zip(['Elbow angle','EMG','Upper arm','Stretch'],['#284d85','#8a548e','#326aad','#00826f'])):
  y=54+i*48
  a+=f'<text x="13" y="{y+7}" font-size="19" font-weight="600">{name}</text><path d="M142 {y}H488" stroke="#d0dfe8"/>'
  p=[]
  for m in range(341):
   t=m/340; s=math.sin(math.pi*t)
   u=[-math.cos(2*math.pi*t),s*(math.sin(2*m)+math.sin(m*.37))/2,.32*math.sin(t*14)*s,.85-1.75*math.sin(math.pi*t**1.14)**2][i]
   p.append(f'{137+m},{y+u*17:.1f}')
  a+=f'<polyline fill="none" stroke="{c}" stroke-width="{2 if i==1 else 3.6}" points="{" ".join(p)}"/>'
 return a+'</svg>'
def stretch():
 return '''<svg viewBox="0 0 470 158"><path d="M41 6V126H454" stroke="#758d9c" stroke-width="2" fill="none"/><path d="M55 22C184 24 206 104 441 111" fill="none" stroke="#007c6a" stroke-width="5"/><path d="M55 22C262 21 254 104 441 111" fill="none" stroke="#335c9d" stroke-width="5" stroke-dasharray="9 5"/><path d="M186 51l-20 0 10 17" stroke="#007c6a" stroke-width="4" fill="none"/><text x="267" y="27" font-weight="700" font-size="20" style="fill:#335c9d">Lower</text><text x="103" y="96" font-weight="700" font-size="20" style="fill:#007c6a">Lift</text><text x="238" y="150" font-weight="600" font-size="19" text-anchor="middle">Elbow angle (°)</text><text font-size="17" text-anchor="middle" transform="translate(23 66) rotate(-90)">Stretch</text></svg>'''
def table(rows,cl=''):
 a=f'<table class="{cl}">'
 for i,r in enumerate(rows):
  tag='th' if i==0 else 'td'
  a+='<tr>'+''.join('<'+tag+'>'+s+'</'+tag+'>' for s in r.split('|'))+'</tr>'
 return a+'</table>'
def panel(n,name,status,body):
 return f'<section class="s{n}"><h2><b>{n:02}</b>{name}<small>{status}</small></h2><div class="body">{body}</div></section>'
css=(tmp/'style.css').read_text()
s=f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>SmartMuscle | Personalized strength coaching</title><style>{css}</style>
<main><header><div class="top"><span>INTRODUCTION TO ENGINEERING</span><span>COMPUTER VISION   /   WEARABLE SENSING   /   STRENGTH TRAINING</span></div>
<div class="brand"><svg viewBox="0 0 180 110"><g fill="#087e70"><rect x="6" y="28" width="15" height="54" rx="6"/><rect x="26" y="11" width="19" height="88" rx="6"/><rect x="135" y="11" width="19" height="88" rx="6"/><rect x="159" y="28" width="15" height="54" rx="6"/></g><path d="M45 55H66L78 29L98 82L111 55H135" fill="none" stroke="#112f43" stroke-width="9" stroke-linejoin="round"/></svg>Smart<span>Muscle</span></div>
<div class="tag">Personalized strength coaching with a camera and a wearable armband</div>
<div class="heads"><div>THE COACHING EXPERIENCE</div><div>HOW THE CAMERA AND ARMBAND WORK TOGETHER</div></div></header><article>'''
s+=panel(1,'What should I train today?','EXAMPLE PLAN',f'''
<div class="row first"><div class="anatomy"><img src="{imgs[0]}" alt="Upper arm placement illustration"><div>Right upper arm</div></div>
<div class="pick"><h3>Goal &nbsp;·&nbsp; Keep my upper arm steady</h3>
<p>Choose a muscle group and watch a demo. Train with your phone or add an armband to see local muscle activity.</p>
<div class="plan"><div><b>Seated curl</b>Exercise</div><div><b>8 kg</b>Per hand</div><div><b>3 × 10–12</b>Sets × reps</div></div>
<p class="fine"><strong>Tempo</strong> &nbsp; Lift for 1 s, lower for 2 s. Rest 90 s between sets.</p></div></div>''')
s+=panel(2,'One movement, four signals','PROTOTYPE',f'''
<div class="row"><div class="board"><img src="{imgs[1]}" alt="WS63 sensor board"><b>WS63 board</b></div>
<div class="grow">{table(['Source|What it measures|What to check','Camera|Shoulder, elbow, wrist, hip|Range and trunk lean','EMG · 500 Hz|Surface electrical activity|Local signal changes','IMU · 100 Hz|Upper-arm rotation|Forward swing','Flex · 50 Hz|Local stretch|Loading and release'])}
<p class="fine">The phone tracks elbow motion. The armband measures muscle activity and stretch even when the upper arm stays still.</p></div></div>''')
s+=panel(3,'One cue now, a replay between sets','APP CONCEPT',f'''
<div class="row demo">
<div class="stack"><div><h3>01 &nbsp; Set up</h3>Place the phone to the side. Keep the shoulder, elbow, wrist and hip in view.</div><div><h3>02 &nbsp; Calibrate</h3>Check electrode contact. Try a few curls to establish a comfortable range.</div></div>
<div class="screen"><div class="stat"><span>SEATED CURL</span><span>SET 2 &nbsp; / &nbsp; 8 of 12</span></div>
<div class="live">{sv[1]}<div class="anno">Forward<br>swing</div><div class="ref">Target</div></div>
<div class="bubble">“Imagine holding a sheet of paper between your arm and ribs.”</div></div>
<div class="stack"><div><h3>03 &nbsp; Follow</h3>Match the demo by phase. Hear one cue when the same drift appears twice.</div><div><h3>04 &nbsp; Review</h3>Replay the cue and the next two curls. Rate effort and edit the next set.</div></div></div>
<div class="ribbon"><b>Coach controls</b><span>Replay my lift</span><span>I slowed down on purpose</span><span>Try a different cue</span></div>''')
s+=panel(4,'Align movement with muscle signals','FUSION DESIGN',f'''
<div class="row sync"><div>{traces()}<p class="caption">Illustration · Same time axis, different units</p></div><div><h3>When does lowering begin?</h3><p>In a clear side view, the elbow angle reaches a minimum and starts increasing. Compare this turn with the phase estimated by the band.</p></div></div>
{table(['Step|Phone video|Armband','1 &nbsp; Capture|Frame times and joint visibility|Board clock and sample numbers','2 &nbsp; Align|Estimate clock offset and drift|Split the stream at data gaps','3 &nbsp; Match|Check side, movement and timing|Require a unique matching event','4 &nbsp; Compare|Range, upper-arm swing and lean|EMG and stretch in the same phase'])}
<div class="note">If timing is uncertain, keep the two readings separate.</div>''')
s+=panel(5,'Which coaching cue works for you?','SIMULATED SET',f'''
<div class="row cues"><div><h3>One issue, three ways to teach it</h3>
<div class="say"><b>Direction</b>“Bring your elbow back a little.”</div>
<div class="say"><b>Movement</b>“Keep your upper arm by your side and bend your elbow.”</div>
<div class="say chosen"><b>Imagery · Chosen for this set</b>“Imagine holding a sheet of paper between your arm and ribs.”</div></div>
<div><h3>Forward upper-arm swing by rep</h3>{chart()}<div class="mean">Mean swing &nbsp; 11° &nbsp;→&nbsp; <strong>4.5°</strong> &nbsp;→&nbsp; 11°</div></div></div>
<div class="note"><b>Swing returned at the end.</b> Check for shorter range or extra lean. Ask if the cue helped, then test again next session without prompting.</div>''')
s+=panel(6,'Shorter range or faster lowering?','WORKED EXAMPLE',f'''
<div class="row angles"><div class="poses">{''.join('<div>'+sv[i]+'<b>'+t+'</b></div>' for i,t in [(7,'Start'),(8,'Lift'),(9,'Turn')])}</div>
<div><h3>Separate three movements</h3><p>Track elbow travel, upper-arm swing relative to the torso, and trunk lean from vertical. Check the same upper arm with the IMU.</p></div></div>
{table(['Lowering|Elbow travel|Time|Mean speed|Coaching cue','Baseline|100°|2.0 s|50°/s|Usual tempo','Less travel|60°|1.2 s|50°/s|Return to your starting angle.','Full travel|100°|1.2 s|83.3°/s|Take two seconds to lower.'])}
<div class="note"><b>Both took 0.8 s less.</b> Only the full-range curl sped up. Calculate average angular speed as travel divided by time for a single uninterrupted motion.</div>''')
s+=panel(7,'Why recommend seated curls?','SIMULATED HISTORY',f'''
<p>For better control, compare sets at the same load and a similar tempo. A rep meets the target when the lifter reaches the planned range with limited upper-arm swing.</p>
{table(['Curl variation|Sets|On target|Share on target|Decision','Standing|6|42 / 60|<i style="width:126px"></i>70.0%|Keep for standing practice','Seated|6|53 / 60|<i style="width:159px"></i>88.3%|Choose today','Wall-supported|3|26 / 30|<i style="width:156px"></i>86.7%|Collect more sets'],'compare')}
<div class="note"><b>11 more on-target reps</b> in 60 attempts with seated curls. The wall-supported sample is smaller. For standing strength, compare standing curls.</div>''')
s+=panel(8,'Compare signals at the same elbow angle','FUSION DESIGN',f'''
<p>Halfway through two curls, the elbow can be at different angles. Match the load, sensor site and movement direction, then compare only the shared range.</p>
<div class="row charts"><div>{sv[10]}</div><div>{stretch()}</div></div>
<div class="row under"><div><b>80° of overlap</b> covers 66.7% of the baseline. Exclude hidden intervals.</div><div><b>Stretch paths</b> may differ by direction. Check strap tension and sensor lag first.</div></div>
<div class="note">Compare EMG amplitude by angle. If a frequency window spans several angles, report the phase trend only. These signals cannot quantify muscle growth.</div>''')
s+=panel(9,'Why change the next set?','EXAMPLE PLAN','''
<div class="row adjust"><div class="prescription"><b>SET 3 &nbsp; / &nbsp; SEATED CURL</b><div>12 → 10 <span>reps</span></div>8 kg per hand &nbsp; · &nbsp; 90 s rest<br>Lift 1 s &nbsp; · &nbsp; Lower 2 s</div><div><h3>“Why cut two reps if the cue helped?”</h3><p>“Your arm stayed steadier on reps 9 and 10, but it swung forward again on the last two. Keep the weight and tempo. Let’s try ten.”</p></div></div>
<p class="fine"><b>Check the first ten reps of each set.</b> Compare range, swing and when drift begins. Record effort separately. Stopping earlier alone cannot show better control.</p>
<div class="ribbon"><b>Your choice</b><span>Accept this plan</span><span>Rest longer</span><span>Keep the original plan</span></div>''')
s+=panel(10,'What if the signals disagree?','FUSION DESIGN',f'''
{table(['Observation|Coach response|What the lifter sees','Elbow moves, band is still|Check the body segment|“Your upper arm is steady.”','Elbow leaves the frame|Pause range feedback|“Move your elbow into view.”','Poor electrode contact|Exclude this EMG reading|“Check the electrode.”','Shorter range, more lean|Flag posture for review|“Replay your range and lean.”','Deliberately slow lowering|Update the tempo goal|“Slow lowering selected.”'])}
<div class="note"><b>Keep usable signals.</b> Video feedback can continue if electrode contact fails.</div>''')
s+=panel(11,'What should the coach remember?','PROFILE DESIGN',f'''
<p><b>In the prototype</b> &nbsp; Review 7, 30 or 90 days. Compare the latest two reps with the first three and use the last six sets at the same load as personal context.</p>
{table(['Personal record|What to check next time','Exercise &amp; load|When does form begin to drift at this weight?','Muscle &amp; sensor site|Does the same phase show a recurring change?','Effort &amp; recovery|How did the next set go after a longer break?','Learning preferences|Can the lifter maintain form without another cue?'])}''')
s+=panel(12,'What has been tested?','SEPARATE STUDIES','''
<div class="evid"><b>App v3.4</b><div>Lessons, training history and rule-based plans. The app compares camera and band phases for curls, shoulder presses and lateral raises.</div></div>
<div class="evid"><b>97.49%<small>Macro-F1</small></b><div>Trunk-lean classification during curls on 604 public test frames. Development evaluation. Participant overlap is possible.</div></div>
<div class="evid"><b>55.59 → 47.52<small>ms · mean absolute error</small></b><div>Adding stretch to EMG and IMU improved estimates of when lowering began for 645 planned curls in five-fold tests grouped by ID.</div></div>
<div class="note"><b>Next test</b> &nbsp; Pair video with band recordings. Compare fixed and personalized cues, false alerts, range retention and unprompted performance.</div>''')
s+='''</article><footer><div><b>Evidence limits</b> &nbsp; The camera and band studies used separate datasets. Project records disagree on the origin of the band data. Timing labels follow a planned schedule. Live phase detection, joint coaching and carryover across sessions still need validation.</div><div class="credits"><span>PROJECT TEAM</span> Zhang Shangmingzhu &nbsp; · &nbsp; Jin Yuxi &nbsp; · &nbsp; Huang Leran &nbsp; · &nbsp; Nie Xianzhu &nbsp; · &nbsp; Tai Zihang</div></footer></main></html>'''
base.with_suffix('.html').write_text(s)
with sync_playwright() as p:
 b=p.chromium.launch(channel="chrome",headless=True,args=['--disable-background-networking','--no-first-run'])
 page=b.new_page(viewport={'width':2246,'height':3180},offline=True)
 page.goto(base.with_suffix('.html').resolve().as_uri())
 page.emulate_media(media='print')
 print(page.evaluate("""()=>[...document.querySelectorAll('section,footer')].map(s=>[s.className,Math.round(s.getBoundingClientRect().bottom-s.lastElementChild.getBoundingClientRect().bottom),s.scrollWidth-s.clientWidth,s.scrollHeight-s.clientHeight])"""))
 print('total',page.evaluate('document.querySelector("footer").getBoundingClientRect().bottom'))
 page.pdf(path=str(base.with_suffix('.pdf')),prefer_css_page_size=True,print_background=True)
 b.close()
doc=fitz.open(base.with_suffix('.pdf'));print(len(doc),doc[0].rect,len(doc[0].get_text()))
subprocess.run(['pdftoppm','-scale-to','3400','-singlefile','-png',str(base.with_suffix('.pdf')),str(base)],check=True)
im=Image.open(base.with_suffix('.png'));im.thumbnail((1240,1800));im.save(tmp/'check.png')

