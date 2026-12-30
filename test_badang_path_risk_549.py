import copy,json,unittest
from collections import defaultdict,Counter
from pathlib import Path
from research_path_risk_549 import path_metrics,stats,make_protocol,check_protocol,score_study,demo
from research_score_prospective_548 import score_bin
from research_market_balance_prospective_545 import evaluate
from badang_decision_427 import FRAME_MS
P=Path(__file__).parent/'research_data'
def load(n):return json.loads((P/n).read_text())
class RiskAudit(unittest.TestCase):
    def test_long_short_and_cost(self):
        bars=[[0,100,100.6,99.4,100.1,1],[1,100.1,101,99.8,100.2,1],
              [2,100.2,100.7,100,100.3,1],[3,100.3,100.4,100,100.22,1]]
        l=path_metrics(bars,'LONG');s=path_metrics(bars,'SHORT')
        self.assertEqual(l['gross_signed_pct'],.22)
        self.assertEqual(l['adverse_excursion_pct'],.6)
        self.assertEqual(l['favorable_excursion_pct'],1)
        self.assertEqual(s['adverse_excursion_pct'],1)
        self.assertEqual(s['favorable_excursion_pct'],.6)
        self.assertEqual(s['gross_signed_pct'],-.22)
        self.assertTrue(l['gross_direction_match']);self.assertFalse(l['cost_adjusted_positive']['0.22'])
        self.assertTrue(l['adverse_touched']['0.5'])
        self.assertEqual(stats([l,s])['correct_but_adverse_touched']['0.5'],1)
    def test_flat_and_bad_inputs(self):
        bars=[[i,1,1,1,1,1] for i in range(4)]
        v=path_metrics(bars,'DOWN')
        self.assertTrue(v['gross_flat'])
        self.assertFalse(v['gross_direction_match'])
        self.assertFalse(v['cost_adjusted_positive']['0.22'])
        self.assertEqual(v['adverse_excursion_pct'],0)
        with self.assertRaises(ValueError):path_metrics(bars,'UNKNOWN')
        with self.assertRaises(ValueError):path_metrics(bars[:2],'LONG')
    def test_registered_and_locked(self):
        f=load('score_prospective_548.json');p=load('score_risk_protocol_549.json')
        check_protocol(p,f)
        self.assertEqual(p['protocol_sha256'],'a00252213f7e308c150ee40f240421b5c7e9d83d03132a36e72b48183bb285bd')
        self.assertTrue(p['window_already_started'])
        self.assertLess(p['registered_ms'],p['earliest_due_ms'])
        with self.assertRaises(ValueError):make_protocol(f,p['earliest_due_ms'])
        bad=copy.deepcopy(p);bad['protocol']['roundtrip_cost_pct']=[0]
        with self.assertRaises(ValueError):check_protocol(bad,f)
    def test_completed_demo(self):
        d=demo(load('market_balance_prospective_545.json'),load('market_balance_prospective_545_follow_final.json'))
        self.assertEqual(d,load('direction_path_review_549.json'))
        g=d['analysis']['groups']['scalp/EMA_20_50']
        self.assertEqual((g['n'],g['direction_match'],g['correct_but_adverse_touched']['0.5']),(9,9,4))
        self.assertEqual(g['positive_after_assumed_cost']['0.44'],6)
        self.assertEqual(d['analysis']['groups']['swing/EMA_20_50']['positive_after_assumed_cost']['0.22'],1)
    def synthetic_follow(self):
        # In-memory synthetic candles only. Never query the pending actual results.
        f=load('score_prospective_548.json');p=load('score_risk_protocol_549.json')
        cut=p['earliest_due_ms'];ready=[r for r in f['records'] if r['due_ms']<=cut]
        results=[];groups=defaultdict(Counter)
        for r in ready:
            step=FRAME_MS[r['frame']];bars=[[t,100,101,99,100.3,1] for t in range(r['future_start_open_ms'],r['due_ms'],step)]
            o=evaluate(r,bars,cut+100,'a'*64);results.append(o)
            for name,s in r['scores'].items():
                g=groups['/'.join((r['mode'],name,score_bin(s)))];g['observed']+=1
                g['abstain' if s is None or r['technical_side'] not in ('LONG','SHORT') else 'match' if r['technical_side']=='LONG' else 'opposed']+=1
        return f,p,{'freeze_sha256':f['freeze_sha256'],'cutoff_ms':cut,'ready':len(ready),'pending':len(f['records'])-len(ready),
                    'results':results,'failures':{},'score_bin_direction_agreement':{k:dict(v) for k,v in groups.items()},'not_trade_return':True}
    def test_synthetic_partial_and_reject_duplicate(self):
        f,p,o=self.synthetic_follow();a=score_study(f,o,p)
        self.assertEqual((a['completed'],a['pending']),(10,10))
        self.assertTrue(a['not_trade_return'])
        self.assertEqual(a['groups']['scalp/technical_score/90-100']['n'],2)
        bad=copy.deepcopy(o);bad['results'].append(bad['results'][0])
        with self.assertRaises(ValueError):score_study(f,bad,p)
    def test_synthetic_reject_missing_and_changed_candle(self):
        f,p,o=self.synthetic_follow()
        for mutate in (lambda v:v['results'].pop(),lambda v:v['results'][0]['bars'].pop()):
            bad=copy.deepcopy(o);mutate(bad)
            with self.assertRaises(ValueError):score_study(f,bad,p)
if __name__=='__main__':unittest.main()
