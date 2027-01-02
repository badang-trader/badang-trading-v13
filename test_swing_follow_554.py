import copy
import unittest
from pathlib import Path
import research_swing_follow_554 as m
from test_swing_prospective_551 import fetch, ASOF

class Follow554Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d=m.frozen.freeze(fetch,lambda:ASOF+1000)
        cls.cut=ASOF+5*m.HOUR+60000
        cls.calls=[]
        def outcome_fetch(path,params):
            cls.calls.append(dict(params));end=int(params['endTime'])
            if params['granularity']=='1H':return fetch(path,params)
            p=dict(params,granularity='1H');whole,_=fetch(path,p)
            half=[]
            for t,o,h,l,c,v in whole[:4]:
                mid=(o+c)/2
                half.extend([(t,o,h,l,mid,v/2),(t+m.HALF,mid,max(mid,c),min(mid,c),c,v/2)])
            return half,m.frozen.digest(half)
        cls.fetcher=staticmethod(outcome_fetch)
        cls.result=m.collect(cls.d,cls.fetcher,lambda:cls.cut)
        cls.initial_calls=tuple(cls.calls)

    def rehash(self,d):
        d['result_sha256']=m.frozen.digest({k:v for k,v in d.items() if k!='result_sha256'})
        return d
    def test_only_first_checkpoint_requested(self):
        self.assertEqual(len(self.initial_calls),20)
        self.assertEqual({(p['granularity'],p['endTime']) for p in self.initial_calls},
                         {('1H',ASOF+5*m.HOUR),('30m',ASOF+5*m.HOUR)})
        a=m.verify(self.d,self.result)
        self.assertEqual((a['hourly_completed'],a['pending_later_horizons'],a['ohlc_cross_verified']),(10,20,10))
        self.assertEqual((a['hourly_bar_count'],a['half_hour_bar_count'],a['ohlc_comparison_count']),(40,80,40))
        self.assertEqual(a['time_clusters'],1)
        self.assertFalse(self.result['used_in_score'])
    def test_no_network_before_due_or_after_next_checkpoint(self):
        def forbidden(*args):raise AssertionError('must never fetch')
        for t in (ASOF+5*m.HOUR-1,ASOF+13*m.HOUR):
            with self.assertRaisesRegex(ValueError,'OUTSIDE_FIRST_CHECKPOINT'):
                m.collect(self.d,forbidden,lambda:t)
    def test_cutoff_is_anchored_when_clock_crosses_next_maturity(self):
        requests=[];t=ASOF+13*m.HOUR
        ticks=iter([t-1])
        def clock():return next(ticks,t+1000)
        def tracked(path,params):
            requests.append(dict(params));return self.fetcher(path,params)
        r=m.collect(self.d,tracked,clock)
        self.assertEqual(r['original_follow']['cutoff_ms'],t-1)
        self.assertEqual(r['original_follow']['pending'],20)
        self.assertEqual({x['endTime'] for x in requests},{ASOF+5*m.HOUR})
    def test_ohlc_mismatch_excluded_even_with_valid_half(self):
        r=copy.deepcopy(self.result);s=m.frozen.SYMBOLS[0]
        q=r['half_hour_sources'][s];b=list(q['bars'][0]);b[2]+=100;q['bars'][0]=tuple(b)
        q['bars_sha256']=m.frozen.digest(q['bars'])
        a=m.verify(self.d,r,require_audit=False)
        self.assertEqual(a['ohlc_cross_verified'],9)
        self.assertEqual(next(x['status'] for x in a['quality'] if x['symbol']==s),'OHLC_MISMATCH')
        self.assertNotIn(s,{v['symbol'] for v in a['verified_rows']})
    def test_volume_mismatch_separate(self):
        r=copy.deepcopy(self.result);q=r['half_hour_sources'][m.frozen.SYMBOLS[0]];b=list(q['bars'][0]);b[5]+=1
        q['bars'][0]=tuple(b);q['bars_sha256']=m.frozen.digest(q['bars'])
        a=m.verify(self.d,r,require_audit=False)
        self.assertEqual((a['ohlc_cross_verified'],a['volume_comparison_mismatch']),(10,1))
    def test_missing_source_is_explicit(self):
        r=copy.deepcopy(self.result);s=m.frozen.SYMBOLS[0]
        del r['half_hour_sources'][s];r['half_hour_errors'][s]='missing'
        a=m.verify(self.d,r,require_audit=False);self.assertEqual(a['ohlc_cross_verified'],9)
        self.assertEqual(next(x['status'] for x in a['quality'] if x['symbol']==s),'MISSING_30M')
    def test_duplicate_and_future_bar_rejected(self):
        r=copy.deepcopy(self.result);q=r['half_hour_sources'][m.frozen.SYMBOLS[0]]
        q['bars'][1]=q['bars'][0];q['bars_sha256']=m.frozen.digest(q['bars'])
        with self.assertRaisesRegex(ValueError,'EXACT_BAR_TIME'):m.verify(self.d,r,require_audit=False)
    def test_rehashed_direction_tampering_rejected(self):
        r=copy.deepcopy(self.result);r['original_follow']['rows'][0]['outcomes']['4']['movement']='FAKE'
        with self.assertRaisesRegex(ValueError,'OUTCOME_RECALC'):m.verify(self.d,self.rehash(r))
    def test_rehashed_later_horizon_rejected(self):
        r=copy.deepcopy(self.result);r['original_follow']['rows'][0]['pending_hours']=[24]
        with self.assertRaisesRegex(ValueError,'HORIZON_COVERAGE'):m.verify(self.d,self.rehash(r))
    def test_rehashed_audit_tamper_rejected(self):
        r=copy.deepcopy(self.result);r['audit']['paired_pullback_n']+=1
        with self.assertRaisesRegex(ValueError,'AUDIT_RECALC'):m.verify(self.d,self.rehash(r))
    def test_wrong_freeze_file_rejected(self):
        with self.assertRaisesRegex(ValueError,'PINNED_FILE_HASH'):m.read_frozen(Path(__file__))

if __name__=='__main__':unittest.main()
