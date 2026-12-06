import unittest
from badang_nearby_spacing_audit import evaluate_zone, paired_audit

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

if __name__=='__main__':
    unittest.main()
