import time
import unittest
from unittest.mock import patch
from badang_oi_direct_516 import parse_history, normalize_history, recent_change, wave_interval_changes_direct, PERIOD_MS
from bitget_market_data import bitget_derivatives_snapshot

S = 'ETHUSDT'
END = 1798293600000

def row(t, v, symbol=S):
    return {'symbol':symbol, 'timestamp':str(t), 'openInterest':str(v)}

class DirectOiTests(unittest.TestCase):
    def test_recent_and_future(self):
        p=parse_history({'list':[row(END,110), row(END-3600000,100),row(END+3600000,900)]}, S,'1h',END+5000)
        self.assertEqual(recent_change(p,'1h',END+5000)['oi_change_pct'],10.0)
        self.assertNotIn(END+3600000,p)
    def test_stale_missing_and_zero_baseline(self):
        for p, cutoff in [({END:110},END),({END:110,END-3600000:100},END+7200000),({END:110,END-3600000:0},END)]:
            self.assertIsNone(recent_change(p,'1h',cutoff))
    def test_true_zero_and_negative(self):
        self.assertEqual(recent_change({END-3600000:100,END:100},'1h',END)['oi_change_pct'],0)
        self.assertEqual(recent_change({END-3600000:100,END:80},'1h',END)['oi_change_pct'],-20)
    def test_invalid_rows(self):
        for rows in [[row(END,1,'BTCUSDT')],[row(END,'nan')],[row(END,1),row(END,2)],[row(END,True)]]:
            with self.assertRaises(ValueError): parse_history({'list':rows}, S,'1h',END)
    def test_exact_wave_and_score_neutral(self):
        key=(END-3600000,END)
        result=wave_interval_changes_direct({'1h':{key[0]:100,key[1]:120}},[key,(key[0]+1,key[1]),(key[0],key[1]+1)],END)
        self.assertEqual(result[key]['status'],'ENDPOINTS_AVAILABLE')
        self.assertEqual(result[key]['oi_change_pct'],20)
        self.assertFalse(result[key]['used_in_score'])
        self.assertFalse(result[key]['continuous_coverage_verified'])
        self.assertIsNone(result[(key[0]+1,key[1])]['oi_change_pct'])
        self.assertIsNone(result[(key[0],key[1]+1)]['oi_change_pct'])
    def test_never_mix_series(self):
        key=(END-3600000,END)
        self.assertIsNone(wave_interval_changes_direct({'15m':{key[0]:100},'1h':{key[1]:120}},[key],END)[key]['oi_change_pct'])
    def test_live_bucket_semantics_shift_and_cutoff(self):
        raw = {
            '5m': {END-1800000: 1, END-1200000: 4, END-900000: 2, END-300000: 5, END: 1000},
            '15m': {END-1800000: 4, END-900000: 5, END: 1000},
        }
        series, checks=normalize_history(raw, END)
        self.assertTrue(checks['15m']['verified'])
        self.assertEqual(series['15m'][END],5)
        self.assertNotIn(END+900000,series['15m'])
        self.assertNotIn(END+300000,series['5m'])
        raw['15m'][END-900000]=99
        series, checks=normalize_history(raw, END)
        self.assertFalse(checks['15m']['verified'])
        self.assertNotIn('15m',series)
    def test_snapshot_documented_shape_and_partial_failure(self):
        now=int(time.time()*1000)
        def get(path,params):
            if path.endswith('open-interest'):
                return {'openInterestList':[{'symbol':S,'size':'250.5'}],'ts':str(now)}
            if path.endswith('current-fund-rate'):
                return [{'symbol':S,'fundingRate':'0.0001'}]
            period=params['period']
            if period=='4h': raise RuntimeError('network')
            step=PERIOD_MS[period]
            end=now//step*step
            # Each period's aggregate is the last 5m bucket in that period.
            return {'list':[row(t,100+(t+step-300000)//300000%1000)
                            for t in (end-i*step for i in range(300))]}
        with patch('bitget_market_data._get',side_effect=get):
            r=bitget_derivatives_snapshot(S,[],as_of_ms=now,include_5m=True)
        self.assertEqual(r['oi_quantity_base'],250.5)
        self.assertEqual(r['oi_observed_at_ms'],now)
        self.assertIsNotNone(r['oi_change_1h_pct'])
        self.assertIsNone(r['oi_change_4h_pct'])
        self.assertEqual(r['oi_change_status'],'PARTIAL_DIRECT_HISTORY')
        self.assertIn('5m',r['_oi_history_points'])
        self.assertFalse(r['eligible_for_alert'])
    def test_wrong_current_symbol(self):
        with patch('bitget_market_data._get',return_value={'openInterestList':[{'symbol':'BTCUSDT','size':'250.5'}],'ts':str(int(time.time()*1000))}):
            r=bitget_derivatives_snapshot(S,[])
        self.assertIsNone(r['oi_contracts'])

if __name__=='__main__': unittest.main()
