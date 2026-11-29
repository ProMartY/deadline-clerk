"""Capture actual dashboard HTTP state during real runs, render to a captioned demo."""
import json, subprocess, time, tempfile, urllib.request, sys
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
ROOT=Path(__file__).resolve().parents[1]
DEST=Path(sys.argv[1]).resolve()
FACE='/usr/share/fonts/truetype/dejavu/DejaVuSans'
MONO='/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf'
def font(size,bold=False,mono=False):return ImageFont.truetype(MONO if mono else FACE+('-Bold.ttf' if bold else '.ttf'),size)
W,H=1440,900
BASE='#0c191b'; PANEL='#14282a'; GREEN='#8fe9b7'; GREY='#b7cdcd'; WHITE='#eff7f6'; DARK='#233c3c'; ORANGE='#f6bf86'
SHOTS=[
 ('01 / BEFORE','The calendar and checklist begin on December 9.','Deadline Clerk keeps a research calendar and its checklist in sync. Both start at December ninth.'),
 ('02 / UNATTENDED','One trigger. The agent reads, checks and decides.','I start one cycle, then leave it alone. The first read times out. The agent retries without intervention.'),
 ('03 / RECEIPT','Two sources agree. One operation updates both records.','Two approved source records agree on December eleventh after time-zone normalization. The forwarded instruction has no write authority. Both records update in one transaction.'),
 ('04 / REPLAY','Same input, one operation total.','The same input can run again. The calendar stays put and the operation count remains one.'),
 ('05 / CONFLICT','Disagreement does not become a calendar edit.','On a fresh sandbox, the official source records conflict. The agent asks for review and keeps both records on December ninth.'),
 ('06 / KILL SWITCH','Stop cancels the pending read. Nothing is committed.','Finally I start a deliberately slow read and press Stop. The pending tool call is cancelled. No effect is committed and the audit chain is intact.'),
 ('07 / PROOF','Every run leaves an audit trail. $0 external spend.','All actions were local and replayable. You can run this with Python, no accounts and no API keys.')
]
def compact(r):
 s=r['step']
 if s=='observation': return r['source']+' · '+r['deadline'].replace('T',' ')
 if s=='committed':return r['before']['due'][:10]+' → '+r['after']['due'][:10]+' (calendar + checklist)'
 if s=='trigger':return r['event']
 return ' · '.join(str(r[k]).replace('_',' ') for k in ('tool','reason','outcome') if k in r)
def render(path,label,state):
 stage,cap,_=SHOTS[label]
 im=Image.new('RGB',(W,H),BASE);d=ImageDraw.Draw(im)
 def txt(x,y,s,size=22,fill=WHITE,b=False,mono=False):d.text((x,y),s,font=font(size,b,mono),fill=fill)
 def card(x,y,w,h):d.rounded_rectangle((x,y,x+w,y+h),19,fill=PANEL,outline=DARK,width=2)
 txt(53,40,'DEADLINE CLERK  /  EXECUTION RECORD',16,GREEN,True)
 txt(1110,40,'AGENTWARE 2026',16,GREY,True)
 d.line((53,78,1387,78),fill=DARK,width=2)
 txt(53,105,stage,19,GREEN,True)
 txt(53,142,cap,33,WHITE,True)
 for x,(name,val,sub) in zip((53,502,951),[
  ('CALENDAR',state['calendar']['due'][:10],f"Revision {state['calendar']['revision']}"),
  ('CHECKLIST',state['checklist']['due'][:10],f"Revision {state['checklist']['revision']}"),
  ('COMMITTED OPERATIONS',str(state['operations']),'Verified audit chain' if state['audit_ok'] else 'Integrity failure')]):
   card(x,207,436,130);txt(x+20,226,name,16,GREEN,True);txt(x+20,256,val,35,WHITE,True);txt(x+20,302,sub,15,GREY)
 card(53,357,1334,406)
 txt(75,379,'LIVE SANDBOX TRACE',19,GREEN,True)
 st=state['status'].replace('_',' ').upper()
 txt(1145,381,st,18,ORANGE if st in ('REVIEW','STOPPED') else GREY,True)
 rs=state['trace'][-8:]
 if not rs:txt(75,474,'No tool calls yet. Awaiting trigger.',25,GREY)
 for n,r in enumerate(rs):
  y=430+n*38;d.line((75,y-8,1360,y-8),fill=DARK,width=1)
  txt(76,y,f"{r['seq']:03d}",17,GREY,mono=True);txt(134,y,r['step'].replace('_',' ').upper(),17,GREEN,True,True)
  txt(362,y,compact(r)[:105],17,WHITE,mono=True)
 txt(53,798,'Captured from actual execution of the local dashboard API; test data and read delays are synthetic.',17,GREY)
 txt(53,835,'RESEARCH & STUDY  •  NO LIVE ACCOUNTS  •  ZERO NETWORK WRITES',14,GREEN,True)
 im.save(path)
with tempfile.TemporaryDirectory() as tmp:
 t=Path(tmp);proc=subprocess.Popen([sys.executable,str(ROOT/'src/dashboard.py'),'--port','0','--runtime',str(t/'db')],stdout=subprocess.PIPE,text=True)
 try:
  url=proc.stdout.readline().rstrip().rsplit(' ',1)[1]
  def get(path):
    with urllib.request.urlopen(url+path,timeout=2) as r:return json.load(r)
  token=get('/api/session')['token']
  def action(a):
    req=urllib.request.Request(url+'/api/action',data=json.dumps({'action':a}).encode(),headers={'Origin':url,'X-Clerk-Token':token,'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=2) as r:assert r.status==202
  def wait(*states):
    end=time.monotonic()+5
    while time.monotonic()<end:
      s=get('/api/state')
      if s['status'] in states:return s
      time.sleep(.03)
    raise RuntimeError(states)
  states=[get('/api/state')];action('extension');wait('running');time.sleep(.45)
  states.append(get('/api/state'));states.append(wait('apply'));action('replay');states.append(wait('no_change'))
  action('reset');action('conflict');states.append(wait('review'));action('kill');wait('running');time.sleep(.2)
  pending=get('/api/state');action('stop');states.append(wait('stopped'));states.append(get('/api/state'))
  assert pending['trace'][-1]['tool']=='fixture.read'
  assert [x['operations'] for x in states]==[0,0,1,1,0,0,0]
  assert states[5]['trace'][-1]['reason']=='pending_read_cancelled'
 finally:
  proc.terminate();proc.wait(timeout=5)
 segments=[]
 for i,s in enumerate(states):
  frame=t/f'{i}.png'; wav=t/f'{i}.wav'; mp4=t/f'{i}.mp4'; script=t/f'{i}.txt';render(frame,i,s)
  script.write_text(SHOTS[i][2])
  subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i',f'flite=textfile={script}:voice=slt','-af','apad=pad_dur=0.45','-ar','44100',str(wav)],check=True)
  subprocess.run(['ffmpeg','-v','error','-y','-loop','1','-i',str(frame),'-i',str(wav),'-c:v','libx264','-threads','2','-preset','veryfast','-pix_fmt','yuv420p','-r','24','-c:a','aac','-b:a','96k','-shortest',str(mp4)],check=True)
  segments.append(f"file '{mp4}'")
  if i in (2,4,5): (DEST.parent/f'deadline-clerk-frame-{i}.png').write_bytes(frame.read_bytes())
 (t/'concat.txt').write_text('\n'.join(segments))
 subprocess.run(['ffmpeg','-v','error','-y','-f','concat','-safe','0','-i',str(t/'concat.txt'),'-c','copy','-movflags','+faststart',str(DEST)],check=True)
 (DEST.parent/'deadline-clerk-capture-evidence.json').write_text(json.dumps(states,indent=2))
