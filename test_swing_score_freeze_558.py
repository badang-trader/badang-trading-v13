import copy
import unittest
import research_swing_score_freeze_558 as m

ASOF=m.PREVIOUS_END
def source(symbol,asof=ASOF,items=220):
    raw={}
    for tf in m.FRAMES:
        step=m.FRAME_MS[tf];end=m.boundary(tf,asof)
        rows=[]
        for i in range(items):
            x=100+i*.2+((i%7)-3)*.1
            rows.append([end-(items-i)*step,x,x+1,x-1,x+.4,100+i])
        raw[tf]={'exchange':'bitget','candles':rows+[[end,999,1000,998,999,1]]}
    item=m.analyze(raw['1H']['candles'][:-1],mode='swing',symbol=symbol)
    item.update(m.technical_direction(item))
    item.update(exchange='bitget',analysis_as_of_ms=asof+3,analysis_reference_price=item['entry_reference'],recommendation='WAIT',
        data_quality={'candles':'VERIFIED','cross_exchange':False},timeframe_trends={tf:'UP' for tf in m.FRAMES},
        timeframe_data_audit_49={tf:{'status':'OK','closed_bars_assumed':items} for tf in m.FRAMES},
        candle_freshness_416={tf:{'ok':True} for tf in m.FRAMES},
        current_wave_context_420={'4H':{'current_structure':'UP'}})
    item['summary_audit_521']=m.summary_audit(item);item['combined_score_524']=m.combined_score(item)
    return item,raw

class ScoreFreezeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        times=iter([ASOF+1])
        cls.d=m.freeze(source,lambda:next(times,ASOF+3))
    def test_fixed_universe_actual_scores_and_early_maturity(self):
        m.validate(self.d)
        self.assertEqual(len(self.d['entries']),10)
        self.assertEqual(self.d['future_start_ms'],ASOF+m.HOUR)
        self.assertEqual(self.d['due_ms']['24'],ASOF+25*m.HOUR)
        for r in self.d['entries'].values():
            self.assertEqual(r['derived']['combined_score'],r['item']['combined_score_524']['score'])
            self.assertFalse(r['derived']['review_eligible'])
            self.assertNotEqual(r['derived']['score_band'],'90-100')
            self.assertLess(r['frames']['1H'][-1][4],999)
    def test_before_previous_window_no_api(self):
        def forbidden(*a):self.fail('unexpected scan')
        with self.assertRaisesRegex(ValueError,'PRIOR_WINDOW_NOT_FINISHED'):m.freeze(forbidden,lambda:ASOF-1)
    def test_missing_and_rejected_data_retained(self):
        def bad(s):
            if s=='BTCUSDT':raise ValueError('missing')
            item,raw=source(s)
            if s=='ETHUSDT':raw['1H']['candles'][1]=raw['1H']['candles'][0]
            return item,raw
        t=iter([ASOF+1]);d=m.freeze(bad,lambda:next(t,ASOF+3))
        self.assertEqual(set(d['errors']),{'BTCUSDT','ETHUSDT'});self.assertEqual(len(d['entries']),8)
    def test_score_tamper_even_with_outer_hash(self):
        d=copy.deepcopy(self.d);r=d['entries']['BTCUSDT'];r['item']['combined_score_524']['score']=99
        d['freeze_sha256']=m.digest({k:v for k,v in d.items() if k!='freeze_sha256'})
        with self.assertRaisesRegex(ValueError,'COMBINED_SCORE_REPLAY'):m.validate(d)
        d=copy.deepcopy(self.d);r=d['entries']['BTCUSDT'];r['item']['long_score']=99
        d['freeze_sha256']=m.digest({k:v for k,v in d.items() if k!='freeze_sha256'})
        with self.assertRaisesRegex(ValueError,'TECHNICAL_SCORE_REPLAY'):m.validate(d)
    def test_fake_derived_or_missing_symbol(self):
        d=copy.deepcopy(self.d);d['entries']['BTCUSDT']['derived']['direction']='FLAT'
        d['freeze_sha256']=m.digest({k:v for k,v in d.items() if k!='freeze_sha256'})
        with self.assertRaisesRegex(ValueError,'DERIVED_REPLAY'):m.validate(d)
        d=copy.deepcopy(self.d);del d['entries']['BTCUSDT']
        d['freeze_sha256']=m.digest({k:v for k,v in d.items() if k!='freeze_sha256'})
        with self.assertRaisesRegex(ValueError,'UNIVERSE_COVERAGE'):m.validate(d)
    def test_no_late_or_future_bars(self):
        i,raw=source('BTCUSDT');raw['1H']['candles'][-2][0]+=m.HOUR
        with self.assertRaisesRegex(ValueError,'FRAME_TIME_GRID'):m.frame_rows(raw['1H'],'1H',ASOF)
        ticks=iter([ASOF+1,ASOF+m.HOUR])
        with self.assertRaisesRegex(ValueError,'CAPTURE_TIMING'):m.capture_one(source,'BTCUSDT',ASOF,lambda:next(ticks))
    def test_band_and_unavailable(self):
        self.assertEqual([m.score_band(v) for v in (None,0,59,60,79,80,89,90,100)],['UNAVAILABLE','0-59','0-59','60-79','60-79','80-89','80-89','90-100','90-100'])
        for v in (-1,101,True,90.0):
            with self.assertRaisesRegex(ValueError,'SCORE_RANGE'):m.score_band(v)
if __name__=='__main__':unittest.main()
