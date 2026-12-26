import copy
import unittest
from badang_summary_audit_521 import summary_audit,CHECK_LABELS,price_location_522
from badang_analysis_v13 import analyze,technical_direction
from research_score_replay_521 import replay as replay_scores,validate,WINDOW

class SummaryTests(unittest.TestCase):
    def fixture(self,side='LONG'):
        other='SHORT' if side=='LONG' else 'LONG'
        score=96
        breakdown=[{'family':'EMA','points':18,'reason':'EMA alignment'},
                  {'family':'EMA','points':8,'reason':'EMA20/50'},
                  {'family':'MACD','points':12,'reason':'MACD'},
                  {'family':'RSI','points':8,'reason':'RSI'}]
        return {'mode':'swing','exchange':'bitget','technical_side':side,'technical_score':score,
            'long_score':score if side=='LONG' else 50,'short_score':score if side=='SHORT' else 50,
            'score_evidence_521':{'baseline':50,'cap':100,'raw_scores':{side:96,other:50},
                'display_scores':{side:96,other:50},'components':{side:breakdown,other:[]},
                'score_is_probability':False,'oi_input_used':False,'funding_input_used':False},
            'signal_precision_418':{'status':'CANDIDATE','checks':{key:{'passed':True} for key in CHECK_LABELS}},
            'decision_427':{'state':'READY_REVIEW','side':side,'plan':{'rr1_net_estimate':1.75}},
            'integrated_audit_439':{'status':'REVIEW_ONLY','direction':side,'missing_flow':['CVD 자료 없음']},
            'data_quality':{'candles':'VERIFIED','cross_exchange':False},
            'candle_freshness_416':{tf:{'ok':True} for tf in ('1H','4H','1D')},
            'timeframe_trends':{tf:'UP' if side=='LONG' else 'DOWN' for tf in ('1H','4H','1D')},
            'recommendation':side,'entry_blockers':[]}
    def test_high_score_wait(self):
        x=self.fixture();x['decision_427']['state']='WAIT';x['decision_427']['reasons']=['확정봉 가격 행동 없음'];x['integrated_audit_439']['status']='WAIT'
        x['signal_precision_418']['status']='WAIT';x['signal_precision_418']['checks']['closed_candle_pattern']={'passed':False,'reason':'확정봉 가격 행동 없음'}
        x['entry_blockers']=['확정봉 가격 행동 없음']
        r=summary_audit(x)
        self.assertEqual(r['status'],'WAIT');self.assertTrue(r['score_over_90'])
        self.assertEqual(r['reasons'][0],'확정봉 가격 행동 없음')
        self.assertFalse(r['order_authorized']);self.assertIsNone(r['probability'])
        self.assertEqual(r['score_breakdown']['LONG']['families'][0],{'family':'EMA','points':26})
    def test_ready_only_both_directions(self):
        for direction in ('LONG','SHORT'):
            r=summary_audit(self.fixture(direction))
            self.assertEqual(r['status'],'REVIEW_ONLY')
            self.assertEqual(r['rr1_net_estimate'],1.75)
            self.assertFalse(r['order_authorized'])
            self.assertFalse(r['oi_in_score'])
    def test_missing_and_contradictory_evidence_fails_closed(self):
        for field in ('score_evidence_521','signal_precision_418','decision_427','integrated_audit_439','data_quality','candle_freshness_416'):
            x=self.fixture();x.pop(field)
            self.assertNotEqual(summary_audit(x)['status'],'REVIEW_ONLY',field)
        for mutate in (lambda x:x['decision_427'].update(side='SHORT'),
                       lambda x:x['integrated_audit_439'].update(direction='SHORT'),
                       lambda x:x['timeframe_trends'].update({'4H':'DOWN'}),
                       lambda x:x['score_evidence_521']['components']['LONG'][0].update(points=19),
                       lambda x:x['data_quality'].update(cross_exchange=True),
                       lambda x:x['signal_precision_418']['checks']['risk_distance'].update(passed=False),
                       lambda x:x['decision_427']['plan'].update(rr1_net_estimate=None),
                       lambda x:x['entry_blockers'].append('차단됨')):
            x=self.fixture();mutate(x)
            self.assertNotEqual(summary_audit(x)['status'],'REVIEW_ONLY')
    def test_exact_threshold_and_neutral(self):
        x=self.fixture()
        x['technical_score']=x['long_score']=90
        x['score_evidence_521']['components']['LONG'][0]['points']=12
        x['score_evidence_521']['display_scores']['LONG']=90
        x['score_evidence_521']['raw_scores']['LONG']=90
        self.assertFalse(summary_audit(x)['score_over_90'])
        x['technical_score']=True;self.assertEqual(summary_audit(x)['status'],'UNVERIFIED')
        x=self.fixture();x['technical_side']='SHORT';self.assertEqual(summary_audit(x)['status'],'UNVERIFIED')
    def test_summary_ui_executes_high_score_wait(self):
        import ast,json,re,subprocess,shutil
        from pathlib import Path
        if shutil.which('node') is None:self.skipTest('Node runtime not installed')
        x=self.fixture();x['decision_427']['state']='WAIT'
        x['entry_blockers']=['확정봉 가격 행동 진입 조건 미충족']
        x['summary_audit_521']=summary_audit(x)
        value=json.dumps(x,ensure_ascii=False)
        for filename in ('app.py','badang_dashboard.py'):
            tree=ast.parse(Path(filename).read_text())
            html=next(v.value for v in ast.walk(tree) if isinstance(v,ast.Constant)
                      and isinstance(v.value,str) and 'function summaryAudit521' in v.value)
            scripts='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',html,re.S))
            start=scripts.index('function chaseAlert522(')
            end=scripts.index('\nfunction ',scripts.index('function summaryAudit521(',start))
            code='const e=String,esc=String;\n'+scripts[start:end]+'\nconst x='+value+';'
            code+='const html=summaryAudit521(x);for(const s of ["진입 대기","96점","EMA 26","승률 아님","확정봉 가격 행동 진입 조건 미충족"])if(!html.includes(s))throw Error(s);'
            subprocess.run(['node','-e',code],check=True,capture_output=True,text=True)

    def with_range(self,side,price):
        x=self.fixture(side);x['recommendation']='WAIT';x['decision_427']['state']='WAIT'
        x['structure_levels']={'status':'AVAILABLE','method':'PREVIOUS_CANDLES_RANGE',
           'lookback_used':40,'excludes_latest_candle':True,
           'support_reference':100,'resistance_reference':200}
        x['entry_reference']=x['analysis_reference_price']=price
        return x
    def test_chase_both_directions_same_existing_threshold(self):
        for side,price,status,pct in [('LONG',180,'CHASE_LONG',80),('LONG',200,'CHASE_LONG',100),
                                     ('SHORT',120,'CHASE_SHORT',20),('SHORT',100,'CHASE_SHORT',0),
                                     ('LONG',179.99,'NO_EDGE_WARNING',79.99),
                                     ('SHORT',120.01,'NO_EDGE_WARNING',20.01)]:
            a=summary_audit(self.with_range(side,price));loc=a['price_location_522']
            self.assertEqual(loc['status'],status);self.assertAlmostEqual(loc['position_pct'],pct)
            self.assertEqual(a['status'],'WAIT');self.assertEqual(a['technical_score'],96)
            self.assertFalse(loc['used_in_score'])
    def test_outside_and_no_false_chase_for_missing_data(self):
        for side,price in [('LONG',201),('SHORT',99)]:
            self.assertEqual(price_location_522(self.with_range(side,price),side)['status'],'RANGE_OUTSIDE')
        for mut in (lambda x:x['structure_levels'].update(support_reference=None),
                    lambda x:x['structure_levels'].update(resistance_reference=100),
                    lambda x:x['structure_levels'].update(excludes_latest_candle=False),
                    lambda x:x['structure_levels'].update(lookback_used=19),
                    lambda x:x['data_quality'].update(candles='CHECK'),
                    lambda x:x['candle_freshness_416']['1H'].update(ok=False),
                    lambda x:x.update(analysis_reference_price=179),
                    lambda x:x.update(recommendation='SHORT'),
                    lambda x:x.update(exchange='okx')):
            x=self.with_range('LONG',180);mut(x)
            self.assertEqual(price_location_522(x,'LONG')['status'],'UNAVAILABLE')
        self.assertEqual(price_location_522(self.with_range('LONG',180),'NEUTRAL')['status'],'DIRECTION_UNKNOWN')
    def test_chase_warning_first_on_both_pages(self):
        import ast,json,re,subprocess,shutil
        from pathlib import Path
        if shutil.which('node') is None:self.skipTest('Node runtime not installed')
        cases=[]
        for side,price in [('LONG',185),('SHORT',110),('LONG',150),('LONG',201)]:
            x=self.with_range(side,price);x['summary_audit_521']=summary_audit(x);cases.append(x)
        for filename in ('app.py','badang_dashboard.py'):
            tree=ast.parse(Path(filename).read_text())
            html=next(v.value for v in ast.walk(tree) if isinstance(v,ast.Constant)
                      and isinstance(v.value,str) and 'function summaryAudit521' in v.value)
            scripts='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',html,re.S))
            start=scripts.index('function chaseAlert522(');end=scripts.index('\nfunction ',scripts.index('function summaryAudit521(',start))
            code='const e=String,esc=String;\n'+scripts[start:end]+'\nconst cases='+json.dumps(cases,ensure_ascii=False)+';'
            code+='const h=cases.map(summaryAudit521);for(const [i,label] of [[0,"추격 롱 주의"],[1,"추격 숏 주의"],[3,"범위 이탈"]]){if(!h[i].includes(label)||h[i].indexOf(label)>h[i].indexOf("진입 대기")||h[i].indexOf(label)>h[i].indexOf("96점"))throw Error(label)} if(h[2].includes("position-alert"))throw Error("false positive");'
            subprocess.run(['node','-e',code],check=True,capture_output=True,text=True)

    def test_capped_score(self):
        x=self.fixture();e=x['score_evidence_521'];e['components']['LONG'].append({'family':'VOLUME','points':8,'reason':'volume'})
        x['technical_score']=x['long_score']=100;e['display_scores']['LONG']=100;e['raw_scores']['LONG']=104
        r=summary_audit(x);self.assertEqual(r['score_breakdown']['LONG']['capped_points'],4)

class ReplayTests(unittest.TestCase):
    def archive(self):
        step=3600000;start=1800000000000//step*step
        raw=[]
        for i in range(WINDOW-1+20):
            p=100+i*.02
            raw.append([start+(i-WINDOW+1)*step,p,p+1,p-1,p+.1,100+i])
        return {'source_exchange':'bitget','symbol':'TESTUSDT','timeframe':'1H','start_ms':start,
            'end_ms':start+20*step,'raw_candles':raw}
    def test_score_evidence_exact(self):
        r=self.archive();a=analyze(r['raw_candles'][:WINDOW],mode='swing')
        e=a['score_evidence_521'];self.assertEqual(e['candle_count'],349)
        for side,k in [('LONG','long_score'),('SHORT','short_score')]:
            self.assertEqual(e['raw_scores'][side],50+sum(c['points'] for c in e['components'][side]))
            self.assertEqual(a[k],min(e['raw_scores'][side],100))
        self.assertEqual(technical_direction(a)['technical_score'],max(a['long_score'],a['short_score']))
    def test_partition_and_future_mutation(self):
        r=self.archive();lo=r['start_ms'];hi=lo+9*3600000
        a=replay_scores(r,lo,hi);self.assertEqual(len(a['samples']),2)
        self.assertEqual(a['samples'][1]['outcomes']['6']['status'],'PENDING')
        changed=copy.deepcopy(r);changed['raw_candles'][-1][2]+=10
        self.assertEqual(a,replay_scores(changed,lo,hi))
        bad=copy.deepcopy(r);bad['raw_candles'][1][0]=bad['raw_candles'][0][0]
        with self.assertRaises(ValueError):validate(bad)

if __name__=='__main__':unittest.main()
