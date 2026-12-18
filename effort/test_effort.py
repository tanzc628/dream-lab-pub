import io,os,tempfile,unittest
from pathlib import Path
from contextlib import redirect_stdout,redirect_stderr
from .__main__ import run,events,changes,source,summarize
from .compare import compare

class Acceptance(unittest.TestCase):
    def setUp(self):
        here=Path.cwd()
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir,here)
        os.chdir(tmp.name)
        Path('check.py').write_text("from pathlib import Path\nraise SystemExit(int(Path('solution.py').read_text()!='ok=1'))\n")
    def test_first_and_retry(self):
        run(['start','operation','fresh'])
        Path('solution.py').write_text('ok=0')
        with redirect_stdout(io.StringIO()):
            self.assertEqual(run(['check']),1)
            run(['mark','debug']);run(['pause','queue']);run(['resume'])
            Path('solution.py').write_text('ok=1')
            self.assertEqual(run(['check']),0)
        a=events(Path('effort.jsonl'))
        b=[dict(x) for x in a];b[0]['condition']='tools'
        pair=compare(a,b)
        self.assertEqual(pair['first']['observed_edit_intervals'],2)
        self.assertEqual(pair['first']['checks_failed'],1)
        self.assertEqual(pair['first_minus_second']['elapsed_s'],0)
        self.assertIsNone(compare(a,b[:4])['first_minus_second'])
        b[0]['criterion']='changed'
        with self.assertRaises(ValueError):compare(a,b)
        with redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):run(['check'])
    def test_criterion(self):
        run(['start','op','new'])
        Path('check.py').write_text('pass')
        with redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):run(['check'])
    def test_change(self):
        p=Path('solution.py');p.write_text('x=1')
        a=source([p]);p.write_text('x = 1 # hi')
        self.assertEqual(changes(a,source([p]))['added'],0)
    def test_clock(self):
        seq=[dict(type='start',ns=0,task='x',condition='y',criterion='z'),
             dict(type='pause',ns=1_000_000_000),dict(type='resume',ns=4_000_000_000),
             dict(type='run',ns=6_000_000_000,phase='check'),dict(type='end',action='check',code=0,ns=8_000_000_000,duration_ns=2_000_000_000)]
        a=summarize(seq)
        self.assertEqual((a['elapsed_s'],a['external_excluded_s'],a['unclassified_s']),(8,3,3))
if __name__=='__main__':unittest.main()
