import unittest
from badang_level_reaction_519 import (frozen_levels,classify,follow_up,level_reactions,
                                       LOOKBACK)
from badang_market_context_517 import candle_index
from badang_decision_427 import FRAME_MS

STEP=FRAME_MS['1H']
BASE=1800000000000//STEP*STEP

def bar(i,o=100,h=101,l=99,c=100,v=100):
    return [BASE+i*STEP,o,h,l,c,v]

def prior(n=80):
    rows=[bar(i) for i in range(n)]
    rows[n-12]=bar(n-12,100,101,95,100)
    rows[n-8]=bar(n-8,100,105,99,100)
    return rows

def levels():
    return frozen_levels(prior(),STEP)

class LevelReactionTest(unittest.TestCase):
    def test_frozen_prior_pivots(self):
        lev=levels()
        self.assertEqual(lev['SUPPORT']['pivot_price'],95)
        self.assertEqual(lev['RESISTANCE']['pivot_price'],105)
        self.assertLessEqual(lev['SUPPORT']['known_at_ms'],lev['SUPPORT']['frozen_at_ms'])
        self.assertAlmostEqual(lev['SUPPORT']['upper']-95,lev['SUPPORT']['prior_mean_tr14']*.15)
        # A new low in the last bar is not confirmed until 3 later bars close.
        p=prior()
        p[-1]=bar(79,100,101,90,100)
        self.assertEqual(frozen_levels(p,STEP)['SUPPORT']['pivot_price'],95)
    def test_contact_reaction_break_inside_gap(self):
        s,r=levels()['SUPPORT'],levels()['RESISTANCE']
        self.assertEqual(classify(s,bar(80,100,101,95,99)),'SUPPORT_REACTION_CLOSE')
        self.assertEqual(classify(s,bar(80,100,101,93,94)),'SUPPORT_BREAK_CLOSE')
        self.assertEqual(classify(s,bar(80,100,101,94,95)),'INSIDE_CLOSE')
        self.assertEqual(classify(s,bar(80,94,94.1,93,94)),'GAP_ACROSS_WITHOUT_TOUCH')
        self.assertEqual(classify(r,bar(80,100,105,99,101)),'RESISTANCE_REACTION_CLOSE')
        self.assertEqual(classify(r,bar(80,100,107,99,106)),'RESISTANCE_BREAK_CLOSE')
        self.assertEqual(classify(r,bar(80)),'NO_CONTACT')
    def test_followup_distinct_bar(self):
        s=levels()['SUPPORT']
        e=bar(80,100,101,93,94)
        self.assertEqual(follow_up(s,e,[],STEP)['status'],'NO_LATER_CLOSED_BAR')
        f=follow_up(s,e,[bar(81,93,94,92,93),bar(82,94,96,94,94),bar(83,96,98,96,97)],STEP)
        self.assertEqual(f['first_later_touch']['close_ms'],BASE+83*STEP)
        self.assertEqual(f['first_later_touch']['close_position'],'BELOW')
        self.assertEqual(f['latest_close_position'],'ABOVE')
    def run_scan(self,rows,series=None,exchange='bitget',asof=None):
        f={'1H':{'candles':rows,'exchange':exchange}}
        a=rows[-1][0] if asof is None else asof
        return level_reactions(f,candle_index(f,a),series or {},'swing',a)
    def test_exact_oi_and_dual_contact_no_future(self):
        rows=prior()+[bar(80,100,106,94,100,200),bar(81,100,200,1,99,10000)]
        oi={'1h':{BASE+80*STEP:100,BASE+81*STEP:103,BASE+82*STEP:999}}
        r=self.run_scan(rows,oi)
        self.assertEqual(r['status'],'AVAILABLE')
        self.assertTrue(r['latest_dual_contact'])
        e=r['latest_events']['SUPPORT']
        self.assertTrue(e['both_zones_touched'])
        self.assertEqual(e['follow_up']['closed_bars'],0)
        self.assertEqual(e['market_context']['oi_change_pct'],3)
        self.assertEqual(e['market_context']['volume_ratio'],2)
        self.assertFalse(r['used_in_score'])
        self.assertEqual(e['level'],levels()['SUPPORT'])
        # Changing the event and the disposable final bar cannot change frozen levels.
        changed=prior()+[bar(80,100,101,95,99),bar(81,100,1000,1,100)]
        self.assertEqual(self.run_scan(changed)['latest_levels'],r['latest_levels'])
    def test_missing_exact_oi_and_source_gate(self):
        rows=prior()+[bar(80,100,101,95,99),bar(81)]
        r=self.run_scan(rows,{'15m':{BASE+80*STEP:100,BASE+81*STEP:105},
                              '1h':{BASE+80*STEP:100,BASE+82*STEP:110}})
        c=r['latest_events']['SUPPORT']['market_context']
        self.assertIsNone(c['oi_change_pct'])
        self.assertEqual(c['oi_missing_reason'],'EXACT_EVENT_OI_ENDPOINT_MISSING')
        self.assertEqual(self.run_scan(rows,exchange='okx')['status'],'UNAVAILABLE')
        self.assertEqual(self.run_scan(rows,asof=BASE+80*STEP)['status'],'UNAVAILABLE')
        self.assertEqual(self.run_scan(rows,asof=BASE+83*STEP)['reason'],'CONFIRMED_FRAME_STALE')
    def test_recent_event_frozen_when_later_bars_arrive(self):
        rows=prior()+[bar(80,100,101,95,99),bar(81,99,101,98,100),bar(82)]
        event=self.run_scan(rows)['latest_events']['SUPPORT']
        self.assertEqual(event['level'],levels()['SUPPORT'])
        self.assertEqual(event['close_ms'],BASE+81*STEP)
        self.assertEqual(event['follow_up']['closed_bars'],1)
        self.assertIsNone(event['follow_up']['first_later_touch'])
    def test_scalp_uses_15m_same_interval(self):
        step=FRAME_MS['15m']
        rows=prior()+[bar(80,100,101,95,99),bar(81)]
        for i,b in enumerate(rows): b[0]=BASE+i*step
        f={'15m':{'candles':rows,'exchange':'bitget'}}
        asof=rows[-1][0]
        oi={'15m':{asof-step:200,asof:198},'1h':{asof-step:100,asof:500}}
        r=level_reactions(f,candle_index(f,asof),oi,'scalp',asof)
        e=r['latest_events']['SUPPORT']
        self.assertEqual(r['timeframe'],'15m')
        self.assertEqual(e['market_context']['oi_change_pct'],-1)
        self.assertEqual(e['market_context']['end_ms']-e['market_context']['start_ms'],step)
    def test_no_level_is_not_no_contact(self):
        p=[bar(i) for i in range(82)]
        result=self.run_scan(p)
        self.assertEqual(result['status'],'PARTIAL')
        self.assertEqual(result['latest_levels'],{})
        self.assertEqual(result['latest_events'],{})

if __name__=='__main__': unittest.main()
