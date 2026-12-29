import ast,copy,json,re,shutil,subprocess,tempfile,unittest
from pathlib import Path
from test_badang_ema_context_539 import input_item,page,END
from badang_ema_context_539 import ema_context
from research_ema_level_540 import prefix,START,distance_bucket,summarize
class EMA540Tests(unittest.TestCase):
 def test_causal_prefix(self):
  step=3600000
  rows={START+i*step:[START+i*step,100,101,99,100,1] for i in range(-70,5)}
  a=prefix(rows,'1H',START,64)
  self.assertEqual(a[1][-1][0],START-step)
  rows[START][2]=9999
  self.assertEqual(a,prefix(rows,'1H',START,64))
  del rows[START-step];self.assertIsNone(prefix(rows,'1H',START,64))
 def test_distance_boundary_and_all_outcomes(self):
  self.assertEqual([distance_bucket(d) for d in (0,1,1.01,3,3.01)],['0-1ATR','0-1ATR','1-3ATR','1-3ATR','3+ATR'])
  rows=[dict(overlap=True,side='SUPPORT',split='A',distance_bucket='0-1ATR',grade='STRONG',status=s) for s in ('UNTOUCHED','HELD_AT_3','BREAK_CLOSE','INSIDE_AT_3')]
  self.assertEqual(sum(summarize(rows)['ALL/YES'].values()),4)
 def test_ui_slope_exact_match_and_invalid(self):
  if not shutil.which('node'):self.skipTest('Node unavailable')
  x,d=input_item();r=ema_context(x,d,'swing',END,page);v=r['frames']['1H']['values']['365'];p=v['price']
  z={'ordinal':1,'low':p-.0001,'high':p+.0001}
  x['reversal_path_514']={'status':'AVAILABLE','score_is_probability':False,'history_timeframe':'1H','reference_close_ms':END,'reference_price':200,'paths':[{'direction':'DOWN','zones':[{'low':z['low'],'high':z['high']}]}]}
  x['level_rank_538']={'version':'5.38','status':'AVAILABLE','used_in_score':False,'entry_gate_changed':False,'order_authorized':False,'is_probability':False,'source_exchange':'bitget','ranking_basis':'CONFIRMED_MULTIFRAME_NO_DISTANCE','lookback_bars':160,'reference_frame':'1H','reference_close_ms':END,'reference_price':200,'required_frames':['1H','4H','1D'],'verified_frames':['1H','4H','1D'],'complete_coverage':True,'groups':{'paths':{'SUPPORT':{'zones':[z]}}}}
  x['ema_context_539']=ema_context(x,d,'swing',END,page)
  driver="""
const fs=require('fs'),vm=require('vm'),payload=JSON.parse(fs.readFileSync(process.argv[2]));
const ctx=vm.createContext({x:payload.x,z:payload.z,console,document:{getElementById:()=>({addEventListener(){},style:{}}),addEventListener(){},querySelectorAll:()=>[]},window:{},setInterval:()=>0,setTimeout,clearTimeout,AbortController,URLSearchParams,fetch:async()=>({ok:true,json:async()=>({})})});
vm.runInContext(fs.readFileSync(process.argv[3],'utf8'),ctx);
const render=()=>vm.runInContext("emaOverlap539(x,'paths','SUPPORT',z)",ctx);
const a=render(),s=payload.x.ema_context_539.frames['1H'].values['365'].slope_5bar_pct,dir=s>0?'상승':s<0?'하락':'보합';
if(!a.includes('EMA 365 '+dir)||!a.includes('점수에는 더하지 않아요')||!a.includes('최근 5개 확정봉'))throw Error('missing slope evidence '+a);
const matches=ctx.x.ema_context_539.overlaps.paths.SUPPORT[0].matches;
const first=matches[0];matches.push(first,null);if(render()!==a)throw Error('duplicate or null rendered');
ctx.x.ema_context_539.overlaps.paths.SUPPORT[0].matches=[{...first,price:first.price+1}];if(render()!=='')throw Error('false match accepted');
"""
  for name in ('app.py','badang_dashboard.py'):
   h=next(n.value for n in ast.walk(ast.parse(Path(name).read_text())) if isinstance(n,ast.Constant) and isinstance(n.value,str) and 'function emaData539' in n.value)
   js='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',h,re.S))
   with tempfile.TemporaryDirectory() as td:
    p=Path(td);(p/'data.json').write_text(json.dumps({'x':x,'z':z}));(p/'page.js').write_text(js);(p/'driver.js').write_text(driver)
    result=subprocess.run(['node',str(p/'driver.js'),str(p/'data.json'),str(p/'page.js')],capture_output=True,text=True,timeout=20)
    self.assertEqual(result.returncode,0,name+' '+result.stderr)
if __name__=='__main__':unittest.main()
