import json, subprocess, sys, tempfile, time, unittest, urllib.error, urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class Dashboard(unittest.TestCase):
    def setUp(self):
        p=tempfile.TemporaryDirectory(); self.addCleanup(p.cleanup)
        self.server=subprocess.Popen([sys.executable,str(ROOT/'src/dashboard.py'),'--port','0','--runtime',p.name],stdout=subprocess.PIPE,text=True)
        self.addCleanup(self.end_server)
        self.url=self.server.stdout.readline().strip().rsplit(' ',1)[1]
        self.token=self.get('/api/session')['token']
    def end_server(self):
        self.server.terminate();self.server.wait(4);self.server.stdout.close()
    def get(self,path):
        with urllib.request.urlopen(self.url+path,timeout=2) as r:return json.load(r)
    def post(self,action,origin=None,token=None):
        req=urllib.request.Request(self.url+'/api/action',data=json.dumps({'action':action}).encode(),
            headers={'Origin':origin or self.url,'X-Clerk-Token':token or self.token,'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(req,timeout=2) as r:return r.status
        except urllib.error.HTTPError as e:return e.code
    def until(self,outcome):
        t=time.monotonic()+4
        while time.monotonic()<t:
            s=self.get('/api/state')
            if s['status']==outcome:return s
            time.sleep(.02)
        self.fail(f'not reached: {outcome}')
    def test_real_effect_and_replay(self):
        self.assertEqual(self.post('extension'),202)
        s=self.until('apply');self.assertEqual(s['operations'],1)
        self.assertEqual(s['checklist']['due'],s['calendar']['due'])
        self.assertTrue(s['audit_ok'])
        self.assertEqual(self.post('replay'),202)
        self.assertEqual(self.until('no_change')['operations'],1)
    def test_conflict_and_stop(self):
        self.assertEqual(self.post('conflict'),202);self.assertEqual(self.until('review')['operations'],0)
        self.assertEqual(self.post('kill'),202)
        self.until('running')
        t=time.monotonic();self.assertEqual(self.post('stop'),202)
        s=self.until('stopped');self.assertEqual(s['operations'],0)
        self.assertLess(time.monotonic()-t,1)
        self.assertTrue(any(r['reason']=='pending_read_cancelled' for r in s['trace'] if r['step']=='stopped'))
    def test_action_origin_and_capability_limit(self):
        self.assertEqual(self.post('extension',origin='https://external.example'),403)
        self.assertEqual(self.post('extension',token='wrong'),403)
        self.assertEqual(self.post('send_email'),400)
        self.assertEqual(self.get('/api/state')['operations'],0)
        with urllib.request.urlopen(self.url,timeout=2) as r:
            self.assertIn(b'Deadline Clerk',r.read());self.assertIn("default-src 'none'",r.headers['Content-Security-Policy'])
    def test_duplicate_and_reset_while_pending(self):
        self.assertEqual(self.post('kill'),202);self.assertEqual(self.post('extension'),400)
        self.assertEqual(self.post('reset'),400)
        self.assertEqual(self.post('stop'),202);self.until('stopped')
        self.assertEqual(self.post('reset'),202);self.assertEqual(self.until('ready')['trace'],[])
if __name__=='__main__':unittest.main()
