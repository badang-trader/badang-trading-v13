import ast,copy,json,re,shutil,subprocess,unittest
from pathlib import Path
from badang_candidate_context_526 import candidate_context
from badang_opportunity_525 import opportunity_score
from research_opportunity_replay_526 import outcome,oi_class,room_class,metrics
import test_badang_opportunity_525 as fixtures

class CandidateContextTests(unittest.TestCase):
    def case(self,side='LONG',level=None):
        x=fixtures.case(score=100,side=side)
        if level is not None:
            key='resistance_levels' if side=='LONG' else 'support_levels'
            x['structure_427']['1H'][key]=[level]
        x['opportunity_525']=opportunity_score(x)
        return x
    def test_cost_and_room_both_sides(self):
        for side,level in [('LONG',100.1),('SHORT',99.9)]:
            x=self.case(side,level);before=copy.deepcopy(x);c=candidate_context(x)
            self.assertEqual(x,before)
            self.assertEqual(c['room_status'],'COST_EXCEEDS_ROOM')
            self.assertEqual(c['net_room_pct'],-.12)
            self.assertFalse(c['score_changed']);self.assertFalse(c['entry_gate_changed']);self.assertFalse(c['order_authorized'])
            self.assertIn('상향' if side=='LONG' else '하향',c['next_check_ko'])
        self.assertEqual(candidate_context(self.case())['room_status'],'LOW_ROOM')
        x=self.case();x['structure_427']['1H']['resistance_levels']=[103];x['structure_427']['4H']['resistance_levels']=[104]
        x['opportunity_525']=opportunity_score(x)
        self.assertEqual(candidate_context(x)['room_status'],'ROOM_AT_LEAST_1R')
    def test_oi_and_missing_context(self):
        x=self.case();c=candidate_context(x);self.assertEqual(c['oi_status'],'AVAILABLE')
        self.assertIn('반대 가격 움직임',c['oi_label_ko'])
        self.assertIn('미결제 규모 증가',c['oi_label_ko'])
        for mutate in (lambda o:o['oi'].update(source_exchange='okx'),lambda o:o['oi'].update(windows=[]),
                       lambda o:o['oi'].update(anchor_ms=1)):
            x=self.case();mutate(x['opportunity_525']);self.assertEqual(candidate_context(x)['oi_status'],'UNAVAILABLE')
        x=self.case();x['opportunity_525']['structure_room']['room_pct']=9
        self.assertEqual(candidate_context(x)['room_status'],'UNAVAILABLE')
        x=self.case();x['opportunity_525']['order_authorized']=True
        self.assertEqual(candidate_context(x)['status'],'UNAVAILABLE')
    def test_ui_both_pages(self):
        if not shutil.which('node'):self.skipTest('node unavailable')
        x=self.case(level=100.1);x['candidate_context_526']=candidate_context(x)
        for name in ('app.py','badang_dashboard.py'):
            h=next(v.value for v in ast.walk(ast.parse(Path(name).read_text())) if isinstance(v,ast.Constant) and isinstance(v.value,str) and 'function candidateContext526' in v.value)
            scripts='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',h,re.S))
            a=scripts.index('function chaseAlert522(');b=scripts.index('\nfunction ',scripts.index('function summaryAudit521(',a))
            js='const e=String,esc=String;\n'+scripts[a:b]+'\nconst x='+json.dumps(x,ensure_ascii=False)+';'
            js+="const h=summaryAudit521(x);for(const v of ['종합 후보점수 89점','가격 폭 0.100% / 비용 가정 0.220%','다음 확인','1시간 수급 해석','미결제 규모 증가','미결제약정 · Bitget'])if(!h.includes(v))throw Error(v);"
            subprocess.run(['node','-e',js],check=True,capture_output=True,text=True)
    def test_replay_labels(self):
        b=[1000,100,101,99,100,1];future=[[2000,100,104,98,102,1],[3000,102,110,101,108,1]]
        o=outcome(b,future,'LONG',1)
        self.assertEqual(o['direction_pct'],2);self.assertEqual(o['net_mark_pct'],1.78)
        self.assertEqual(o['mfe_pct'],4);self.assertEqual(o['mae_pct'],2)
        self.assertEqual(o,outcome(b,[future[0],future[1][:3]+[0,1,1]],'LONG',1))
        self.assertEqual(outcome(b,future,'SHORT',1)['direction_pct'],-2)
        self.assertEqual(outcome(b,future,'LONG',3)['status'],'PENDING')
        self.assertEqual(metrics([{'outcomes':{'1':{'status':'PENDING'}}}],1)['complete'],0)
        prev=[0,99,100,98,99,1];self.assertIsNone(oi_class(b,prev,{1000:10,3000:20},2000,1000,'LONG'))
        r=oi_class(b,prev,{1000:10,2000:11,3000:20},2000,1000,'LONG')
        self.assertEqual(r['class'],'ALIGNED_OI_UP')
        self.assertEqual(room_class({'status':'UNAVAILABLE'}),'UNKNOWN')
if __name__=='__main__':unittest.main()
