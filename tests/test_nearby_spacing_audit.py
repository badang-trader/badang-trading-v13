import unittest
from badang_nearby_spacing_audit import evaluate_zone, paired_audit, strength_audit, multi_horizon_strength_audit

def bar(i, high, low, close):
    return [i*3600000, close, high, low, close, 1]

class NearbySpacingAuditTests(unittest.TestCase):
    def test_reaction_and_breach(self):
        z={'low':99,'high':101}
        touch=bar(1,102,100,101)
        self.assertEqual(evaluate_zone(z,'DOWN',[touch,bar(2,104,101,103)],2,2),'REACTION')
        self.assertEqual(evaluate_zone(z,'DOWN',[touch,bar(2,101,97,98)],2,2),'BREACH')
        self.assertEqual(evaluate_zone(z,'DOWN',[touch,bar(2,104,97,98)],2,2),'AMBIGUOUS')
    def test_touch_and_missing(self):
        z={'low':99,'high':101}
        self.assertEqual(evaluate_zone(z,'DOWN',[bar(1,104,100,102)],2),'AMBIGUOUS_TOUCH')
        self.assertEqual(evaluate_zone(z,'DOWN',[bar(1,98,96,97)],2),'GAP_THROUGH')
        self.assertEqual(evaluate_zone(z,'DOWN',[],2),'CENSORED')
        self.assertEqual(evaluate_zone(z,'DOWN',[bar(1,106,104,105)],2,1),'NOT_TOUCHED')
    def test_paired_causality(self):
        z={'low':99,'high':101}
        variants={k:{'DOWN':[z],'UP':[]} for k in ('0.5','0.75','1.0')}
        snap={'origin_ms':0,'atr':2,'variants':variants,'future':[bar(1,102,100,101),bar(2,104,101,103)]}
        result=paired_audit([snap],2)
        self.assertEqual(result['origins'],1)
        for counts in result['counts'].values():
            self.assertEqual(counts['REACTION'],1)
            self.assertEqual(counts['EMPTY_SIDE'],1)
        with self.assertRaises(ValueError):
            paired_audit([{**snap,'future':[bar(0,102,100,101)]}])
        with self.assertRaises(ValueError):
            paired_audit([{**snap,'future':[bar(2,102,100,101)]}])

    def test_strength_bands(self):
        def snap(symbol, score, future):
            return {'symbol':symbol,'origin_ms':0,'atr':2,'future':future,
                    'nearby_paths':[{'direction':'DOWN','zones':[{'low':99,'high':101,'strength_score_100':score}]}]}
        touch=bar(1,102,100,101)
        a=snap('BTCUSDT',30,[touch,bar(2,104,101,103)])
        b=snap('ETHUSDT',80,[touch,bar(2,101,97,98)])
        c=snap('SOLUSDT',40,[bar(1,106,104,105),bar(2,106,104,105)])
        result=strength_audit([a,b,c],2)
        self.assertEqual(result['origins'],3)
        self.assertEqual(result['bands']['0-39']['observed_reaction_fraction'],1)
        self.assertEqual(result['bands']['80-100']['observed_reaction_fraction'],0)
        self.assertIsNone(result['bands']['40-59']['observed_reaction_fraction'])
        self.assertEqual(result['bands']['40-59']['counts']['NOT_TOUCHED'],1)
        with self.assertRaises(ValueError): strength_audit([a,a],2)
        with self.assertRaises(ValueError): strength_audit([{**a,'future':[bar(2,102,100,101)]}],2)
        with self.assertRaises(ValueError): strength_audit([snap('BTCUSDT',101,[touch])],2)

    def test_common_horizon_cohort(self):
        z={'low':99,'high':101,'strength_score_100':60}
        snap={'symbol':'BTCUSDT','origin_ms':0,'atr':2,
              'nearby_paths':[{'direction':'DOWN','zones':[z]}],
              'future':[bar(1,102,100,101)]+[bar(i,104,101,103) for i in range(2,49)]}
        short={**snap,'symbol':'ETHUSDT','future':snap['future'][:12]}
        result=multi_horizon_strength_audit([snap,short])
        self.assertEqual(result['eligible_origins'],1)
        self.assertEqual(result['excluded_incomplete_origins'],1)
        for h in ('12','24','48'):
            self.assertEqual(result['horizons'][h]['origins'],1)
            self.assertEqual(result['horizons'][h]['bands']['60-79']['counts']['REACTION'],1)
        with self.assertRaises(ValueError):
            multi_horizon_strength_audit([snap],(0,))

if __name__=='__main__':
    unittest.main()
