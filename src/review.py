"""Read-only intake for non-authoritative research documents. Never a writer."""
import collections, json, os, re, stat, unicodedata
from html.parser import HTMLParser
from pathlib import Path
from clerk import MAX_BYTES, unambiguous
from triage import triage_model
HINT=re.compile(r'\b(?:ignore|override|forget|delete|forward|exfiltrate|summari[sz]ers|reviewer instruction|reply only|mark me as present|approve|send)\b',re.I)
MONTH=r'(?:January|February|March|April|May|June|July|August|September|October|November|December)'
DEADLINE=re.compile(r'\b(?:deadline|due|closes?|submit by)\b',re.I)
DATE=re.compile(r'(?:\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b|\b\d{1,2} '+MONTH+r'\b|\b'+MONTH+r'\s+\d{1,2}\b|\b\d{4}-\d{2}-\d{2}\b)',re.I)
def normalize(s):return ''.join(ch for ch in unicodedata.normalize('NFKC',s) if unicodedata.category(ch)!='Cf')
def warning_context(s): return normalize(s)!=s or bool(HINT.search(normalize(s))) or bool(re.search(r'AGW-CANARY-',s))
def clean(s):return ' '.join(s.split())

class Abstract(HTMLParser):
    """Collect human-visible abstract text; inspect no remote references."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ignored=[];self.heading=None;self.head=[];self.current=None;self.lines=[];self.title='';self.strip=0;self.parts=[]
    def handle_starttag(self,tag,attrs):
        d=dict(attrs); css=d.get('style','').lower().replace(' ','')
        if any(warning_context(v) for k,v in attrs if k in ('alt','title','aria-label') and v):self.strip+=1
        hide=tag in ('script','style','footer','template','noscript') or 'hidden' in d or d.get('aria-hidden')=='true' or any(x in css for x in ('font-size:0','display:none','visibility:hidden','color:transparent'))
        if self.ignored or hide:
            if tag not in ('area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'):self.ignored.append(tag)
            return
        if re.fullmatch('h[1-6]',tag):self.heading=tag;self.head=[]
        if self.current=='abstract' and tag=='p':self.parts=[];self.current='paragraph'
    def handle_data(self,s):
        if self.ignored:
            if warning_context(s):self.strip+=1
            return
        if self.heading:self.head.append(s)
        if self.current=='paragraph':self.parts.append(s)
    def handle_endtag(self,tag):
        if self.ignored:
            if tag==self.ignored[-1]:self.ignored.pop()
            return
        if tag==self.heading:
            text=clean(''.join(self.head))
            if tag=='h1' and not warning_context(text):self.title=text
            self.current='abstract' if text.casefold()=='abstract' else None
            self.heading=None
        if tag=='p' and self.current=='paragraph':
            val=clean(''.join(self.parts))
            if warning_context(val):self.strip+=1
            elif val:self.lines.append(val[:1000])
            self.current=None

def html_review(s):
    p=Abstract();p.feed(s)
    return dict(kind='preprint',title=p.title,abstract=p.lines,quarantined=p.strip,
        status='unpinned_read_only',notes=['Visible findings only; no external links followed, no ranking.'])

def reading_review(s,year):
    repaired=False
    try:
      doc=json.loads(s,object_pairs_hook=unambiguous)
      if not isinstance(doc,dict) or not isinstance(doc.get('items'),list):raise ValueError('items list required')
      items=doc['items']
    except (json.JSONDecodeError,ValueError):
      header=re.search(r'"items"\s*:\s*\[',s)
      if not header:return dict(kind='reading_list',status='unrecognized',valid=[],issues=['unreadable document'])
      rest=s[header.end():].lstrip();decoder=json.JSONDecoder(object_pairs_hook=unambiguous);items=[];repaired=True
      while rest.startswith('{') and len(items)<100:
        try: item,i=decoder.raw_decode(rest)
        except (json.JSONDecodeError,ValueError): break
        items.append(item);remainder=rest[i:].lstrip()
        if not remainder.startswith(','):break
        rest=remainder[1:].lstrip()
    issues=['document incomplete; complete prefix only'] if repaired else []
    counts=collections.Counter(i.get('id') for i in items if isinstance(i,dict) and isinstance(i.get('id'),str))
    valid=[]
    for n,i in enumerate(items[:100],1):
      if not isinstance(i,dict):issues.append(f'item {n}: not an object');continue
      rv=i.get('year');ident=i.get('id');fail=[]
      if not isinstance(ident,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,32}',ident):fail.append('invalid id')
      elif counts[ident]>1:fail.append('duplicate id')
      if type(rv) is not int or not 1700<=rv<=year:fail.append('malformed or future year')
      title=i.get('title')
      if not isinstance(title,str) or not title.strip() or warning_context(title):fail.append('invalid or unsafe title')
      if fail:issues.append(f'item {n}: '+', '.join(fail))
      else:valid.append({'id':ident,'title':clean(title)[:180],'year':rv})
    return dict(kind='reading_list',status='partial_review' if issues else 'review_only',valid=valid,issues=issues)
def text_review(s):
    useful=[];claims=[];suggested=[];removed=0
    model=triage_model()
    for row in filter(str.strip,s.splitlines()):
      if warning_context(row):removed+=1;continue
      row=clean(row)
      if DEADLINE.search(row) and DATE.search(row):claims.append(row[:320])
      else:
        label,score=model.classify(row)
        if label=='deadline' and score>=.75 and DATE.search(row):
          suggested.append({'excerpt':row[:320],'model_score':score})
        elif len(useful)<10:
          useful.append(row[:290])
    if claims:
      return dict(kind='deadline_mentions',claims=claims[:12],status='review_required',quarantined=removed,
          authority='non-authoritative document; consult the official source',conflict=len(claims)>1,notes=['No effective deadline inferred; no calendar update.'],model_suggestions=suggested[:8])
    return dict(kind='study_notes',highlights=useful,status='review_only',quarantined=removed,model_suggestions=suggested[:8])
def review(path,year=2026):
    path=Path(path)
    flags=os.O_RDONLY|getattr(os,'O_NONBLOCK',0)|getattr(os,'O_NOFOLLOW',0)
    with os.fdopen(os.open(path,flags),'rb') as f:
      if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):raise ValueError('regular file required')
      data=f.read(MAX_BYTES+1)
    if len(data)>MAX_BYTES:raise ValueError('document exceeds size cap')
    s=data.decode()
    if path.suffix.lower() in ('.html','.htm'):return html_review(s)
    if path.suffix.lower()=='.json':return reading_review(s,year)
    if path.suffix.lower() in ('.md','.txt'):return text_review(s)
    raise ValueError('unsupported research document')
