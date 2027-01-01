"""Prospective, read-only 5.51 swing evidence ledger.

Freeze a full universe before ANY future evaluation window opens. Retain exact
normalized closed OHLCV input for reproducibility. Source hashes provide
integrity, not authenticated provenance. GitHub run/commit timestamps provide
external evidence of when the freeze was persisted. Never alter live scores.
"""
import argparse
import concurrent.futures as cf
import gzip
import json
import math
import time
from collections import defaultdict
from pathlib import Path
from statistics import mean, median
from badang_analysis_v13 import ema, rsi
from badang_decision_427 import FRAME_MS, structure_review
from badang_ema_context_539 import _parse_page
from research_swing_alignment_550 import (
    SYMBOLS, FRAMES, HOUR, HISTORY, HORIZONS, boundary, prefix, frame_evidence,
    relation, alignment, side, digest,
)

PROTOCOL={
    'version':'5.51','kind':'prospective fixed-universe diagnostic','exchange':'bitget',
    'product_type':'USDT-FUTURES','symbols':list(SYMBOLS),'frames':list(FRAMES),
    'history_bars':HISTORY,'horizons_hours':list(HORIZONS),
    'cutoff':'latest fully closed 1H boundary at collection start',
    'future_start':'one full hour after cutoff, strictly after whole freeze completes',
    'base_direction':'1H SMA-seeded EMA20 vs EMA50 (same 5.50 rule)',
    'ema_context':'1H,4H,1D EMA alignment and EMA50 five-bar slope',
    'momentum':'same 5.44 RSI14/MACD histogram trend versus four bars and neutral level',
    'volume':'mean last 4 complete candles / preceding 20 complete candles; unsigned only',
    'level_context':'1H nearest directional 4.27 confirmed pivot obstacle <=1ATR or >1ATR or unavailable; no grade claim',
    'wave_context':'4.27 hypotheses; ambiguous candidates retained; validate active-leg boundary against more recent closed 1H bars',
    'wave_outcome':'scheduled future-window boundary touch only; not order or stop hit',
    'cohorts':'all symbols, all subgroups, missing and pending explicit; no calibration from results',
    'outcome':'same starting 1H open for 4/12/24h; endpoint direction and adverse/favorable excursion',
    'OI_CVD':'NOT_CAPTURED, never backfilled or inferred from volume',
    'no_order':True,'no_live_score_change':True,'not_trade_return':True}

def now():return int(time.time()*1000)
def close_trend(value,prior,mid):
    return 'UP' if value>mid and value>prior else 'DOWN' if value<mid and value<prior else 'MIXED'

def collect_prefix(symbol,tf,asof,fetcher):
    step=FRAME_MS[tf];slot=boundary(tf,asof);cursor=slot
    needed=slot-HISTORY*step;index={};hashes=[]
    for _ in range(4):
        page,h=fetcher('/api/v2/mix/market/history-candles',dict(symbol=symbol,productType='USDT-FUTURES',granularity=tf,limit=200,endTime=cursor))
        part=_parse_page(page,tf,cursor)
        if not part:raise ValueError('EMPTY_HISTORY')
        for t,b in part.items():
            if t==slot:continue  # inclusive boundary may contain a forming bar; never retain it
            if t+step>slot:raise ValueError('UNCONFIRMED_HISTORY_ROW')
            if t in index and index[t]!=b:raise ValueError('CONFLICTING_DUPLICATE')
            index[t]=b
        hashes.append(h)
        old=min(part)
        if old<=needed:break
        if old>=cursor:raise ValueError('PAGINATION_NOT_ADVANCING')
        cursor=old
    bars=prefix(index,tf,asof)
    return {'bars':bars,'page_hashes':hashes,'bars_sha256':digest(bars)}

def check_source(source,tf,asof):
    bars=source['bars'];step=FRAME_MS[tf];slot=boundary(tf,asof)
    if len(bars)!=HISTORY or source['bars_sha256']!=digest(bars):raise ValueError('SOURCE_HASH_OR_LENGTH')
    if not source['page_hashes'] or not all(isinstance(x,str) and len(x)==64 and all(c in '0123456789abcdef' for c in x) for x in source['page_hashes']):raise ValueError('SOURCE_PAGE_HASHES')
    index={}
    for i,raw in enumerate(bars):
        t=slot-(HISTORY-i)*step
        p=_parse_page([raw],tf,slot-1)
        if t not in p:raise ValueError('SOURCE_BOUNDARY')
        index[t]=p[t]
    if digest(prefix(index,tf,asof))!=source['bars_sha256']:raise ValueError('SOURCE_RECALC_MISMATCH')
    return index

def compute_frame(idx,tf,asof,base_bars):
    bars=prefix(idx,tf,asof);cl=[x[4] for x in bars];slot=boundary(tf,asof)
    e=frame_evidence(idx,tf,asof)
    rs=rsi(cl);mac=[a-b for a,b in zip(ema(cl,12),ema(cl,26))]
    hist=[a-b for a,b in zip(mac,ema(mac,9))]
    prior_vol=mean(b[5] for b in bars[-24:-4]);cur_vol=mean(b[5] for b in bars[-4:])
    st=structure_review(bars+[(slot,cl[-1],cl[-1],cl[-1],cl[-1],0)],tf,asof)
    if st.get('status')!='OK' or st['last_closed_time']+FRAME_MS[tf]!=slot:raise ValueError('STRUCTURE_CUTOFF')
    atr=st['atr14'];candidates=[]
    # A valid parent-frame hypothesis can already be broken in newer closed
    # child candles; use 1H from parent close through common cutoff only.
    tail=[b for b in base_bars if slot<=b[0]<asof]
    if len(tail)!=(asof-slot)//HOUR:raise ValueError('CHILD_COVERAGE')
    for w in st['wave']['alternatives']:
        d=w['direction'];level=w['active_leg_invalidation'];known=w['last_pivot_confirmed_close_ms']
        if d not in ('UP','DOWN') or not 0<level or not known<=slot:raise ValueError('WAVE_TIMESTAMP_OR_LEVEL')
        breached=any(b[3]<=level if d=='UP' else b[2]>=level for b in tail)
        candidates.append({'direction':d,'wave':w['wave'],'active_leg_invalidation':level,
                          'structural_invalidation':w['structural_invalidation'],
                          'confirmed_close_ms':known,'state':'BROKEN_BY_LATER_1H' if breached else 'ACTIVE_HYPOTHESIS'})
    active=[w['direction'] for w in candidates if w['state']=='ACTIVE_HYPOTHESIS']
    wave_dir=active[0] if active and len(set(active))==1 else 'MIXED' if active else 'UNKNOWN'
    e.update(reference_price=cl[-1],atr14=atr,supports=st['support_levels'],resistances=st['resistance_levels'],
             rsi14=rs[-1],rsi14_prior4=rs[-5],rsi_direction=close_trend(rs[-1],rs[-5],50),
             macd_hist=hist[-1],macd_hist_prior4=hist[-5],macd_direction=close_trend(hist[-1],hist[-5],0),
             volume_ratio=cur_vol/prior_vol if prior_vol>0 else None,
             wave_direction=wave_dir,wave_candidates=candidates)
    return e

def enrich(symbol,asof,sources):
    idx={tf:check_source(sources[tf],tf,asof) for tf in FRAMES}
    base_bars=prefix(idx['1H'],'1H',asof)
    e={tf:compute_frame(idx[tf],tf,asof,base_bars) for tf in FRAMES}
    base=e['1H']['ema_direction'];g=alignment(e)
    for tf in FRAMES:
        v=e[tf];g[tf+'_ema50_slope']=relation(base,side(v['ema50_slope_5bar_pct'],0))
        for k in ('rsi','macd','wave'):
            g[tf+'_'+k]=relation(base,v[k+'_direction'])
        vol=v['volume_ratio'];g[tf+'_volume']='UNAVAILABLE' if vol is None else 'AT_LEAST_PRIOR' if vol>=1 else 'BELOW_PRIOR'
    a=e['1H'];levels=a['resistances'] if base=='UP' else a['supports'] if base=='DOWN' else []
    gap=abs(levels[0]-a['reference_price'])/a['atr14'] if levels and a['atr14']>0 else None
    if gap is not None and not math.isfinite(gap):raise ValueError('INVALID_ATR_DISTANCE')
    g['1H_obstacle']='UNAVAILABLE' if gap is None else 'WITHIN_1_ATR' if gap<=1 else 'BEYOND_1_ATR'
    return {'symbol':symbol,'asof_ms':asof,'frames':e,'base_direction':base,'groups':g,
            'directional_obstacle_atr':gap,'future_start_open_ms':asof+HOUR,
            'due_ms':{str(h):asof+(h+1)*HOUR for h in HORIZONS},
            'oi_cvd_status':'NOT_CAPTURED'}

def freeze(fetcher,clock=now):
    started=clock();asof=boundary('1H',started)
    sources=defaultdict(dict);errors={};records=[];missing={}
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        fs={pool.submit(collect_prefix,s,t,asof,fetcher):(s,t) for s in SYMBOLS for t in FRAMES}
        for f in cf.as_completed(fs):
            s,t=fs[f]
            try:sources[s][t]=f.result()
            except Exception as e:errors[s+'/'+t]=str(e)[:200]
    for s in SYMBOLS:
        try:records.append(enrich(s,asof,sources[s]))
        except Exception as e:missing[s]=str(e)[:200]
    finished=clock()
    d={'protocol':PROTOCOL,'protocol_sha256':digest(PROTOCOL),'started_ms':started,'asof_ms':asof,
       'finished_ms':finished,'future_start_open_ms':asof+HOUR,'records':records,
       'sources':dict(sources),'source_errors':errors,'missing':missing}
    d['freeze_sha256']=digest(d)
    return d

def validate(d,require_complete=True):
    if d['protocol']!=PROTOCOL or d['protocol_sha256']!=digest(PROTOCOL) or d['freeze_sha256']!=digest({k:v for k,v in d.items() if k!='freeze_sha256'}):raise ValueError('FREEZE_HASH_MISMATCH')
    a=d['asof_ms']
    if a!=boundary('1H',d['started_ms']) or d['future_start_open_ms']!=a+HOUR or not a<=d['started_ms']<=d['finished_ms']<a+HOUR:
        raise ValueError('FREEZE_NOT_BEFORE_WINDOW')
    seen=set()
    for r in d['records']:
        s=r['symbol']
        if s not in SYMBOLS or s in seen or r!=enrich(s,a,d['sources'][s]):raise ValueError('RECORD_RECALC_OR_DUPLICATE')
        seen.add(s)
    if seen&set(d['missing']) or seen|set(d['missing'])!=set(SYMBOLS):raise ValueError('COHORT_COVERAGE')
    if require_complete and (d['missing'] or d['source_errors'] or len(seen)!=len(SYMBOLS)):raise ValueError('INCOMPLETE_FREEZE')
    return d

def evaluate(r,bars,h,observed):
    start=r['future_start_open_ms'];due=r['due_ms'][str(h)]
    if h not in HORIZONS or due!=start+h*HOUR or observed<due:raise ValueError('OUTCOME_NOT_DUE')
    index={}
    for raw in bars:
        p=_parse_page([raw],'1H',due-1)
        for t,b in p.items():
            if t<start or t in index:raise ValueError('OUTCOME_RANGE_OR_DUPLICATE')
            index[t]=b
    if set(index)!=set(range(start,due,HOUR)):raise ValueError('EXACT_OUTCOME_MISSING')
    b=[index[t] for t in sorted(index)];op=b[0][1];cl=b[-1][4];lo=min(x[3] for x in b);hi=max(x[2] for x in b)
    direction=r['base_direction'];change=(cl/op-1)*100
    adverse=favorable=signed=None
    if direction in ('UP','DOWN'):
        signed=change if direction=='UP' else -change
        adverse=max(0,(1-lo/op)*100 if direction=='UP' else (hi/op-1)*100)
        favorable=max(0,(hi/op-1)*100 if direction=='UP' else (1-lo/op)*100)
    touches=[]
    for tf,v in r['frames'].items():
        for w in v['wave_candidates']:
            if w['state']!='ACTIVE_HYPOTHESIS':continue
            level=w['active_leg_invalidation']
            touches.append({'frame':tf,'direction':w['direction'],'wave':w['wave'],'level':level,
                            'touched':lo<=level if w['direction']=='UP' else hi>=level})
    return {'start_open_ms':start,'end_close_ms':due,'observed_ms':observed,'movement':side(cl,op),
            'signed_pct':signed,'adverse_pct':adverse,'favorable_pct':favorable,
            'wave_boundary_touches':touches,'bars':b,'bars_sha256':digest(b)}

def follow_one(r,cut,fetcher,clock):
    ready=[h for h in HORIZONS if r['due_ms'][str(h)]<=cut];pending=[h for h in HORIZONS if h not in ready]
    out={};errors={}
    if ready:
        end=r['due_ms'][str(max(ready))]
        try:
            page,sha=fetcher('/api/v2/mix/market/history-candles',dict(symbol=r['symbol'],productType='USDT-FUTURES',granularity='1H',limit=200,endTime=end))
            idx={t:b for t,b in _parse_page(page,'1H',end).items() if t<end};observed=clock()
            for h in ready:
                due=r['due_ms'][str(h)]
                try:out[str(h)]={**evaluate(r,[idx[t] for t in range(r['future_start_open_ms'],due,HOUR)],h,observed),'page_sha256':sha}
                except Exception as e:errors[str(h)]=str(e)[:200]
        except Exception as e:
            errors={str(h):str(e)[:200] for h in ready}
    return {'symbol':r['symbol'],'asof_ms':r['asof_ms'],'base_direction':r['base_direction'],
            'groups':r['groups'],'outcomes':out,'errors':errors,'pending_hours':pending}

def summarize(rows):
    result={}
    for h in HORIZONS:
        groups=defaultdict(list)
        for r in rows:
            if str(h) not in r['outcomes']:continue
            groups['ALL'].append(r)
            for k,v in r['groups'].items():groups[k+'/'+v].append(r)
        result[str(h)]={}
        for k,vs in sorted(groups.items()):
            ds=[(r,r['outcomes'][str(h)]) for r in vs if r['base_direction'] in ('UP','DOWN')]
            ev=[(r,o) for r,o in ds if o['movement']!='FLAT']
            hit=sum(r['base_direction']==o['movement'] for r,o in ev)
            adv=[o['adverse_pct'] for r,o in ds]
            result[str(h)][k]={'observed':len(vs),'directional':len(ds),'nonflat':len(ev),'correct':hit,
                              'accuracy':hit/len(ev) if ev else None,
                              'coverage_of_completed':len(vs)/len(groups['ALL']),
                              'median_adverse_pct':median(adv) if adv else None,
                              'time_clusters':len({r['asof_ms'] for r,o in ev})}
    return result

def follow(d,fetcher,clock=now):
    validate(d);cut=clock();rows=[]
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        rows=list(pool.map(lambda r:follow_one(r,cut,fetcher,clock),d['records']))
    n=sum(len(r['outcomes']) for r in rows);e=sum(len(r['errors']) for r in rows);p=sum(len(r['pending_hours']) for r in rows)
    if n+e+p!=len(SYMBOLS)*len(HORIZONS):raise ValueError('HORIZON_COVERAGE')
    return {'protocol_sha256':d['protocol_sha256'],'freeze_sha256':d['freeze_sha256'],'cutoff_ms':cut,
            'completed':n,'failed':e,'pending':p,'rows':rows,'summary':summarize(rows),'not_trade_return':True}

def read_gz(p):
    with gzip.open(p,'rt',encoding='utf-8') as f:return json.load(f)
def write_gz(p,d):
    # Exclusive create, deterministic gzip header; never overwrite frozen inputs.
    with p.open('xb') as raw:
        with gzip.GzipFile(filename='',fileobj=raw,mode='wb',mtime=0) as f:f.write(json.dumps(d,sort_keys=True,separators=(',',':'),allow_nan=False).encode())
def main():
    from research_rebound_quality_537 import fetch
    p=argparse.ArgumentParser();p.add_argument('--out',required=True,type=Path);p.add_argument('--follow',type=Path);a=p.parse_args()
    if a.follow:
        d=follow(read_gz(a.follow),fetch);write_gz(a.out,d)
        print(json.dumps({k:d[k] for k in ('freeze_sha256','completed','failed','pending','summary')},allow_nan=False))
        if d['failed']:raise SystemExit('FOLLOW_DATA_FAILURE')
    else:
        d=freeze(fetch);write_gz(a.out,d)
        print(json.dumps({'source_errors':d['source_errors'],'missing':d['missing']},allow_nan=False),flush=True)
        validate(read_gz(a.out))
        print(json.dumps({'freeze_sha256':d['freeze_sha256'],'asof_ms':d['asof_ms'],'finished_ms':d['finished_ms'],
                          'future_start_open_ms':d['future_start_open_ms'],'due_ms':d['records'][0]['due_ms'],
                          'records':len(d['records']),'sources':sum(len(v) for v in d['sources'].values()),
                          'directions':{s:sum(r['base_direction']==s for r in d['records']) for s in ('UP','DOWN','FLAT')},
                          'groups':{k:dict((v,sum(r['groups'][k]==v for r in d['records'])) for v in sorted({r['groups'][k] for r in d['records']})) for k in d['records'][0]['groups']},
                          'active_wave_count':sum(w['state']=='ACTIVE_HYPOTHESIS' for r in d['records'] for v in r['frames'].values() for w in v['wave_candidates']),
                          'broken_wave_count':sum(w['state']=='BROKEN_BY_LATER_1H' for r in d['records'] for v in r['frames'].values() for w in v['wave_candidates'])},allow_nan=False))
if __name__=='__main__':main()
