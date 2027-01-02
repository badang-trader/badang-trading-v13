import copy
import unittest
from research_swing_checkpoint_557 import common_rows,wave_counts

class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.row={'symbol':'BTCUSDT','directions':{'EMA':'UP'},'wave_candidates':2,'wave_touches':0,'adverse_pct':1.0,'favorable_pct':2.0}
        self.later=dict(self.row,wave_touches=1,adverse_pct=2.0)
    def test_pair_only_common(self):
        a,b=common_rows([self.row,dict(self.row,symbol='ETHUSDT')],[self.later])
        self.assertEqual((len(a),len(b)),(1,1))
    def test_duplicate_and_changed_predictor(self):
        with self.assertRaisesRegex(ValueError,'DUPLICATE_SYMBOL'):common_rows([self.row,self.row],[self.later])
        with self.assertRaisesRegex(ValueError,'PREDICTION_CHANGED'):common_rows([self.row],[dict(self.later,directions={'EMA':'DOWN'})])
    def test_regressed_excursion_or_boundary(self):
        for change,message in [({'adverse_pct':.5},'EXCURSION_REGRESSED'),({'favorable_pct':None},'EXCURSION_REGRESSED'),({'wave_candidates':3},'WAVE_CANDIDATES_CHANGED')]:
            with self.assertRaisesRegex(ValueError,message):common_rows([self.row],[dict(self.later,**change)])
        with self.assertRaisesRegex(ValueError,'BOUNDARY_TOUCH_REGRESSED'):common_rows([self.later],[dict(self.later,wave_touches=0)])
    def test_wave_identity_and_touch_monotonic(self):
        w={'frame':'4H','direction':'UP','wave':3,'level':99.0,'touched':False}
        b=dict(w,touched=True);self.assertEqual(wave_counts([w],[b]),[{'frame':'4H','direction':'UP','touched4':False,'touched12':True}])
        with self.assertRaisesRegex(ValueError,'WAVE_TOUCH_REGRESSED'):wave_counts([b],[w])
        with self.assertRaisesRegex(ValueError,'WAVE_ID_CHANGED'):wave_counts([w],[dict(b,level=98.0)])
        with self.assertRaisesRegex(ValueError,'WAVE_COUNT_CHANGED'):wave_counts([w],[])
if __name__=='__main__':unittest.main()
