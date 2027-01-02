import ast,copy,json,re,shutil,subprocess,unittest
from pathlib import Path
from badang_level_reaction_519 import follow_up
from badang_price_reaction_529 import price_reaction
from research_reaction_replay_529 import summarize
from test_badang_price_story_528 import fixture,STEP

def contact(side='SUPPORT',state=None,closes=(100,)):
    x=fixture();r=x['level_reaction_519'];end=r['last_closed_ms'];n=len(closes)
    closed=end-n*STEP;opened=closed-STEP
    lo,hi=(98,99) if side=='SUPPORT' else (101,102)
    if state is None:state=side+'_REACTION_CLOSE'
    # No later candle: set event close to reference exactly, with a valid range.
    close=(lo+hi)/2 if state=='INSIDE_CLOSE' else 100
    if not n and state=='INSIDE_CLOSE':lo,hi=99,101;close=100
    bar=[opened,(lo+hi)/2,max(hi,close)+.1,min(lo,close)-.1,close,1]
    level={'side':side,'lower':lo,'upper':hi,'known_at_ms':opened-STEP,'frozen_at_ms':opened}
    later=[[closed+i*STEP,v,v+.2,v-.2,v,1] for i,v in enumerate(closes)]
    e={'state':state,'level':level,'open_ms':opened,'close_ms':closed,'both_zones_touched':False,
       'ohlcv':dict(zip(('open','high','low','close','volume'),bar[1:])), 'follow_up':follow_up(level,bar,later,STEP)}
    r['latest_events']={side:e};x['price_reaction_529']=price_reaction(x)
    return x

class ReactionTests(unittest.TestCase):
    def test_states_and_immutable(self):
        for side,pos in [('SUPPORT','ABOVE'),('RESISTANCE','BELOW')]:
            x=contact(side);old=copy.deepcopy(x);v=price_reaction(x)
            self.assertEqual(x,old);self.assertEqual(v['status'],'AVAILABLE')
            self.assertEqual(v['event']['latest_position'],pos)
            self.assertFalse(v['used_in_score']);self.assertFalse(v['entry_gate_changed']);self.assertFalse(v['order_authorized'])
        v=price_reaction(contact(state='INSIDE_CLOSE',closes=()))
        self.assertEqual(v['event']['latest_position'],'INSIDE');self.assertEqual(v['event']['later_closed_bars'],0)
    def test_reject_inconsistent_events(self):
        for key,value in [('both_zones_touched',True),('state','SUPPORT_BREAK_CLOSE'),('close_ms',0)]:
            x=contact();x['level_reaction_519']['latest_events']['SUPPORT'][key]=value
            self.assertIsNone(price_reaction(x)['event'])
        for key,value in [('latest_close',99),('latest_close_ms',0),('closed_bars',2),('latest_close_position','BELOW')]:
            x=contact();x['level_reaction_519']['latest_events']['SUPPORT']['follow_up'][key]=value
            self.assertIsNone(price_reaction(x)['event'])
        x=contact();e=x['level_reaction_519']['latest_events']['SUPPORT'];e['level']['known_at_ms']=e['open_ms']+STEP
        self.assertIsNone(price_reaction(x)['event'])
        x=contact();e=x['level_reaction_519']['latest_events']['SUPPORT'];e['ohlcv']['low']=99.5
        self.assertIsNone(price_reaction(x)['event'])
        x=contact();x['level_reaction_519']['latest_events']['RESISTANCE']=copy.deepcopy(x['level_reaction_519']['latest_events']['SUPPORT'])
        self.assertEqual(price_reaction(x)['status'],'AMBIGUOUS')
        x=contact();x['level_reaction_519']['last_closed_price']=99
        self.assertIsNone(price_reaction(x)['event'])
    def test_newer_gap_or_break_not_favorable_old_reaction(self):
        x=contact();r=x['level_reaction_519'];r['latest_events']['RESISTANCE']={'state':'RESISTANCE_BREAK_CLOSE','close_ms':r['last_closed_ms'],'both_zones_touched':False}
        self.assertEqual(price_reaction(x)['status'],'OTHER_LATEST_EVENT')
        r['latest_events']['RESISTANCE']['state']='GAP_ACROSS_WITHOUT_TOUCH'
        self.assertIsNone(price_reaction(x)['event'])
    def test_pending_and_completed_distinct(self):
        rows=[{'group':'REACTION','results':{str(n):{'status':'AVAILABLE','relative_to_reaction':'REACTION_SIDE'} for n in (3,6,12)}},
              {'group':'REACTION','results':{str(n):{'status':'PENDING'} for n in (3,6,12)}}]
        h=summarize(rows)['REACTION']['horizons']['12']
        self.assertEqual((h['complete'],h['pending'],h['reaction_side']),(1,1,1))
    def test_both_ui_pages(self):
        if not shutil.which('node'):self.skipTest('node unavailable')
        xs=[contact(),contact('RESISTANCE'),contact(state='INSIDE_CLOSE',closes=())]
        for name in ('app.py','badang_dashboard.py'):
            h=next(v.value for v in ast.walk(ast.parse(Path(name).read_text())) if isinstance(v,ast.Constant) and isinstance(v.value,str) and 'function reaction529' in v.value)
            scripts='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',h,re.S))
            a=scripts.index('function chaseAlert522(');b=scripts.index('\nfunction ',scripts.index('function summaryAudit521(',a))
            js='const e=String,esc=String;\n'+scripts[a:b]+'\nconst xs='+json.dumps(xs,ensure_ascii=False)+';'
            js+=r"""
const assert=(b,m)=>{if(!b)throw Error(m)};
for(const x of xs){const h=summaryAudit521(x);for(const t of ['최근 지지·저항 반응','과거 가격대','가격이 오른다면','가격이 내린다면','미결제약정(OI)'])assert(h.includes(t),t);}
assert(reaction529(xs[0]).includes('지지 가격대에 닿은 뒤 위에서 마감'),'support');
assert(reaction529(xs[1]).includes('저항 가격대에 닿은 뒤 아래에서 마감'),'resistance');
assert(reaction529(xs[2]).includes('아직 다음 봉 마감 전'),'pending');
xs[0].price_reaction_529.order_authorized=true;assert(!reaction529(xs[0]),'unauthorized source');
"""
            subprocess.run(['node','-e',js],check=True,capture_output=True,text=True)
if __name__=='__main__':unittest.main()
