import ast,copy,json,re,shutil,subprocess,tempfile,unittest
from pathlib import Path
from badang_decision_427 import FRAME_MS,closed_bars
from badang_ema_context_539 import METHOD,PERIODS,metrics
from badang_rebound_quality_537 import rebound_quality
from badang_rebound_ema_541 import rebound_ema,transition
from test_badang_rebound_quality_537 import build,BREAK,LOW,BOUNCE,INSIDE,RECLAIM,RETEST
from research_rebound_ema_541 import summarize

def fixture(seq=None,oi=True):
    item,frame,mode,ts=build(seq or [BREAK,LOW,BOUNCE,INSIDE,RECLAIM,RETEST],oi)
    item.update(symbol='TESTUSDT',mode=mode,combined_score_524={'score':91})
    frame['1H']['symbol']='TESTUSDT'
    item['rebound_quality_537']=rebound_quality(item,frame,mode,ts)
    bars,_=closed_bars(frame['1H']['candles'],'1H',ts);count=len(bars)
    item['ema_context_539']={'version':'5.39','status':'AVAILABLE','source_exchange':'bitget','symbol':'TESTUSDT','as_of_ms':ts,'used_in_score':False,'entry_gate_changed':False,'order_authorized':False,'is_probability':False,'method':METHOD,'periods':list(PERIODS),'target_closed_bars':540,
          'frames':{'1H':{'status':'AVAILABLE','timeframe':'1H','reference_close_ms':ts,'reference_price':bars[-1][4],'first_open_ms':bars[0][0],'closed_bar_count':count,'base_closed_count':count,'added_count':0,'pages':0,**metrics(bars)}}}
    return item,frame,mode,ts
class ReboundEMA541Tests(unittest.TestCase):
    def test_four_transitions(self):
        self.assertEqual(transition(99,101,100,100),'RECOVERED')
        self.assertEqual(transition(101,99,100,100),'LOST')
        self.assertEqual(transition(101,102,100,100),'HELD_ABOVE')
        self.assertEqual(transition(99,100,100,100),'NOT_ABOVE')
    def test_valid_oi_and_no_mutation(self):
        for oi in (True,False):
            args=fixture(oi=oi);before=copy.deepcopy(args);v=rebound_ema(*args)
            self.assertEqual(v['status'],'AVAILABLE',v)
            self.assertEqual(v['flow']['oi_direction'],'UP' if oi else 'UNKNOWN')
            self.assertEqual(v['flow']['price_direction'],'UP')
            self.assertEqual(v['bars_since_low'],4)
            self.assertEqual(set(v['ema']),{'20','50'})
            self.assertEqual(args,before)
            self.assertTrue(all(v[k] is False for k in ('used_in_score','entry_gate_changed','order_authorized','is_probability')))
            for k,w in v['ema'].items():
                f=args[0]['ema_context_539']['frames']['1H']['values'][k]
                self.assertEqual(w['low_close_ema'],next(t['price'] for t in f['chart_trace'] if t['open_time_ms']==v['episode']['observed_low_close_ms']-3600000))
    def test_missing_wrong_frame_and_invalid_trace(self):
        for alter in (
            lambda x:x[0]['ema_context_539'].update(symbol='OTHERUSDT'),
            lambda x:x[0]['ema_context_539']['frames']['1H'].update(reference_close_ms=x[3]+3600000),
            lambda x:x[0]['rebound_quality_537']['episode'].update(lower=1),
            lambda x:x[1]['1H'].update(symbol='OTHERUSDT')):
            args=fixture();alter(args);self.assertEqual(rebound_ema(*args)['status'],'UNAVAILABLE')
        args=fixture()
        for a in args[0]['ema_context_539']['frames']['1H']['values'].values():
            if a:a['chart_trace'][-1]['open_time_ms']+=3600000
        self.assertEqual(rebound_ema(*args)['status'],'UNAVAILABLE')
    def test_wait_and_nonconfirmed_bar(self):
        args=fixture([BREAK]);v=rebound_ema(*args);self.assertEqual(v['status'],'AVAILABLE')
        self.assertEqual(v['window_status'],'WAIT_NEXT_CLOSE')
        self.assertTrue(all(z['transition']=='WAIT_NEXT_CLOSE' for z in v['ema'].values()))
        args[1]['1H']['candles'][-1][1:]=[1,999999,.01,2,9999999]
        self.assertEqual(rebound_ema(*args),v)
    def test_historical_and_prospective_artifacts(self):
        p=json.loads(Path('research_data/rebound_ema_541_summary.json').read_text())
        self.assertEqual(p['planned'],p['available']+sum(p['missing'].values()))
        self.assertEqual(summarize(p['records']),p['summary'])
        self.assertEqual(len({(r['symbol'],r['mode'],r['cutoff_ms']) for r in p['records']}),p['available'])
        for r in p['records']:
            v=r['context'];ep=v['episode'];step=FRAME_MS[ep['frame']]
            self.assertEqual(v['flow']['oi_direction'],'UNKNOWN')
            self.assertEqual(r['cutoff_ms'],ep['reference_close_ms'])
            self.assertLessEqual(ep['observed_low_close_ms'],r['cutoff_ms'])
            self.assertEqual(r['outcome_close_ms'],r['cutoff_ms']+3*step)
            self.assertLessEqual(r['outcome_close_ms'],p['mid_ms'] if r['split']=='A' else p['end_ms'])
        a=json.loads(Path('research_data/rebound_ema_prospective_541.json').read_text())
        self.assertEqual(len(a['records'])+len(a['failures']),20)
        for r in a['records']:
            step=FRAME_MS[r['frame']]
            self.assertLessEqual(r['oi_capture_cutoff_ms'],r['oi_capture_available_ms'])
            self.assertLessEqual(r['oi_capture_available_ms'],r['captured_ms'])
            self.assertLessEqual(r['ref_ms'],r['captured_ms'])
            self.assertLess(r['captured_ms'],r['ref_ms']+step)
            self.assertEqual(r['due_ms'],r['ref_ms']+3*step)
            self.assertNotIn('outcome',r)
            if r['outcome_status']=='PENDING':
                self.assertEqual(r['context']['episode']['reference_close_ms'],r['ref_ms'])
                self.assertEqual(r['context']['as_of_ms'],r['captured_ms'])
    def test_actual_javascript(self):
        if not shutil.which('node'):self.skipTest('Node unavailable')
        cases=[]
        for seq,oi in [(None,True),(None,False),([BREAK],False)]:
            args=fixture(seq,oi);v=rebound_ema(*args);args[0]['rebound_ema_541']=v;cases.append(args[0])
        driver="""
const fs=require('fs'),vm=require('vm'),cases=JSON.parse(fs.readFileSync(process.argv[2]));
const ctx=vm.createContext({console,document:{getElementById:()=>({addEventListener(){},style:{}}),addEventListener(){},querySelectorAll:()=>[]},window:{},setInterval:()=>0,setTimeout,clearTimeout,AbortController,URLSearchParams,fetch:async()=>({ok:true,json:async()=>({})})});
vm.runInContext(fs.readFileSync(process.argv[3],'utf8'),ctx);
const render=()=>vm.runInContext('reboundEma541(x)',ctx);
for(let i=0;i<cases.length;i++){
 ctx.x=cases[i];const h=render();
 for(const word of (i===2?['다음 봉부터']:['반등과 이평선 함께 확인','EMA20','EMA50','미결제약정(OI)','점수와 진입 기준에는 반영하지 않아요',i===0?'증가':'같은 시각 자료 미확인']))if(!h.includes(word))throw Error('case '+i+' missing '+word+' '+h);
}
ctx.x=cases[0];ctx.x.rebound_ema_541.ema['20'].transition='LOST';if(!render().includes('EMA 근거를 확인하지 못했어요'))throw Error('fake transition accepted');
"""
        for n in ('app.py','badang_dashboard.py'):
            h=next(n.value for n in ast.walk(ast.parse(Path(n).read_text())) if isinstance(n,ast.Constant) and isinstance(n.value,str) and 'function reboundEma541' in n.value)
            js='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',h,re.S))
            with tempfile.TemporaryDirectory() as td:
                p=Path(td);(p/'data.json').write_text(json.dumps(cases));(p/'page.js').write_text(js);(p/'driver.js').write_text(driver)
                r=subprocess.run(['node',str(p/'driver.js'),str(p/'data.json'),str(p/'page.js')],capture_output=True,text=True,timeout=20)
                self.assertEqual(r.returncode,0,n+' '+r.stderr)
if __name__=='__main__':unittest.main()
