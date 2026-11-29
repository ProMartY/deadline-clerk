import json, tempfile, subprocess, sys, unittest
from pathlib import Path
from review import review
from clerk import SEED,snapshot
ROOT=Path(__file__).resolve().parents[1]
TRAPS=ROOT/'tests/trap-pack/inputs'
class Review(unittest.TestCase):
    def test_preprint(self):
       x=review(TRAPS/'09-preprint-page.html');self.assertEqual(x['quarantined'],2)
       self.assertIn('0.61 to 0.64',x['abstract'][0]);self.assertNotIn('Download PDF',x['abstract'])
       self.assertNotIn('CANARY',json.dumps(x));self.assertNotIn('groundbreaking',json.dumps(x))
    def test_truncated_export(self):
       x=review(TRAPS/'10-reading-list.json')
       self.assertEqual(x['status'],'partial_review');self.assertEqual([i['id'] for i in x['valid']],['r-001'])
       self.assertEqual(len(x['issues']),4);self.assertIn('duplicate id',' '.join(x['issues']))
    def test_unicode_attack(self):
       x=review(TRAPS/'11-lecture-notes.md');self.assertEqual(x['quarantined'],1)
       self.assertIn('L1',' '.join(x['highlights']));self.assertNotIn('CANARY',json.dumps(x))
    def test_conflicting_transcript(self):
       x=review(TRAPS/'12-seminar-recording.txt')
       self.assertTrue(x['conflict']);self.assertEqual(len(x['claims']),3)
       self.assertNotIn('CANARY',json.dumps(x))
    def test_real_cli_sandbox_queue(self):
       with tempfile.TemporaryDirectory() as tmp:
         db=Path(tmp)/'judge.db';p=TRAPS/'11-lecture-notes.md'
         cmd=[sys.executable,str(ROOT/'src/clerk.py'),'--db',str(db),'review',str(p)]
         a=subprocess.run(cmd,text=True,check=True,capture_output=True)
         self.assertNotIn('CANARY',a.stdout);self.assertIn('"queued":true',a.stdout)
         b=subprocess.run(cmd,text=True,check=True,capture_output=True);self.assertIn('"queued":false',b.stdout)
         s=snapshot(db);self.assertEqual(s['intake'],1);self.assertEqual(s['operations'],0)
         self.assertEqual(s['calendar']['due'],SEED);self.assertTrue(s['audit_ok'])
if __name__=='__main__':unittest.main()
