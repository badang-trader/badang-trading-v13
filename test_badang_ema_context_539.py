import ast,copy,json,re,shutil,subprocess,tempfile,unittest
from pathlib import Path
from badang_ema_context_539 import ema_context,extend,metrics,TARGET
from badang_decision_427 import FRAME_MS
from test_badang_level_rank_538 import swing_fixture
END=1800000000000//86400000*86400000+57600000
SYMBOL='TESTUSDT'
def bar(t,tf):
    # Smooth changing prices, independently reproducible by absolute timestamp.
    p=100+(t//FRAME_MS[tf])%1000*.01
    return (t,p,p+1,p-1,p,100.)
def record(tf,count):
    step=FRAME_MS[tf]
    return {'symbol':SYMBOL,'exchange':'bitget','candles':[list(bar(END-i*step,tf)) for i in range(count,-1,-1)]}
def page(s,tf,cursor):
    step=FRAME_MS[tf]
    return [list(bar(cursor-step*i,tf)) for i in range(200,0,-1)]
def input_item(count=349):
    x={'symbol':SYMBOL,'exchange':'bitget','mode':'swing','analysis_as_of_ms':END,
       'combined_score_524':{'score':91},'reversal_path_514':{}}
    d={tf:record(tf,count) for tf in ('1H','4H','1D')}
    return x,d
class EMA539Tests(unittest.TestCase):
    def test_extension_and_no_mutation(self):
        x,d=input_item();old=copy.deepcopy((x,d))
        result=ema_context(x,d,'swing',END,page)
        self.assertEqual(result['status'],'AVAILABLE')
        for c in result['frames'].values():
            self.assertEqual(c['closed_bar_count'],TARGET);self.assertEqual(c['added_count'],191)
            self.assertEqual(c['ready_periods'],[20,50,120,200,365])
            self.assertIsNotNone(c['values']['365']['slope_5bar_pct'])
            self.assertEqual(c['reference_close_ms'],END);self.assertEqual(c['pages'],1)
        self.assertEqual((x,d),old)
        for k in ('used_in_score','entry_gate_changed','order_authorized','is_probability'):self.assertIs(result[k],False)
    def test_partial_available_and_failure(self):
        x,d=input_item()
        def fail(*a):raise TimeoutError()
        r=ema_context(x,d,'swing',END,fail)
        for c in r['frames'].values():
            self.assertEqual(c['history_status'],'HISTORY_REQUEST_FAILED')
            self.assertEqual(c['ready_periods'],[20,50,120,200]);self.assertEqual(c['missing_periods'],[365])
            self.assertIn(c['array'],('BULLISH','BEARISH','MIXED'))
            self.assertEqual(c['spread']['periods'],[20,50,120,200])
    def test_gap_conflict_invalid_future_reject(self):
        bars=[bar(END-i*3600000,'1H') for i in range(349,0,-1)]
        for fn,why in [
            (lambda s,t,c:page(s,t,c)[:-1],'HISTORY_GAP'),
            (lambda s,t,c:page(s,t,c)+[[c+3600000,1,2,.5,1,100]],'INVALID_HISTORY_PAGE'),
            (lambda s,t,c:[[c,1,2,.5,1,100]]+page(s,t,c)[:-1],'INVALID_HISTORY_PAGE')]:
            series,pages,status=extend(bars,'1H',SYMBOL,fn)
            self.assertEqual(series,bars);self.assertEqual(status,why)
    def test_partial_valid_prefix_then_gap(self):
        bars=[bar(END-i*3600000,'1H') for i in range(349,0,-1)]
        def gap(s,t,c):return [b for b in page(s,t,c) if b[0]!=c-4*3600000]
        series,pages,status=extend(bars,'1H',SYMBOL,gap)
        self.assertEqual(len(series),352);self.assertEqual(series[-349:],bars);self.assertEqual(status,'HISTORY_GAP')
    def test_365_value_but_five_bar_slope_unavailable(self):
        b=[bar(END-i*3600000,'1H') for i in range(365,0,-1)]
        m=metrics(b);self.assertIsNotNone(m['values']['365'])
        self.assertIsNone(m['values']['365']['slope_5bar_pct']);self.assertNotIn(365,m['spread']['periods'])
    def test_disposable_ignored_and_source_guard(self):
        x,d=input_item();a=ema_context(x,d,'swing',END,page)
        d['1H']['candles'][-1][1:]=[1,10000,.1,2,999999]
        self.assertEqual(ema_context(x,d,'swing',END,page),a)
        d['1H']['symbol']='OTHERUSDT';r=ema_context(x,d,'swing',END,page)
        self.assertEqual(r['frames']['1H']['status'],'UNAVAILABLE')
    def test_overlap_exact_range(self):
        x,d=input_item();base=ema_context(x,d,'swing',END,page)
        v=base['frames']['1H']['values']['365']['price'];lo=v-.001;hi=v+.001
        z={'ordinal':1,'low':lo,'high':hi}
        x['reversal_path_514']={'reference_close_ms':END,'reference_price':200,'paths':[{'direction':'DOWN','zones':[{'low':lo,'high':hi}]}]}
        x['level_rank_538']={'version':'5.38','status':'AVAILABLE','used_in_score':False,'source_exchange':'bitget',
                         'reference_close_ms':END,'reference_price':200,'groups':{'paths':{'SUPPORT':{'zones':[z]}}}}
        r=ema_context(x,d,'swing',END,page)
        matches=r['overlaps']['paths']['SUPPORT'][0]['matches']
        self.assertIn({'frame':'1H','period':365,'price':v,'reference_close_ms':END},matches)
        self.assertTrue(all(lo<=q['price']<=hi for q in matches))
    def test_real_scripts_partial_and_complete(self):
        if not shutil.which('node'):self.skipTest('Node unavailable')
        x,d=input_item();complete=copy.deepcopy(x);complete['ema_context_539']=ema_context(x,d,'swing',END,page)
        partial=copy.deepcopy(x);partial['ema_context_539']=ema_context(x,d,'swing',END,lambda *a:[])
        driver="""
const fs=require('fs'),vm=require('vm');
const cases=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const ctx=vm.createContext({console,document:{getElementById:()=>({addEventListener(){},style:{}}),addEventListener(){},querySelectorAll:()=>[]},window:{},setInterval:()=>0,setTimeout,clearTimeout,AbortController,URLSearchParams,fetch:async()=>({ok:true,json:async()=>({})})});
vm.runInContext(fs.readFileSync(process.argv[3],'utf8'),ctx);
for(let i=0;i<cases.length;i++){
 ctx.x=cases[i];const h=vm.runInContext('emaSummary539(x)',ctx);
 for(const s of (i===0?['5개 EMA','확정봉 540개','EMA 365']:['확인된 4개 EMA','EMA365 미확인','최소 365봉 필요']))if(!h.includes(s))throw Error('missing '+s);
 if(h.includes('확정봉 자료 미확인'))throw Error('valid data rejected');
}
ctx.x.ema_context_539.frames['1H'].values['20'].price=0;
if(vm.runInContext("emaFrame539(x,'1H')",ctx)!==null)throw Error('invalid EMA accepted');
"""
        for name in ('app.py','badang_dashboard.py'):
            h=next(n.value for n in ast.walk(ast.parse(Path(name).read_text())) if isinstance(n,ast.Constant) and isinstance(n.value,str) and 'function emaData539' in n.value)
            js='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',h,re.S))
            with tempfile.TemporaryDirectory() as td:
                p=Path(td);(p/'case.json').write_text(json.dumps([complete,partial],sort_keys=True));(p/'page.js').write_text(js);(p/'driver.js').write_text(driver)
                run=subprocess.run(['node',str(p/'driver.js'),str(p/'case.json'),str(p/'page.js')],capture_output=True,text=True,timeout=20)
                self.assertEqual(run.returncode,0,name+' '+run.stderr)
if __name__=='__main__':unittest.main()
