import copy,json,unittest
from pathlib import Path
from unittest.mock import patch
from test_badang_market_balance_544 import enriched
from research_market_balance_prospective_545 import (PROTOCOL,MODES,SYMBOLS,HORIZON,digest,cohort,make_record,
    validate_frozen,evaluate,summarize,follow)
from badang_decision_427 import FRAME_MS
def snapshot():
    x,_,t,_=enriched();s=SYMBOLS[0]
    x['symbol']=s
    for k in ('market_balance_544','wave_timeline_542','technical_alignment_543'):x[k]['symbol']=s
    return x,s,t
def record():
    x,s,t=snapshot();return make_record(x,s,'swing',t-1000,t+5000,'a'*64)
def frozen(r):
    d={'version':'5.45','study':'prospective frozen 5.44 direction evidence','protocol':PROTOCOL,'protocol_sha256':digest(PROTOCOL),
       'started_ms':r['request_started_ms']-1,'finished_ms':r['received_ms']+1,'records':[r],
       'failures':{s+'/'+m:'TEST_MISSING' for s in SYMBOLS for m in MODES if (s,m)!=(r['symbol'],r['mode'])}}
    d['freeze_sha256']=digest(d);return d
def page(r,cl=102):
    t=r['future_start_open_ms'];step=FRAME_MS[r['frame']]
    return [[t+i*step,100 if i==0 else 101,103,99,cl if i==HORIZON-1 else 101,20] for i in range(HORIZON)]
class Prospective545Tests(unittest.TestCase):
 def test_cohort_no_vote_from_neutral_or_missing(self):
    self.assertEqual(cohort({'a':'UP','b':'DOWN','c':'UP'}),'MIXED')
    self.assertEqual(cohort({'a':'DOWN','b':'UNKNOWN'}),'DOWN_ONLY')
    self.assertEqual(cohort({'a':'FLAT','b':'MIXED'}),'NEUTRAL')
 def test_reference_and_strict_future_start(self):
    r=record();step=FRAME_MS[r['frame']]
    self.assertEqual(r['future_start_open_ms'],r['reference_close_ms']+step)
    self.assertGreater(r['future_start_open_ms'],r['received_ms'])
    self.assertEqual(r['due_ms'],r['future_start_open_ms']+4*step)
    self.assertEqual(r['outcome_status'],'PENDING')
 def test_reject_stale_source_and_oi(self):
    x,s,t=snapshot()
    with self.assertRaisesRegex(ValueError,'AGE'):make_record(x,s,'swing',t-1000,t+120001,'a'*64)
    y=copy.deepcopy(x);y['market_balance_544']['frames']['1H']['windows'][0]['oi']['evidence']['end_ms']-=3600000
    with self.assertRaisesRegex(ValueError,'OI_WINDOW'):make_record(y,s,'swing',t-1000,t+5000,'a'*64)
    y=copy.deepcopy(x);y['market_balance_544']['frames']['1H']['directions']['RSI_14']='UNKNOWN'
    with self.assertRaisesRegex(ValueError,'DIRECTION'):make_record(y,s,'swing',t-1000,t+5000,'a'*64)
 def test_hash_and_planned_coverage(self):
    r=record();f=frozen(r);self.assertEqual(validate_frozen(f),f)
    f=copy.deepcopy(f);f['records'][0]['reference_price']+=1
    with self.assertRaisesRegex(ValueError,'HASH'):validate_frozen(f)
    f=frozen(r);f['failures'].pop(next(iter(f['failures'])));f['freeze_sha256']=digest({k:v for k,v in f.items() if k!='freeze_sha256'})
    with self.assertRaisesRegex(ValueError,'COVERAGE'):validate_frozen(f)
 def test_future_requires_due_and_exact_window(self):
    r=record();p=page(r)
    with self.assertRaisesRegex(ValueError,'NOT_DUE'):evaluate(r,p,r['due_ms']-1,'b'*64)
    with self.assertRaisesRegex(ValueError,'MISSING'):evaluate(r,p[:-1],r['due_ms'],'b'*64)
    # Candle after horizon is disposable; it cannot alter the observed result.
    p+=[[r['due_ms'],1,999999,.001,9,1]]
    q=evaluate(r,p,r['due_ms']+1,'b'*64)
    self.assertEqual(q['movement'],'UP');self.assertEqual(q['first_open'],100);self.assertEqual(q['last_close'],102)
    self.assertAlmostEqual(q['change_pct'],2)
 def test_summary_separates_hypothesis_and_coverage(self):
    r=record();o=evaluate(r,page(r,99),r['due_ms']+1,'b'*64)
    s=summarize([r],[o]);self.assertEqual(s['completed_observations'],1)
    c=s['cohort_outcomes']['ALL/'+r['cohort']]
    self.assertEqual(c['DOWN'],1)
    if r['cohort']=='MIXED':self.assertNotIn('MATCH',c)
    for k,v in s['individual_indicators'].items():
        self.assertEqual(v['OBSERVED'],v.get('MATCH',0)+v.get('OPPOSED',0)+v.get('FLAT_OUTCOME',0)+v.get('ABSTAIN',0))
    with self.assertRaisesRegex(ValueError,'DUPLICATE'):summarize([r],[o,o])
 def test_actual_fixed_cohort_and_initial_follow(self):
    data=validate_frozen(json.loads(Path('research_data/market_balance_prospective_545.json').read_text()))
    self.assertEqual(len(data['records']),20);self.assertFalse(data['failures'])
    self.assertLess(data['finished_ms'],min(r['future_start_open_ms'] for r in data['records']))
    initial=json.loads(Path('research_data/market_balance_prospective_545_follow_initial.json').read_text())
    self.assertEqual(initial['freeze_sha256'],data['freeze_sha256'])
    self.assertEqual(initial['not_yet_due'],20);self.assertEqual(initial['ready'],0);self.assertEqual(initial['results'],[])
 def test_follow_does_not_call_exchange_before_due(self):
    r=record();f=frozen(r)
    with patch('research_market_balance_prospective_545.now',return_value=r['due_ms']-1),patch('research_market_balance_prospective_545.follow_one') as fetch:
        q=follow(f);fetch.assert_not_called()
    self.assertEqual(q['not_yet_due'],1);self.assertEqual(q['ready'],0);self.assertEqual(q['results'],[])
if __name__=='__main__':unittest.main()
