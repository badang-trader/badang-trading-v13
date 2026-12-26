import ast,copy,json,re,shutil,subprocess,unittest
from pathlib import Path
from badang_summary_audit_521 import summary_audit
from badang_combined_score_524 import combined_score,WEIGHTS
import test_badang_summary_audit_521 as fixtures

def case(side='LONG',ready=True,score=96):
    x=fixtures.SummaryTests().fixture(side)
    if score!=96:
        ev=x['score_evidence_521'];ev['components'][side][-1]['points']+=score-96
        ev['raw_scores'][side]=ev['display_scores'][side]=score
        x['technical_score']=x['long_score' if side=='LONG' else 'short_score']=score
    s=1 if side=='LONG' else -1;entry=100;stop=100-s;tp1=100+s*2.2;tp2=100+s*3
    x['price_action_45']={'side':side if ready else 'WAIT'}
    x['decision_plan_425']={'side':side,'entry':entry,'stop':stop,'tp1':tp1,'tp2':tp2,
        'fee_assumption_roundtrip_pct':.12,'slippage_assumption_roundtrip_pct':.10,
        'rr1_net_estimate':round((2.2-.22)/(1+.22),2),
        'rr2_net_estimate':round((3-.22)/(1+.22),2)}
    x['current_wave_context_420']={'4H':{'current_structure':'UP' if side=='LONG' else 'DOWN'}}
    if not ready:
        x['decision_427']['state']='WAIT';x['recommendation']='WAIT'
        x['integrated_audit_439']['status']='WAIT'
        x['signal_precision_418']['status']='WAIT'
        x['signal_precision_418']['checks']['closed_candle_pattern']={'passed':False}
        for k in ('stop_target_geometry','risk_distance','reward_risk','score_direction','timeframe_alignment'):
            x['signal_precision_418']['checks'][k]={'passed':False,'applicable':False}
        x['entry_blockers']=['확정봉 가격 행동 미확인']
    x['summary_audit_521']=summary_audit(x)
    return x

class CombinedTests(unittest.TestCase):
    def assert_invariant(self,x):
        original=copy.deepcopy(x);c=combined_score(x)
        self.assertEqual(x,original)
        self.assertEqual(c['score_is_probability'],False)
        self.assertEqual(c['order_authorized'],False)
        if c['score'] is not None:
            self.assertEqual(sum(v['max'] for v in c['components']),100)
            self.assertEqual(sum(v['points'] for v in c['components'])+c['gate_adjustment'],c['score'])
            self.assertEqual(c['score']>=90,c['review_eligible'])
            if c['review_eligible']:self.assertEqual(summary_audit(x)['status'],'REVIEW_ONLY')
        return c
    def test_both_sides_ready(self):
        for side in ('LONG','SHORT'):
            c=self.assert_invariant(case(side))
            self.assertEqual(c['status'],'REVIEW_ONLY');self.assertEqual(c['score'],98)
            self.assertEqual([r['points'] for r in c['components']],[38,20,20,20])
    def test_ready_highest_score_and_neutral_tie(self):
        x=case(score=100);self.assertEqual(self.assert_invariant(x)['score'],100)
        x=case();x['short_score']=96;x['technical_side']='NEUTRAL'
        ev=x['score_evidence_521'];ev['raw_scores']['SHORT']=ev['display_scores']['SHORT']=96
        ev['components']['SHORT']=copy.deepcopy(ev['components']['LONG'])
        c=self.assert_invariant(x);self.assertEqual(c['status'],'NEUTRAL');self.assertIsNone(c['score'])
    def test_high_technical_score_wait_scores_only_observed_evidence(self):
        x=case(ready=False,score=100)
        c=self.assert_invariant(x);self.assertEqual(c['score'],60);self.assertEqual(c['status'],'TIMING_WAIT')
        x['timeframe_trends']['1D']='DOWN';c=self.assert_invariant(x)
        self.assertEqual(c['score'],55);self.assertEqual(c['status'],'DIRECTION_WAIT')
    def test_pullback_bonus_no_gate_promotion(self):
        x=case(ready=False)
        for state,expected in [('PULLBACK_WATCH',66),('PULLBACK_REBOUND',72)]:
            x['pullback_watch_523']={'status':state,'direction':'LONG','used_in_entry_gate':False,'used_in_score':False,'order_authorized':False}
            c=self.assert_invariant(x);self.assertEqual(c['score'],expected);self.assertEqual(c['status'],state)
        x['pullback_watch_523']['order_authorized']=True;self.assertEqual(self.assert_invariant(x)['score'],58)
    def test_cap_and_risk_recalculation(self):
        x=case();x['integrated_audit_439']['status']='WAIT';c=self.assert_invariant(x)
        self.assertEqual(c['raw_score'],98);self.assertEqual(c['score'],89)
        x['decision_plan_425']['rr1_net_estimate']=999;c=self.assert_invariant(x)
        self.assertEqual(c['components'][-1]['points'],10);self.assertEqual(c['score'],88)
        x['price_action_45']['side']='SHORT';c=self.assert_invariant(x)
        self.assertEqual(c['components'][-1]['points'],0);self.assertEqual(c['components'][-2]['points'],0)
    def test_fail_closed_missing_and_invalid(self):
        for mutate in (lambda x:x['data_quality'].update(candles='CHECK'),
                       lambda x:x['candle_freshness_416']['1D'].update(ok=False),
                       lambda x:x.pop('score_evidence_521'),
                       lambda x:x['timeframe_trends'].update({'4H':'UNAVAILABLE'}),
                       lambda x:x['decision_plan_425'].update(rr1_net_estimate=999),
                       lambda x:x['current_wave_context_420']['4H'].update(current_structure='DOWN')):
            x=case();mutate(x);c=self.assert_invariant(x);self.assertIsNone(c['score'])
    def test_ui_executes_and_cannot_show_inconsistent_high_score(self):
        if not shutil.which('node'):self.skipTest('node unavailable')
        cases=[case(ready=False,score=100),case()]
        for x in cases:x['combined_score_524']=combined_score(x)
        for filename in ('app.py','badang_dashboard.py'):
            html=next(v.value for v in ast.walk(ast.parse(Path(filename).read_text())) if isinstance(v,ast.Constant) and isinstance(v.value,str) and 'function combined524' in v.value)
            scripts='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',html,re.S))
            start=scripts.index('function chaseAlert522(');end=scripts.index('\nfunction ',scripts.index('function summaryAudit521(',start))
            code='const e=String,esc=String;\n'+scripts[start:end]+'\nconst xs='+json.dumps(cases,ensure_ascii=False)+';'
            code+="const [a,b]=xs.map(summaryAudit521);if(!a.includes('종합점수 60점')||!a.includes('기존 기술적 롱 방향 점수 참고: 100점')||!b.includes('종합점수 98점')||!b.includes('진입 검토 가능'))throw Error('score');xs[1].decision_427.state='WAIT';if(combined524(xs[1])!==null||summaryAudit521(xs[1]).includes('종합점수 98점'))throw Error('invalid high score');"
            subprocess.run(['node','-e',code],check=True,capture_output=True,text=True)

if __name__=='__main__':unittest.main()
