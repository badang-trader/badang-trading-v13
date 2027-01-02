"""Run the complete shipped page scripts, without injecting application helpers.
Regression for the 5.29 root-page esc ReferenceError on real reaction states.
The HTTP responses are deterministic fixtures; no network or actual orders.
"""
import ast,json,re,shutil,subprocess,tempfile,unittest
from pathlib import Path
from test_badang_price_reaction_529 import contact

ROOT=Path(__file__).resolve().parent
DRIVER=r"""
const fs=require('fs'),vm=require('vm');
const cases=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const source=fs.readFileSync(process.argv[3],'utf8');
const isRoot=process.argv[4]==='root';
(async()=>{
 for(const x of cases){
  for(const single of [true,false]){
   const vals={symbol:x.symbol.replace(/USDT$/,''),filter:'ALL',mode:x.mode,limit:'1'};
   const nodes=new Map(),requests=[];
   const document={getElementById(id){
     if(!nodes.has(id))nodes.set(id,{value:vals[id]||'',style:{},disabled:false,addEventListener(){},
       replaceChildren(){this.innerHTML=''},innerHTML:'',textContent:''});
     return nodes.get(id);
    },addEventListener(){},querySelectorAll(){return []}};
   const response={results:[x],errors:[],technical_candidates:[{symbol:x.symbol}],next_offset:1,total:1};
   const ctx=vm.createContext({document,window:{innerHeight:900},console,AbortController,URLSearchParams,
     fetch:async(url)=>{requests.push(url);return {ok:true,json:async()=>response}},
     setTimeout,clearTimeout,setInterval:()=>0});
   // Real delivered JS: no injected e/esc or analysis functions.
   vm.runInContext(source,ctx);
   const action=isRoot?'start('+single+')':'load(false,'+JSON.stringify(single?x.symbol:'')+')';
   await vm.runInContext(action,ctx);
   const msg=document.getElementById('status').textContent;
   const markup=document.getElementById(isRoot?'results':'cards').innerHTML;
   if(/오류|실패:/.test(msg)||!markup.includes(x.symbol)||!markup.includes('종합 후보점수'))
     throw Error(x.symbol+' '+action+': '+msg+' / '+markup.slice(0,120));
   const show=x.rebound_532?.status==='AVAILABLE'&&x.rebound_532.order_authorized===false;
   const active=x.price_reaction_529.status==='AVAILABLE'&&!show;
   if(markup.includes('최근 지지·저항 반응')!==active)throw Error('reaction visibility: '+x.symbol);
   if(!markup.includes('미결제약정(OI)'))throw Error('OI display lost');
   if(markup.includes('반등 분석 ·')!==show)throw Error('rebound visibility: '+x.symbol);
   if(show)for(const label of ['저점 이후 반등했지만','저점 봉 마감 이후','OI +1.25%','거래량 1.40배','롱·숏 주체를 단정할 수 없어요'])
     if(!markup.includes(label))throw Error('rebound label missing: '+label);
   if(show&&x.rebound_alignment_535?.status==='AVAILABLE'){
     for(const label of ['반등 근거 함께 보기','저점 이후 확정봉 3개가 아직 안 지났어요','열린 계약 규모 증가','평소보다 많음'])
       if(!markup.includes(label))throw Error('alignment label missing: '+label);
   }
   if(x.symbol==='BTCUSDT'){
     for(const label of ['반등 구조 다시 확인','별도의 지지 반응이 2번','지지 가격대 아래에서 마감'])
       if(!markup.includes(label))throw Error('5.37 evidence missing: '+label);
   }else if(markup.includes('반등 구조 다시 확인'))throw Error('5.37 evidence leaked');
   if(x.oi_archive_536?.status==='AVAILABLE'){
     for(const label of ['OI 확인 상태 (1시간 기준)','직접 확인 29개','보관 40개','보완 가능 11개','자동 연속 수집은 아직 연결하지 않았고'])
       if(!markup.includes(label))throw Error('archive label missing: '+label);
     if(x.symbol==='BTCUSDT'&&!markup.includes('부족했던 OI를 동일 시간대의 검증된 보관 자료로 보완했어요.'))throw Error('archive source missing');
     if(x.symbol==='ETHUSDT'&&!markup.includes('반등 구간이 확인되면 같은 시간의 OI를 비교해요.'))throw Error('archive missing episode');
   }
   const level=x.level_strength_533?.status==='AVAILABLE';
   if(markup.includes('중요 지지·저항 한눈에')!==level)throw Error('level ranking visibility: '+x.symbol);
   if(level)for(const label of ['강한 지지 후보','가장 가까운 가격대','별도 반등','근거 적음','분석 용어 쉽게 보기'])
     if(!markup.includes(label))throw Error('level label missing: '+label);
   const distance=x.level_context_534?.status==='AVAILABLE';
   if(markup.includes('평소 1시간봉 움직임의 약 2.0배 거리')!==distance)throw Error('distance display mismatch');
   if(distance)for(const label of ['평소 1시간봉 움직임의 약 0.5배 거리','지지 근거를 다시 확인','최근 별도 반응:'])
     if(!markup.includes(label))throw Error('distance context missing: '+label);
   for(const label of ['가격 기준:','확정봉 기준 100 USDT','한국시간','기준가보다 2.00% 위','기준가보다 2.00% 아래','실시간 가격과 청산가는 거래소에서 별도로 확인'])
     if(!markup.includes(label))throw Error('reference/price distance missing: '+label);
   if(!requests[0]||!requests[0].includes('/api/v13-scan?')||
      (single&&!requests[0].includes('symbol='+x.symbol)))throw Error('search request mismatch');
   if(document.getElementById(isRoot?'single':'search-button').disabled)throw Error('controls not restored');
  }
 }
})().catch(err=>{console.error(err);process.exitCode=1});
"""
class SearchRenderRegressionTests(unittest.TestCase):
    def run_page(self,name,kind):
        if not shutil.which('node'):self.skipTest('Node unavailable')
        source=(ROOT/name).read_text(encoding='utf-8')
        html=next(n.value for n in ast.walk(ast.parse(source)) if isinstance(n,ast.Constant) and isinstance(n.value,str) and 'function reaction529' in n.value)
        js='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',html,re.S))
        cases=[]
        for symbol,side,state,closes in [('BTCUSDT','SUPPORT',None,(100,)),('STRKUSDT','RESISTANCE',None,(100,)),
                ('ETHUSDT','SUPPORT','INSIDE_CLOSE',()),('XRPUSDT','RESISTANCE',None,(100,))]:
            x=contact(side,state,closes);x['symbol']=symbol;x['technical_candidate']=True
            if symbol=='XRPUSDT':x['price_reaction_529'].update(status='AMBIGUOUS',event=None)
            if symbol in ('BTCUSDT','STRKUSDT'):
                end=x['price_story_528']['current']['reference_close_ms'];step=3600000
                x['rebound_532']={'version':'5.32','status':'AVAILABLE','source_exchange':'bitget',
                    'used_in_score':False,'entry_gate_changed':False,'order_authorized':symbol=='STRKUSDT',
                    'episode':{'stage':'BOUNCE_BELOW_SUPPORT','frame':'1H','lower':101,'upper':102,
                        'event_close_ms':end-2*step,'reference_close_ms':end,'reference_price':100,
                        'observed_low':96,'observed_low_close_ms':end-step,'low_candle_close':98,
                        'from_low_pct':4.16667,'later_closed_bars':2,'historical_band_not_current_level':True},
                    'flow':{'status':'ALIGNED_CONTEXT_AVAILABLE','source_exchange':'bitget','used_in_score':False,
                        'basis':'LOW_CANDLE_CLOSE_TO_LATEST_CLOSE','start_ms':end-step,'end_ms':end,
                        'price_frame':'1H','price_change_pct':2.0408,'oi_change_pct':1.25,
                        'oi_value_kind':'LAST_OBSERVATION_WITHIN_BUCKET','volume_ratio':1.4}}
            if symbol=='BTCUSDT':
                r=x['rebound_532'];e=r['episode'];f=r['flow']
                al={k:e[k] for k in ('stage','frame','lower','upper','reference_close_ms','reference_price','observed_low_close_ms','observed_low','event_close_ms')}
                x['rebound_alignment_535']={'version':'5.35','status':'AVAILABLE','source_exchange':'bitget',
                    'used_in_score':False,'entry_gate_changed':False,'order_authorized':False,'is_probability':False,
                    'episode':al,'context_state':'PRICE_RECOVERY_PARTIAL',
                    'flow':dict(f,start_close=98,end_close=100,price_direction='UP',oi_direction='UP',volume_context='ABOVE'),
                    'divergence':{'status':'PIVOT_PENDING','used_in_score':False,'indicators':[],'opposing_indicators':[],
                        'observed_low_open_ms':e['observed_low_close_ms']-3600000,'observable_close_ms':None}}
                x['rebound_quality_537']={'version':'5.37','status':'AVAILABLE','source_exchange':'bitget',
                    'used_in_score':False,'entry_gate_changed':False,'order_authorized':False,'is_probability':False,
                    'episode':al,'prior':{'label':'PRIOR_REPEATED','known_at_ms':end-16*step,
                        'pre_event_end_ms':end-3*step,'lookback_bars':64,'separate_reactions':2,
                        'last_reaction_close_ms':end-5*step,'last_break_close_ms':None,'same_frame_only':True,
                        'historical_band_not_current_level':True},
                    'recovery':{'label':'BELOW_BAND','above_band_now':False,'separate_contacts':0}}
                end=x['price_story_528']['current']['reference_close_ms']
                p=lambda lo,hi:{'low':lo,'high':hi,'center':(lo+hi)/2,'expected_score':50,
                    'change_pct':lo-100,'invalidation':lo-1,'reasons':['확정봉 저점'],'target_ladder':[]}
                a,b=p(95,96),p(98,99)
                x['reversal_path_514']={'status':'AVAILABLE','score_is_probability':False,
                    'history_timeframe':'1H','reference_price':100,'reference_close_ms':end,'atr14_wilder':2,
                    'history':[{'price':100}],'valid_frames':['1H','4H','1D'],'required_frames':['1H','4H','1D'],
                    'paths':[{'direction':'DOWN','zones':[a,b]}]}
                best={'side':'SUPPORT','low':95,'high':96,'grade':'STRONG','position':'EXPECTED_SIDE',
                    'pivot_frames':['1H','4H'],'separate_reactions':2,'distance_pct':4,'last_reaction_ms':end-3600000}
                near={'side':'SUPPORT','low':98,'high':99,'grade':'LIMITED','position':'EXPECTED_SIDE',
                    'pivot_frames':[],'separate_reactions':0,'distance_pct':1}
                x['level_strength_533']={'version':'5.33','status':'AVAILABLE','source_exchange':'bitget',
                    'used_in_score':False,'entry_gate_changed':False,'order_authorized':False,'is_probability':False,
                    'lookback_bars':96,'reference_price':100,'reference_frame':'1H','reference_close_ms':end,
                    'verified_frames':['1H','4H','1D'],'complete_coverage':True,
                    'sides':{'SUPPORT':{'zones':[near,best],'nearest':near,'best':best},'RESISTANCE':{'zones':[]}}}
                from badang_level_context_534 import level_context
                x['level_context_534']=level_context(x)
                self.assertEqual(x['level_context_534']['status'],'AVAILABLE')
            if symbol in ('BTCUSDT','ETHUSDT'):
                e=x.get('rebound_532',{}).get('episode',{})
                end=x['price_story_528']['current']['reference_close_ms']
                x['oi_archive_536']={'version':'5.36','status':'AVAILABLE','symbol':symbol,'source_exchange':'bitget',
                    'as_of_ms':end,'archive_status':'AVAILABLE','continuous_collection':False,'storage_kind':'VERSIONED_REPOSITORY_SNAPSHOT',
                    'used_in_score':False,'entry_gate_changed':False,'order_authorized':False,
                    'periods':{'1h':{'status':'ARCHIVE_EXTENDED','direct_count':29,'archive_count':40,
                    'added_count':11,'matching_overlap':29,'conflicting_overlap':0}}}
                if symbol=='BTCUSDT':
                    x['oi_archive_536']['rebound']={'period':'1h','start_ms':e['observed_low_close_ms'],'end_ms':e['reference_close_ms'],
                        'reason':'ARCHIVE_SUPPLEMENTED','used_in_score':False,'continuous_coverage_verified':False,'oi_change_pct':1.25}
            cases.append(x)
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);(p/'driver.js').write_text(DRIVER);(p/'page.js').write_text(js);(p/'cases.json').write_text(json.dumps(cases))
            run=subprocess.run(['node',str(p/'driver.js'),str(p/'cases.json'),str(p/'page.js'),kind],capture_output=True,text=True,timeout=20)
            self.assertEqual(run.returncode,0,run.stderr)
    def test_root_search_and_scan_all_reaction_states(self):
        self.run_page('app.py','root')
    def test_dashboard_search_and_scan_all_reaction_states(self):
        self.run_page('badang_dashboard.py','dashboard')
if __name__=='__main__':unittest.main()
