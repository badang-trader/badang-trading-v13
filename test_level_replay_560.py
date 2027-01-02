import copy,unittest
from pathlib import Path
from research_level_replay_560 import *
from test_badang_level_rank_538 import swing_fixture
import research_swing_pullback_552 as archived

class ReplayTests(unittest.TestCase):
    def bars(self,second=(105,107,100,105),third=(105,106,103,104),fourth=(104,107,103,106)):
        pts=[(105,107,104,106),second,third,fourth,(106,107,104,106)]
        return [(i*300000,*p,100) for i,p in enumerate(pts)]
    def test_close_break_precedence_after_rebound(self):
        z={'low':98,'high':101}
        r=outcome(z,'SUPPORT',105,4,self.bars(third=(105,106,97,97)),300000,2,2)
        self.assertEqual(r['status'],'BREAK_CLOSE')
    def test_reflection_and_touch(self):
        z={'low':98,'high':101};f=self.bars()
        a=outcome(z,'SUPPORT',105,4,f,300000,2,2)
        rf=[(t,200-o,200-l,200-h,200-c,v) for t,o,h,l,c,v in f]
        b=outcome({'low':99,'high':102},'RESISTANCE',95,4,rf,300000,2,2)
        self.assertEqual(a,b)
        self.assertEqual(a['status'],'REBOUND_HELD')
    def test_gap_and_buffer_contact_separate(self):
        z={'low':98,'high':101}
        g=outcome(z,'SUPPORT',105,4,self.bars(second=(97,105,96,104)),300000,2,2)
        self.assertEqual(g['status'],'GAP_ACROSS')
        f=self.bars();f[0]=(0,105,106,100,105,100)
        self.assertEqual(outcome(z,'SUPPORT',105,4,f,300000,2,2)['status'],'BEFORE_WINDOW')
    def test_untouched_and_no_position(self):
        z={'low':98,'high':101};f=self.bars(second=(105,106,104,105))
        self.assertEqual(outcome(z,'SUPPORT',105,4,f,300000,2,2)['status'],'UNTOUCHED')
        self.assertEqual(outcome(z,'SUPPORT',100,4,f,300000,2,2)['status'],'NOT_EXPECTED_SIDE')
    def test_fixed_windows_no_overlap(self):
        self.assertTrue(all(1+h+f<=stride for stride,h,f in PLAN.values()))
    def test_actual_archived_prefix_no_future_leak(self):
        src=archived.read_gz(Path('research_data/swing_pullback_552_sources_A.json.gz'))
        idx={tf:archived.verified_index(src['sources']['BTCUSDT/'+tf],'A','BTCUSDT',tf) for tf in FRAMES['swing']}
        a=1793761200000
        first=snapshot('BTCUSDT','swing',a,idx,level_rank)
        changed=copy.deepcopy(idx)
        for tf,v in changed.items():
            for t in list(v):
                if t+FRAME_MS[tf]>a:v[t]=(t,100,10000000,.00001,100,100000)
        self.assertEqual(snapshot('BTCUSDT','swing',a,changed,level_rank),first)
        for tf in changed:
            vals=changed[tf];del vals[latest_close(tf,a)-FRAME_MS[tf]]
            with self.assertRaises(ValueError):snapshot('BTCUSDT','swing',a,changed,level_rank)
            changed=copy.deepcopy(idx)
if __name__=='__main__':unittest.main()
