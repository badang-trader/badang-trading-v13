import ast,json,math,re,shutil,subprocess,unittest
from copy import deepcopy
from pathlib import Path
from badang_pullback_523 import pullback_geometry,pullback_watch,watch_candidate
from badang_decision_427 import FRAME_MS
from badang_analysis_v13 import ema
from badang_summary_audit_521 import price_location_522

ASOF=1798315200000
def series(tf, bullish=True, n=80):
    step=FRAME_MS[tf];off=16*3600000 if tf=='1D' else 0
    end=(ASOF-off)//step*step+off
    bars=[]
    for i in range(n):
        c=100+i*.1*(1 if bullish else -1)
        bars.append((end-(n-i)*step,c-.03,c+.12,c-.14,c,100))
    return bars

def scenario(rebound=False):
    b=series('15m')
    # Shift to leave room for contact and any next bar, ending at same cutoff.
    step=FRAME_MS['15m'];n=2 if rebound else 1
    b=[(v[0]-n*step,*v[1:]) for v in b]
    b.append((b[-1][0]+step,107.28,107.32,106.95,107.1,100))
    if rebound:b.append((b[-1][0]+step,107.12,107.37,107.06,107.33,100))
    return b

def record(b,tf):
    c=b[-1][4]
    return {'exchange':'bitget','candles':b+[(b[-1][0]+FRAME_MS[tf],c,c,c,c,0)]}
def fixture(rebound=False):
    b=scenario(rebound);price=b[-1][4]
    frames={tf:record(series(tf),tf) for tf in ('30m','1H')}
    frames['15m']=record(b,'15m')
    x={'exchange':'bitget','mode':'scalp','data_quality':{'candles':'VERIFIED'},
       'candle_freshness_416':{tf:{'ok':True} for tf in frames},'analysis_reference_price':price,
       'entry_reference':price,'timeframe_trends':{'15m':'DOWN','30m':'UP','1H':'UP'},
       'technical_side':'LONG','long_score':76,'short_score':50,'technical_score':76,
       'recommendation':'WAIT','summary_audit_521':{'status':'WAIT'},
       'structure_levels':{'status':'AVAILABLE','method':'PREVIOUS_CANDLES_RANGE',
          'lookback_used':40,'excludes_latest_candle':True,
          'support_reference':min(q[3] for q in b[-41:-1]),'resistance_reference':max(q[2] for q in b[-41:-1])}}
    return x,frames

class PullbackTests(unittest.TestCase):
    def test_watch_and_rebound_under_80_and_correction(self):
        for rebound,status in [(False,'PULLBACK_WATCH'),(True,'PULLBACK_REBOUND')]:
            x,f=fixture(rebound);original=deepcopy(x)
            self.assertIn(price_location_522(x,'LONG')['status'],('NO_EDGE_WARNING','CHASE_LONG'))
            w=pullback_watch(x,f,ASOF)
            self.assertEqual(w['status'],status,w)
            self.assertEqual(x,original)
            self.assertEqual(w['location_status'],price_location_522(x,'LONG')['status']);self.assertFalse(w['used_in_score']);self.assertFalse(w['used_in_entry_gate'])
            self.assertFalse(w['order_authorized']);self.assertFalse(w['performance_validated'])
            self.assertTrue(watch_candidate({'pullback_watch_523':w}))
    def test_upper_trend_and_missing_data_fail_closed(self):
        for mut,status in [
            (lambda x,f:x['timeframe_trends'].update({'30m':'DOWN'}),'TREND_CONFLICT'),
            (lambda x,f:f.update({'30m':record(series('30m',False),'30m')}),'TREND_CONFLICT'),
            (lambda x,f:x['candle_freshness_416']['1H'].update(ok=False),'UNAVAILABLE'),
            (lambda x,f:f['1H'].update(exchange='other'),'UNAVAILABLE'),
            (lambda x,f:x.update(analysis_reference_price=123),'UNAVAILABLE'),
            (lambda x,f:x.update(long_score=69),'NO_SETUP'),
            (lambda x,f:x.update(short_score=90),'NO_SETUP'),
            (lambda x,f:x['structure_levels'].update(support_reference=90,resistance_reference=107.0),'CHASE_CAUTION'),
            (lambda x,f:x['structure_levels'].update(support_reference=None),'UNAVAILABLE')]:
            x,f=fixture();mut(x,f);w=pullback_watch(x,f,ASOF)
            self.assertEqual(w['status'],status,w)
    def test_no_lookahead_and_invalidation(self):
        x,f=fixture();a=pullback_watch(x,f,ASOF)
        b=f['15m']['candles'][-1];f['15m']['candles'][-1]=(b[0],100,200,1,199,1e10)
        self.assertEqual(a,pullback_watch(x,f,ASOF))
        rows=scenario();val=rows[-1][4];rows.append((rows[-1][0]+900000,val,val+.01,106.7,106.75,100))
        self.assertEqual(pullback_geometry(rows)['status'],'NO_SETUP')
        self.assertEqual(pullback_geometry(series('15m'))['status'],'NO_SETUP')
    def test_ui_both_pages(self):
        if not shutil.which('node'):self.skipTest('node unavailable')
        x,f=fixture(True);x['pullback_watch_523']=pullback_watch(x,f,ASOF)
        for name in ('app.py','badang_dashboard.py'):
            h=next(v.value for v in ast.walk(ast.parse(Path(name).read_text())) if isinstance(v,ast.Constant) and isinstance(v.value,str) and 'function summaryAudit521' in v.value)
            script='\n'.join(re.findall(r'<script[^>]*>(.*?)</script>',h,re.S))
            start=script.index('function chaseAlert522(');end=script.index('\nfunction ',script.index('function summaryAudit521('))
            code='const e=String,esc=String;\n'+script[start:end]+'\nconst x='+json.dumps(x,ensure_ascii=False)+';'
            code+="const r=summaryAudit521(x);if(!r.includes('눌림목 반등 확인')||!r.includes('진입 대기')||r.indexOf('눌림목 반등 확인')>r.indexOf('진입 대기'))throw Error(r); x.pullback_watch_523={status:'NO_SETUP'};if(summaryAudit521(x).includes('눌림목 반등 확인'))throw Error('false badge');"
            subprocess.run(['node','-e',code],check=True,capture_output=True)
if __name__=='__main__':unittest.main()
