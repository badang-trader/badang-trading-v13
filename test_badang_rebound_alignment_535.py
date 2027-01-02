import copy,unittest
from unittest.mock import patch
from badang_rebound_alignment_535 import rebound_alignment
from badang_rebound_532 import rebound_context
from test_badang_rebound_532 import record,BREAK,LOW,BOUNCE,INSIDE,RECLAIM,RETEST
from test_badang_level_reaction_519 import STEP
from research_rebound_alignment_535 import outcome

class AlignmentTests(unittest.TestCase):
    def setup_case(self,seq,oi=True):
        f,idx,series,mode,asof,events=record(seq,oi=oi)
        r=rebound_context(f,idx,series,mode,asof,events)
        self.assertEqual(r['status'],'AVAILABLE')
        item={'exchange':'bitget','analysis_as_of_ms':asof,'rebound_532':r}
        return item,f,idx,series,mode,asof
    def divergence(self,args,shift=0,direction='UP',confirmed=None):
        e=args[0]['rebound_532']['episode']
        pivot=e['observed_low_close_ms']-STEP+shift
        return {'type':'REGULAR','indicator':'RSI','reversal_direction':direction,'pivot_time':pivot,
                'confirmed_at':confirmed if confirmed is not None else pivot+3*STEP,'price':e['observed_low']}
    def test_matching_low_and_exact_flow(self):
        a=self.setup_case([BREAK,LOW,BOUNCE,INSIDE,RECLAIM,RETEST])
        d=self.divergence(a)
        with patch('badang_rebound_alignment_535.reversal_divergences',return_value=[d]):
            r=rebound_alignment(*a)
        self.assertEqual(r['divergence']['status'],'MATCHED_BULLISH')
        self.assertEqual(r['divergence']['observable_close_ms'],d['confirmed_at']+STEP)
        self.assertEqual(r['context_state'],'OBSERVED_CONFLUENCE')
        for k in ('price_change_pct','oi_change_pct','volume_ratio','start_ms','end_ms'):
            self.assertEqual(r['flow'][k],a[0]['rebound_532']['flow'][k])
        for k in ('used_in_score','entry_gate_changed','order_authorized','is_probability'):
            self.assertIs(r[k],False)
    def test_other_low_not_evidence_and_conflict(self):
        a=self.setup_case([BREAK,LOW,BOUNCE,INSIDE,RECLAIM,RETEST])
        for ds,state in [([self.divergence(a,-STEP)],'NO_MATCHED_BULLISH'),
                         ([self.divergence(a),self.divergence(a,-STEP,'DOWN')],'CONFLICT'),
                         ([self.divergence(a,-STEP,'DOWN')],'OPPOSING_ONLY'),
                         ([self.divergence(a,confirmed=a[-1])],'NO_MATCHED_BULLISH')]:
            with patch('badang_rebound_alignment_535.reversal_divergences',return_value=ds):
                r=rebound_alignment(*a)
            self.assertEqual(r['divergence']['status'],state)
            self.assertNotEqual(r['context_state'],'OBSERVED_CONFLUENCE')
    def test_pending_and_missing_oi(self):
        a=self.setup_case([BREAK,LOW,BOUNCE],oi=False)
        with patch('badang_rebound_alignment_535.reversal_divergences',return_value=[self.divergence(a)]):
            r=rebound_alignment(*a)
        self.assertEqual(r['divergence']['status'],'PIVOT_PENDING')
        self.assertEqual(r['flow']['oi_direction'],'UNKNOWN')
        self.assertIsNone(r['flow']['oi_change_pct'])
        self.assertEqual(r['context_state'],'PRICE_RECOVERY_PARTIAL')
    def test_tampering_and_future(self):
        a=self.setup_case([BREAK,LOW,BOUNCE,INSIDE,RECLAIM])
        old=copy.deepcopy(a);baseline=rebound_alignment(*a);self.assertEqual(old,a)
        for k,v in [('later_closed_bars',None),('observed_low',1),('reference_price',900),('observed_low_close_ms',a[-1]+STEP)]:
            b=copy.deepcopy(a);b[0]['rebound_532']['episode'][k]=v
            self.assertEqual(rebound_alignment(*b)['status'],'UNAVAILABLE')
        b=copy.deepcopy(a);b[1]['1H']['candles'][-1][1:]=[1,100000,0.1,2,900000]
        self.assertEqual(rebound_alignment(*b),baseline)
    def test_outcomes_not_equated_with_profit(self):
        ep={'lower':95,'upper':96,'reference_price':97}
        b=lambda c:[0,0,0,0,c,0]
        self.assertEqual(outcome(ep,[b(94),b(97),b(98)]),'BREAK')
        self.assertEqual(outcome(ep,[b(95.5),b(96),b(97)]),'HELD')
        ep['reference_price']=94
        self.assertEqual(outcome(ep,[b(94),b(95.5),b(97)]),'RECOVERED')
if __name__=='__main__':unittest.main()
