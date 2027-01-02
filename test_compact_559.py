"""Test compact UI in both page scripts, including invalid and partial evidence."""
import ast, json, re, subprocess, tempfile, unittest
from pathlib import Path
from badang_compact_559 import compact_html
from copy import deepcopy

def base_html(name):
    return next(n.value for n in ast.walk(ast.parse(Path(name).read_text()))
                if isinstance(n,ast.Constant) and isinstance(n.value,str)
                and 'function levelData538' in n.value)

def item(mode='swing'):
    fs=['1H','4H','1D'] if mode=='swing' else ['5m','15m','30m','1H']
    steps={'5m':300000,'15m':900000,'30m':1800000,'1H':3600000,'4H':14400000,'1D':86400000}
    stamp=1800000000000
    ref=100
    zones=[]
    for i,(l,h) in enumerate(((95,96),(90,91),(85,86)),1):
        pf=fs[:2] if i==2 else fs[:1]
        rf=fs[:1] if i==2 else []
        hits=2 if i==2 else 0
        grade='STRONG' if i==2 else 'BASIC'
        zones.append(dict(ordinal=i,side='SUPPORT',low=l,high=h,position='EXPECTED_SIDE',
            grade=grade,pivot_frames=pf,reaction_frames=rf,max_separate_reactions=hits,
            reaction_count_frame=rf[0] if rf else None,last_break_ms=None,
            distance_pct=(ref-h)/ref*100,
            by_frame={t:dict(pivot_count=int(t in pf),reactions=hits if t in rf else 0,closed_bars=160,
                last_reaction_ms=stamp-steps[t] if t in rf else None,last_break_ms=None) for t in fs},
            evidence_key=[4 if i==2 else 2,hits,steps[rf[0]] if rf else 0,steps[pf[-1]],len(pf)]))
    rank=dict(version='5.38',status='AVAILABLE',source_exchange='bitget',used_in_score=False,
              entry_gate_changed=False,order_authorized=False,is_probability=False,lookback_bars=160,
              ranking_basis='CONFIRMED_MULTIFRAME_NO_DISTANCE',reference_frame=fs[0],reference_price=ref,
              reference_close_ms=stamp,verified_frames=fs,required_frames=fs,complete_coverage=True,
              groups={'paths':{'SUPPORT':dict(zones=zones,best_ordinals=[2],has_strong=True,tie=False)}})
    path=dict(status='AVAILABLE',score_is_probability=False,history_timeframe=fs[0],
              reference_price=ref,reference_close_ms=stamp,
              valid_frames=fs,required_frames=fs,paths=[dict(direction='DOWN',zones=[dict(low=z['low'],high=z['high'],center=(z['low']+z['high'])/2,expected_score=20,reasons=[]) for z in zones])])
    return dict(symbol='TESTUSDT',exchange='bitget',mode=mode,analysis_as_of_ms=stamp+60000,
                analysis_reference_price=ref,technical_side='LONG',technical_candidate=True,
                timeframe_trends={t:'UP' for t in fs},
                combined_score_524=dict(version='5.24',score=75,status='WAIT',review_eligible=False),
                level_rank_538=rank,reversal_path_514=path)

DRIVER=r"""
const fs=require('fs'),vm=require('vm'),item=JSON.parse(fs.readFileSync(process.argv[2]));
const ctx=vm.createContext({console,document:{getElementById:()=>({addEventListener(){},style:{}}),addEventListener(){},querySelectorAll:()=>[]},window:{},setInterval:()=>0,setTimeout,clearTimeout,AbortController,URLSearchParams,fetch:async()=>({ok:true,json:async()=>({})})});
vm.runInContext(fs.readFileSync(process.argv[3],'utf8'),ctx);
const run=(x,fn)=>{ctx.x=x;return vm.runInContext(fn+'(x)',ctx)};
const copy=x=>JSON.parse(JSON.stringify(x));
const must=(ok,s)=>{if(!ok)throw Error(s)};
const get=x=>run(x,'compactSupport559'), valid=x=>run(x,'compactSupportData559');
must(vm.runInContext('compactPrice559(46042.64048139616)',ctx)==='46,042.64','large price precision');
must(vm.runInContext('compactPrice559(0.00000001234567)',ctx)!=='0','small price rounded to zero');
must(vm.runInContext('compactRange559(1000.001,1000.002)',ctx).includes('1000.002'),'narrow range collapsed');
const h=get(item);
must(valid(item),'valid rank refused');
must(h.includes('분할매수 관찰 지지선')&&h.includes('95 ~ 96')&&h.includes('90 ~ 91')&&h.includes('85 ~ 86'),'ranges missing');
must(/2차<\/span><span[^>]*>90 ~ 91<\/span><span[^>]*>가장 강한 지지/.test(h),'second strongest not correctly shown');
must(!/1차<\/span><span[^>]*>95 ~ 96<\/span><span[^>]*>가장 강한 지지/.test(h),'first was incorrectly ranked');
const summary=run(item,'compactSummary559');
must(summary.includes('진입 대기')&&summary.includes('75점')&&summary.includes(h),'summary incomplete');
for(const mutate of [x=>x.analysis_as_of_ms+=3600000,x=>x.exchange='other',x=>delete x.level_rank_538,x=>x.level_rank_538.groups.paths.SUPPORT.best_ordinals=[1],x=>x.level_rank_538.groups.paths.SUPPORT.zones[1].grade='BASIC',x=>x.level_rank_538.groups.paths.SUPPORT.zones[1].distance_pct=1]){
 const bad=copy(item);mutate(bad);must(!valid(bad)&&get(bad).includes('검증된 지지 가격대 확인 불가')&&!get(bad).includes('90 ~ 91'),'invalid evidence shown');
}
const partial=copy(item),r=partial.level_rank_538,g=r.groups.paths.SUPPORT,t=r.verified_frames.pop();
r.complete_coverage=false;
for(const z of g.zones)delete z.by_frame[t];
g.zones[1].grade='WATCH';g.zones[1].evidence_key[0]=3;g.has_strong=false;
must(valid(partial)&&get(partial).includes('일부 시간봉 자료 부족')&&!get(partial).includes('가장 강한 지지'),'partial falsely strong');
const few=copy(item);few.level_rank_538.groups.paths.SUPPORT.zones.pop();few.reversal_path_514.paths[0].zones.pop();
must(valid(few)&&get(few).includes('나머지 차수는 확인된 가격대 없음')&&!get(few).includes('85 ~ 86'),'invented missing third');
const markup=run(item,process.argv[4]);
must(markup.indexOf('분할매수 관찰 지지선')>=0&&markup.indexOf('분할매수 관찰 지지선')<markup.indexOf('<details class="coin-detail-559"'),'summary hidden');
must(markup.includes('<summary>상세 분석 펼치기</summary>')&&!markup.includes('class="coin-detail-559" open'),'default not collapsed');
"""
def browser_check(html,x,kind,driver=DRIVER):
    scripts='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',html,re.S))
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)
        (p/'page.js').write_text(scripts)
        (p/'item.json').write_text(json.dumps(x))
        (p/'driver.js').write_text(driver)
        return subprocess.run(['node',str(p/'driver.js'),str(p/'item.json'),str(p/'page.js'),
                               'card' if kind=='root' else 'render'],capture_output=True,text=True,timeout=30)

class Compact559Tests(unittest.TestCase):
    def test_both_modes_both_pages(self):
        for kind,name in [('root','app.py'),('dashboard','badang_dashboard.py')]:
            html=compact_html(base_html(name),kind)
            self.assertEqual(compact_html(html,kind),html)
            self.assertIn('id="compact-559-css"',html)
            self.assertIn('compactRestore559(',html)
            for mode in ('swing','scalp'):
                with self.subTest(page=kind,mode=mode):
                    r=browser_check(html,item(mode),kind)
                    self.assertEqual(r.returncode,0,r.stderr)
    def test_dashboard_accumulates(self):
        h=compact_html(base_html('badang_dashboard.py'),'dashboard')
        for s in ['scanned559=merge559(scanned559,analyzed)','visible559=merge559(visible559,symbol?analyzed:rows)','if(!next){scanned559=[];visible559=[];}','scanned559=[];visible559=[]']:
            self.assertIn(s,h)
    def test_changed_html_fails(self):
        with self.assertRaises(ValueError):
            compact_html('<html><head></head></html>','root')
if __name__=='__main__':unittest.main()
