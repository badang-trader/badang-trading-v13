import ast,copy,json,re,shutil,subprocess,tempfile,unittest
from pathlib import Path
from badang_level_rank_538 import level_rank, _rank
from badang_decision_427 import FRAME_MS
from test_badang_level_strength_533 import fixture,END

def swing_fixture():
    end=END//86400000*86400000+57600000
    data={}
    for tf in ('1H','4H','1D'):
        step=FRAME_MS[tf]
        def b(i,o=100,h=101,l=99,c=100):return [end+(i-80)*step,o,h,l,c,100]
        rows=[b(i) for i in range(81)]
        if tf=='4H':
            rows[48]=b(48,l=95);rows[56]=b(56,h=105)
            rows[60]=b(60,l=95);rows[68]=b(68,l=95)
        elif tf=='1D':
            rows[56]=b(56,l=95)
        data[tf]={'exchange':'bitget','candles':rows}
    z=lambda lo,hi:{'low':lo,'high':hi}
    paths=[{'direction':'DOWN','zones':[z(98,98.5),z(96.5,97),z(94.5,95.5)]},
           {'direction':'UP','zones':[z(102,103),z(104,106)]}]
    near=[{'direction':'DOWN','zones':[z(94.5,95.5),z(93,94)]}]
    x={'symbol':'TESTUSDT','mode':'swing','exchange':'bitget','analysis_as_of_ms':end,
       'reversal_path_514':{'status':'AVAILABLE','score_is_probability':False,'history_timeframe':'1H',
        'reference_price':100,'reference_close_ms':end,'paths':paths,'nearby_paths':near}}
    return x,data,end
class RankTests(unittest.TestCase):
    def test_second_place_strong_on_both_sides(self):
        x,d=fixture()
        for p in x['reversal_path_514']['paths']:p['zones'].reverse()
        orig=copy.deepcopy((x,d));r=level_rank(x,d,'scalp',END)
        for s in ('SUPPORT','RESISTANCE'):
            g=r['groups']['paths'][s]
            self.assertEqual(g['best_ordinals'],[2]);self.assertEqual(g['zones'][1]['grade'],'STRONG')
            self.assertEqual(g['zones'][0]['grade'],'LIMITED')
        self.assertEqual((x,d),orig)
        for k in ('used_in_score','entry_gate_changed','order_authorized','is_probability'):self.assertIs(r[k],False)
    def test_third_wins_from_higher_frame_and_groups_separate(self):
        x,d,end=swing_fixture();r=level_rank(x,d,'swing',end)
        g=r['groups']['paths']['SUPPORT'];self.assertEqual(g['best_ordinals'],[3],g)
        z=g['zones'][2];self.assertEqual(z['grade'],'STRONG');self.assertEqual(z['by_frame']['1H']['reactions'],0)
        self.assertGreaterEqual(z['by_frame']['4H']['reactions'],2)
        self.assertEqual(z['max_separate_reactions'],max(v['reactions'] for v in z['by_frame'].values()))
        self.assertEqual(r['groups']['nearby_paths']['SUPPORT']['best_ordinals'],[1])
    def test_later_break_erases_higher_timeframe_reactions(self):
        x,d,end=swing_fixture();d['1H']['candles'][-4][1:]=[100,101,93,94,100]
        g=level_rank(x,d,'swing',end)['groups']['paths']['SUPPORT'];z=g['zones'][2]
        self.assertEqual(z['grade'],'RECHECK',z);self.assertEqual(z['max_separate_reactions'],0);self.assertNotIn(3,g['best_ordinals'])
    def test_partial_does_not_call_strong_and_tail_is_ignored(self):
        x,d,end=swing_fixture();r=level_rank(x,d,'swing',end)
        d['1H']['candles'][-1][2]=100000;d['1H']['candles'][-1][3]=0.001
        self.assertEqual(level_rank(x,d,'swing',end),r)
        d['1D']['exchange']='other';p=level_rank(x,d,'swing',end)
        self.assertFalse(p['complete_coverage']);self.assertFalse(p['groups']['paths']['SUPPORT']['has_strong'])
    def test_tie_does_not_prefer_distance_or_ordinal(self):
        a={'ordinal':1,'grade':'STRONG','position':'EXPECTED_SIDE','evidence_key':[4,2,3600000,14400000,2],'distance_pct':1}
        b=dict(a,ordinal=3,distance_pct=10)
        self.assertEqual(_rank([a,b])['best_ordinals'],[1,3]);self.assertTrue(_rank([a,b])['tie'])
    def test_no_evidence_and_bad_ladder(self):
        x,d,end=swing_fixture()
        x['reversal_path_514']['paths'][0]['zones']=[{'low':92,'high':93},{'low':90,'high':91}]
        r=level_rank(x,d,'swing',end);self.assertEqual(r['groups']['paths']['SUPPORT']['best_ordinals'],[])
        x['reversal_path_514']['paths'][0]['zones'][0]['low']=94
        self.assertNotIn('SUPPORT',level_rank(x,d,'swing',end)['groups']['paths'])
    def test_display_real_scripts_group_identity_and_tampering(self):
        if not shutil.which('node'):self.skipTest('Node unavailable')
        x,d,end=swing_fixture();x['level_rank_538']=level_rank(x,d,'swing',end)
        driver="""
const fs=require('fs'),vm=require('vm');
const x=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const ctx=vm.createContext({x,console,document:{getElementById:()=>({addEventListener(){},style:{}}),addEventListener(){},querySelectorAll:()=>[]},window:{},setInterval:()=>0,setTimeout,clearTimeout,AbortController,URLSearchParams,fetch:async()=>({ok:true,json:async()=>({})})});
vm.runInContext(fs.readFileSync(process.argv[3],'utf8'),ctx);
const run=s=>vm.runInContext(s,ctx);
const h=run('levelSummary533(x)');
for(const word of ['3차 가장 강한 지지 후보','1차 지지 ·','2차 지지 ·','3차 지지 ·','4시간봉','가까운 1시간봉 가격대 별도 비교','1차 가장 강한 지지 후보'])if(!h.includes(word))throw Error('missing '+word);
if(!run("levelTag533(x,'DOWN',x.reversal_path_514.paths[0].zones[2])").includes('3차 · 가장 강한 지지 후보'))throw Error('detail wrong ordinal');
if(!run("levelTag533(x,'DOWN',x.reversal_path_514.nearby_paths[0].zones[0],'nearby_paths')").includes('1차 · 가장 강한 지지 후보'))throw Error('nearby ordinal collision');
ctx.x.level_rank_538.groups.paths.SUPPORT.best_ordinals=[1];
if(run('levelSummary533(x)').includes('3차 가장 강한 지지 후보'))throw Error('tampered group shown');
"""
        for file in ('app.py','badang_dashboard.py'):
            h=next(n.value for n in ast.walk(ast.parse(Path(file).read_text())) if isinstance(n,ast.Constant) and isinstance(n.value,str) and 'function levelData538' in n.value)
            js='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',h,re.S))
            with tempfile.TemporaryDirectory() as td:
                p=Path(td);(p/'driver.js').write_text(driver);(p/'page.js').write_text(js)
                # Flask sorts JSON object keys; preserve order only for arrays.
                (p/'case.json').write_text(json.dumps(x,sort_keys=True))
                result=subprocess.run(['node',str(p/'driver.js'),str(p/'case.json'),str(p/'page.js')],capture_output=True,text=True,timeout=20)
                self.assertEqual(result.returncode,0,file+': '+result.stderr)
if __name__=='__main__':unittest.main()
