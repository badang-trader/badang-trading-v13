"""Small, point-in-time Bitget observation audit; not a strategy backtest.
Snapshot cadence six bars, subsequent three-bar close only for observation.
No tuning, no orders, no assumption of independent cross-market samples.
"""
import argparse,json,time,hashlib,urllib.request,urllib.parse
from collections import Counter,defaultdict
from pathlib import Path
from badang_market_context_517 import candle_index
from badang_level_reaction_519 import level_reactions
from badang_rebound_532 import rebound_context
from badang_oi_direct_516 import parse_history,normalize_history
from badang_decision_427 import FRAME_MS

SYMBOLS=('BTCUSDT','ETHUSDT','SOLUSDT','XRPUSDT','STRKUSDT','SUIUSDT')
BASE='https://api.bitget.com'
def fetch(path,params):
    time.sleep(.12)
    with urllib.request.urlopen(BASE+path+'?'+urllib.parse.urlencode(params),timeout=12) as resp:
        payload=json.load(resp)
    if payload.get('code')!='00000':raise ValueError(str(payload.get('msg')))
    return payload['data'],hashlib.sha256(json.dumps(payload['data'],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def evaluate(symbol,mode,raw,raw_oi,cutoff):
    tf='15m' if mode=='scalp' else '1H';step=FRAME_MS[tf]
    rows=sorted(raw,key=lambda b:int(b[0]))
    # A snapshot includes only the disposable next row and earlier bars.
    latest=max(int(b[0]) for b in rows if int(b[0])<=cutoff)
    out=[]
    for back in (36,30,24,18,12,6,0):
        end=latest-back*step
        prefix=[b for b in rows if int(b[0])<=end]
        frame={tf:{'exchange':'bitget','candles':prefix}}
        idx=candle_index(frame,end)
        series,checks=normalize_history(raw_oi,end)
        reactions=level_reactions(frame,idx,series,mode,end)
        result=rebound_context(frame,idx,series,mode,end,reactions)
        ep=result.get('episode') or {};flow=result.get('flow') or {};before=result.get('before_flow') or {}
        record={'symbol':symbol,'mode':mode,'cutoff_ms':end,'status':result['status'],'reason':result['reason'],
                'episode':ep,'flow':flow,'before_flow':before,'oi_alignment':checks,'outcome_3':None}
        if ep:
            key='15m' if mode=='scalp' else '1h'
            assert ep['reference_close_ms']==end
            assert ep['event_close_ms']<=ep['observed_low_close_ms']<=end
            for c in (flow,before):
                if c:
                    assert c['end_ms']<=end and c['start_ms']<c['end_ms']
                    if c.get('oi_change_pct') is not None:
                        assert c['start_ms'] in series[key] and c['end_ms'] in series[key]
            # Future observation stored separately, never passed into stage computation.
            due=end+3*step
            future=next((float(b[4]) for b in rows if int(b[0])+step==due and due<=cutoff),None)
            if future is not None:
                record['outcome_3']={'due_ms':due,'close':future,'position':'ABOVE' if future>ep['upper'] else 'BELOW' if future<ep['lower'] else 'INSIDE'}
        out.append(record)
    return out

def main():
    p=argparse.ArgumentParser();p.add_argument('--out',required=True);args=p.parse_args()
    cutoff=int(time.time()*1000);rows=[];failure={};hashes={}
    for sym in SYMBOLS:
        raw_oi={}
        for period in ('5m','15m','1h','4h'):
            try:
                d,h=fetch('/api/v3/market/open-interest-history',{'symbol':sym,'period':period})
                raw_oi[period]=parse_history(d,sym,period,cutoff);hashes[sym+'-OI-'+period]=h
            except Exception as exc:failure[sym+'-OI-'+period]=str(exc)
        for mode,tf in [('scalp','15m'),('swing','1H')]:
            try:
                d,h=fetch('/api/v2/mix/market/candles',{'symbol':sym,'productType':'USDT-FUTURES','granularity':tf,'limit':150})
                hashes[sym+'-'+tf]=h;rows.extend(evaluate(sym,mode,d,raw_oi,cutoff))
            except Exception as exc:failure[sym+'-'+tf]=str(exc)
    by=defaultdict(Counter)
    for r in rows:
        if r['status']!='AVAILABLE':continue
        s=by[r['episode']['stage']];s['observed']+=1
        if r['flow'].get('oi_change_pct') is not None:s['aligned_after_oi']+=1
        if r['before_flow'].get('oi_change_pct') is not None:s['aligned_before_oi']+=1
        outcome=r['outcome_3']
        if outcome:s[outcome['position']]+=1
        else:s['pending']+=1
    result={'cutoff_ms':cutoff,'symbols':SYMBOLS,'snapshots':len(rows),'available':sum(r['status']=='AVAILABLE' for r in rows),
            'unavailable_reasons':dict(Counter(r['reason'] for r in rows if r['status']!='AVAILABLE')),
            'stage_counts':dict(by),'fetch_failures':failure,'source_sha256':hashes,'rows':rows,
            'scores_changed':False,'not_a_performance_backtest':True,'no_training_or_threshold_tuning':True,
            'cross_market_and_mode_dependence_possible':True}
    Path(args.out).write_text(json.dumps(result,ensure_ascii=False,separators=(',',':')))
    print(json.dumps({k:v for k,v in result.items() if k not in ('rows','source_sha256')},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
