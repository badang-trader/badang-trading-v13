import copy, unittest
from badang_rebound_532 import rebound_context
from badang_market_context_517 import candle_index
from badang_level_reaction_519 import level_reactions
from test_badang_level_reaction_519 import bar,prior,BASE,STEP

def record(sequence,mode='swing',oi=True):
    step=STEP if mode=='swing' else 900000
    tf,period=('1H','1h') if mode=='swing' else ('15m','15m')
    rows=prior()+[bar(80+i,*v) for i,v in enumerate(sequence)]
    rows.append(bar(len(rows),100,200,1,100,999999))
    for i,b in enumerate(rows):b[0]=BASE+i*step
    asof=rows[-1][0];f={tf:{'exchange':'bitget','candles':rows}}
    idx=candle_index(f,asof)
    series={period:{BASE+i*step:1000+i for i in range(len(rows)+1)}} if oi else {}
    ev=level_reactions(f,idx,series,mode,asof)
    return f,idx,series,mode,asof,ev

BREAK=(100,101,93,94,200)
LOW=(94,94.4,91,92,200)
BOUNCE=(92,94.3,91.5,93.7,170)
INSIDE=(93.7,95.1,93.6,95,180)
RECLAIM=(95,96.5,94.8,96,200)
RETEST=(96,97,94.9,96.2,150)
FAIL=(96.2,96.3,92,93,250)
SUPPORT=(100,101,95,99,200)
SUPPORT_RETEST=(99,100,95,98,150)

class ReboundTests(unittest.TestCase):
    def run_case(self,s,mode='swing',oi=True):
        return rebound_context(*record(s,mode,oi))
    def test_break_and_real_bounce_not_recovery(self):
        r=self.run_case([BREAK]);self.assertEqual(r['episode']['stage'],'BELOW_SUPPORT')
        self.assertIsNone(r['flow'])
        r=self.run_case([BREAK,LOW,BOUNCE])
        self.assertEqual(r['episode']['stage'],'BOUNCE_BELOW_SUPPORT')
        self.assertEqual(r['episode']['observed_low'],91)
        self.assertEqual(r['flow']['start_ms'],BASE+82*STEP)
        self.assertEqual(r['flow']['end_ms'],BASE+83*STEP)
        self.assertEqual(r['flow']['price_change_pct'],round((93.7/92-1)*100,5))
        self.assertEqual(r['flow']['oi_change_pct'],round((1083/1082-1)*100,5))
        self.assertEqual(r['before_flow']['start_ms'],BASE+80*STEP)
        self.assertEqual(r['before_flow']['end_ms'],BASE+82*STEP)
    def test_inside_reclaim_and_separate_retest(self):
        for seq,state in [([BREAK,LOW,BOUNCE,INSIDE],'RECOVERY_IN_BAND'),
                          ([BREAK,LOW,BOUNCE,INSIDE,RECLAIM],'RECLAIMED'),
                          ([BREAK,LOW,BOUNCE,INSIDE,RECLAIM,RETEST],'RETEST_HELD')]:
            r=self.run_case(seq);self.assertEqual(r['episode']['stage'],state,r)
    def test_reclaim_failure_not_stale_success(self):
        r=self.run_case([BREAK,LOW,BOUNCE,INSIDE,RECLAIM,RETEST,FAIL])
        self.assertEqual(r['episode']['stage'],'RECLAIM_FAILED')
    def test_normal_support_bounce(self):
        r=self.run_case([SUPPORT])
        self.assertEqual(r['episode']['stage'],'SUPPORT_BOUNCE')
        r=self.run_case([SUPPORT,SUPPORT_RETEST])
        self.assertEqual(r['episode']['stage'],'SUPPORT_RETEST_HELD')
    def test_oi_unavailable_preserves_price_stage(self):
        r=self.run_case([BREAK,LOW,BOUNCE],oi=False)
        self.assertEqual(r['episode']['stage'],'BOUNCE_BELOW_SUPPORT')
        self.assertIsNone(r['flow']['oi_change_pct'])
        self.assertEqual(r['flow']['status'],'PRICE_VOLUME_AVAILABLE')
    def test_scalp_exact_endpoints_and_incomplete_future(self):
        args=record([BREAK,LOW,BOUNCE],mode='scalp')
        r=rebound_context(*args);self.assertEqual(r['episode']['frame'],'15m')
        self.assertEqual(r['flow']['end_ms']-r['flow']['start_ms'],900000)
        a=copy.deepcopy(args);a[0]['15m']['candles'][-1][1:]=[1,999999,.01,2,9999999]
        self.assertEqual(rebound_context(*a),r)
        a[2]['15m'][r['flow']['end_ms']+900000]=999999
        self.assertEqual(rebound_context(*a),r)
    def test_no_source_no_future_no_tampered_level(self):
        args=record([BREAK,LOW,BOUNCE])
        for mutate in [
            lambda a:a[0]['1H'].update(exchange='okx'),
            lambda a:a[5]['latest_breakouts']['SUPPORT']['level'].update(known_at_ms=BASE+100*STEP),
            lambda a:a[5]['latest_events']['SUPPORT'].update(both_zones_touched=True),
            lambda a:a[0]['1H']['candles'].pop(50),
            lambda a:a[5].update(last_closed_ms=BASE+999*STEP)]:
            a=copy.deepcopy(args);mutate(a)
            self.assertEqual(rebound_context(*a)['status'],'UNAVAILABLE')
    def test_no_action_or_scoring_and_input_immutable(self):
        args=record([BREAK,LOW,BOUNCE])
        old=copy.deepcopy(args);r=rebound_context(*args)
        self.assertEqual(args,old)
        for k in ('entry_gate_changed','used_in_score','order_authorized'):self.assertIs(r[k],False)

if __name__=='__main__':unittest.main()
