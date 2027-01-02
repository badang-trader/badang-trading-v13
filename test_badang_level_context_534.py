import copy,unittest
from badang_level_context_534 import level_context
from badang_level_strength_533 import level_strength
from test_badang_level_strength_533 import fixture,END
from research_level_strength_replay_534 import observe,prefix,FOLLOW

class ContextTests(unittest.TestCase):
    def data(self):
        x,d=fixture();x['reversal_path_514']['atr14_wilder']=2
        x['level_strength_533']=level_strength(x,d,'scalp',END)
        return x
    def test_distance_and_boundary_separate(self):
        x=self.data();old=copy.deepcopy(x);r=level_context(x)
        self.assertEqual(r['status'],'AVAILABLE');self.assertEqual(x,old)
        near,best=r['sides']['SUPPORT']['nearest'],r['sides']['SUPPORT']['best']
        self.assertAlmostEqual(near['gap_to_near_edge_atr'],.6)
        self.assertAlmostEqual(best['gap_to_near_edge_atr'],2.25)
        self.assertEqual(best['recheck_boundary'],94.5);self.assertEqual(best['recheck_on_close'],'BELOW')
        self.assertLessEqual(best['last_reaction_close_ms'],END)
        resist=r['sides']['RESISTANCE']['nearest']
        self.assertAlmostEqual(resist['gap_to_near_edge_atr'],.75)
        self.assertEqual(resist['recheck_boundary'],102);self.assertEqual(resist['recheck_on_close'],'ABOVE')
        for key in ('used_in_score','entry_gate_changed','order_authorized','is_probability'):self.assertFalse(r[key])
    def test_ref_and_atr_integrity(self):
        for k,v in [('reference_close_ms',END-1),('reference_price',1),('atr14_wilder',float('nan')),('atr14_wilder',0),('atr14_wilder',True)]:
            x=self.data();x['reversal_path_514'][k]=v
            self.assertEqual(level_context(x)['status'],'UNAVAILABLE')
    def test_data_and_source_gate(self):
        x=self.data();x['exchange']='other';self.assertEqual(level_context(x)['status'],'UNAVAILABLE')
        x=self.data();x['level_strength_533']['used_in_score']=True;self.assertEqual(level_context(x)['status'],'UNAVAILABLE')
        x=self.data();x['level_strength_533']['sides']['SUPPORT']['best']={'side':'SUPPORT','low':50,'high':51,'position':'EXPECTED_SIDE'}
        self.assertNotIn('best',level_context(x)['sides']['SUPPORT'])
    def test_bad_reaction_time_omitted(self):
        x=self.data();z=x['level_strength_533']['sides']['SUPPORT']['best'];z['last_reaction_ms']=END+1
        self.assertIsNone(level_context(x)['sides']['SUPPORT']['best']['last_reaction_close_ms'])

class ReplayTests(unittest.TestCase):
    def test_disposable_row_masked_and_future_absent(self):
        x,d=fixture();raw=d['5m']['candles'];r=prefix(raw,'5m',END)
        raw[-1][2]=10000;raw[-1][3]=.1;raw.append([END+300000,1,100000,1,50000,1])
        self.assertEqual(r,prefix(raw,'5m',END));self.assertEqual(r[-1][1],r[-2][4])
    def test_touch_hold_break_gap_and_untouched(self):
        z={'low':95,'high':96,'side':'SUPPORT'}
        def b(i,low=99,close=100,high=101,open_=100):return [END+i*300000,open_,high,low,close,100]
        touched=[b(0,95,97)]+[b(i) for i in range(1,6)]
        self.assertEqual(observe(z,100,'5m',touched,3,2)['status'],'HELD_AT_3')
        broken=touched.copy();broken[2]=b(2,94,94)
        self.assertEqual(observe(z,100,'5m',broken,3,2)['status'],'BREAK_CLOSE')
        gap=touched.copy();gap[0]=b(0,92,93,94,93)
        self.assertEqual(observe(z,100,'5m',gap,3,2)['status'],'GAP_ACROSS')
        untouched=[b(i) for i in range(6)]
        self.assertEqual(observe(z,100,'5m',untouched,3,2)['status'],'UNTOUCHED')
        self.assertEqual(observe(z,100,'5m',touched[:2],3,2)['status'],'UNAVAILABLE')
    def test_resistance_mirror(self):
        z={'low':104,'high':105,'side':'RESISTANCE'}
        rows=[[END+i*300000,100,105 if i==0 else 101,99,100,100] for i in range(6)]
        self.assertEqual(observe(z,100,'5m',rows,3,2)['status'],'HELD_AT_3')
        rows[1]=[END+300000,101,106,100,106,100]
        self.assertEqual(observe(z,100,'5m',rows,3,2)['status'],'BREAK_CLOSE')

if __name__=='__main__':unittest.main()
