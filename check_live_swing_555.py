"""Read-only integration smoke test on public Bitget market data.
Run in isolated CI with no database or trading credentials.
"""
import json
from app import app,database_url

def main():
    if database_url():raise RuntimeError('LIVE_SMOKE_DATABASE_MUST_BE_DISABLED')
    with app.test_client() as client:
        for p in ('/','/dashboard'):
            x=client.get(p)
            assert x.status_code==200 and b'function swingContext555' in x.data,p
        response=client.get('/api/v13-scan?mode=swing&symbol=BTCUSDT')
        assert response.status_code==200,response.status_code
        b=response.get_json();assert not b.get('errors') and len(b.get('results',[]))==1,str(b.get('errors'))[:400]
        x=b['results'][0];q=x['swing_context_555'];w=x.get('wave_validity_553',{})
        assert q['version']=='5.55' and q['symbol']=='BTCUSDT' and q['mode']=='swing'
        assert q['status'] in ('AVAILABLE','PARTIAL') and q['as_of_ms']==x['analysis_as_of_ms']
        assert all(q[k] is False for k in ('used_in_score','entry_gate_changed','order_authorized','is_probability','performance_validated'))
        assert q['prior4_price']['last_close_price']==x['analysis_reference_price']
        assert q['prior4_price']['bar_count']==4
        print(json.dumps({'status':'PASS','mode':'swing','symbol':x['symbol'],'as_of_ms':q['as_of_ms'],
                          'context_status':q['status'],'frames':{t:{k:v[k] for k in ('status','reason','closed_count','reference_close_ms','ema_direction')} for t,v in q['frames'].items()},
                          'price_vs_1h_ema':q['price_vs_1h_ema'],'ema_alignment':q['ema_alignment'],
                          'prior4_direction':q['prior4_price']['direction'],'wave_validity_status':w.get('status'),
                          'score_present':bool(x.get('combined_score_524')),'used_in_score':False,'order_authorized':False},ensure_ascii=False))
if __name__=='__main__':main()
