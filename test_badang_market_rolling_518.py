import unittest
from badang_market_rolling_518 import rolling_context,describe_context
H=3600000; M=900000
END=1800000000000//H*H
ASOF=END+5*60000

def rows(step, end=END,count=100):
    return {end-i*step:(200-i, 20 if i<4 else 10) for i in range(count)}
def oi(step,end=END,count=29):
    return {end-i*step:1000-i for i in range(count)}

class RollingContextTests(unittest.TestCase):
    def test_swing_same_close_all_horizons(self):
        r=rolling_context({'1H':rows(H)},{'1h':oi(H)},'swing',ASOF)
        self.assertEqual(r['status'],'AVAILABLE')
        self.assertEqual(r['anchor_ms'],END)
        self.assertEqual(r['complete_window_count'],3)
        self.assertEqual({c['end_ms'] for c in r['windows'].values()},{END})
        self.assertEqual(r['windows']['24h']['start_ms'],END-24*H)
        self.assertEqual(r['windows']['24h']['bar_count'],24)
        self.assertAlmostEqual(r['windows']['24h']['oi_change_pct'],(1000/976-1)*100,places=5)
        self.assertFalse(r['used_in_score'])
        self.assertTrue(all(not c['used_in_score'] for c in r['windows'].values()))

    def test_scalp_same_15m_granularity(self):
        r=rolling_context({'15m':rows(M)},{'15m':oi(M)},'scalp',ASOF)
        self.assertEqual(r['window_order'],['15m','1h','4h'])
        self.assertEqual(r['windows']['4h']['bar_count'],16)
        self.assertEqual(r['windows']['4h']['oi_source_period'],'15m')
        self.assertEqual(r['complete_window_count'],3)

    def test_missing_24h_does_not_substitute_daily_or_earlier_end(self):
        r=rolling_context({'1H':rows(H)},{'1h':oi(H,count=10),'1d':oi(24*H)},'swing',ASOF)
        self.assertEqual(r['status'],'PARTIAL')
        self.assertEqual(r['windows']['24h']['end_ms'],END)
        self.assertIsNone(r['windows']['24h']['oi_change_pct'])
        self.assertEqual(r['windows']['24h']['reason'],'ROLLING_OI_ENDPOINT_MISSING')

    def test_latest_common_not_future(self):
        data=oi(H);data[END+H]=1234
        prices=rows(H);prices[END+H]=(100,100)
        r=rolling_context({'1H':prices},{'1h':data},'swing',ASOF)
        self.assertEqual(r['anchor_ms'],END)

    def test_stale_anchor_rejected(self):
        r=rolling_context({'1H':rows(H)},{'1h':oi(H,end=END-2*H)},'swing',ASOF)
        self.assertEqual(r['status'],'UNAVAILABLE')
        self.assertEqual(r['reason'],'COMMON_ENDPOINT_STALE')
        self.assertIsNone(r['anchor_ms'])

    def test_no_common_exact_timestamp(self):
        r=rolling_context({'1H':rows(H)},{'1h':oi(H,end=END-1)},'swing',ASOF)
        self.assertEqual(r['reason'],'NO_COMMON_VERIFIED_ENDPOINT')

    def test_missing_candle_interior(self):
        prices=rows(H);del prices[END-2*H]
        r=rolling_context({'1H':prices},{'1h':oi(H)},'swing',ASOF)
        self.assertEqual(r['windows']['4h']['reason'],'ROLLING_PRICE_INTERVAL_MISSING')
        self.assertEqual(r['windows']['1h']['status'],'ALIGNED_CONTEXT_AVAILABLE')

    def test_baseline_missing_is_not_zero(self):
        r=rolling_context({'1H':rows(H,count=26)},{'1h':oi(H)},'swing',ASOF)
        c=r['windows']['24h']
        self.assertEqual(c['status'],'ALIGNED_CONTEXT_AVAILABLE')
        self.assertIsNone(c['volume_ratio'])
        self.assertEqual(c['reason'],'VOLUME_BASELINE_UNAVAILABLE')

    def test_flat_and_zero_not_missing(self):
        data=oi(H);data[END-H]=data[END]
        r=rolling_context({'1H':rows(H)},{'1h':data},'swing',ASOF)
        self.assertEqual(r['windows']['1h']['oi_change_pct'],0)
        self.assertIn('변화 없음',r['windows']['1h']['description_ko'])

    def test_description_directions_and_volume(self):
        cases=[(1,1,'함께'),(-1,-1,'함께'),(1,-1,'올랐지만'),(-1,1,'내려갔지만')]
        for p,o,part in cases:
            text=describe_context({'price_change_pct':p,'oi_change_pct':o,'volume_ratio':.6})
            self.assertIn(part,text);self.assertIn('적었습니다',text)
            self.assertNotIn('진입',text)
        self.assertIn('확인하지 못했습니다',describe_context({'price_change_pct':1,'oi_change_pct':None}))

    def test_no_source_fallback(self):
        r=rolling_context({'1H':rows(H)},{'15m':oi(M)},'swing',ASOF)
        self.assertEqual(r['reason'],'OI_OR_CONFIRMED_CANDLE_SERIES_MISSING')

if __name__=='__main__':unittest.main()
