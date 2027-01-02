import gzip,hashlib,json,unittest
from collections import defaultdict
from pathlib import Path
from research_market_balance_paired_546 import (PROTOCOL,PERIODS,STRIDE,HORIZON,MODES,plan,compare,observe_future,digest,snapshot)
from badang_decision_427 import FRAME_MS
class Paired546Tests(unittest.TestCase):
 def test_protocol_nonoverlap_and_unique(self):
    rows=list(plan());self.assertEqual(len(rows),900);self.assertEqual(len(set(rows)),900)
    last={}
    for label,s,m,t,asof in rows:
        step=FRAME_MS[t];start,end=PERIODS[label]
        self.assertGreaterEqual(asof,start);self.assertLessEqual(asof+(HORIZON+1)*step,end)
        k=(label,s,t)
        if k in last:self.assertGreaterEqual(asof,last[k]+STRIDE*step)
        last[k]=asof
    self.assertGreaterEqual(STRIDE,HORIZON+1)
 def test_same_sample_not_different_denominator(self):
    def row(b,r,move,group='MIXED'):
        return {'period':'A','mode':'scalp','directions':{'PRICE_4_BARS':b,'RSI_14':r},'movement':move,'cohort':group}
    rows=[row('UP','DOWN','DOWN'),row('DOWN','DOWN','DOWN'),row('UP','UNKNOWN','UP'),row('FLAT','UP','UP'),row('UP','DOWN','FLAT')]
    s=compare(rows);p=s['paired']['ALL/RSI_14'];d=s['directional']['ALL/RSI_14']
    self.assertEqual(p['same_cases'],3);self.assertEqual(p['nonflat_cases'],2)
    self.assertEqual(p['indicator_match'],2);self.assertEqual(p['baseline_match'],1);self.assertEqual(p['indicator_only'],1);self.assertEqual(p['both_match'],1)
    self.assertEqual(p['flat'],1);self.assertEqual(d['direction_available'],4);self.assertEqual(d['abstain'],1)
    self.assertEqual(s['directional']['ALL/AGREEMENT_ONLY']['abstain'],5)
 def test_future_excludes_cutoff_candle_and_post_horizon(self):
    asof=PERIODS['A'][0];step=FRAME_MS['15m'];idx={}
    for i in range(6):
        t=asof+i*step;idx[t]=[t,100,110,90,102 if i==4 else 100,1]
    idx[asof]=[asof,1,9999,.001,999,1];idx[asof+5*step]=[asof+5*step,1,9999,.001,999,1]
    o=observe_future(idx,'15m',asof,asof+5*step)
    self.assertEqual(o['future_first_open'],100);self.assertEqual(o['future_last_close'],102);self.assertEqual(o['movement'],'UP')
    self.assertIsNone(observe_future(idx,'15m',asof,asof+4*step))
    idx.pop(asof+3*step);self.assertIsNone(observe_future(idx,'15m',asof,asof+5*step))
 def test_actual_artifact_hash_and_totals(self):
    s=json.loads(Path('research_data/market_balance_paired_546_summary.json').read_text())
    packed=gzip.decompress(Path('research_data/market_balance_paired_546_records.json.gz').read_bytes());rows=json.loads(packed)
    self.assertEqual(s['protocol_sha256'],digest(PROTOCOL));self.assertEqual(s['detail_sha256'],hashlib.sha256(packed).hexdigest())
    self.assertEqual(s['counts']['complete'],len(rows));self.assertEqual(s['counts']['planned'],900)
    self.assertEqual(s['counts']['complete']+sum(s['missing'].values()),900)
    self.assertEqual(len({(r['period'],r['symbol'],r['frame'],r['as_of_ms']) for r in rows}),len(rows))
    for r in rows:
        st=FRAME_MS[r['frame']]
        self.assertEqual(r['future_start_open_ms'],r['as_of_ms']+st)
        self.assertEqual(r['future_end_close_ms'],r['future_start_open_ms']+HORIZON*st)
        self.assertEqual(r['oi_status'],'UNAVAILABLE_NO_AS_OF_CAPTURE')
    a=compare(rows);self.assertEqual(s['paired'],a['paired']);self.assertEqual(s['directional'],a['directional'])
    for p in s['paired'].values():
        self.assertEqual(p['same_cases'],p.get('nonflat_cases',0)+p.get('flat',0))
        self.assertEqual(p.get('nonflat_cases',0),sum(p.get(k,0) for k in ('both_match','indicator_only','baseline_only','neither_match')))
        self.assertEqual(p.get('indicator_match',0),p.get('both_match',0)+p.get('indicator_only',0))
        self.assertEqual(p.get('baseline_match',0),p.get('both_match',0)+p.get('baseline_only',0))
if __name__=='__main__':unittest.main()
