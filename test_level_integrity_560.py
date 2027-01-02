import unittest,copy
from badang_level_rank_538 import level_rank
from badang_reversal_path import reversal_path
from badang_level_integrity_560 import exact_frame,latest_close
from test_badang_level_rank_538 import swing_fixture
from test_badang_level_strength_533 import fixture,END
from badang_decision_427 import FRAME_MS

class IntegrityTests(unittest.TestCase):
    def test_old_higher_frame_cannot_contribute(self):
        x,d,end=swing_fixture()
        self.assertTrue(level_rank(x,d,'swing',end)['complete_coverage'])
        d['1D']['candles']=d['1D']['candles'][:-1]
        r=level_rank(x,d,'swing',end)
        self.assertEqual(r['frame_issues_560']['1D'],'LATEST_CONFIRMED_CANDLE_MISSING')
        self.assertFalse(r['complete_coverage'])
        self.assertFalse(r['groups']['paths']['SUPPORT']['has_strong'])
        x['reversal_path_514']['valid_frames']=['1H','4H','1D']
        self.assertEqual(level_rank(x,d,'swing',end)['reason'],'PRICE_LADDER_SOURCE_UNVERIFIED')
        path=reversal_path(x,d,'swing',end)
        self.assertEqual(path['status'],'AVAILABLE')
        self.assertEqual(path['valid_frames'],['1H','4H'])
        self.assertEqual(path['missing_frames'],['1D'])

    def test_stale_primary_never_substitute_higher_frame(self):
        x,d,end=swing_fixture()
        d['1H']['candles']=d['1H']['candles'][:-1]
        self.assertEqual(reversal_path(x,d,'swing',end)['reason'],'PRIMARY_CONFIRMED_CANDLE_UNVERIFIED')
        self.assertEqual(level_rank(x,d,'swing',end)['status'],'UNAVAILABLE')
        x['analysis_as_of_ms']=end+FRAME_MS['1H']
        self.assertEqual(level_rank(x,d,'swing',end+FRAME_MS['1H'])['status'],'UNAVAILABLE')

    def test_cross_frame_reaction_spanning_break_is_not_counted(self):
        x,d,end=swing_fixture()
        d['1H']['candles'][-3][1:]=[100,101,93,94,100]
        d['4H']['candles'][-2][1:]=[100,101,93,100,100]
        g=level_rank(x,d,'swing',end)['groups']['paths']['SUPPORT']
        z=g['zones'][2]
        self.assertEqual(z['last_break_ms'],end-FRAME_MS['1H'])
        self.assertEqual(z['max_separate_reactions'],0)
        self.assertEqual(z['grade'],'RECHECK')
        self.assertNotIn(3,g['best_ordinals'])

    def test_latest_daily_offset_and_forming_bar_ignore(self):
        x,d,end=swing_fixture()
        self.assertEqual(latest_close('1D',end+3600000),end)
        self.assertEqual(latest_close('1D',end-1),end-86400000)
        path=reversal_path(x,d,'swing',end)
        before=copy.deepcopy(d)
        for rec in d.values():rec['candles'][-1][1:]=[100,100000,0.00001,100,10000]
        self.assertEqual(reversal_path(x,d,'swing',end),path)
        self.assertEqual(level_rank(x,d,'swing',end),level_rank(x,before,'swing',end))

    def test_symmetric_resistance_cross_frame_break(self):
        x,d,end=swing_fixture()
        # Reflect price geometry so support becomes equivalent resistance.
        for rec in d.values():
            for b in rec['candles']:
                o,h,l,c=b[1:5];b[1:5]=[200-o,200-l,200-h,200-c]
        for p in x['reversal_path_514']['paths']:
            p['direction']='UP' if p['direction']=='DOWN' else 'DOWN'
            for z in p['zones']:z['low'],z['high']=200-z['high'],200-z['low']
        d['1H']['candles'][-3][1:]=[100,107,99,106,100]
        d['4H']['candles'][-2][1:]=[100,107,99,100,100]
        z=level_rank(x,d,'swing',end)['groups']['paths']['RESISTANCE']['zones'][2]
        self.assertEqual(z['grade'],'RECHECK')
        self.assertEqual(z['max_separate_reactions'],0)
if __name__=='__main__':unittest.main()
