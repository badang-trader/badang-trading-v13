"""5.50: fixed retrospective swing MTF audit, never a trading/score rule.
Only exactly closed historical Bitget candles; every symbol and date retained.
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median, mean
from badang_decision_427 import FRAME_MS, closed_bars, confirmed_turns
from badang_ema_context_539 import metrics, _parse_page

SYMBOLS=('BTCUSDT','ETHUSDT','SOLUSDT','STRKUSDT','XRPUSDT','SUIUSDT','DOGEUSDT','AVAXUSDT','ADAUSDT','LINKUSDT')
FRAMES=('1H','4H','1D')
HOUR=FRAME_MS['1H']
DAY=24*HOUR
HISTORY=260
HORIZONS=(4,12,24)
def ms(s):
    return int(dt.datetime.fromisoformat(s+'T00:00:00+00:00').timestamp()*1000)
START,END=ms('2026-12-23'),ms('2026-12-30')
CUTOFFS=tuple(range(START,END-(max(HORIZONS)+1)*HOUR+1,DAY))
PROTOCOL={
    'version':'5.50','kind':'fixed retrospective diagnostic, not prospective or independent of all prior research',
    'source':'Bitget USDT futures public historical OHLCV','symbols':list(SYMBOLS),'frames':list(FRAMES),
    'cutoffs_utc_ms':list(CUTOFFS),'period_end_ms':END,'history_bars':HISTORY,
    'horizons_hours':list(HORIZONS),'wait_hours':1,'daily_open_offset_utc_hours':16,
    'ema':'SMA seed then recursive EMA20/50; exact 260 preceding bars per frame',
    'baseline':'1H EMA20 vs EMA50; no direction for equal values',
    'subgroups':'1H baseline against 4H and 1D EMA direction separately and jointly; opposing/mixed cases retained',
    'structure':'same-frame confirmed 3-right-bar high/low pairs, no later bars',
    'comparison':'directional endpoint and adverse/favorable path only; coverage and daily clusters disclosed',
    'no_oi_backfill':True,'no_live_score_change':True,'no_orders':True,'not_trade_return':True}
def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def side(a,b):
    return 'UP' if a>b else 'DOWN' if a<b else 'FLAT'
def boundary(tf,asof):
    step=FRAME_MS[tf];offset=16*HOUR if tf=='1D' else 0
    return (asof-offset)//step*step+offset
def prefix(index,tf,asof):
    step=FRAME_MS[tf];slot=boundary(tf,asof)
    bars=[index.get(t) for t in range(slot-HISTORY*step,slot,step)]
    if any(b is None for b in bars):raise ValueError('MISSING_CLOSED_HISTORY')
    # Legacy verifier expects a trailing disposable row. It is a synthetic
    # sentinel formed only from the final known close, not market evidence.
    last=bars[-1][4]
    checked,reason=closed_bars(bars+[(slot,last,last,last,last,0)],tf,asof)
    if checked is None or checked[-1][0]+step!=slot:raise ValueError('INVALID_CLOSED_HISTORY:'+reason)
    return checked
def frame_evidence(index,tf,asof):
    bars=prefix(index,tf,asof)
    v=metrics(bars)['values'];a,b=v['20']['price'],v['50']['price']
    direction=side(a,b)
    ts=confirmed_turns(bars,window=3)
    hs=[p for p in ts if p['kind']=='H'];ls=[p for p in ts if p['kind']=='L']
    structure='UNKNOWN'
    if len(hs)>=2 and len(ls)>=2:
        h=side(hs[-1]['price'],hs[-2]['price']);l=side(ls[-1]['price'],ls[-2]['price'])
        structure=h if h==l and h!='FLAT' else 'MIXED'
    return {'reference_close_ms':bars[-1][0]+FRAME_MS[tf],'ema20':a,'ema50':b,
            'ema50_slope_5bar_pct':v['50']['slope_5bar_pct'],'ema_direction':direction,
            'structure_direction':structure,'last_confirmed_pivot_close_ms':ts[-1]['confirmed_at']+FRAME_MS[tf] if ts else None}
def relation(base,other):
    if base not in ('UP','DOWN') or other not in ('UP','DOWN'):return 'NEUTRAL'
    return 'ALIGNED' if base==other else 'OPPOSED'
def alignment(e):
    base=e['1H']['ema_direction']
    a=relation(base,e['4H']['ema_direction']);b=relation(base,e['1D']['ema_direction'])
    return {'4H':a,'1D':b,'joint':'ALIGNED' if a==b=='ALIGNED' else 'OPPOSED' if a==b=='OPPOSED' else 'MIXED_OR_NEUTRAL',
            '4H_structure':relation(base,e['4H']['structure_direction']),
            '1D_structure':relation(base,e['1D']['structure_direction'])}
def outcome(index,asof,horizon,base):
    start=asof+HOUR;end=start+horizon*HOUR
    if end>END:raise ValueError('OUTCOME_OUTSIDE_FIXED_PERIOD')
    raw=[index.get(t) for t in range(start,end,HOUR)]
    if any(b is None for b in raw):raise ValueError('MISSING_OUTCOME')
    # Validate independently of the signal prefix (no influence on indicators).
    bars=[]
    for t,b in zip(range(start,end,HOUR),raw):
        p=_parse_page([b],'1H',end)
        if t not in p:raise ValueError('OUTCOME_TIMESTAMP_MISMATCH')
        bars.append(p[t])
    op=bars[0][1];cl=bars[-1][4]
    move=side(cl,op);signed=None;adverse=None;favorable=None
    if base in ('UP','DOWN'):
        lo=min(x[3] for x in bars);hi=max(x[2] for x in bars)
        f=lambda p:(p/op-1)*100
        signed=f(cl) if base=='UP' else -f(cl)
        adverse=max(0,-f(lo) if base=='UP' else f(hi))
        favorable=max(0,f(hi) if base=='UP' else -f(lo))
    return {'start_open_ms':start,'end_close_ms':end,'move':move,'signed_pct':signed,
            'adverse_pct':adverse,'favorable_pct':favorable}
def observe(symbol,asof,indices):
    e={tf:frame_evidence(indices[tf],tf,asof) for tf in FRAMES}
    g=alignment(e);base=e['1H']['ema_direction']
    return {'symbol':symbol,'asof_ms':asof,'frames':e,'groups':g,'base_direction':base,
            'outcomes':{str(h):outcome(indices['1H'],asof,h,base) for h in HORIZONS}}
def collect(symbol,tf,fetcher):
    step=FRAME_MS[tf];cursor=boundary(tf,END);target=boundary(tf,START)-HISTORY*step
    index={};hashes=[]
    for _ in range(6):
        page,sha=fetcher('/api/v2/mix/market/history-candles',dict(symbol=symbol,productType='USDT-FUTURES',granularity=tf,limit=200,endTime=cursor))
        part=_parse_page(page,tf,cursor)
        if not part:raise ValueError('EMPTY_BITGET_PAGE')
        for t,b in part.items():
            if t in index and index[t]!=b:raise ValueError('CONFLICTING_DUPLICATE')
            index[t]=b
        hashes.append(sha)
        old=min(part)
        if old<=target:break
        if old>=cursor:raise ValueError('PAGINATION_NOT_ADVANCING')
        cursor=old
    if min(index)>target:raise ValueError('INSUFFICIENT_FETCH_HISTORY')
    return index,{'page_hashes':hashes,'bars':len(index),'earliest_open_ms':min(index),'latest_open_ms':max(index),'parsed_sha256':digest(sorted(index.values()))}
def stats(rows,h):
    direction=[r for r in rows if r['base_direction'] in ('UP','DOWN')]
    evaluable=[r for r in direction if r['outcomes'][str(h)]['move']!='FLAT']
    correct=sum(r['base_direction']==r['outcomes'][str(h)]['move'] for r in evaluable)
    clusters=defaultdict(list)
    for r in evaluable:clusters[r['asof_ms']].append(r['base_direction']==r['outcomes'][str(h)]['move'])
    adverse=[r['outcomes'][str(h)]['adverse_pct'] for r in direction]
    return {'observed':len(rows),'directional':len(direction),'nonflat':len(evaluable),'correct':correct,
            'accuracy':correct/len(evaluable) if evaluable else None,'time_clusters':len(clusters),
            'equal_time_cluster_accuracy':mean(mean(v) for v in clusters.values()) if clusters else None,
            'median_adverse_pct':median(adverse) if adverse else None,
            'adverse_at_least_1pct':sum(v>=1 for v in adverse),
            'up_count':sum(r['base_direction']=='UP' for r in direction),
            'down_count':sum(r['base_direction']=='DOWN' for r in direction)}
def summarize(rows):
    if len({(r['symbol'],r['asof_ms']) for r in rows})!=len(rows):raise ValueError('DUPLICATE_OBSERVATION')
    groups=defaultdict(list)
    for r in rows:
        groups['ALL'].append(r)
        for k,v in r['groups'].items():groups[k+'/'+v].append(r)
    return {str(h):{k:dict(stats(v,h),coverage=len(v)/len(rows)) for k,v in sorted(groups.items())} for h in HORIZONS}
def run(out):
    from research_rebound_quality_537 import fetch
    indices=defaultdict(dict);sources={};errors={};rows=[];missing={}
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        futures={pool.submit(collect,s,t,fetch):(s,t) for s in SYMBOLS for t in FRAMES}
        for f in cf.as_completed(futures):
            s,t=futures[f];key=s+'/'+t
            try:indices[s][t],sources[key]=f.result()
            except Exception as e:errors[key]=str(e)[:200]
    for s in SYMBOLS:
        for asof in CUTOFFS:
            try:rows.append(observe(s,asof,indices[s]))
            except (ValueError,KeyError) as e:missing[s+'/'+str(asof)]=str(e)[:200]
    assert len(rows)+len(missing)==len(SYMBOLS)*len(CUTOFFS)
    report={'protocol':PROTOCOL,'protocol_sha256':digest(PROTOCOL),'planned':len(SYMBOLS)*len(CUTOFFS),
            'observed':len(rows),'missing':missing,'source_errors':errors,'sources':sources,
            'summary':summarize(rows),'records':rows}
    with out.open('x') as f:json.dump(report,f,indent=2,allow_nan=False)
    print(json.dumps({k:report[k] for k in ('planned','observed','source_errors','summary')},allow_nan=False),flush=True)
    if missing:raise SystemExit('incomplete cohort; report retained, not a successful validation')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',required=True,type=Path);run(p.parse_args().out)
