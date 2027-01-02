import unittest
from copy import deepcopy
from badang_wave_validity_553 import wave_validity, check_candidate, boundary, HOUR
from badang_decision_427 import structure_review, FRAME_MS

ASOF=boundary('1D', 1798886400000)+3*HOUR+1234

def candidate(kind='PULLBACK',direction='UP'):
    up=direction=='UP'
    return {'direction':direction,'wave':2 if kind=='PULLBACK' else 3,
            'known_at_ms':ASOF-4*HOUR,'last_pivot_confirmed_close_ms':ASOF-4*HOUR,
            'structural_invalidation':90 if up else 110,'active_leg_invalidation':95 if up else 105,
            'pivot_prices':[90,110] if up else [110,90]}

def bar(t,hi=105,lo=95):
    return (t,100,hi,lo,100,1)

def fixture():
    i={'symbol':'TESTUSDT','exchange':'bitget','mode':'swing','analysis_as_of_ms':ASOF,'structure_427':{}}
    f={}
    for tf in ('1H','4H','1D'):
        end=boundary(tf,ASOF);step=FRAME_MS[tf]
        rows=[bar(t) for t in range(end-200*step,end+step,step)]
        f[tf]={'symbol':i['symbol'],'exchange':'bitget','candles':rows}
        i['structure_427'][tf]=structure_review(rows,tf,ASOF)
    return i,f

class ValidityTests(unittest.TestCase):
    def test_pullback_origin_equality_and_end_strict(self):
        e=ASOF-3*HOUR;c=candidate()
        self.assertEqual(check_candidate(c,'PULLBACK',e,[bar(e,110,91)])['state'],'ACTIVE_HYPOTHESIS')
        x=check_candidate(c,'PULLBACK',e,[bar(e,110,90)])
        self.assertEqual(x['state'],'BROKEN_ORIGIN')
        self.assertEqual(x['first_trigger_touch']['close_ms'],e+HOUR)
        self.assertEqual(check_candidate(c,'PULLBACK',e,[bar(e,111,91)])['state'],'EXTENDED_PAST_END')
    def test_down_symmetry(self):
        e=ASOF-3*HOUR;c=candidate(direction='DOWN')
        self.assertEqual(check_candidate(c,'PULLBACK',e,[bar(e,109,90)])['state'],'ACTIVE_HYPOTHESIS')
        self.assertEqual(check_candidate(c,'PULLBACK',e,[bar(e,110,90)])['state'],'BROKEN_ORIGIN')
        self.assertEqual(check_candidate(c,'PULLBACK',e,[bar(e,109,89)])['state'],'EXTENDED_PAST_END')
    def test_both_hits_same_bar_no_intrabar_sequence(self):
        e=ASOF-3*HOUR
        x=check_candidate(candidate(),'PULLBACK',e,[bar(e,111,89)])
        self.assertTrue(x['same_candle_both'])
        self.assertIsNotNone(x['first_end_extension']);self.assertIsNotNone(x['first_trigger_touch'])
    def test_impulse_active_leg_distinct_from_structure(self):
        e=ASOF-3*HOUR;c=candidate('IMPULSE')
        x=check_candidate(c,'IMPULSE',e,[bar(e,105,94),bar(e+HOUR,105,90)])
        self.assertEqual(x['first_trigger_touch']['close_ms'],e+HOUR)
        self.assertEqual(x['first_structural_touch']['close_ms'],e+2*HOUR)
        self.assertIsNone(x['first_end_extension'])
    def test_no_child_not_called_active(self):
        self.assertEqual(check_candidate(candidate(),'PULLBACK',ASOF,[])['state'],'NO_NEWER_CLOSED_1H')
    def test_candidate_must_already_be_known(self):
        c=candidate();c['known_at_ms']=ASOF+1
        with self.assertRaises(ValueError):check_candidate(c,'PULLBACK',ASOF,[])
    def test_complete_exact_and_nonmutating(self):
        i,f=fixture();snapshot=deepcopy((i,f));r=wave_validity(i,f,'swing',ASOF)
        self.assertEqual((i,f),snapshot)
        self.assertTrue(all(x['status']=='AVAILABLE' for x in r['frames'].values()))
        self.assertEqual(r['frames']['1D']['checked_child_bars'],3)
        self.assertFalse(r['used_in_score']);self.assertFalse(r['performance_validated'])
    def test_forming_values_excluded(self):
        i,f=fixture();r=wave_validity(i,f,'swing',ASOF)
        rows=f['1H']['candles'];rows[-1]=bar(rows[-1][0],10000,1)
        self.assertEqual(r,wave_validity(i,f,'swing',ASOF))
    def test_stale_or_gap_child_fails_closed(self):
        for edit in (lambda rows:rows[:-1],lambda rows:rows[:-3]+rows[-2:]):
            i,f=fixture();f['1H']['candles']=edit(f['1H']['candles'])
            r=wave_validity(i,f,'swing',ASOF)
            self.assertTrue(all(x['reason']=='CHILD_UNVERIFIED' for x in r['frames'].values()))
    def test_parent_wrong_symbol_or_stale(self):
        i,f=fixture();f['1D']['symbol']='OTHERUSDT';f['4H']['candles']=f['4H']['candles'][:-1]
        r=wave_validity(i,f,'swing',ASOF)
        self.assertTrue(all(x['status']=='UNAVAILABLE' and not x['candidates'] for x in r['frames'].values()))
    def test_same_venue_parent_ohlc_mismatch(self):
        i,f=fixture();rows=f['1D']['candles'];rows[-2]=bar(rows[-2][0],106,95)
        i['structure_427']['1D']=structure_review(rows,'1D',ASOF)
        self.assertEqual(wave_validity(i,f,'swing',ASOF)['frames']['1D']['reason'],'PARENT_CHILD_OHLC_MISMATCH')
    def test_changed_parent_annotation_rejected(self):
        i,f=fixture();i['structure_427']['1D']['last_closed_price']=1
        self.assertEqual(wave_validity(i,f,'swing',ASOF)['frames']['1D']['reason'],'PARENT_STRUCTURE_MISMATCH')
    def test_mode_time_venue_guard(self):
        i,f=fixture()
        self.assertEqual(wave_validity(i,f,'scalp',ASOF)['status'],'NOT_APPLICABLE')
        self.assertEqual(wave_validity(i,f,'swing',ASOF+1)['status'],'UNAVAILABLE')
        i['exchange']='other'
        self.assertEqual(wave_validity(i,f,'swing',ASOF)['status'],'UNAVAILABLE')

class PageTests(unittest.TestCase):
    def test_both_dashboard_pages_and_stale_api_guard(self):
        import ast,json,re,subprocess,tempfile
        from pathlib import Path
        import research_swing_pullback_552 as prior
        from verify_wave_validity_553 import records
        from badang_wave_timeline_542 import wave_timeline
        src=prior.read_gz(Path('research_data/swing_pullback_552_sources_A.json.gz'))
        indices={tf:prior.verified_index(src['sources']['BTCUSDT/'+tf],'A','BTCUSDT',tf) for tf in prior.FRAMES}
        a=1793761200000
        x,frames=records(indices,'BTCUSDT',a)
        x['wave_validity_553']=wave_validity(x,frames,'swing',a)
        x['wave_timeline_542']=wave_timeline(x,frames,'swing',a)
        self.assertTrue(any(c['state']=='BROKEN_ORIGIN' for c in x['wave_validity_553']['frames']['4H']['candidates']))
        driver="""
const fs=require('fs'),vm=require('vm'),item=JSON.parse(fs.readFileSync(process.argv[2]));
const ctx=vm.createContext({console,document:{getElementById:()=>({addEventListener(){},style:{}}),addEventListener(){},querySelectorAll:()=>[]},window:{},setInterval:()=>0,setTimeout,clearTimeout,AbortController,URLSearchParams,fetch:async()=>({ok:true,json:async()=>({})})});
vm.runInContext(fs.readFileSync(process.argv[3],'utf8'),ctx);
ctx.x=item;
const h=vm.runInContext("waveTimeline542(x)",ctx);
for(const t of ['4시간봉 파동 · 최신 1시간봉 재확인','무효화 기준 도달','상위봉 파동 재확인 필요','일봉 파동 · 최신 1시간봉 재확인'])if(!h.includes(t))throw Error('missing '+t);
if(!vm.runInContext("waveValidityFrame553(x,'4H')",ctx))throw Error('valid frame rejected');
ctx.x.wave_validity_553.frames['4H'].child_reference_close_ms-=3600000;
if(vm.runInContext("waveValidityFrame553(x,'4H')",ctx)!==null)throw Error('stale accepted');
if(!vm.runInContext("waveValidity553(x,'4H')",ctx).includes('자료 확인 불가'))throw Error('missing fallback');
ctx.x.mode='scalp';
if(vm.runInContext("waveValidity553(x,'4H')",ctx)!=='')throw Error('scalp changed');
"""
        for name in ('app.py','badang_dashboard.py'):
            source=Path(name).read_text()
            html=next(n.value for n in ast.walk(ast.parse(source)) if isinstance(n,ast.Constant) and isinstance(n.value,str) and 'function waveValidity553' in n.value)
            scripts='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',html,re.S))
            with tempfile.TemporaryDirectory() as td:
                p=Path(td);(p/'item.json').write_text(json.dumps(x));(p/'page.js').write_text(scripts);(p/'driver.js').write_text(driver)
                r=subprocess.run(['node',str(p/'driver.js'),str(p/'item.json'),str(p/'page.js')],capture_output=True,text=True,timeout=20)
                self.assertEqual(r.returncode,0,name+' '+r.stderr)

if __name__=='__main__':unittest.main()
