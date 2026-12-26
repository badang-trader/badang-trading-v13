import unittest
from badang_market_context_517 import candle_index, interval_context, recent_context
from badang_oi_direct_516 import wave_interval_changes_direct

H=3600000
BASE=1800000000000//H*H

def candles(step=H,count=100):
    out=[]
    for i in range(count+1):
        close=100+i
        volume=10 if i<61 else 20
        out.append([str(BASE+i*step),str(close),str(close+1),str(close-1),str(close),str(volume)])
    return out

def evidence(start,end,change=2):
    return {'start_ms':start,'end_ms':end,'oi_change_pct':change,
            'timestamp_kind':'COMPLETED_BUCKET_END','value_kind':'LAST_OBSERVATION_WITHIN_BUCKET'}

class MarketContextTests(unittest.TestCase):
    def setUp(self):
        self.cutoff=BASE+100*H
        self.idx=candle_index({'1H':{'exchange':'bitget','candles':candles()}},self.cutoff)
        self.start,self.end=BASE+61*H,BASE+65*H

    def test_exact_closed_interval_and_baseline(self):
        c=interval_context(self.idx,self.start,self.end,self.cutoff,oi_evidence=evidence(self.start,self.end))
        self.assertEqual(c['status'],'ALIGNED_CONTEXT_AVAILABLE')
        self.assertEqual(c['start_close'],160)
        self.assertEqual(c['end_close'],164)
        self.assertEqual(c['price_change_pct'],2.5)
        self.assertEqual(c['bar_count'],4)
        self.assertEqual(c['volume_ratio'],2)
        self.assertEqual(c['oi_change_pct'],2)
        self.assertFalse(c['used_in_score'])

    def test_no_marker_and_cross_venue(self):
        self.assertNotIn(self.cutoff+H,self.idx['1H'])
        self.assertEqual(candle_index({'1H':{'exchange':'okx','candles':candles()}},self.cutoff),{})

    def test_mismatched_or_unverified_oi(self):
        for ev in [evidence(self.start+1,self.end),{'start_ms':self.start,'end_ms':self.end,'oi_change_pct':2}]:
            c=interval_context(self.idx,self.start,self.end,self.cutoff,oi_evidence=ev)
            self.assertEqual(c['status'],'PRICE_VOLUME_AVAILABLE')
            self.assertIsNone(c['oi_change_pct'])

    def test_no_nearest_interpolation(self):
        c=interval_context(self.idx,self.start+1,self.end,self.cutoff,oi_evidence=evidence(self.start+1,self.end))
        self.assertEqual(c['status'],'PRICE_INTERVAL_UNAVAILABLE')
        self.assertIsNone(c['price_change_pct'])
        self.assertEqual(c['oi_change_pct'],2)

    def test_future_and_missing_interior(self):
        self.assertEqual(interval_context(self.idx,self.start,self.cutoff+H,self.cutoff)['status'],'INVALID_OR_FUTURE_INTERVAL')
        del self.idx['1H'][self.start+H]
        self.assertEqual(interval_context(self.idx,self.start,self.end,self.cutoff)['status'],'PRICE_INTERVAL_UNAVAILABLE')

    def test_baseline_absent_not_zero(self):
        start=BASE+5*H
        c=interval_context(self.idx,start,start+H,self.cutoff)
        self.assertEqual(c['status'],'PRICE_VOLUME_AVAILABLE')
        self.assertIsNone(c['volume_ratio'])

    def test_zero_oi_not_missing(self):
        c=interval_context(self.idx,self.start,self.end,self.cutoff,oi_evidence=evidence(self.start,self.end,0))
        self.assertEqual(c['oi_direction'],'FLAT')
        self.assertEqual(c['oi_change_pct'],0)

    def test_daily_oi_can_use_hourly_exact_bounds(self):
        end=BASE+96*H;start=end-24*H
        r=recent_context(self.idx,{'oi_history':{'24h':evidence(start,end)}},self.cutoff)
        self.assertEqual(r['24h']['price_frame'],'1H')
        self.assertEqual(r['24h']['bar_count'],24)
        self.assertEqual(r['15m']['status'],'OI_INTERVAL_UNAVAILABLE')

    def test_wave_does_not_substitute_other_frame(self):
        c=interval_context(self.idx,self.start,self.end,self.cutoff,preferred_tf='4H',oi_evidence=evidence(self.start,self.end))
        self.assertEqual(c['status'],'PRICE_INTERVAL_UNAVAILABLE')

    def test_separate_missing_reasons(self):
        key=(self.start,self.end)
        self.assertEqual(wave_interval_changes_direct({},[key],self.cutoff)[key]['missing_reason'],'NO_VERIFIED_SERIES')
        self.assertEqual(wave_interval_changes_direct({'1h':{self.end:100,self.end+H:101}},[key],self.cutoff)[key]['missing_reason'],'OUTSIDE_SINGLE_SERIES_RANGE')
        self.assertEqual(wave_interval_changes_direct({'1h':{self.start-1:100,self.end+1:101}},[key],self.cutoff)[key]['missing_reason'],'EXACT_BOUNDARY_OR_OBSERVATION_MISSING')

if __name__=='__main__': unittest.main()
