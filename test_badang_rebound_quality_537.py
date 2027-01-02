import unittest,copy,json
from pathlib import Path
from badang_rebound_quality_537 import rebound_quality,separate_retest
from badang_rebound_532 import rebound_context
from badang_rebound_alignment_535 import rebound_alignment
from test_badang_rebound_532 import record,BREAK,LOW,BOUNCE,INSIDE,RECLAIM,RETEST
from research_rebound_quality_537 import summarize,FRAME_MS
def build(seq,oi=True):
    f,idx,series,mode,asof,ev=record(seq,oi=oi)
    item={'exchange':'bitget','analysis_as_of_ms':asof,'level_reaction_519':ev,
          'rebound_532':rebound_context(f,idx,series,mode,asof,ev)}
    item['rebound_alignment_535']=rebound_alignment(item,f,idx,series,mode,asof)
    return item,f,mode,asof
def simple(seq):
    rows=[(i*10,c,max(c,l),l,c,10) for i,(l,c) in enumerate(seq)]
    return separate_retest(rows,95,96,10)
class QualityTest(unittest.TestCase):
    def test_consecutive_touches_are_not_separate(self):
        self.assertEqual(simple([(94,93),(94,97),(95.5,97),(95.5,98)])['label'],'ABOVE_NOT_SEPARATELY_TESTED')
    def test_clear_then_retest(self):
        r=simple([(93,94),(95,97),(97,98),(95,97)])
        self.assertEqual(r['label'],'ABOVE_SEPARATE_HELD');self.assertEqual(r['separate_contacts'],1)
        self.assertEqual(simple([(93,94),(95,97),(97,98),(95,97),(95,95.5),(95,97)])['label'],'ABOVE_RETEST_UNCONFIRMED')
    def test_reset(self):
        self.assertEqual(simple([(95,97),(97,98),(95,97),(93,94)])['label'],'BELOW_AFTER_ABOVE')
        r=simple([(95,97),(97,98),(95,97),(93,94),(95,97)])
        self.assertEqual(r['label'],'ABOVE_NOT_SEPARATELY_TESTED');self.assertEqual(r['separate_contacts'],0)
    def test_verified_and_missing_oi(self):
        args=build([BREAK,LOW,BOUNCE,INSIDE,RECLAIM,RETEST],False);original=copy.deepcopy(args)
        q=rebound_quality(*args)
        self.assertEqual(q['status'],'AVAILABLE',q)
        self.assertEqual(q['flow']['oi_direction'],'UNKNOWN')
        self.assertEqual(q['recovery']['label'],'ABOVE_NOT_SEPARATELY_TESTED')
        self.assertLess(q['prior']['pre_event_end_ms'],q['episode']['event_close_ms'])
        for k in ('used_in_score','entry_gate_changed','order_authorized','is_probability'):self.assertIs(q[k],False)
        self.assertEqual(args,original)
        args[1]['1H']['candles'][-1][1:]=[1,999999,.01,2,9999999]
        self.assertEqual(rebound_quality(*args),q)
        args[0]['rebound_alignment_535']['episode']['lower']+=1
        self.assertEqual(rebound_quality(*args)['status'],'UNAVAILABLE')
    def test_research_counts_and_causality(self):
        p=json.loads(Path('research_data/rebound_quality_537_summary.json').read_text())
        self.assertEqual(p['planned'],p['available']+sum(p['missing'].values()))
        self.assertEqual(summarize(p['records']),p['summary'])
        self.assertEqual(len({(r['symbol'],r['mode'],r['asof_ms']) for r in p['records']}),p['available'])
        for r in p['records']:
            e=r['episode'];step=FRAME_MS[e['frame']]
            self.assertEqual(r['flow']['oi_direction'],'UNKNOWN')
            self.assertEqual(r['asof_ms'],e['reference_close_ms'])
            self.assertEqual(r['prior']['pre_event_end_ms'],e['event_close_ms']-step)
            self.assertLessEqual(r['prior']['known_at_ms'],r['prior']['pre_event_end_ms'])
            self.assertEqual(r['outcome_close_ms'],r['asof_ms']+3*step)
            self.assertLessEqual(r['outcome_close_ms'],p['mid_ms'] if r['partition']=='A' else p['end_ms'])
    def test_frozen_live_inputs_no_outcomes(self):
        p=json.loads(Path('research_data/rebound_prospective_537.json').read_text())
        self.assertEqual(len(p['records'])+len(p['failures']),20)
        for r in p['records']:
            self.assertLessEqual(r['oi_capture_available_ms'],r['captured_ms'])
            self.assertLessEqual(r['ref_ms'],r['captured_ms'])
            self.assertLess(r['captured_ms'],r['ref_ms']+FRAME_MS[r['frame']])
            self.assertEqual(r['due_ms'],r['ref_ms']+3*FRAME_MS[r['frame']])
            self.assertIn(r['outcome_status'],('PENDING','NO_VERIFIED_EPISODE'))
            self.assertNotIn('outcome',r)
