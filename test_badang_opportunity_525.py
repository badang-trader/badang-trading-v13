import ast,copy,json,re,shutil,subprocess,unittest
from pathlib import Path
import test_badang_combined_score_524 as fixtures
from badang_combined_score_524 import combined_score
from badang_opportunity_525 import opportunity_score
from badang_summary_audit_521 import summary_audit

def case(ready=False,score=96,side='LONG'):
    x=fixtures.case(side,ready,score)
    anchor=1798315200000
    x.update(analysis_as_of_ms=anchor+60000,analysis_reference_price=100,entry_reference=100,
             derivatives_source_exchange='bitget')
    x['structure_levels']={'status':'AVAILABLE','method':'PREVIOUS_CANDLES_RANGE','lookback_used':40,
          'excludes_latest_candle':True,'support_reference':90,'resistance_reference':110}
    x['structure_427']={tf:{'status':'OK','last_closed_time':anchor-ms,'atr14':1,
          'support_levels':[99], 'resistance_levels':[101]} for tf,ms in [('1H',3600000),('4H',14400000)]}
    x['market_rolling_518']={'source_exchange':'bitget','oi_source_period':'1H','price_frame':'1H',
       'anchor_ms':anchor,'as_of_ms':anchor+60000,'windows':{}}
    from badang_market_rolling_518 import WINDOWS
    period,tf,horizons=WINDOWS['swing']
    x['market_rolling_518']['oi_source_period']=period
    for w,n in horizons:
        x['market_rolling_518']['windows'][w]={'status':'ALIGNED_CONTEXT_AVAILABLE','source_exchange':'bitget',
          'price_frame':tf,'oi_source_period':period,'start_ms':anchor-n*3600000,'end_ms':anchor,
          'price_change_pct':-1,'oi_change_pct':2}
    x['summary_audit_521']=summary_audit(x)
    x['combined_score_524']=combined_score(x)
    return x

class OpportunityTests(unittest.TestCase):
    def check(self,x):
        before=copy.deepcopy(x);r=opportunity_score(x)
        self.assertEqual(before,x)
        self.assertEqual(r['review_eligible'],x['combined_score_524']['review_eligible'])
        self.assertFalse(r['order_authorized']);self.assertFalse(r['score_is_probability'])
        if r['score'] is not None:
            self.assertEqual(sum(v['max'] for v in r['components']),100)
            self.assertEqual(sum(v['points'] for v in r['components'])+r['gate_adjustment'],r['score'])
            if not r['review_eligible']:self.assertLess(r['score'],90)
        return r
    def test_manual_priority(self):
        x=case(score=100);r=self.check(x)
        self.assertEqual(r['score'],89);self.assertEqual(r['status'],'PRIORITY_WATCH')
        self.assertTrue(r['watch_candidate']);self.assertFalse(r['review_eligible'])
        self.assertEqual(r['entry_readiness_score'],60)
        self.assertLess(r['structure_room']['net_rr_reference'],1)
        self.assertEqual(r['oi']['status'],'AVAILABLE')
        x=case();x['timeframe_trends']['1D']='DOWN';x['combined_score_524']=combined_score(x)
        self.assertEqual(self.check(x)['score'],83)
    def test_ready_gate_unchanged(self):
        for s in ('LONG','SHORT'):
            r=self.check(case(ready=True,side=s));self.assertTrue(r['review_eligible'])
            self.assertEqual(r['status'],'REVIEW_ONLY');self.assertFalse(r['watch_candidate'])
    def test_oi_not_points(self):
        x=case();a=self.check(x)
        for w in x['market_rolling_518']['windows'].values():w['oi_change_pct']*=-100
        b=self.check(x)
        self.assertEqual(a['score'],b['score'])
        self.assertEqual(b['oi']['status'],'AVAILABLE')
        self.assertFalse(b['oi']['used_in_opportunity_score'])
        self.assertNotEqual(a['oi']['windows'],b['oi']['windows'])
        for mutation in (lambda x:x.update(derivatives_source_exchange='okx'),
                         lambda x:x['market_rolling_518'].update(anchor_ms=1),
                         lambda x:x['structure_427']['1H'].update(last_closed_time=1),
                         lambda x:x.pop('market_rolling_518')):
            x=case();mutation(x);b=self.check(x)
            self.assertEqual(b['oi']['status'],'UNAVAILABLE');self.assertEqual(a['score'],b['score'])
        x=case();next(iter(x['market_rolling_518']['windows'].values()))['end_ms']-=1
        self.assertEqual(self.check(x)['oi']['status'],'PARTIAL')
    def test_range_missing_opposite_and_chase(self):
        x=case();x['price_action_45']['side']='SHORT'
        self.assertFalse(self.check(x)['watch_candidate'])
        x=case();x.pop('structure_levels')
        self.assertFalse(self.check(x)['watch_candidate'])
        x=case(score=100);x['structure_levels']['support_reference']=60
        self.assertEqual(self.check(x)['components'][2]['points'],3)
    def test_ui_both_pages(self):
        if not shutil.which('node'):self.skipTest('node unavailable')
        x=case(score=100);x['opportunity_525']=opportunity_score(x)
        for f in ('app.py','badang_dashboard.py'):
            h=next(v.value for v in ast.walk(ast.parse(Path(f).read_text())) if isinstance(v,ast.Constant) and isinstance(v.value,str) and 'function combined524' in v.value)
            scripts='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',h,re.S))
            start=scripts.index('function chaseAlert522(');end=scripts.index('\nfunction ',scripts.index('function summaryAudit521(',start))
            js='const e=String,esc=String;\n'+scripts[start:end]+'\nconst x='+json.dumps(x,ensure_ascii=False)+';'
            js+="const h=summaryAudit521(x);for (const v of ['종합 후보점수 89점','우선 관찰 후보','진입 준비도 60점','미결제약정 · Bitget','OI +2.000%','점수 가산 없음','여유 부족'])if(!h.includes(v))throw Error(v);x.opportunity_525.score=99;if(opportunity525(x)!==null||summaryAudit521(x).includes('종합 후보점수 99점'))throw Error('inconsistent score');"
            subprocess.run(['node','-e',js],check=True,capture_output=True,text=True)
if __name__=='__main__':unittest.main()
