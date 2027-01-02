import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import research_swing_prospective_551 as m

ASOF=1798797600000 # 2027-01-01 10:00 UTC
def fetch(path,params):
    tf=params['granularity'];step=m.FRAME_MS[tf]
    off=16*m.HOUR if tf=='1D' else 0
    end=(int(params['endTime'])-off)//step*step+off-step # Bitget floors then excludes the boundary
    bars=[]
    for i in range(200):
        t=end-i*step
        x=100+((t//step)%30)*.1
        bars.append([t,x,x+1,x-1,x+.1,10+(t//step)%8])
    return bars,m.digest(bars)

class ProspectiveSwing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d=m.freeze(fetch,lambda:ASOF+1000)
        m.validate(cls.d)
    def test_complete_and_gzip_recalc(self):
        self.assertEqual(len(self.d['records']),10)
        self.assertEqual(sum(len(s) for s in self.d['sources'].values()),30)
        with tempfile.TemporaryDirectory() as p:
            f=Path(p)/'f.json.gz';m.write_gz(f,self.d)
            self.assertEqual(m.validate(m.read_gz(f))['freeze_sha256'],self.d['freeze_sha256'])
            with self.assertRaises(FileExistsError):m.write_gz(f,self.d)
    def test_inclusive_boundary_discard_and_exact_pagination(self):
        def inclusive(path,params):
            p=dict(params);tf=p['granularity'];step=m.FRAME_MS[tf]
            p['endTime']=int(p['endTime'])+step
            return fetch(path,p)
        s=m.collect_prefix('BTCUSDT','4H',ASOF,inclusive)
        self.assertEqual(len(s['bars']),m.HISTORY)
        self.assertEqual(s['bars'][-1][0]+4*m.HOUR,m.boundary('4H',ASOF))
        self.assertTrue(all(b[0]<m.boundary('4H',ASOF) for b in s['bars']))
    def test_closed_prefix_and_daily(self):
        for r in self.d['records']:
            for tf,v in r['frames'].items():
                self.assertEqual(v['reference_close_ms'],m.boundary(tf,ASOF))
                self.assertTrue(all(w['confirmed_close_ms']<=v['reference_close_ms'] for w in v['wave_candidates']))
        self.assertEqual(self.d['future_start_open_ms'],ASOF+m.HOUR)
    def test_tamper_even_with_outer_hash(self):
        d=copy.deepcopy(self.d);d['records'][0]['groups']['joint']='FAKE'
        d['freeze_sha256']=m.digest({k:v for k,v in d.items() if k!='freeze_sha256'})
        with self.assertRaisesRegex(ValueError,'RECORD_RECALC'):m.validate(d)
        d=copy.deepcopy(self.d);t=m.FRAMES[0]
        d['sources'][m.SYMBOLS[0]][t]['bars'][0]=[0,1,1,1,1,1]
        d['freeze_sha256']=m.digest({k:v for k,v in d.items() if k!='freeze_sha256'})
        with self.assertRaisesRegex(ValueError,'SOURCE_HASH'):m.validate(d)
    def test_late_capture_rejected(self):
        d=copy.deepcopy(self.d);d['finished_ms']=ASOF+m.HOUR
        d['freeze_sha256']=m.digest({k:v for k,v in d.items() if k!='freeze_sha256'})
        with self.assertRaisesRegex(ValueError,'FREEZE_NOT_BEFORE_WINDOW'):m.validate(d)
    def test_premature_follow_never_fetches(self):
        def forbidden(*args):raise AssertionError('unexpected network request')
        r=m.follow(self.d,forbidden,lambda:ASOF+4*m.HOUR)
        self.assertEqual((r['completed'],r['failed'],r['pending']),(0,0,30))
    def test_partial_follow_only_due_horizon(self):
        r=m.follow(self.d,fetch,lambda:ASOF+5*m.HOUR)
        self.assertEqual((r['completed'],r['failed'],r['pending']),(10,0,20))
        self.assertEqual(set(r['rows'][0]['outcomes']),{'4'})
        self.assertEqual(r['rows'][0]['pending_hours'],[12,24])
        self.assertEqual(r['summary']['4']['ALL']['time_clusters'],1)
    def test_full_outcomes_and_coverage(self):
        r=m.follow(self.d,fetch,lambda:ASOF+25*m.HOUR)
        self.assertEqual((r['completed'],r['failed'],r['pending']),(30,0,0))
        for x in r['rows']:
            self.assertEqual({k:len(v['bars']) for k,v in x['outcomes'].items()},{'4':4,'12':12,'24':24})
            self.assertEqual(len({v['start_open_ms'] for v in x['outcomes'].values()}),1)
    def test_missing_or_future_bar_rejected(self):
        r=self.d['records'][0];a=r['future_start_open_ms']
        bars=[[a+i*m.HOUR,100,102,98,101,3] for i in range(4)]
        with self.assertRaisesRegex(ValueError,'OUTCOME_NOT_DUE'):m.evaluate(r,bars,4,a+3*m.HOUR)
        with self.assertRaisesRegex(ValueError,'EXACT_OUTCOME_MISSING'):m.evaluate(r,bars[:-1],4,a+4*m.HOUR)
        with self.assertRaises(ValueError):m.evaluate(r,bars+[[a+4*m.HOUR,100,102,98,101,3]],4,a+4*m.HOUR)
    def test_parent_hypothesis_breaks_in_newer_hour(self):
        # Construct a parent cutoff with a 2-hour newer closed-child interval.
        a=ASOF;self.assertEqual(a-m.boundary('4H',a),2*m.HOUR)
        src=self.d['sources'][m.SYMBOLS[0]]
        b=m.prefix(m.check_source(src['1H'],'1H',a),'1H',a)
        st={'status':'OK','last_closed_time':m.boundary('4H',a)-4*m.HOUR,
            'atr14':1.0,'support_levels':[90.0],'resistance_levels':[110.0],
            'wave':{'alternatives':[{'direction':'UP','wave':3,'active_leg_invalidation':1000.0,
                 'structural_invalidation':99.0,'last_pivot_confirmed_close_ms':m.boundary('4H',a)}]}}
        with patch.object(m,'structure_review',return_value=st):
            e=m.compute_frame(m.check_source(src['4H'],'4H',a),'4H',a,b)
        self.assertEqual(e['wave_direction'],'UNKNOWN')
        self.assertEqual(e['wave_candidates'][0]['state'],'BROKEN_BY_LATER_1H')
    def test_horizon_path_boundary_touch(self):
        r=copy.deepcopy(self.d['records'][0]);r['base_direction']='UP';a=r['future_start_open_ms']
        r['frames']['1H']['wave_candidates']=[{'direction':'UP','wave':3,'active_leg_invalidation':99.0,'state':'ACTIVE_HYPOTHESIS'}]
        bars=[[a+i*m.HOUR,100,102,98,101,3] for i in range(4)]
        e=m.evaluate(r,bars,4,a+4*m.HOUR)
        self.assertTrue(e['wave_boundary_touches'][0]['touched'])
        self.assertAlmostEqual(e['adverse_pct'],2)
        self.assertAlmostEqual(e['favorable_pct'],2)
if __name__=='__main__':unittest.main()
