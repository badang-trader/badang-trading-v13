import copy
import unittest
from unittest.mock import patch
import research_swing_pullback_552 as m

def fetch(path,params):
    tf=params['granularity'];step=m.FRAME_MS[tf]
    off=16*m.HOUR if tf=='1D' else 0
    end=(int(params['endTime'])-off)//step*step+off-step
    raw=[]
    for i in range(200):
        t=end-i*step;x=100+(t//step)%30*.1
        raw.append([t,x,x+1,x-1,x+.1,10+(t//step)%8])
    return raw,m.digest(raw)

def candidate(d='UP',state='ACTIVE_HYPOTHESIS',value=.5):
    return {'direction':d,'state':state,'parent_retracement':value,'correction_volume_ratio':.7,'parent_directional_body':1}

def row(s,t,base,pb,actual):
    return {'symbol':s,'asof_ms':t,'period':'A','base_direction':base,'groups':{'x':'ALIGNED'},
            'pullbacks':{tf:{'direction':pb} for tf in m.FRAMES},
            'outcomes':{str(h):{'movement':actual,'first_open':100,'last_close':101,'path_low':98,'path_high':102} for h in m.HORIZONS}}

class HistoricalPullbackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.label='A';cls.s='BTCUSDT';cls.a=m.cutoffs('A')[0]
        cls.src={t:m.collect_range('A',cls.s,t,fetch) for t in m.FRAMES}
        cls.idx={t:m.verified_index(cls.src[t],'A',cls.s,t) for t in m.FRAMES}
    def test_protocol_windows(self):
        self.assertEqual(sum(len(m.cutoffs(x)) for x in m.PERIODS),18)
        for label in m.PERIODS:
            self.assertTrue(all(b-a>=24*m.HOUR for a,b in zip(m.cutoffs(label),m.cutoffs(label)[1:])))
            self.assertLessEqual(m.cutoffs(label)[-1]+25*m.HOUR,m.PERIODS[label][1])
    def test_exact_history_source_integrity(self):
        d=copy.deepcopy(self.src['1H']);d['bars'][0]=(0,1,1,1,1,1)
        with self.assertRaisesRegex(ValueError,'SOURCE_HASH'):m.verified_index(d,'A',self.s,'1H')
        d=copy.deepcopy(self.src['4H']);d['bars'][0]=d['bars'][1];d['bars_sha256']=m.digest(d['bars'])
        with self.assertRaisesRegex(ValueError,'CHRONOLOGY'):m.verified_index(d,'A',self.s,'4H')
    def test_group_ambiguous_not_forced(self):
        d,g=m.pb_group([candidate('UP'),candidate('DOWN')],'UP')
        self.assertEqual((d,g['presence'],g['relation']),('MIXED','AMBIGUOUS','NEUTRAL'))
        d,g=m.pb_group([candidate('UP'),candidate('UP','BROKEN_ORIGIN')],'UP')
        self.assertEqual((d,g['relation'],g['retracement'],g['correction_volume']),('UP','ALIGNED','382_TO_618','BELOW_IMPULSE'))
        d,g=m.pb_group([candidate('UP'),candidate('UP')],'UP')
        self.assertEqual(g['retracement'],'NO_SINGLE_CANDIDATE')
    def test_parent_pullback_broken_or_extended(self):
        a=self.a+2*m.HOUR;child=m.prefix(self.idx['1H'],'1H',a)
        slot=m.boundary('4H',a)
        def trial(origin,end):
            st={'status':'OK','last_closed_time':slot-4*m.HOUR,'pullback_wave_candidates':[{
                'direction':'UP','wave':2,'known_at_ms':slot,'structural_invalidation':origin,
                'pivot_prices':[origin,end],'retrace_ratio':.5,'volume_context':{'ratio':.8},
                'reaction_context':{'directional_body':1}}]}
            with patch.object(m,'structure_review',return_value=st):
                return m.pullback_evidence(self.idx['4H'],'4H',a,child)[0]['state']
        self.assertEqual(trial(105,110),'BROKEN_ORIGIN')
        self.assertEqual(trial(90,99),'EXTENDED_PAST_END')
        self.assertEqual(trial(90,120),'ACTIVE_HYPOTHESIS')
    def test_actual_observe_boundaries_and_groups(self):
        r=m.observe('A',self.s,self.a,self.src,self.idx,m.PERIODS['A'][1]+m.HOUR)
        for h in m.HORIZONS:
            o=r['outcomes'][str(h)]
            self.assertEqual(o['start_open_ms'],self.a+m.HOUR)
            self.assertEqual(o['end_close_ms'],self.a+(h+1)*m.HOUR)
        self.assertEqual(set(r['pullbacks']),set(m.FRAMES))
        # Change a future candle strictly after analysis cutoff: features unchanged.
        idx=copy.deepcopy(self.idx);t=self.a+2*m.HOUR;old=idx['1H'][t]
        idx['1H'][t]=(t,old[1],old[2]+3,old[3],old[4],old[5])
        b=m.observe('A',self.s,self.a,self.src,idx,m.PERIODS['A'][1]+m.HOUR)
        for field in ('frames','groups','base_direction','pullbacks'):self.assertEqual(r[field],b[field])
        self.assertNotEqual(r['outcomes']['4']['bars_sha256'],b['outcomes']['4']['bars_sha256'])
    def test_paired_identical_cases_and_neutral(self):
        a=self.a;rs=[row('A',a,'UP','DOWN','DOWN'),row('B',a,'DOWN','UP','DOWN'),
                      row('C',a,'UP','UNKNOWN','UP'),row('D',a+m.DAY,'UP','UP','UP')]
        p=m.paired_groups(rs,4,'1H')
        self.assertEqual((p['paired_n'],p['coverage'],p['pullback_only_match'],p['ema_only_match']),(3,.75,1,1))
        self.assertEqual((p['ema']['match'],p['pullback']['match']), (2,2))
        self.assertEqual(p['day_clusters'],2)
        self.assertEqual(p['mean_difference_pp'],0)
    def test_equal_time_cluster_not_equal_record(self):
        a=self.a;rs=[row(str(i),a,'UP','DOWN','DOWN') for i in range(9)]
        rs.append(row('B',a+m.DAY,'UP','DOWN','UP'))
        p=m.paired_groups(rs,4,'4H')
        self.assertEqual(p['mean_difference_pp'],80)
        self.assertEqual(p['equal_day_difference_pp'],0)
    def test_no_duplicate_and_no_empty_inference(self):
        r=row('A',self.a,'UP','UNKNOWN','DOWN')
        with self.assertRaisesRegex(ValueError,'DUPLICATE'):m.summarize([r,r])
        p=m.paired_groups([r],24,'1D')
        self.assertEqual(p['paired_n'],0);self.assertIsNone(p['mean_difference_pp'])
if __name__=='__main__':unittest.main()
