import ast,copy,json,re,shutil,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from test_badang_wave_timeline_542 import fixture,STEP,START
from badang_technical_alignment_543 import technical_alignment,frame_alignment,fib_context,divergence_context
def enriched(monotonic=False):
    x,r,t=fixture(monotonic=monotonic)
    x['technical_alignment_543']=technical_alignment(x,{'1H':r},'swing',t)
    return x,r,t
class Technical543Tests(unittest.TestCase):
 def test_same_reference_and_no_score(self):
    x,r,t=enriched();a=x['technical_alignment_543'];f=a['frames']['1H'];w=x['wave_timeline_542']['frames']['1H']
    self.assertEqual(f['status'],'AVAILABLE');self.assertEqual(f['reference_price'],r['candles'][-2][4]);self.assertEqual(f['reference_close_ms'],t)
    self.assertEqual(f['fibonacci']['end'],w['confirmed_points'][-1])
    for k in ('used_in_score','entry_gate_changed','order_authorized','is_probability'):self.assertIs(a[k],False)
    self.assertEqual(a['frames']['4H']['status'],'UNAVAILABLE')
 def test_stale_tampered_and_unconfirmed(self):
    x,r,t=enriched();a=x['technical_alignment_543'];r['candles'][-1][1:]=[1,99999,.001,2,100]
    self.assertEqual(technical_alignment(x,{'1H':r},'swing',t),a)
    x['wave_timeline_542']['frames']['1H']['confirmed_points'][0]['price']+=1
    self.assertEqual(technical_alignment(x,{'1H':r},'swing',t)['frames']['1H']['status'],'UNAVAILABLE')
 def test_fib_both_directions_and_break(self):
    a={'kind':'L','price':100,'open_ms':1};b={'kind':'H','price':120,'open_ms':2}
    def bar(t,lo,hi):return [t,(lo+hi)/2,hi,lo,(lo+hi)/2,1]
    z=fib_context([a,b],[bar(3,109,115)],110)
    self.assertEqual(z['current_retracement'],.5);self.assertEqual(z['levels'][2]['price'],110)
    z=fib_context([a,b],[bar(3,99,121)],111)
    self.assertEqual(z['origin_status'],'BROKEN');self.assertTrue(z['end_extended'])
    self.assertEqual(z['current_position'],'INSIDE_RANGE') # wick invalidation survives recovered close
    z=fib_context([dict(b,open_ms=1),dict(a,open_ms=2)],[bar(3,99,119)],110)
    self.assertEqual(z['direction'],'DOWN');self.assertEqual(z['levels'][2]['price'],110);self.assertTrue(z['end_extended'])
 def test_divergence_breach_and_age(self):
    bars=[[START+i*STEP,100,102,99,100,1] for i in range(50)]
    def p(i,v,kind):return {'open_ms':bars[i][0],'price':v,'kind':kind,'confirmed_close_ms':bars[i+3][0]+STEP}
    a,b=p(27,100,'L'),p(38,98,'L')
    bars[27][3]=100;bars[38][3]=98
    osc=[50.0]*50;osc[38]=55
    with patch('badang_technical_alignment_543.rsi',return_value=osc):
        d=divergence_context([a,b],bars,STEP,START+50*STEP)[0]
        self.assertEqual(d['indicators'][0]['status'],'UNBROKEN');self.assertEqual(d['indicators'][0]['type'],'REGULAR')
        bars[-1][3]=97
        self.assertEqual(divergence_context([a,b],bars,STEP,START+50*STEP)[0]['indicators'][0]['status'],'BROKEN')
        bars[-1][3]=99
        self.assertEqual(divergence_context([a,b],bars,STEP,START+63*STEP)[0]['indicators'][0]['status'],'OLDER_THAN_FILTER')
 def test_no_pivots(self):
    x,r,t=enriched(True);a=x['technical_alignment_543']['frames']['1H']
    self.assertEqual(a['fibonacci']['status'],'UNAVAILABLE')
    self.assertEqual([q['status'] for q in a['divergences']],['UNAVAILABLE']*2)
 def test_replay(self):
    d=json.loads(Path('research_data/technical_alignment_543_summary.json').read_text());c=d['counts']
    self.assertEqual(c['planned'],c['available']+c.get('missing',0)+c.get('unavailable',0))
    self.assertEqual(c['forming_bar_invariance'],c['available'])
    self.assertGreater(c['same_anchors_changed_position'],0)
    self.assertFalse(d['score_changed'])
 def test_both_ui(self):
    if not shutil.which('node'):self.skipTest('Node unavailable')
    cases=[enriched()[0],enriched(True)[0]]
    driver="""
const fs=require('fs'),vm=require('vm'),cases=JSON.parse(fs.readFileSync(process.argv[2]));
const ctx=vm.createContext({console,document:{getElementById:()=>({addEventListener(){},style:{}}),addEventListener(){},querySelectorAll:()=>[]},window:{},setInterval:()=>0,setTimeout,clearTimeout,AbortController,URLSearchParams,fetch:async()=>({ok:true,json:async()=>({})})});
vm.runInContext(fs.readFileSync(process.argv[3],'utf8'),ctx);
for(const x of cases){ctx.x=x;const a=vm.runInContext("alignedFrame543(x,'1H')",ctx);if(!a)throw Error('valid frame rejected');
 const h=vm.runInContext("technicalAlignment543(x)",ctx);if(!h.includes('data-aligned-close="'+a.reference_price+'"')||!h.includes('RSI·MACD'))throw Error('reference absent');}
ctx.x=cases[0];ctx.x.technical_alignment_543.frames['1H'].fibonacci.levels[0].price+=1;
if(vm.runInContext("alignedFrame543(x,'1H')",ctx)!==null)throw Error('fake fib accepted');
"""
    for f in ('app.py','badang_dashboard.py'):
        h=next(n.value for n in ast.walk(ast.parse(Path(f).read_text())) if isinstance(n,ast.Constant) and isinstance(n.value,str) and 'function technicalAlignment543' in n.value)
        js='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',h,re.S))
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);(p/'cases.json').write_text(json.dumps(cases));(p/'page.js').write_text(js);(p/'driver.js').write_text(driver)
            r=subprocess.run(['node',str(p/'driver.js'),str(p/'cases.json'),str(p/'page.js')],capture_output=True,text=True,timeout=20)
            self.assertEqual(r.returncode,0,f+' '+r.stderr)
if __name__=='__main__':unittest.main()
