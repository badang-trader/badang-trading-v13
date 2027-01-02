import copy,unittest
from badang_decision_427 import FRAME_MS
from badang_level_strength_533 import level_strength,_reactions,FRAMES

END=1800000000000//3600000*3600000

def fixture():
    d={}
    for tf in FRAMES['scalp']:
        step=FRAME_MS[tf]
        def b(i,o=100,h=101,l=99,c=100):return [END+(i-80)*step,o,h,l,c,100]
        bars=[b(i) for i in range(81)]
        bars[68]=b(68,l=95)
        bars[72]=b(72,h=105)
        if tf=='5m':
            bars[74]=b(74,l=95,c=99)
            bars[75]=b(75,l=95,c=99) # continuous touch counts once
            bars[77]=b(77,l=95,c=99)
            bars[78]=b(78,h=105,c=100)
        d[tf]={'exchange':'bitget','candles':bars}
    path=[{'direction':'DOWN','zones':[{'low':94.5,'high':95.5},{'low':98.5,'high':98.8}]},
          {'direction':'UP','zones':[{'low':104.5,'high':105.5},{'low':101.5,'high':102}]}]
    x={'exchange':'bitget','analysis_as_of_ms':END,'reversal_path_514':{'status':'AVAILABLE','score_is_probability':False,
       'history_timeframe':'5m','reference_price':100,'reference_close_ms':END,'paths':path,'nearby_paths':copy.deepcopy(path)}}
    return x,d

class LevelStrengthTests(unittest.TestCase):
    def run_level(self,x,d):return level_strength(x,d,'scalp',END)
    def test_nearest_and_best_are_distinct(self):
        x,d=fixture();original=copy.deepcopy((x,d));r=self.run_level(x,d)
        self.assertEqual(r['status'],'AVAILABLE');self.assertTrue(r['complete_coverage'])
        s=r['sides']['SUPPORT'];self.assertEqual(len(s['zones']),2)
        self.assertEqual(s['nearest']['low'],98.5);self.assertEqual(s['best']['low'],94.5)
        self.assertEqual(s['best']['grade'],'STRONG');self.assertEqual(s['best']['separate_reactions'],3)
        self.assertEqual(s['best']['sources'],['paths','nearby_paths']);self.assertEqual(len(s['best']['pivot_frames']),4)
        self.assertFalse(r['used_in_score']);self.assertFalse(r['entry_gate_changed']);self.assertFalse(r['is_probability'])
        self.assertEqual((x,d),original)
    def test_partial_never_strong(self):
        x,d=fixture();d['15m']['exchange']='other';r=self.run_level(x,d)
        self.assertFalse(r['complete_coverage']);self.assertEqual(r['sides']['SUPPORT']['best']['grade'],'WATCH')
    def test_disposable_end_and_bad_reference(self):
        x,d=fixture();original=self.run_level(x,d)
        d['5m']['candles'][-1][2]=10000;d['5m']['candles'][-1][3]=1
        self.assertEqual(self.run_level(x,d),original)
        x['reversal_path_514']['reference_price']=100.01
        self.assertEqual(self.run_level(x,d)['reason'],'REFERENCE_CANDLE_MISMATCH')
    def test_no_evidence_no_best_and_wrong_side(self):
        x,d=fixture();x['reversal_path_514']['nearby_paths']=[]
        x['reversal_path_514']['paths']=[{'direction':'DOWN','zones':[{'low':97,'high':98},{'low':102,'high':103},{'low':99,'high':101}]}]
        r=self.run_level(x,d)['sides']['SUPPORT'];self.assertIsNone(r['best'])
        self.assertEqual({z['low']:z['grade'] for z in r['zones']},{97:'LIMITED',102:'WRONG_SIDE',99:'CONTACT'})
    def test_break_resets_and_distinct_retest(self):
        step=300000
        def b(i,o=100,h=101,l=99,c=100):return (i*step,o,h,l,c,100)
        rows=[b(0),b(1,l=95),b(2,l=95),b(3),b(4,l=93,c=94),b(5,o=94,h=101,l=94,c=100)]
        hits,broken=_reactions(rows,step,94.5,95.5,'SUPPORT',0)
        self.assertEqual(hits,[]);self.assertEqual(broken,5*step)
        hits,broken=_reactions(rows+[b(6),b(7,l=95)],step,94.5,95.5,'SUPPORT',0)
        self.assertEqual(hits,[8*step]);self.assertEqual(broken,5*step)
    def test_wrong_source(self):
        x,d=fixture();x['exchange']='okx';self.assertEqual(self.run_level(x,d)['status'],'UNAVAILABLE')

if __name__=='__main__':unittest.main()
