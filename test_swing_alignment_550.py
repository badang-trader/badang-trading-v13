import unittest
import research_swing_alignment_550 as m

def series(tf,asof,trend=1):
    step=m.FRAME_MS[tf];slot=m.boundary(tf,asof)
    return {slot+i*step:(slot+i*step,300+trend*i,301+trend*i,299+trend*i,300+trend*i,1)
            for i in range(-m.HISTORY, 26 if tf=='1H' else 2)}
class SwingAlignmentTest(unittest.TestCase):
    def test_boundary_and_future_invariance(self):
        asof=m.CUTOFFS[0]+3*m.HOUR
        idx=series('1D',asof)
        e=m.frame_evidence(idx,'1D',asof)
        self.assertEqual(e['reference_close_ms'],m.boundary('1D',asof))
        i=m.boundary('1D',asof);idx[i]=(i,900,999,2,888,3)
        self.assertEqual(e,m.frame_evidence(idx,'1D',asof))
    def test_higher_timeframe_disagreement(self):
        asof=m.CUTOFFS[0]
        r=m.observe('BTCUSDT',asof,{t:series(t,asof,-1 if t=='1D' else 1) for t in m.FRAMES})
        self.assertEqual(r['groups']['joint'],'MIXED_OR_NEUTRAL')
        self.assertEqual(r['groups']['4H'],'ALIGNED')
        self.assertEqual(r['groups']['1D'],'OPPOSED')
        self.assertEqual(r['outcomes']['24']['start_open_ms'],asof+m.HOUR)
        self.assertEqual(r['outcomes']['24']['end_close_ms'],asof+25*m.HOUR)
    def test_no_missing_history_or_outcome(self):
        a=m.CUTOFFS[0];idx=series('1H',a)
        del idx[a-3*m.HOUR]
        with self.assertRaisesRegex(ValueError,'MISSING_CLOSED_HISTORY'):m.frame_evidence(idx,'1H',a)
        idx=series('1H',a);del idx[a+2*m.HOUR]
        with self.assertRaisesRegex(ValueError,'MISSING_OUTCOME'):m.outcome(idx,a,4,'UP')
    def test_direction_and_path(self):
        a=m.CUTOFFS[0];idx=series('1H',a)
        u=m.outcome(idx,a,4,'UP');d=m.outcome(idx,a,4,'DOWN')
        self.assertAlmostEqual(u['signed_pct'],-d['signed_pct'])
        self.assertAlmostEqual(u['adverse_pct'],d['favorable_pct'])
        self.assertAlmostEqual(u['favorable_pct'],d['adverse_pct'])
    def test_coverage_not_hidden_and_deduplication(self):
        a=m.CUTOFFS[0];rows=[]
        for s,trend in [('A',1),('B',-1)]:
            rows.append(m.observe(s,a,{t:series(t,a,trend if t=='1D' else 1) for t in m.FRAMES}))
        r=m.summarize(rows)['4']
        self.assertEqual(r['ALL']['observed'],2)
        self.assertEqual(r['joint/ALIGNED']['coverage'],.5)
        self.assertEqual(r['ALL']['time_clusters'],1)
        with self.assertRaisesRegex(ValueError,'DUPLICATE'):m.summarize(rows+rows)
    def test_missing_ema_is_not_assumed_aligned(self):
        self.assertEqual(m.relation('UP','UNKNOWN'),'NEUTRAL')
        self.assertEqual(m.relation('FLAT','DOWN'),'NEUTRAL')
    def test_windows_nonoverlapping(self):
        self.assertTrue(all(b-a>=24*m.HOUR for a,b in zip(m.CUTOFFS,m.CUTOFFS[1:])))
        self.assertLessEqual(m.CUTOFFS[-1]+25*m.HOUR,m.END)
        self.assertEqual(len(m.CUTOFFS),6)
if __name__=='__main__':unittest.main()
