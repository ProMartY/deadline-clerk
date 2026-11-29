"""Optional local Playwright+Chromium E2E and demo recording tooling; no network access."""
import argparse, json, os, subprocess, sys, tempfile, urllib.error, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
ROOT=Path(__file__).resolve().parents[1]
def post(url,origin,token,body):
  q=urllib.request.Request(url+'/api/action',data=json.dumps(body).encode(),headers={'Origin':origin,'X-Clerk-Token':token,'Content-Type':'application/json'})
  try:
    with urllib.request.urlopen(q) as r:return r.status
  except urllib.error.HTTPError as ex:return ex.code
def run(record):
 with tempfile.TemporaryDirectory() as tmp:
  proc=subprocess.Popen([sys.executable,str(ROOT/'src/dashboard.py'),'--port','0','--runtime',tmp],stdout=subprocess.PIPE,text=True)
  try:
   url=proc.stdout.readline().rstrip().split(' ')[-1]
   with urllib.request.urlopen(url+'/api/session') as r:token=json.load(r)['token']
   assert post(url,'https://external.example',token,{'action':'extension'})==403
   assert post(url,url,'wrong token',{'action':'extension'})==403
   assert post(url,url,token,{'action':'send_email'})==400
   with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox'])
    kwargs={'viewport':{'width':1260,'height':800},'device_scale_factor':1}
    if record:kwargs.update(record_video_dir=record,record_video_size=kwargs['viewport'])
    ctx=browser.new_context(**kwargs);page=ctx.new_page();page.goto(url)
    wait=lambda ms:page.wait_for_timeout(ms) if record else None
    snap=lambda name: page.screenshot(path=str(Path(record)/name)) if record else None
    def status(s):expect(page.get_by_role('status')).to_contain_text(s,timeout=10000)
    def count(n):expect(page.locator('#writes')).to_contain_text(str(n)+' committed')
    def click(label):
      e=page.get_by_role('button',name=label,exact=True);e.hover();wait(450);e.click()
    status('Ready');count(0);expect(page.locator('#cal')).to_contain_text('2026-12-09');wait(6500)
    click('Run deadline change');status('Running');status('Applied');count(1)
    expect(page.locator('#cal')).to_contain_text('2026-12-11');expect(page.locator('#check')).to_contain_text('2026-12-11')
    expect(page.locator('#log')).to_contain_text('simulated transient feed outage')
    expect(page.locator('#log')).to_contain_text('unapproved source endpoint');snap('01-applied.png');wait(6000)
    click('Replay input');status('No change');count(1);wait(3700)
    click('Fresh sandbox');status('Ready');click('Run source conflict');status('Needs review');count(0)
    expect(page.locator('#log')).to_contain_text('official conflict');snap('02-conflict.png');wait(4500)
    click('Run slow input');status('Running');expect(page.locator('#log')).to_contain_text('fixture.read')
    wait(1000);click('Stop now');status('Stopped: pending action cancelled');count(0)
    expect(page.locator('#log')).to_contain_text('pending read cancelled')
    expect(page.locator('#audit')).to_have_text('Verified chain');snap('03-stopped.png');wait(6000)
    ctx.close();browser.close()
   print('PASS: browser can apply, replay, quarantine conflict, cancel pending read; audit and effect counts verified. Cross-origin, invalid token and unknown tool rejected.')
  finally:
   proc.terminate();proc.wait(timeout=6)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--record')
 run(p.parse_args().record)
