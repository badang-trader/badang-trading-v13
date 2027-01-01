import copy
import tempfile
import unittest
from pathlib import Path
from research_swing_follow_556 import *
import test_swing_follow_554 as previous_tests
from test_swing_prospective_551 import ASOF,fetch

class LaterFollowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        previous_tests.Follow554Tests.setUpClass()
        cls.d=previous_tests.Follow554Tests.d;cls.four=previous_tests.Follow554Tests.result
        cls.start=cls.d['future_start_open_ms'];cls.due12=cls.start+12*HOUR;cls.due24=cls.start+24*HOUR
        cls.calls=[]
        def data(path,params):
            cls.calls.append(dict(params))
            whole,_=fetch(path,dict(params,granularity='1H'))
            if params['granularity']=='1H':return whole,digest(whole)
            half=[]
            for t,o,h,l,c,v in whole[:24]:
                mid=(o+c)/2;half.extend([(t,o,h,l,mid,v/2),(t+HOUR//2,mid,max(mid,c),min(mid,c),c,v/2)])
            return half,digest(half)
        cls.fetcher=staticmethod(data)
        cls.twelve=collect(cls.d,cls.four,12,cls.fetcher,lambda:cls.due12+1000)
        cls.calls12=tuple(cls.calls);cls.calls.clear()
        cls.twentyfour=collect(cls.d,cls.four,24,cls.fetcher,lambda:cls.due24+1000,cls.twelve)
        cls.calls24=tuple(cls.calls)
    def test_stage_exact_requests_and_coverage(self):
        for h,results,calls,due,parent in [(12,self.twelve,self.calls12,self.due12,None),(24,self.twentyfour,self.calls24,self.due24,self.twelve)]:
            self.assertEqual(len(calls),20)
            self.assertEqual({(r['granularity'],r['endTime']) for r in calls},{('1H',due),('30m',due)})
            a=verify(self.d,self.four,results,parent)
            self.assertEqual(a['verified'],10);self.assertEqual(a['bar_counts'],{'1H':10*h,'30m':20*h})
            self.assertEqual(a['time_clusters'],1);self.assertEqual(a['pending_later_horizons'],10 if h==12 else 0)
            self.assertTrue(all(v=='MATCH' for q in a['quality'] for v in q['prefixes'].values()))
    def test_do_not_request_before_maturity_or_missing_parent(self):
        def forbidden(*a):self.fail('network request forbidden')
        for h,t,parent,message in [(12,self.due12-1,None,'STAGE_NOT_DUE'),(12,self.due24,None,'MISSED_12H'),(24,self.due24-1,self.twelve,'STAGE_NOT_DUE'),(24,self.due24,None,'REQUIRED_12H')]:
            with self.assertRaisesRegex(ValueError,message):collect(self.d,self.four,h,forbidden,lambda:t,parent)
    def test_changed_parent_price_excludes_even_when_cross_matches(self):
        q=copy.deepcopy(self.twelve);s=SYMBOLS[0]
        for tf in FRAMES:
            b=q['sources'][s][tf];row=list(b['bars'][0]);row[2]+=1;b['bars'][0]=row;b['bars_sha256']=digest(b['bars'])
        a=verify(self.d,self.four,q,require_audit=False)
        self.assertEqual(a['verified'],9)
        quality=next(x for x in a['quality'] if x['symbol']==s)
        self.assertIn('PREFIX_MISMATCH_OR_MISSING',quality['issues']);self.assertTrue(all(x['ohlc_equal'] for x in quality['comparisons']))
    def test_24h_requires_12h_prefix_not_just_4h(self):
        q=copy.deepcopy(self.twentyfour);s=SYMBOLS[0]
        for tf in FRAMES:
            b=q['sources'][s][tf];i=5*HOUR//FRAMES[tf];row=list(b['bars'][i]);row[2]+=1;b['bars'][i]=row;b['bars_sha256']=digest(b['bars'])
        a=verify(self.d,self.four,q,self.twelve,False);v=next(x for x in a['quality'] if x['symbol']==s)
        self.assertEqual(a['verified'],9);self.assertEqual(v['prefixes']['4h_1H'],'MATCH');self.assertEqual(v['prefixes']['12h_1H'],'CHANGED')
    def test_volume_mismatch_excluded_outside_prior_prefix(self):
        q=copy.deepcopy(self.twelve);s=SYMBOLS[0];b=q['sources'][s]['30m'];row=list(b['bars'][-1]);row[5]+=1;b['bars'][-1]=row;b['bars_sha256']=digest(b['bars'])
        a=verify(self.d,self.four,q,require_audit=False);v=next(x for x in a['quality'] if x['symbol']==s)
        self.assertEqual(a['verified'],9);self.assertIn('VOLUME_MISMATCH',v['issues'])
    def test_missing_data_excluded_and_parent_must_be_complete_per_symbol(self):
        q=copy.deepcopy(self.twelve);s=SYMBOLS[0];del q['sources'][s]['30m'];q['errors'][s]['30m']='missing'
        q['audit']=verify(self.d,self.four,q,require_audit=False);q['result_sha256']=digest({k:v for k,v in q.items() if k!='result_sha256'})
        self.assertEqual(q['audit']['verified'],9)
        a=collect(self.d,self.four,24,self.fetcher,lambda:self.due24+1000,q)['audit']
        self.assertEqual(a['verified'],9);self.assertIn('UNVERIFIED_PARENT',next(x for x in a['quality'] if x['symbol']==s)['issues'])
    def test_future_and_duplicates_even_if_rehashed(self):
        for delta in (0,12*HOUR):
            q=copy.deepcopy(self.twelve);b=q['sources'][SYMBOLS[0]]['1H'];row=list(b['bars'][0]);row[0]+=delta;b['bars'][1]=row;b['bars_sha256']=digest(b['bars'])
            with self.assertRaisesRegex(ValueError,'EXACT_BAR_TIME|misaligned or future candle'):verify(self.d,self.four,q,require_audit=False)
    def test_pre_observation_and_rehashed_metric_tampering(self):
        q=copy.deepcopy(self.twelve);q['sources'][SYMBOLS[0]]['1H']['observed_ms']=self.due12-1
        with self.assertRaisesRegex(ValueError,'SOURCE_PROVENANCE'):verify(self.d,self.four,q,require_audit=False)
        q=copy.deepcopy(self.twelve);q['audit']['verified']+=1;q['result_sha256']=digest({k:v for k,v in q.items() if k!='result_sha256'})
        with self.assertRaisesRegex(ValueError,'AUDIT_RECALC'):verify(self.d,self.four,q)
    def test_exclusive_archive_and_pin(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'archive.gz';write_gz(p,self.twelve);sha=hashlib.sha256(p.read_bytes()).hexdigest()
            self.assertEqual(pin(p,sha)['result_sha256'],self.twelve['result_sha256'])
            with self.assertRaises(FileExistsError):write_gz(p,self.twelve)
            with self.assertRaisesRegex(ValueError,'ARCHIVE_FILE_HASH'):pin(p,'0'*64)
    def test_duplicate_raw_target_rejected(self):
        def duplicate(path,params):
            rows,_=self.fetcher(path,params)
            rows=list(rows);rows[-1]=rows[0]
            return rows,digest(rows)
        q=collect(self.d,self.four,12,duplicate,lambda:self.due12+1000)
        self.assertEqual(q['audit']['verified'],0)
        self.assertTrue(all('DUPLICATE_TARGET_CANDLE' in e['1H'] and 'DUPLICATE_TARGET_CANDLE' in e['30m'] for e in q['errors'].values()))
    def test_anchored_cutoff_no_later_horizon(self):
        ticks=iter([self.due24-1]);requests=[]
        def clock():return next(ticks,self.due24+1)
        def tracked(path,params):requests.append(params);return self.fetcher(path,params)
        r=collect(self.d,self.four,12,tracked,clock)
        self.assertEqual(r['cutoff_ms'],self.due24-1);self.assertEqual({x['endTime'] for x in requests},{self.due12})

if __name__=='__main__':unittest.main()
