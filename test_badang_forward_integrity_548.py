import copy,json,unittest
from pathlib import Path
from research_forward_integrity_548 import audit_direction,audit_support,source,FROZEN_541,SCALP_541
from research_score_prospective_548 import score_bin,validate,PROTOCOL
from research_market_balance_prospective_545 import digest
P=Path(__file__).parent/'research_data'
def load(n):return json.loads((P/n).read_text())
class ForwardAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f=load('market_balance_prospective_545.json')
        cls.o=load('market_balance_prospective_545_follow_final.json')
    def test_paired_and_time_clusters(self):
        d=audit_direction(self.f,self.o)['modes']
        self.assertEqual(d['scalp']['time_windows'],1)
        self.assertEqual(d['swing']['time_windows'],1)
        self.assertEqual(d['scalp']['comparisons']['EMA_20_50']['n'],9)
        self.assertEqual(d['ALL']['comparisons']['EMA_20_50']['indicator_only'],4)
        self.assertEqual(d['ALL']['comparisons']['EMA_20_50']['baseline_match'],7)
    def test_reject_outcome_tamper(self):
        o=copy.deepcopy(self.o);o['results'][0]['movement']='UP'
        with self.assertRaises(ValueError):audit_direction(self.f,o)
    def test_reject_candle_gap(self):
        o=copy.deepcopy(self.o);o['results'][0]['bars'].pop()
        with self.assertRaises(ValueError):audit_direction(self.f,o)
    def test_reject_missing_or_duplicate(self):
        for mutate in (lambda r:r.pop(),lambda r:r.append(r[0])):
            o=copy.deepcopy(self.o);mutate(o['results'])
            with self.assertRaises(ValueError):audit_direction(self.f,o)
    def test_support_coverage_and_legacy_timing(self):
        d=audit_support(source(P/'rebound_ema_prospective_541.json',FROZEN_541),source(P/'rebound_ema_prospective_541_follow_scalp.json',SCALP_541),load('rebound_ema_prospective_541_follow_swing.json'),load('support_541_exact_bars_548.json'))
        self.assertEqual(d['pending_at_freeze'],12)
        self.assertEqual(d['outcomes']['swing'],{'BREAK':2,'BELOW':2,'HELD':1})
        self.assertTrue(d['first_candle_open_precedes_capture'])
        self.assertEqual(d['exact_bar_recheck_count'],12)
        self.assertEqual(d['exact_bar_recheck_missing'],[])
    def test_support_exact_rejects_changed_bar(self):
        exact=load('support_541_exact_bars_548.json');exact['results'][0]['bars'].pop()
        with self.assertRaises(ValueError):audit_support(source(P/'rebound_ema_prospective_541.json',FROZEN_541),source(P/'rebound_ema_prospective_541_follow_scalp.json',SCALP_541),load('rebound_ema_prospective_541_follow_swing.json'),exact)
    def test_bins_and_frozen_score(self):
        self.assertEqual([score_bin(s) for s in (None,0,59,60,79,80,89,90,100)],
                         ['UNAVAILABLE','0-59','0-59','60-79','60-79','80-89','80-89','90-100','90-100'])
        for s in (True,-1,101,90.0):
            with self.assertRaises(ValueError):score_bin(s)
        path=P/'score_prospective_548.json'
        d=validate(json.loads(path.read_text()));self.assertEqual(len(d['records'])+len(d['failures']),20)
        self.assertEqual(d['freeze_sha256'],'7bf817701694e35fdf4c595840640a71440b2d966a600a7a8e162bc4956a71fa')
        x=copy.deepcopy(d);x['protocol']['score_bins']=['ALL']
        with self.assertRaises(ValueError):validate(x)
    def test_score_cohort_invalid_coverage(self):
        d={'protocol':PROTOCOL,'protocol_sha256':digest(PROTOCOL),'started_ms':0,'finished_ms':0,'records':[],'failures':{}}
        d['freeze_sha256']=digest(d)
        with self.assertRaises(ValueError):validate(d)
if __name__=='__main__':unittest.main()
