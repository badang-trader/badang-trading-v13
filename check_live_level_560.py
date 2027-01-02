"""Public Bitget integration, no DB, credentials or orders."""
import json
from app import app,database_url
from check_live_compact_559 import DRIVER
from test_compact_559 import browser_check
from badang_level_integrity_560 import latest_close
from badang_decision_427 import FRAME_MS
from badang_level_strength_533 import FRAMES
def main():
    assert not database_url()
    with app.test_client() as c:
        pages={k:c.get(u) for k,u in [('root','/'),('dashboard','/dashboard')]}
        assert all(r.status_code==200 for r in pages.values())
        for mode in ('scalp','swing'):
            r=c.get('/api/v13-scan?mode='+mode+'&symbol=BTCUSDT');assert r.status_code==200
            b=r.get_json();assert not b.get('errors') and len(b.get('results',[]))==1,b.get('errors')
            x=b['results'][0];p=x['reversal_path_514'];q=x['level_rank_538'];a=x['analysis_as_of_ms']
            assert p['status']=='AVAILABLE' and q['status']=='AVAILABLE'
            assert p['history_timeframe']==FRAMES[mode][0]
            assert p['reference_close_ms']==q['reference_close_ms']==latest_close(FRAMES[mode][0],a)
            assert set(p['frame_issues_560'])==set(p['required_frames'])-set(p['valid_frames'])
            assert q['verified_close_ms_560']=={tf:latest_close(tf,a) for tf in q['verified_frames']}
            assert all(q[k] is False for k in ('used_in_score','entry_gate_changed','order_authorized','is_probability'))
            for g,sides in q['groups'].items():
                for side,rec in sides.items():
                    for z in rec['zones']:
                        if z['last_break_ms'] is not None:
                            for tf,e in z['by_frame'].items():
                                if e['last_reaction_ms'] is not None:
                                    assert e['last_reaction_ms']-FRAME_MS[tf]>=z['last_break_ms']
            for kind,h in pages.items():
                b=browser_check(h.get_data(as_text=True),x,kind,DRIVER)
                assert b.returncode==0,b.stderr
            print(json.dumps({'mode':mode,'symbol':x['symbol'],'asof_ms':a,'verified_close_ms':q['verified_close_ms_560'],
                'frame_issues':q['frame_issues_560'],'groups':{g:{s:[{'ordinal':z['ordinal'],'grade':z['grade']} for z in v['zones']] for s,v in sides.items()} for g,sides in q['groups'].items()},
                'score_present':bool(x.get('combined_score_524')),'order_authorized':False},ensure_ascii=False))
    print('PASS exact closed support/resistance reference, both modes and both pages')
if __name__=='__main__':main()
