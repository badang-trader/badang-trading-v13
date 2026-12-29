import copy,json,unittest
from pathlib import Path
from unittest.mock import patch
from research_ema_robustness_547 import (PROTOCOL,load_source,unit,totals,analyze,stratified_range,quantile,digest,DAY_MS)
from research_market_balance_paired_546 import PERIODS
class Robustness547Tests(unittest.TestCase):
 def test_actual_source_and_report_reproducible(self):
    report,rows=load_source(Path('research_data/market_balance_paired_546_summary.json'),Path('research_data/market_balance_paired_546_records.json.gz'))
    got=json.loads(Path('research_data/ema_robustness_547_summary.json').read_text())
    self.assertEqual(got['protocol_sha256'],digest(PROTOCOL));self.assertEqual(got['analysis'],analyze(rows))
    a=got['analysis'];p=report['paired']['ALL/EMA_20_50']
    self.assertEqual(a['all']['n'],p['nonflat_cases'])
    self.assertEqual(a['all']['ema_match']-a['all']['baseline_match'],17)
    self.assertEqual(a['positive_days']+a['negative_days']+a['tied_days'],6)
    self.assertEqual(a['leave_one_day_sign_reversal_count'],2)
    self.assertEqual(sum(d['difference'] for d in a['day_blocks']),a['all']['difference'])
    self.assertEqual(sum(d['n'] for d in a['day_blocks']),a['all']['n'])
    self.assertEqual(a['stratified_block_range']['resamples'],729)
    self.assertLess(a['stratified_block_range']['p025_pp'],0)
    self.assertGreater(a['stratified_block_range']['p975_pp'],0)
    self.assertTrue(a['stratified_block_range']['descriptive_only'])
 def test_disagreements_not_double_counted(self):
    r={'ema_match':1,'base_match':0,'ema_direction':'UP','baseline_direction':'DOWN'}
    g=totals([r,dict(r,ema_match=0,base_match=1),dict(r,base_match=1,baseline_direction='UP')])
    self.assertEqual(g['n'],3);self.assertEqual(g['disagree'],2);self.assertEqual(g['difference'],0)
    self.assertEqual(g['ema_only'],1);self.assertEqual(g['baseline_only'],1);self.assertEqual(g['both_match'],1)
 def test_unit_requires_both_directions_nonflat_and_same_day(self):
    t=PERIODS['A'][0];r={'period':'A','mode':'scalp','symbol':'BTCUSDT','as_of_ms':t,
      'future_start_open_ms':t+900000,'future_end_close_ms':t+4500000,'directions':{'EMA_20_50':'UP','PRICE_4_BARS':'DOWN'},'movement':'UP'}
    self.assertEqual(unit(r)['difference'],1)
    self.assertIsNone(unit(dict(r,movement='FLAT')))
    self.assertIsNone(unit(dict(r,directions={'EMA_20_50':'UNKNOWN','PRICE_4_BARS':'DOWN'})))
    with self.assertRaisesRegex(ValueError,'CROSS_DAY'):unit(dict(r,future_end_close_ms=t+DAY_MS+1))
 def test_stratified_block_resamples_keep_whole_days(self):
    d=[{'period':p,'n':10,'difference':1} for p in PERIODS for _ in range(3)]
    v=stratified_range(d)
    self.assertEqual(v['resamples'],729);self.assertEqual(v['p025_pp'],10);self.assertEqual(v['p975_pp'],10)
    self.assertEqual(v['nonpositive_resamples'],0)
    with self.assertRaises(ValueError):stratified_range(d[:-1])
 def test_quantile_boundaries(self):
    self.assertEqual(quantile([0,10],.5),5);self.assertEqual(quantile([0,10],0),0);self.assertEqual(quantile([0,10],1),10)
if __name__=='__main__':unittest.main()
