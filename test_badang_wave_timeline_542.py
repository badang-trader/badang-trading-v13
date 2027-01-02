import ast,copy,json,re,shutil,subprocess,tempfile,unittest
from pathlib import Path
from badang_decision_427 import FRAME_MS,structure_review
from badang_wave_timeline_542 import chart_frame,wave_timeline
STEP=3600000;START=1800000000000//STEP*STEP
SYM='TESTUSDT'
def fixture(extra=0,monotonic=False):
    pivots=[(0,80),(10,85),(15,80),(25,100),(35,90),(45,110),(52,101),(63,114),(65,116)]
    bars=[]
    for i in range(64+extra):
        if monotonic:v=100+i*.2
        else:
            l,r=next((a,b) for a,b in zip(pivots,pivots[1:]) if a[0]<=i<=b[0])
            v=l[1]+(i-l[0])*(r[1]-l[1])/(r[0]-l[0])
        bars.append([START+i*STEP,v,v+.1,v-.1,v,100])
    end=START+len(bars)*STEP;last=bars[-1][4];bars.append([end,last,last,last,last,0])
    rec={'symbol':SYM,'exchange':'bitget','candles':bars}
    st=structure_review(bars,'1H',end)
    x={'symbol':SYM,'exchange':'bitget','mode':'swing','analysis_as_of_ms':end,'structure_427':{'1H':st},'timeframe_trends':{'1H':'UP'}}
    x['wave_timeline_542']=wave_timeline(x,{'1H':rec},'swing',end)
    return x,rec,end
class Wave542Tests(unittest.TestCase):
 def test_real_current_price_changes_even_if_wave_points_unchanged(self):
    x,r,t=fixture();y,s,u=fixture(1)
    a=x['wave_timeline_542']['frames']['1H'];b=y['wave_timeline_542']['frames']['1H']
    self.assertEqual(a['status'],'AVAILABLE')
    self.assertTrue(a['candidates'],x['structure_427']['1H']['wave'])
    self.assertTrue(b['candidates'])
    self.assertEqual(a['candidates'][0]['points'][-1]['price'],b['candidates'][0]['points'][-1]['price'])
    self.assertNotEqual(a['reference_price'],b['reference_price'])
    self.assertEqual(b['reference_price'],s['candles'][-2][4])
    self.assertEqual(b['reference_close_ms'],u)
    self.assertNotEqual(a['candidates'][0]['observed_extreme'],b['candidates'][0]['observed_extreme'])
    self.assertFalse(b['candidates'][0]['extreme_is_confirmed_pivot'])
 def test_unconfirmed_bar_and_future_no_leak(self):
    x,r,t=fixture();st=x['structure_427']['1H'];old=copy.deepcopy(r);a=chart_frame(r,st,'1H',SYM,t)
    self.assertEqual(r,old)
    r['candles'][-1][1:]=[1,999999,.001,3,9999999]
    self.assertEqual(chart_frame(r,st,'1H',SYM,t),a)
    for p in a['confirmed_points']:self.assertLessEqual(p['confirmed_close_ms'],t)
    self.assertEqual(chart_frame(r,st,'1H',SYM,t+STEP)['status'],'UNAVAILABLE')
    self.assertEqual(chart_frame(dict(r,symbol='OTHERUSDT'),st,'1H',SYM,t)['status'],'UNAVAILABLE')
    bad=copy.deepcopy(st);bad['last_closed_price']+=1
    self.assertEqual(chart_frame(r,bad,'1H',SYM,t)['status'],'UNAVAILABLE')
 def test_reject_tampered_pivots_fallback_still_has_latest(self):
    x,r,t=fixture();s=copy.deepcopy(x['structure_427']['1H'])
    for a in s['wave']['alternatives']:a['pivot_prices'][-1]+=1
    a=chart_frame(r,s,'1H',SYM,t)
    self.assertEqual(a['status'],'AVAILABLE');self.assertEqual(a['candidates'],[]);self.assertTrue(a['candidate_rejections'])
    self.assertEqual(a['reference_price'],r['candles'][-2][4])
 def test_no_candidate_and_score_unchanged(self):
    x,r,t=fixture(monotonic=True);v=x['wave_timeline_542']
    f=v['frames']['1H'];self.assertEqual(f['status'],'AVAILABLE');self.assertFalse(f['candidates'])
    self.assertFalse(f['confirmed_points']);self.assertIsNone(f['current_range'])
    self.assertTrue(all(v[k] is False for k in ('used_in_score','entry_gate_changed','order_authorized','is_probability')))
 def test_replay_summary(self):
    s=json.loads(Path('research_data/wave_timeline_542_summary.json').read_text());c=s['counts']
    self.assertEqual(c['planned'],c['available']+c.get('unavailable',0)+c.get('missing_history',0))
    self.assertGreater(c['same_pivot_changed_close'],0)
    self.assertLessEqual(c['same_pivot_changed_close'],c['consecutive_pairs'])
    for r in s['examples']:self.assertNotEqual(r['previous_close'],r['current_close'])
 def test_ui_on_both_real_pages(self):
    if not shutil.which('node'):self.skipTest('Node unavailable')
    cases=[fixture()[0],fixture(1)[0],fixture(monotonic=True)[0]]
    driver="""
const fs=require('fs'),vm=require('vm'),cases=JSON.parse(fs.readFileSync(process.argv[2]));
const ctx=vm.createContext({console,document:{getElementById:()=>({addEventListener(){},style:{}}),addEventListener(){},querySelectorAll:()=>[]},window:{},setInterval:()=>0,setTimeout,clearTimeout,AbortController,URLSearchParams,fetch:async()=>({ok:true,json:async()=>({})})});
vm.runInContext(fs.readFileSync(process.argv[3],'utf8'),ctx);
for(let i=0;i<cases.length;i++){
 ctx.x=cases[i];const f=vm.runInContext("waveFrame542(x,'1H')",ctx);if(!f)throw Error('valid frame rejected '+i);
 const h=vm.runInContext("waveTimeline542(x)",ctx);
 if(!h.includes('data-current-close="'+f.reference_price+'"')||!h.includes('최신 확정봉'))throw Error('latest price not plotted');
 if(i<2){for(const t of ['1파 종료 후보','2파 종료 후보','진행 중 · 최신 종가','종료 미확정','조건부 피보나치 참고 목표','관측 최고가'])if(!h.includes(t))throw Error('missing '+t+' '+h)}
 else if(!h.includes('현재 파동 번호 미확정'))throw Error('no candidate fallback omitted');
}
ctx.x=cases[0];ctx.x.wave_timeline_542.frames['1H'].reference_price+=1;
if(vm.runInContext("waveFrame542(x,'1H')",ctx)!==null)throw Error('wrong close accepted');
ctx.x=cases[1];ctx.x.wave_timeline_542.frames['1H'].confirmed_points[0].confirmed_close_ms+=3600000;
if(vm.runInContext("waveFrame542(x,'1H')",ctx)!==null)throw Error('fake pivot time accepted');
"""
    for n in ('app.py','badang_dashboard.py'):
        h=next(n.value for n in ast.walk(ast.parse(Path(n).read_text())) if isinstance(n,ast.Constant) and isinstance(n.value,str) and 'function waveTimeline542' in n.value)
        js='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',h,re.S))
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);(p/'data.json').write_text(json.dumps(cases));(p/'page.js').write_text(js);(p/'driver.js').write_text(driver)
            r=subprocess.run(['node',str(p/'driver.js'),str(p/'data.json'),str(p/'page.js')],capture_output=True,text=True,timeout=20)
            self.assertEqual(r.returncode,0,n+' '+r.stderr)
if __name__=='__main__':unittest.main()
