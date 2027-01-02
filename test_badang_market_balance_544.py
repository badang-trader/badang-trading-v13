import ast,copy,json,re,shutil,subprocess,tempfile,unittest
from pathlib import Path
from test_badang_wave_timeline_542 import fixture,STEP
from badang_ema_context_539 import ema_context
from badang_technical_alignment_543 import technical_alignment
from badang_market_balance_544 import exact_oi,market_balance
def enriched():
    x,r,t=fixture();frame={'1H':r}
    x['technical_alignment_543']=technical_alignment(x,frame,'swing',t)
    x['ema_context_539']=ema_context(x,frame,'swing',t,lambda *a:[])
    direct={'1h':{t-i*STEP:100+i for i in range(5)}}
    x['market_balance_544']=market_balance(x,frame,'swing',t,direct,direct)
    return x,r,t,direct
class Market544Tests(unittest.TestCase):
 def test_no_stale_oi_or_archive_only(self):
    end=1800000000000//STEP*STEP;start=end-STEP
    old={'1h':{start:100,start-STEP:99}}
    e=exact_oi(old,old,start,end,end)
    self.assertEqual(e['reason'],'LATEST_BUCKET_MISSING');self.assertIsNone(e['evidence']);self.assertEqual(e['latest_compatible_end_ms'],start)
    self.assertEqual(exact_oi({}, {'1h':{start:100,end:101}},start,end,end)['reason'],'NO_VERIFIED_SERIES')
    self.assertEqual(exact_oi({'1h':{start:100,end:101}}, {},start,end,end-1)['reason'],'INVALID_INTERVAL')
 def test_exact_same_series_conflict_and_4h_for_day(self):
    end=1800000000000//STEP*STEP;start=end-STEP
    d={'1h':{start:100,end:101},'15m':{start:100,end:102}}
    self.assertEqual(exact_oi(d,d,start,end,end)['reason'],'CONFLICTING_VERIFIED_SERIES')
    # UTC-16h daily candle boundaries are not aligned to midnight OI daily buckets.
    day=86400000;end=end//day*day+16*STEP;start=end-day
    d={'4h':{start:100,end:101},'1d':{start-16*STEP:100,end-16*STEP:101}}
    self.assertEqual(exact_oi(d,d,start,end,end)['evidence']['source_period'],'4h')
 def test_archive_extension_requires_two_matching_points(self):
    end=1800000000000//STEP*STEP;start=end-4*STEP
    d={'1h':{end:120,end-STEP:115}};m={'1h':{start:100,**d['1h']}}
    x=exact_oi(d,m,start,end,end);self.assertEqual(x['evidence']['source'],'ARCHIVE_SUPPLEMENTED')
    self.assertEqual(x['evidence']['oi_change_pct'],20)
    self.assertEqual(exact_oi({'1h':{end:120}},m,start,end,end)['reason'],'EXACT_START_MISSING')
    m['1h'][end]=121
    self.assertEqual(exact_oi(d,m,start,end,end)['reason'],'ARCHIVE_CONFLICT')
 def test_same_close_and_partial_missing(self):
    x,r,t,d=enriched();root=x['market_balance_544'];f=root['frames']['1H']
    self.assertEqual(f['status'],'AVAILABLE');self.assertEqual(f['reference_price'],r['candles'][-2][4]);self.assertEqual(f['oi_available_windows'],2)
    self.assertEqual([w['bar_count'] for w in f['windows']],[1,4]);self.assertEqual(f['ema']['status'],'AVAILABLE')
    self.assertNotIn('OI',f['directions']);self.assertTrue(all(root[k] is False for k in ('used_in_score','entry_gate_changed','order_authorized','is_probability')))
    z=market_balance(x,{'1H':r},'swing',t,{}, {})['frames']['1H']
    self.assertEqual(z['status'],'AVAILABLE');self.assertEqual(z['oi_available_windows'],0)
    self.assertEqual(z['directions'],f['directions'])
 def test_tampering_and_forming_bar(self):
    x,r,t,d=enriched();a=x['market_balance_544'];r['candles'][-1][1:]=[1,99999,.001,2,100]
    self.assertEqual(market_balance(x,{'1H':r},'swing',t,d,d),a)
    y=copy.deepcopy(x);y['ema_context_539']['frames']['1H']['values']['20']['chart_trace'][-2]['price']+=10
    v=market_balance(y,{'1H':r},'swing',t,d,d)['frames']['1H'];self.assertNotIn('20',v['ema']['values'])
    y=copy.deepcopy(x);y['structure_427']['1H']['atr14']+=1
    self.assertEqual(market_balance(y,{'1H':r},'swing',t,d,d)['frames']['1H']['status'],'UNAVAILABLE')
 def test_actual_replay(self):
    q=json.loads(Path('research_data/market_balance_544_summary.json').read_text());c=q['counts']
    self.assertEqual(c['planned'],c['available']+c.get('missing_history',0)+c.get('unavailable',0))
    self.assertEqual(c['forming_bar_invariance'],c['available'])
    self.assertEqual(c['windows'],sum(v for k,v in c.items() if k.startswith('oi_')))
    self.assertGreater(c['oi_DIRECT'],0);self.assertGreater(c['oi_LATEST_BUCKET_MISSING'],0)
    self.assertFalse(q['score_changed'])
 def test_both_ui(self):
    if not shutil.which('node'):self.skipTest('Node unavailable')
    x,r,t,d=enriched();no=copy.deepcopy(x);no['market_balance_544']=market_balance(no,{'1H':r},'swing',t,{}, {})
    driver="""
const fs=require('fs'),vm=require('vm'),cases=JSON.parse(fs.readFileSync(process.argv[2]));
const ctx=vm.createContext({console,document:{getElementById:()=>({addEventListener(){},style:{}}),addEventListener(){},querySelectorAll:()=>[]},window:{},setInterval:()=>0,setTimeout,clearTimeout,AbortController,URLSearchParams,fetch:async()=>({ok:true,json:async()=>({})})});
vm.runInContext(fs.readFileSync(process.argv[3],'utf8'),ctx);
for(const x of cases){ctx.x=x;const a=vm.runInContext("balanceFrame544(x,'1H')",ctx);if(!a)throw Error('valid frame rejected');
 const h=vm.runInContext("marketBalance544(x)",ctx);if(!h.includes('data-balance-close="'+a.reference_price+'"')||!h.includes('상승 근거:')||!h.includes('하락 근거:'))throw Error('reference absent');
 if(a.oi_available_windows===0&&!h.includes('검증된 OI 자료 없음'))throw Error('missing OI not explained');
}
ctx.x=cases[0];ctx.x.market_balance_544.frames['1H'].windows[0].oi.evidence.end_ms-=3600000;
if(vm.runInContext("balanceFrame544(x,'1H')",ctx)!==null)throw Error('stale OI accepted');
"""
    for f in ('app.py','badang_dashboard.py'):
        h=next(n.value for n in ast.walk(ast.parse(Path(f).read_text())) if isinstance(n,ast.Constant) and isinstance(n.value,str) and 'function marketBalance544' in n.value)
        js='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',h,re.S))
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);(p/'cases.json').write_text(json.dumps([x,no]));(p/'page.js').write_text(js);(p/'driver.js').write_text(driver)
            r=subprocess.run(['node',str(p/'driver.js'),str(p/'cases.json'),str(p/'page.js')],capture_output=True,text=True,timeout=20)
            self.assertEqual(r.returncode,0,f+' '+r.stderr)
if __name__=='__main__':unittest.main()
