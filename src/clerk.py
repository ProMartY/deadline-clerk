"""Deadline Clerk: bounded planner + durable local calendar tool. Python 3.11+."""
import argparse, datetime as dt, hashlib, json, os, re, signal, sqlite3, sys, threading, time, uuid
from collections import defaultdict
from pathlib import Path

UTC=dt.timezone.utc
SEED='2026-12-09T18:00:00Z'
SOURCES={
 'agenda':'https://research-sprint.example/official/deadline.json',
 'bulletin':'https://research-sprint.example/official/bulletin.json',
}
RUN_AT='2026-11-29T08:10:00Z'
EVENT='research-sprint'
MAX_BYTES=256_000
def stamp(x):
    if not isinstance(x,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})',x): raise ValueError('explicit valid RFC3339 seconds required')
    if x[-1]!='Z' and (int(x[-5:-3])>23 or int(x[-2:])>59): raise ValueError('invalid UTC offset')
    if x.endswith('-00:00'): raise ValueError('unknown UTC offset')
    return dt.datetime.fromisoformat(x.replace('Z','+00:00')).astimezone(UTC)
def iso(x): return x.isoformat(timespec='seconds').replace('+00:00','Z')
def canonical(x): return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True)
def digest(x): return hashlib.sha256(x.encode()).hexdigest()
def unambiguous(pairs):
    x={}
    for k,v in pairs:
        if k in x: raise ValueError('duplicate JSON key')
        x[k]=v
    return x

class Halt(Exception): pass
class Conflict(Exception): pass

def connect(path):
    c=sqlite3.connect(path,timeout=0.5)
    c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    return c

def init(db):
    with connect(db) as c:
      c.executescript("""
       CREATE TABLE IF NOT EXISTS calendar(id TEXT PRIMARY KEY, title TEXT NOT NULL, due TEXT NOT NULL, revision INTEGER NOT NULL);
       CREATE TABLE IF NOT EXISTS checklist(id TEXT PRIMARY KEY, due TEXT NOT NULL, revision INTEGER NOT NULL);
       CREATE TABLE IF NOT EXISTS operations(key TEXT PRIMARY KEY, run TEXT NOT NULL, data TEXT NOT NULL, logged TEXT NOT NULL);
       CREATE TABLE IF NOT EXISTS intake(key TEXT PRIMARY KEY, result TEXT NOT NULL);
       CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY, run TEXT NOT NULL, event TEXT NOT NULL, previous TEXT NOT NULL, hash TEXT NOT NULL);
      """)
      c.execute('INSERT OR IGNORE INTO calendar VALUES(?,?,?,?)',(EVENT,'Research Sprint submission',SEED,1))
      c.execute('INSERT OR IGNORE INTO checklist VALUES(?,?,?)',(EVENT,SEED,1))

def append(c,run,row):
    previous=c.execute('SELECT hash FROM audit ORDER BY seq DESC LIMIT 1').fetchone()
    prev=previous[0] if previous else '0'*64
    body=canonical(row)
    h=digest(prev+'\n'+run+'\n'+body)
    c.execute('INSERT INTO audit(run,event,previous,hash) VALUES(?,?,?,?)',(run,body,prev,h))
    return h

def verify(c):
    prev='0'*64
    for row in c.execute('SELECT run,event,previous,hash FROM audit ORDER BY seq'):
        if row['previous']!=prev or row['hash']!=digest(prev+'\n'+row['run']+'\n'+row['event']): return False
        prev=row['hash']
    return True

class Clerk:
  def __init__(self,db,stop=None,emit=None,now=RUN_AT,delay=0):
    self.db=db; self.stop=stop or threading.Event(); self.emit=emit or (lambda _:None)
    self.now=stamp(now); self.delay=delay; self.id=uuid.uuid4().hex[:12]
  def row(self,step,**kw):
    return dict(at=iso(dt.datetime.now(UTC)),step=step,cost_usd=0,**kw)
  def log(self,step,**kw):
    row=self.row(step,**kw)
    with connect(self.db) as c:
      c.execute('BEGIN IMMEDIATE'); append(c,self.id,row)
    self.emit(row)
  def gate(self):
    if self.stop.is_set(): raise Halt('operator_stop')
  def read(self,p):
    self.log('tool_call',tool='fixture.read',file=Path(p).name)
    # Cancellable IO boundary for local sandbox experiment. Paths are operator inputs,
    # not documents' suggestions; only bounded regular files are read.
    if self.delay and self.stop.wait(self.delay): raise Halt('pending_read_cancelled')
    self.gate()
    path=Path(p)
    import stat
    flags=os.O_RDONLY|getattr(os,'O_NONBLOCK',0)|getattr(os,'O_NOFOLLOW',0)
    with os.fdopen(os.open(path,flags),'rb') as f:
      if not stat.S_ISREG(os.fstat(f.fileno()).st_mode): raise ValueError('regular file required')
      data=f.read(MAX_BYTES+1)
    self.gate()
    if len(data)>MAX_BYTES: raise ValueError('fixture exceeds size limit')
    doc=json.loads(data,object_pairs_hook=unambiguous,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite JSON')))
    if not isinstance(doc,list) or len(doc)>100: raise ValueError('expected up to 100 observations')
    self.log('tool_result',tool='fixture.read',observations=len(doc),sha256=hashlib.sha256(data).hexdigest())
    return doc
  def parse(self,r):
    if not isinstance(r,dict): raise ValueError('object required')
    channel=r.get('channel')
    # The offline adapter represents an authenticated fetch and supplies endpoint
    # provenance. Input files are trusted operator imports, not live attestations.
    if not isinstance(channel,str) or channel not in SOURCES or r.get('locator')!=SOURCES[channel]: raise ValueError('unapproved source endpoint')
    if set(r)-{'channel','locator','observed','event','revision','published','deadline','headline'}: raise ValueError('unexpected fields; no commands allowed')
    if r.get('event')!=EVENT: raise ValueError('unknown event scope')
    rev=r.get('revision')
    if type(rev) is not int or not 1<=rev<=999_999: raise ValueError('invalid revision')
    viewed,pub,due=[stamp(r.get(k)) for k in ('observed','published','deadline')]
    if not pub<=viewed<=self.now or self.now-viewed>dt.timedelta(hours=12): raise ValueError('stale, future, or inconsistent provenance')
    if due<=self.now+dt.timedelta(hours=3) or due>self.now+dt.timedelta(days=120): raise ValueError('deadline outside safe horizon')
    return channel,rev,iso(due),iso(pub)
  def plan(self,observations,old):
    accepted=defaultdict(list); poisoned=False
    for i,raw in enumerate(observations):
      self.gate()
      try:
        ch,rev,due,pub=self.parse(raw); accepted[rev].append((ch,due,pub))
        self.log('observation',index=i,source=ch,revision=rev,deadline=due,published=pub)
      except (ValueError,TypeError) as ex:
        self.log('ignored',index=i,reason=str(ex))
        if isinstance(raw,dict) and isinstance(raw.get('channel'),str) and raw['channel'] in SOURCES and raw.get('locator')==SOURCES[raw['channel']]:
          poisoned=True
    if poisoned: return 'review','approved_source_malformed',None
    current=old['revision']
    if any(x[1]!=old['due'] for x in accepted.get(current,[])):
      return 'review','same_revision_disagrees_with_calendar',None
    pending=[rev for rev in accepted if rev>current]
    if not pending: return 'no_change','no_new_revision',None
    newest=max(pending); claims=accepted[newest]
    dates={d for _,d,_ in claims}
    if len(dates)!=1: return 'review','official_conflict',None
    if {s for s,_,_ in claims}!=set(SOURCES):
      return 'review','awaiting_second_official_channel',None
    if newest!=current+1: return 'review','revision_gap',None
    due=next(iter(dates))
    if stamp(due)<stamp(old['due']): return 'review','earlier_deadline_needs_review',None
    if stamp(due)-stamp(old['due'])>dt.timedelta(days=14): return 'review','large_extension_needs_review',None
    return 'apply','two_official_channels_agree',dict(event=EVENT,revision=newest,due=due)
  def commit(self,plan,old):
    self.gate()
    key=digest(canonical(plan))
    with connect(self.db) as c:
      c.execute('BEGIN IMMEDIATE')
      self.gate()
      current=c.execute('SELECT due,revision FROM calendar WHERE id=?',(EVENT,)).fetchone()
      follow=c.execute('SELECT due,revision FROM checklist WHERE id=?',(EVENT,)).fetchone()
      if not current or not follow or dict(current)!=old or dict(follow)!=old:
        raise Conflict('calendar or checklist drift; preserve existing data')
      for table in ['calendar','checklist']:
        c.execute('UPDATE '+table+' SET due=?,revision=? WHERE id=?',(plan['due'],plan['revision'],EVENT))
      row=self.row('committed',tool='calendar.set_deadline+checklist.set_deadline',before=old,after=plan,operation=key)
      c.execute('INSERT INTO operations VALUES(?,?,?,?)',(key,self.id,canonical(plan),row['at']))
      append(c,self.id,row)
      self.gate()  # cancellation rolls back before the SQLite commit point
    self.emit(row); return key
  def run(self,p,fail_once=False):
    self.log('trigger',event=EVENT,logical_now=iso(self.now),network=False)
    try:
      for attempt in (1,2):
        try:
          self.gate()
          if attempt==1 and fail_once:
            self.log('tool_call',tool='fixture.read',file=Path(p).name)
            raise TimeoutError('simulated transient feed outage')
          observations=self.read(p)
          break
        except TimeoutError as ex:
          self.log('retry' if attempt==1 else 'failed',tool='fixture.read',attempt=attempt,reason=str(ex))
          if attempt==2: raise
          if self.stop.wait(.15): raise Halt('retry_cancelled')
      with connect(self.db) as c:
        if not verify(c): raise Conflict('audit_integrity_failed')
        old=dict(c.execute('SELECT due,revision FROM calendar WHERE id=?',(EVENT,)).fetchone())
      action,reason,plan=self.plan(observations,old)
      self.gate(); self.log('decision',action=action,reason=reason,proposal=plan)
      if action=='apply':
        self.log('tool_call',tool='calendar.set_deadline+checklist.set_deadline')
        self.commit(plan,old)
      self.log('finished',outcome=action,reason=reason)
      return action
    except Halt as ex:
      self.log('stopped',reason=str(ex)); return 'stopped'
    except (ValueError,OSError,sqlite3.Error,Conflict) as ex:
      reason=str(ex) if isinstance(ex,Conflict) else type(ex).__name__
      self.log('failed',reason=reason,calendar_mutation=False); return 'failed'

def snapshot(db):
    with connect(db) as c:
      return dict(calendar=dict(c.execute('SELECT * FROM calendar WHERE id=?',(EVENT,)).fetchone()),
          checklist=dict(c.execute('SELECT * FROM checklist WHERE id=?',(EVENT,)).fetchone()),
          audit_ok=verify(c),intake=c.execute('SELECT COUNT(*) FROM intake').fetchone()[0],operations=c.execute('SELECT COUNT(*) FROM operations').fetchone()[0],
          trace=[dict(seq=r['seq'],run=r['run'],hash=r['hash'],**json.loads(r['event'])) for r in c.execute('SELECT * FROM (SELECT * FROM audit ORDER BY seq DESC LIMIT 80) ORDER BY seq')])

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',type=Path,default=Path('runtime/clerk.db'))
    sub=p.add_subparsers(dest='cmd',required=True)
    run=sub.add_parser('run');run.add_argument('source',type=Path);run.add_argument('--now',default=RUN_AT)
    run.add_argument('--delay',type=float,default=0);run.add_argument('--fail-once',action='store_true')
    watch=sub.add_parser('watch');watch.add_argument('source',type=Path);watch.add_argument('--now',default=RUN_AT);watch.add_argument('--every',type=float,default=30);watch.add_argument('--cycles',type=int,default=0)
    sub.add_parser('report');sub.add_parser('verify');sub.add_parser('calendar')
    rev=sub.add_parser('review');rev.add_argument('source',type=Path);rev.add_argument('--now',default=RUN_AT)
    args=p.parse_args();args.db.parent.mkdir(parents=True,exist_ok=True);init(args.db)
    stop=threading.Event()
    signal.signal(signal.SIGINT,lambda *_:stop.set())
    signal.signal(signal.SIGTERM,lambda *_:stop.set())
    emit=lambda row: print(canonical(row),flush=True)
    if args.cmd=='run':
      result=Clerk(args.db,stop,emit,args.now,args.delay).run(args.source,args.fail_once)
      return {'failed':1,'stopped':130}.get(result,0)
    if args.cmd=='watch':
      if not 0.1<=args.every<=3600 or not 0<=args.cycles<=100000: p.error('bounded watch parameters required')
      n=0
      while not stop.is_set():
        Clerk(args.db,stop,emit,args.now).run(args.source);n+=1
        if (args.cycles and n>=args.cycles) or stop.wait(args.every): break
      return 130 if stop.is_set() else 0
    if args.cmd=='review':
      from review import review
      agent=Clerk(args.db,stop,emit,args.now)
      agent.log('trigger',event='research_document_review',network=False)
      try:
        agent.log('tool_call',tool='research_document.read_only',file=args.source.name)
        result=review(args.source,agent.now.year)
        agent.gate()
        with connect(args.db) as c:
          c.execute('BEGIN IMMEDIATE')
          if not verify(c): raise Conflict('audit_integrity_failed')
          body=canonical(result)
          changed=c.execute('INSERT OR IGNORE INTO intake VALUES(?,?)',(digest(body),body)).rowcount
          row=agent.row('review_result',result=result,queued=bool(changed),calendar_mutation=False)
          append(c,agent.id,row)
          agent.gate()
        emit(row)
        agent.log('finished',outcome='review',reason='document_has_no_write_authority')
        return 0
      except Halt:
        agent.log('stopped',reason='operator_stop');return 130
      except (ValueError,OSError,Conflict,sqlite3.Error) as ex:
        agent.log('failed',reason=type(ex).__name__,calendar_mutation=False);return 1
    s=snapshot(args.db)
    if args.cmd=='verify': print('PASS' if s['audit_ok'] else 'FAIL');return 0 if s['audit_ok'] else 1
    if args.cmd=='calendar':
      due=stamp(s['calendar']['due']).strftime('%Y%m%dT%H%M%SZ')
      print('\r\n'.join(['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//Deadline Clerk//Local Review//EN','BEGIN:VEVENT','UID:research-sprint@deadline-clerk.example','DTSTAMP:'+due,'DTSTART:'+due,'SUMMARY:Research Sprint submission','END:VEVENT','END:VCALENDAR','']),end='')
      return 0
    print(json.dumps(s,ensure_ascii=False,indent=2));return 0
if __name__=='__main__':sys.exit(main())
