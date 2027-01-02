import unittest,copy,ast,json,re,subprocess,tempfile
from pathlib import Path
from badang_swing_context_555 import swing_context,HOUR,FRAMES
from test_wave_validity_553 import fixture,ASOF,bar
import research_swing_pullback_552 as prior
from verify_wave_validity_553 import records

def example():
    src=prior.read_gz(Path('research_data/swing_pullback_552_sources_A.json.gz'))
    idx={tf:prior.verified_index(src['sources']['BTCUSDT/'+tf],'A','BTCUSDT',tf) for tf in FRAMES}
    a=1793761200000
    x,f=records(idx,'BTCUSDT',a)
    x.update(analysis_reference_price=x['structure_427']['1H']['last_closed_price'],technical_side='LONG')
    return x,f,a

class Context555Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.x,cls.f,cls.a=example()
    def test_exact_live_reference_and_nonmutating(self):
        x,f,a=copy.deepcopy((self.x,self.f,self.a));before=copy.deepcopy((x,f))
        r=swing_context(x,f,'swing',a)
        self.assertEqual(r['status'],'AVAILABLE');self.assertEqual((x,f),before)
        self.assertEqual(r['prior4_price']['last_close_price'],x['analysis_reference_price'])
        self.assertFalse(r['used_in_score']);self.assertFalse(r['is_probability'])
        self.assertFalse(r['performance_validated']);self.assertFalse(r['entry_gate_changed']);self.assertFalse(r['order_authorized'])
    def test_forming_bar_invariance(self):
        x,f,a=copy.deepcopy((self.x,self.f,self.a));r=swing_context(x,f,'swing',a)
        for tf in FRAMES:
            b=f[tf]['candles'][-1];f[tf]['candles'][-1]=(b[0],100,99999999,.0001,200,999999)
        self.assertEqual(r,swing_context(x,f,'swing',a))
    def test_short_history_partial_not_confident_alignment(self):
        x,f,a=copy.deepcopy((self.x,self.f,self.a));f['4H']['candles']=f['4H']['candles'][-206:]
        r=swing_context(x,f,'swing',a);self.assertEqual(r['status'],'PARTIAL')
        self.assertEqual(r['ema_alignment'],'UNAVAILABLE')
        self.assertEqual(r['frames']['4H']['reason'],'INSUFFICIENT_260_CLOSED_BARS')
        self.assertEqual(r['prior4_price']['status'],'AVAILABLE')
    def test_parent_price_mismatch(self):
        x,f,a=copy.deepcopy((self.x,self.f,self.a));b=list(f['1D']['candles'][-2]);b[2]*=2;f['1D']['candles'][-2]=b
        r=swing_context(x,f,'swing',a)
        self.assertEqual(r['frames']['1D']['reason'],'PARENT_CHILD_UNVERIFIED')
        self.assertEqual(r['ema_alignment'],'UNAVAILABLE')
    def test_stale_wrong_symbol_or_analysis_reference(self):
        x,f,a=copy.deepcopy((self.x,self.f,self.a));f['1H']['symbol']='WRONGUSDT'
        self.assertEqual(swing_context(x,f,'swing',a)['status'],'UNAVAILABLE')
        x,f,a=copy.deepcopy((self.x,self.f,self.a));x['analysis_reference_price']+=1
        self.assertEqual(swing_context(x,f,'swing',a)['status'],'UNAVAILABLE')
        self.assertEqual(swing_context(self.x,self.f,'swing',self.a+HOUR)['status'],'UNAVAILABLE')
    def test_mode_guard(self):
        self.assertEqual(swing_context(self.x,self.f,'scalp',self.a)['status'],'NOT_APPLICABLE')
    def test_both_dashboard_render_and_stale_payload(self):
        x,f,a=copy.deepcopy((self.x,self.f,self.a));x['swing_context_555']=swing_context(x,f,'swing',a)
        # Actual frozen archived data, not manufactured browser evidence.
        driver="""
const fs=require('fs'),vm=require('vm'),item=JSON.parse(fs.readFileSync(process.argv[2]));
const ctx=vm.createContext({console,document:{getElementById:()=>({addEventListener(){},style:{}}),addEventListener(){},querySelectorAll:()=>[]},window:{},setInterval:()=>0,setTimeout,clearTimeout,AbortController,URLSearchParams,fetch:async()=>({ok:true,json:async()=>({})})});
vm.runInContext(fs.readFileSync(process.argv[3],'utf8'),ctx);ctx.x=item;
if(!vm.runInContext('swingContextData555(x)',ctx))throw Error('valid frame rejected');
const h=vm.runInContext('swingContext555(x)',ctx);
for(const s of ['스윙 방향 교차 점검','직전 4시간 실제 가격','260개 확정봉','점수·진입 조건·승률 추정에 반영하지 않아요'])if(!h.includes(s))throw Error('missing '+s);
if(item.swing_context_555.candidate_conflicts.length&&!h.includes('현재 기술적 후보와 반대인 근거'))throw Error('missing warning');
ctx.x.swing_context_555.frames['1D'].reference_close_ms-=86400000;
if(vm.runInContext('swingContextData555(x)',ctx)!==null||!vm.runInContext('swingContext555(x)',ctx).includes('확정봉 근거 확인 불가'))throw Error('stale accepted');
ctx.x.mode='scalp';if(vm.runInContext('swingContext555(x)',ctx)!=='')throw Error('scalp changed');
"""
        for name in ('app.py','badang_dashboard.py'):
            src=Path(name).read_text()
            html=next(n.value for n in ast.walk(ast.parse(src)) if isinstance(n,ast.Constant) and isinstance(n.value,str) and 'function swingContext555' in n.value)
            self.assertIn('${summaryAudit521(x)}${swingContext555(x)}',html)
            scripts='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',html,re.S))
            with tempfile.TemporaryDirectory() as td:
                p=Path(td);(p/'item.json').write_text(json.dumps(x));(p/'page.js').write_text(scripts);(p/'driver.js').write_text(driver)
                r=subprocess.run(['node',str(p/'driver.js'),str(p/'item.json'),str(p/'page.js')],capture_output=True,text=True,timeout=20)
                self.assertEqual(r.returncode,0,name+' '+r.stderr)
if __name__=='__main__':unittest.main()
