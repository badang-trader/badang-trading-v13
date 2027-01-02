import copy
import unittest
from badang_breakout_followup_520 import breakout_horizons
from research_breakout_replay_520 import validate_archive,replay,summarize
from test_badang_level_reaction_519 import bar,prior,levels,BASE,STEP
from badang_level_reaction_519 import level_reactions
from badang_market_context_517 import candle_index

class FollowupTests(unittest.TestCase):
    def test_exact_horizons_and_recovery(self):
        level=levels()['RESISTANCE'];event=bar(80,100,108,99,106)
        later=[bar(81,106,109,105,108),bar(82,108,110,103,104),
               bar(83,104,109,104,108),bar(84,108,111,107,110),
               bar(85,110,112,109,111),bar(86,111,113,110,112)]
        h=breakout_horizons(level,event,later,STEP,'RESISTANCE_BREAK_CLOSE')['horizons']
        self.assertTrue(h['1']['all_closes_beyond_breakout'])
        self.assertEqual(h['3']['first_opposite_close_bar'],2)
        self.assertEqual(h['3']['close_position'],'BEYOND_BREAKOUT_BOUNDARY')
        self.assertFalse(h['6']['all_closes_beyond_breakout'])
        self.assertEqual(h['6']['due_close_ms'],BASE+87*STEP)
        self.assertAlmostEqual(h['6']['max_favorable_pct'],(113/106-1)*100,places=4)
        self.assertAlmostEqual(h['6']['max_adverse_pct'],(1-103/106)*100,places=4)
    def test_short_direction(self):
        level=levels()['SUPPORT']; event=bar(80,100,101,92,94)
        later=[bar(81,94,97,90,91)]
        h=breakout_horizons(level,event,later,STEP,'SUPPORT_BREAK_CLOSE')['horizons']
        self.assertEqual(h['1']['close_position'],'BEYOND_BREAKOUT_BOUNDARY')
        self.assertGreater(h['1']['directional_close_pct'],0)
        self.assertAlmostEqual(h['1']['max_favorable_pct'],(1-90/94)*100,places=4)
        self.assertAlmostEqual(h['1']['max_adverse_pct'],(97/94-1)*100,places=4)
        self.assertIsNone(h['3']['directional_close_pct'])
    def test_pending_gaps_and_ambiguity(self):
        l=levels()['RESISTANCE'];event=bar(80,100,108,99,106)
        h=breakout_horizons(l,event,[bar(82)],STEP,'RESISTANCE_BREAK_CLOSE')['horizons']
        self.assertEqual(h['1']['available_bars'],0)
        self.assertEqual(h['6']['status'],'PENDING_OR_MISSING_CLOSED_BARS')
        self.assertEqual(breakout_horizons(l,event,[],STEP,'RESISTANCE_BREAK_CLOSE',True)['status'],'AMBIGUOUS_DUAL_CONTACT')
        self.assertEqual(breakout_horizons(l,event,[],STEP,'RESISTANCE_REACTION_CLOSE')['status'],'NOT_BREAKOUT')
        self.assertEqual(breakout_horizons(l,bar(80),[],STEP,'RESISTANCE_BREAK_CLOSE')['status'],'INCONSISTENT_EVENT')
    def test_later_touch_does_not_erase_breakout(self):
        rows=prior()+[bar(80,100,108,99,106),bar(81,106,107,99,100),
                      bar(82,100,105,99,101),bar(83)]
        f={'1H':{'exchange':'bitget','candles':rows}}
        now=rows[-1][0]
        r=level_reactions(f,candle_index(f,now),{},'swing',now)
        self.assertEqual(r['latest_breakouts']['RESISTANCE']['close_ms'],BASE+81*STEP)
        self.assertEqual(r['latest_events']['RESISTANCE']['close_ms'],BASE+83*STEP)
        self.assertEqual(r['latest_breakouts']['RESISTANCE']['breakout_horizons_520']['horizons']['1']['close_position'],'OPPOSITE_SIDE')

class ReplayTests(unittest.TestCase):
    def fixture(self):
        rows=prior()+[bar(80,100,108,99,106),bar(81,106,107,99,100),
                      bar(82,100,106,99,106),bar(83,106,107,99,100)]
        rows.extend(bar(i) for i in range(84,100))
        return {'source_exchange':'bitget','symbol':'TESTUSDT','timeframe':'1H',
                'start_ms':BASE+64*STEP,'end_ms':BASE+100*STEP,'raw_candles':rows}
    def test_strict_archive_validation(self):
        record=self.fixture();validate_archive(record)
        for mutation in ('duplicate','wrong_source','bad_cutoff'):
            a=copy.deepcopy(record)
            if mutation=='duplicate':a['raw_candles'][65][0]=a['raw_candles'][64][0]
            if mutation=='wrong_source':a['source_exchange']='okx'
            if mutation=='bad_cutoff':a['end_ms']+=STEP
            with self.assertRaises(ValueError):validate_archive(a)
    def test_no_overlap_pending_and_no_future(self):
        r=self.fixture();start=BASE+64*STEP;cut=BASE+83*STEP
        left=replay(r,start,cut)
        self.assertEqual(left['selected'],1)
        self.assertGreaterEqual(left['overlap_skipped'],1)
        e=left['events'][0]
        self.assertEqual(e['event_open_ms'],BASE+80*STEP)
        self.assertEqual(e['level']['frozen_at_ms'],e['event_open_ms'])
        self.assertEqual(e['outcome']['horizons']['1']['close_position'],'OPPOSITE_SIDE')
        self.assertEqual(e['outcome']['horizons']['3']['status'],'PENDING_OR_MISSING_CLOSED_BARS')
        s=summarize(left['events'])
        self.assertEqual(s['6']['pending'],1);self.assertEqual(s['6']['complete'],0)
        # Future raw rows cannot change partition results.
        future=copy.deepcopy(r);future['raw_candles'][83]=bar(83,100,200,1,100)
        self.assertEqual(replay(future,start,cut),left)
    def test_non_overlapping_partition_events(self):
        r=self.fixture()
        for lo,hi in [(BASE+64*STEP,BASE+83*STEP),(BASE+83*STEP,BASE+100*STEP)]:
            a=replay(r,lo,hi)
            times=[x['event_open_ms'] for x in a['events']]
            self.assertTrue(all(lo<=t<hi for t in times))
            self.assertTrue(all(b-a>6*STEP for a,b in zip(times,times[1:])))
            for e in a['events']:
                for h in e['outcome']['horizons'].values():
                    if h['status']=='AVAILABLE':self.assertLessEqual(h['due_close_ms'],hi)

if __name__=='__main__':unittest.main()
