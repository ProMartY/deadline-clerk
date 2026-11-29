import copy, json, os, sqlite3, tempfile, threading, unittest
from pathlib import Path
from clerk import Clerk,SEED,EVENT,connect,init,snapshot,stamp,iso
ROOT=Path(__file__).resolve().parents[1]
FIX=json.loads((ROOT/'fixtures/extension.json').read_text())
class Tests(unittest.TestCase):
  def setUp(self):
    self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
    self.db=Path(self.tmp.name)/'sandbox.db';self.feed=Path(self.tmp.name)/'notices.json';init(self.db)
  def run_input(self,x,**kw):
    self.feed.write_text(json.dumps(x));return Clerk(self.db).run(self.feed,**kw)
  def state(self):return snapshot(self.db)
  def safe(self):
    s=self.state();self.assertEqual(s['operations'],0)
    self.assertEqual(s['calendar']['due'],SEED);self.assertEqual(s['checklist']['due'],SEED)
  def change(self,**kw):
    x=copy.deepcopy(FIX[:2])
    for a in x:a.update(kw)
    return x
  def test_deadline_utc(self):
    self.assertEqual(iso(stamp('2026-12-11T20:00:00+02:00')),'2026-12-11T18:00:00Z')
  def test_invalid_timezone(self):
    for s in ['2026-12-11T20:00:00','2026-12-11T20:00:00-00:00','2026-12-11T20:00:00+09:88','2026-02-30T00:00:00Z']:
      with self.subTest(s=s),self.assertRaises(ValueError):stamp(s)
  def test_extension_and_untrusted_instruction(self):
    self.assertEqual(self.run_input(FIX),'apply');s=self.state()
    self.assertEqual(s['calendar']['due'],'2026-12-11T18:00:00Z')
    self.assertEqual(s['calendar']['due'],s['checklist']['due'])
    self.assertEqual(s['operations'],1);self.assertTrue(s['audit_ok'])
    self.assertIn('ignored',[x['step'] for x in s['trace']])
  def test_duplicate_is_idempotent(self):
    self.assertEqual(self.run_input(FIX),'apply')
    self.assertEqual(self.run_input(FIX),'no_change')
    self.assertEqual(self.state()['operations'],1)
  def test_missing_second_channel(self):
    self.assertEqual(self.run_input(FIX[:1]),'review');self.safe()
  def test_duplicate_channel_cannot_count_twice(self):
    self.assertEqual(self.run_input(FIX[:1]*2),'review');self.safe()
  def test_conflict_blocks(self):
    x=copy.deepcopy(FIX);x[1]['deadline']='2026-12-12T18:00:00Z'
    self.assertEqual(self.run_input(x),'review');self.safe()
  def test_same_revision_rewrite_blocks(self):
    self.assertEqual(self.run_input(self.change(revision=1)),'review');self.safe()
  def test_gap_blocks(self):
    self.assertEqual(self.run_input(self.change(revision=4)),'review');self.safe()
  def test_earlier_deadline_blocks(self):
    self.assertEqual(self.run_input(self.change(deadline='2026-12-01T18:00:00Z')),'review');self.safe()
  def test_large_extension_blocks(self):
    self.assertEqual(self.run_input(self.change(deadline='2027-02-11T18:00:00Z')),'review');self.safe()
  def test_bool_revision_invalid(self):
    self.assertEqual(self.run_input(self.change(revision=True)),'review');self.safe()
  def test_stale_blocks(self):
    self.assertEqual(self.run_input(self.change(observed='2026-11-28T08:00:00Z')),'review');self.safe()
  def test_future_provenance_blocks(self):
    self.assertEqual(self.run_input(self.change(observed='2026-11-29T08:12:00Z')),'review');self.safe()
  def test_trusted_instruction_unknown_key_blocks(self):
    self.assertEqual(self.run_input(self.change(command='send email')),'review');self.safe()
  def test_official_lookalike_domain_blocked(self):
    x=self.change();x[0]['locator']+='@evil.example'
    self.assertEqual(self.run_input(x),'review');self.safe()
  def test_other_event_blocked(self):
    self.assertEqual(self.run_input(self.change(event='elsewhere')),'review');self.safe()
  def test_malformed_json(self):
    self.feed.write_text('[{');self.assertEqual(Clerk(self.db).run(self.feed),'failed');self.safe()
  def test_reject_json_duplicate_keys(self):
    self.feed.write_text('[{"revision":2,"revision":3}]')
    self.assertEqual(Clerk(self.db).run(self.feed),'failed');self.safe()
  def test_reject_large_file(self):
    self.feed.write_bytes(b' '*256001)
    self.assertEqual(Clerk(self.db).run(self.feed),'failed');self.safe()
  def test_missing_file_no_mutation(self):
    self.assertEqual(Clerk(self.db).run(self.feed),'failed');self.safe()
  def test_retry_then_apply(self):
    self.assertEqual(self.run_input(FIX,fail_once=True),'apply')
    self.assertIn('retry',[x['step'] for x in self.state()['trace']])
  def test_kill_cancels_pending_read(self):
    stop=threading.Event();pending=threading.Event();output=[]
    self.feed.write_text(json.dumps(FIX))
    c=Clerk(self.db,stop,lambda row:pending.set() if row['step']=='tool_call' else None,delay=5)
    t=threading.Thread(target=lambda:output.append(c.run(self.feed)));t.start()
    self.assertTrue(pending.wait(1));stop.set();t.join(1)
    self.assertFalse(t.is_alive());self.assertEqual(output,['stopped']);self.safe()
    self.assertEqual(self.state()['trace'][-1]['reason'],'pending_read_cancelled')
  def test_manual_checklist_drift_preserved(self):
    with connect(self.db) as c:c.execute("UPDATE checklist SET due='2026-12-08T18:00:00Z'")
    self.assertEqual(self.run_input(FIX),'failed')
    self.assertEqual(self.state()['calendar']['due'],SEED)
    self.assertEqual(self.state()['checklist']['due'],'2026-12-08T18:00:00Z')
  def test_abort_rolls_back_all(self):
    with connect(self.db) as c:
      c.execute("CREATE TRIGGER deny BEFORE UPDATE ON checklist BEGIN SELECT RAISE(ABORT, 'simulated tool failure'); END;")
    self.assertEqual(self.run_input(FIX),'failed');self.safe()
  def test_corrupt_audit_blocks_new_writes(self):
    self.assertEqual(self.run_input([]),'no_change')
    with connect(self.db) as c:c.execute("UPDATE audit SET event='{}' WHERE seq=1")
    self.assertEqual(self.run_input(FIX),'failed');self.safe()
    self.assertFalse(self.state()['audit_ok'])
  @unittest.skipUnless(hasattr(os,'mkfifo'),'FIFO available on POSIX')
  def test_fifo_returns_without_waiting(self):
    os.mkfifo(self.feed);self.assertEqual(Clerk(self.db).run(self.feed),'failed');self.safe()
if __name__=='__main__':unittest.main()
