import ast,copy,json,re,shutil,subprocess,unittest
from pathlib import Path
from badang_price_story_528 import price_story
from badang_breakout_followup_520 import breakout_horizons
from badang_opportunity_525 import opportunity_score
from badang_candidate_context_526 import candidate_context
from research_price_story_528 import condition
from test_badang_opportunity_525 import case

STEP=3600000
def fixture(side='LONG',direction='UP',closes=(98,99,100)):
    x=case(side=side,score=96);anchor=x['analysis_as_of_ms']-60000
    for tf in ('1H','4H'):
        x['structure_427'][tf].update(timeframe=tf,last_closed_price=100)
    x['structure_427']['1H'].update(support_levels=[98,96],resistance_levels=[104,106])
    x['structure_427']['4H'].update(support_levels=[97],resistance_levels=[102])
    up=direction=='UP';key='RESISTANCE' if up else 'SUPPORT';state=key+'_BREAK_CLOSE'
    lo,hi=(94,95) if up else (105,106)
    closed=anchor-len(closes)*STEP;opened=closed-STEP
    level={'side':key,'lower':lo,'upper':hi,'frozen_at_ms':opened,'known_at_ms':opened-STEP}
    event=[opened,94.5 if up else 105.5,96 if up else 107,93 if up else 104,96 if up else 104,1]
    subsequent=[[closed+i*STEP,v,v+.2,v-.2,v,1] for i,v in enumerate(closes)]
    e={'state':state,'both_zones_touched':False,'level':level,'open_ms':opened,'close_ms':closed,
       'ohlcv':dict(zip(('open','high','low','close','volume'),event[1:])),
       'breakout_horizons_520':breakout_horizons(level,event,subsequent,STEP,state)}
    x['level_reaction_519']={'status':'AVAILABLE','source_exchange':'bitget','used_in_score':False,'timeframe':'1H','last_closed_ms':anchor,'last_closed_price':100,'latest_breakouts':{key:e}}
    x['opportunity_525']=opportunity_score(x);x['candidate_context_526']=candidate_context(x)
    x['price_story_528']=price_story(x)
    return x

class PriceStoryTests(unittest.TestCase):
    def test_current_two_sides(self):
        x=fixture();old=copy.deepcopy(x);p=price_story(x)
        self.assertEqual(x,old);self.assertEqual(p['current']['support']['price'],98);self.assertEqual(p['current']['resistance']['price'],102)
        self.assertEqual(p['current']['resistance']['frame'],'4H')
        self.assertFalse(p['used_in_score']);self.assertFalse(p['entry_gate_changed']);self.assertFalse(p['order_authorized'])
        x['candle_freshness_416']['4H']['ok']=False
        self.assertEqual(price_story(x)['current']['resistance']['price'],104)
        x['analysis_reference_price']=101;self.assertEqual(price_story(x)['status'],'UNAVAILABLE')
    def test_prior_states_and_no_future(self):
        self.assertEqual(fixture()['price_story_528']['prior_breakout']['followup']['status'],'ALL_HELD')
        self.assertEqual(fixture(direction='DOWN',closes=(104,103,100))['price_story_528']['prior_breakout']['direction'],'DOWN')
        for closes,expected in [((98,94.5,98),'OUTSIDE_AGAIN'),((98,99,94.5),'INSIDE_AGAIN'),((98,99,93),'OPPOSITE_CLOSE'),((),'PENDING')]:
            self.assertEqual(fixture(closes=closes)['price_story_528']['prior_breakout']['followup']['status'],expected)
        x=fixture();e=x['level_reaction_519']['latest_breakouts']['RESISTANCE']
        e['level']['known_at_ms']=e['open_ms']+STEP
        self.assertIsNone(price_story(x)['prior_breakout'])
        x=fixture();e=x['level_reaction_519']['latest_breakouts']['RESISTANCE']
        e['breakout_horizons_520']['horizons']['3']['due_close_ms']+=STEP
        self.assertEqual(price_story(x)['prior_breakout']['followup']['bars'],1)
        x=fixture();x['level_reaction_519']['latest_breakouts']['RESISTANCE']['both_zones_touched']=True
        self.assertIsNone(price_story(x)['prior_breakout'])
        x=fixture();x['data_quality']['cross_exchange']=True
        self.assertEqual(price_story(x)['status'],'UNAVAILABLE')
    def test_research_distinguishes_pending(self):
        rows=[]
        for closes in ((98,99,100),(94.5,93,98),()):
            x=fixture(closes=closes)
            rows.append({'outcome':x['level_reaction_519']['latest_breakouts']['RESISTANCE']['breakout_horizons_520']})
        r=condition(rows,1,3)
        self.assertEqual(r['HELD']['outside'],1);self.assertEqual(r['RETURNED']['outside'],1);self.assertEqual(r['EARLY_PENDING']['pending'],1)
        self.assertRaises(ValueError,condition,rows,3,1)
    def test_ui_both_pages(self):
        if not shutil.which('node'):self.skipTest('node unavailable')
        xs=[fixture(),fixture(direction='DOWN',closes=(104,103,100)),fixture(closes=(98,99,94.5))]
        for name in ('app.py','badang_dashboard.py'):
            h=next(v.value for v in ast.walk(ast.parse(Path(name).read_text())) if isinstance(v,ast.Constant) and isinstance(v.value,str) and 'function priceStory528' in v.value)
            scripts='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',h,re.S))
            a=scripts.index('function chaseAlert522(');b=scripts.index('\nfunction ',scripts.index('function summaryAudit521(',a))
            js='const e=String,esc=String;\n'+scripts[a:b]+'\nconst xs='+json.dumps(xs,ensure_ascii=False)+';'
            js+=r"""
const assert=(b,m)=>{if(!b)throw Error(m)};
for(const x of xs){
 const h=summaryAudit521(x),top=h.split('<details><summary>세부 수치와 분석 근거 보기</summary>')[0];
 for(const t of ['가격이 오른다면','102 USDT','가격이 내린다면','98 USDT','과거 가격대','미결제약정(OI)','종합 후보점수 '+x.opportunity_525.score+'점'])assert(top.includes(t),t);
 assert(!top.includes('1R')&&!top.includes('손익비'),'jargon in first screen');
}
assert(prior528(xs[0]).includes('3개 봉 모두 위에서 마감'),'up hold');
assert(prior528(xs[1]).includes('3개 봉 모두 아래에서 마감'),'down hold');
assert(prior528(xs[2]).includes('이전 가격대 안으로 돌아와'),'return inside');
xs[0].price_story_528.order_authorized=true;assert(!prior528(xs[0])&&!next528(xs[0]),'inconsistent source allowed');
"""
            subprocess.run(['node','-e',js],check=True,capture_output=True,text=True)
if __name__=='__main__':unittest.main()
