"""Optional, score-neutral EMA history extension for the exact scan cutoffs.
Never replace primary candles. Only prepend real contiguous Bitget history.
A longer SMA-seeded EMA reference is not exchange-chart parity or probability.
"""
from concurrent.futures import ThreadPoolExecutor
import math
from badang_decision_427 import FRAME_MS, closed_bars
from badang_level_strength_533 import FRAMES
from badang_price_story_528 import obj,positive

PERIODS=(20,50,120,200,365)
TARGET=540
MAX_PAGES=2
METHOD='SMA_SEED_THEN_RECURSIVE_EMA'

def fetch_history(symbol,tf,cursor):
    from bitget_market_data import _get
    return _get('/api/v2/mix/market/history-candles',
                {'symbol':symbol,'productType':'USDT-FUTURES','granularity':tf,
                 'endTime':str(cursor),'limit':'200'},optional_history=True)

def _parse_page(page,tf,cursor):
    if not isinstance(page,list) or len(page)>200:raise ValueError('invalid page size')
    step=FRAME_MS[tf];offset=16*3600000 if tf=='1D' else 0;result={}
    for row in page:
        if not isinstance(row,(list,tuple)) or len(row)<6 or any(isinstance(v,bool) for v in row[:6]):
            raise ValueError('invalid candle')
        t=float(row[0]);v=tuple(float(a) for a in row[1:6]);o,h,l,c,vol=v
        if not math.isfinite(t) or not t.is_integer() or not 0<=t<=cursor or (int(t)-offset)%step:
            raise ValueError('misaligned or future candle')
        if not all(math.isfinite(x) for x in v) or min(o,h,l,c)<=0 or vol<0 or h<max(o,l,c) or l>min(o,h,c):
            raise ValueError('invalid OHLCV')
        t=int(t);b=(t,*v)
        if t in result and result[t]!=b:raise ValueError('conflicting duplicate')
        result[t]=b
    return result

def extend(bars,tf,symbol,fetcher):
    # Preserve the original series exactly; only extra historical prefix is optional.
    series=list(bars);base=len(series);step=FRAME_MS[tf];pages=0;reason='TARGET_REACHED'
    for _ in range(MAX_PAGES):
        if len(series)>=TARGET:break
        cursor=series[0][0]
        try:
            page=fetcher(symbol,tf,cursor);pages+=1
        except Exception:
            reason='HISTORY_REQUEST_FAILED';break
        try:
            older=_parse_page(page,tf,cursor)
            if cursor in older and older[cursor]!=series[0]:raise ValueError('conflicting overlap')
        except (ValueError,TypeError,OverflowError):
            reason='INVALID_HISTORY_PAGE';break
        if not older or not any(t<cursor for t in older):
            reason='NO_OLDER_DATA';break
        prefix=[];next_time=cursor-step
        while next_time in older:
            prefix.append(older[next_time]);next_time-=step
        # Accept only the contiguous suffix adjacent to existing verified data;
        # never cross a gap or use a fabricated candle.
        if not prefix:
            reason='HISTORY_GAP';break
        series=list(reversed(prefix))+series
        if any(t<next_time for t in older):
            reason='HISTORY_GAP';break
    else:
        if len(series)<TARGET:reason='PAGE_BUDGET_REACHED'
    if len(series)>=TARGET:reason='TARGET_REACHED'
    # Retain original count if already larger than the supplemental target;
    # otherwise keep the latest fixed target, with the exact original suffix.
    series=series[-max(TARGET,base):]
    return series,pages,reason

def metrics(bars):
    count=len(bars);price=bars[-1][4];values={}
    for k in PERIODS:
        if count<k:
            values[str(k)]=None;continue
        seed=sum(b[4] for b in bars[:k])/k
        trace=[seed]
        for b in bars[k:]:trace.append(trace[-1]+(b[4]-trace[-1])*2/(k+1))
        v=trace[-1];prior=trace[-6] if len(trace)>=6 else None
        values[str(k)]={'price':v,'distance_pct':(price/v-1)*100,
                       'previous_5bar_price':prior,'slope_5bar_pct':(v/prior-1)*100 if prior else None,
                       'chart_trace':[{'open_time_ms':b[0],'price':a} for b,a in zip(bars[-min(24,len(trace)):],trace[-24:])],
                       'warmup_after_seed':count-k}
    ready=[k for k in PERIODS if values[str(k)] is not None]
    vv=[values[str(k)]['price'] for k in ready]
    order='UNAVAILABLE' if len(vv)<2 else 'BULLISH' if all(a>b for a,b in zip(vv,vv[1:])) else 'BEARISH' if all(a<b for a,b in zip(vv,vv[1:])) else 'MIXED'
    comparable=[k for k in ready if values[str(k)]['previous_5bar_price'] is not None]
    spreads=None
    if len(comparable)>=2:
        current=[values[str(k)]['price'] for k in comparable]
        previous=[values[str(k)]['previous_5bar_price'] for k in comparable]
        a=(max(current)/min(current)-1)*100;b=(max(previous)/min(previous)-1)*100
        spreads={'periods':comparable,'now_pct':a,'previous_pct':b,'change_pp':a-b}
    return {'values':values,'ready_periods':ready,'missing_periods':[k for k in PERIODS if k not in ready],
            'array':order,'spread':spreads}

def _frame(tf,record,symbol,asof,fetcher):
    baseout={'status':'UNAVAILABLE','timeframe':tf,'reason':'UNVERIFIED_FRAME'}
    if record.get('exchange')!='bitget' or record.get('symbol')!=symbol:return baseout
    bars,_=closed_bars(record.get('candles'),tf,asof)
    if not bars:return baseout
    step=FRAME_MS[tf];end=bars[-1][0]+step
    if not 0<=asof-end<=step+120000:return dict(baseout,reason='STALE_FRAME')
    series,pages,status=extend(bars,tf,symbol,fetcher)
    assert series[-len(bars):]==bars
    return dict(baseout,status='AVAILABLE',reason=None,reference_close_ms=end,reference_price=bars[-1][4],
                base_closed_count=len(bars),closed_bar_count=len(series),added_count=len(series)-len(bars),
                first_open_ms=series[0][0],history_status=status,pages=pages,**metrics(series))

def _overlaps(item,frames):
    rank=obj(item.get('level_rank_538'));p=obj(item.get('reversal_path_514'))
    if (rank.get('version')!='5.38' or rank.get('status')!='AVAILABLE' or rank.get('used_in_score') is not False
        or rank.get('source_exchange')!='bitget' or rank.get('reference_close_ms')!=p.get('reference_close_ms')
        or rank.get('reference_price')!=p.get('reference_price')):return {}
    end=rank['reference_close_ms'];result={}
    for group,g in rank.get('groups',{}).items():
        if group not in ('paths','nearby_paths'):continue
        for side,q in g.items():
            direction={'SUPPORT':'DOWN','RESISTANCE':'UP'}.get(side)
            paths=[v for v in p.get(group,[]) if v.get('direction')==direction]
            zs=q.get('zones',[])
            if len(paths)!=1 or len(paths[0]['zones'])!=len(zs):continue
            out=[]
            for i,(z,original) in enumerate(zip(zs,paths[0]['zones']),1):
                lo,hi=z.get('low'),z.get('high')
                if (z.get('ordinal')!=i or lo!=original.get('low') or hi!=original.get('high')
                    or not positive(lo) or not positive(hi) or lo>=hi):break
                matches=[]
                for tf,ctx in frames.items():
                    if ctx.get('status')!='AVAILABLE' or ctx['reference_close_ms']>end:continue
                    for k,v in ctx['values'].items():
                        if v is not None and lo<=v['price']<=hi:
                            matches.append({'frame':tf,'period':int(k),'price':v['price'],'reference_close_ms':ctx['reference_close_ms']})
                out.append({'ordinal':i,'low':lo,'high':hi,'matches':matches})
            if len(out)==len(zs):result.setdefault(group,{})[side]=out
    return result

def ema_context(item,frame_data,mode,asof,fetcher=fetch_history):
    symbol=item.get('symbol')
    out={'version':'5.39','status':'UNAVAILABLE','source_exchange':'bitget','symbol':symbol,
         'used_in_score':False,'entry_gate_changed':False,'order_authorized':False,'is_probability':False,
         'method':METHOD,'target_closed_bars':TARGET,'periods':list(PERIODS),'as_of_ms':asof,'frames':{},'overlaps':{}}
    if (mode not in FRAMES or type(asof) is not int or item.get('analysis_as_of_ms')!=asof or item.get('exchange')!='bitget'
        or not isinstance(symbol,str) or not symbol.endswith('USDT')):return out
    # Optional requests use the existing exchange throttle and one attempt each;
    # no more than two pages per timeframe. Isolate failures from every score.
    tfs=FRAMES[mode]
    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks={tf:pool.submit(_frame,tf,obj(frame_data.get(tf)),symbol,asof,fetcher) for tf in tfs}
        for tf,task in tasks.items():
            try:out['frames'][tf]=task.result()
            except Exception:out['frames'][tf]={'status':'UNAVAILABLE','timeframe':tf,'reason':'EMA_CONTEXT_FAILED'}
    if any(c['status']=='AVAILABLE' for c in out['frames'].values()):
        out['status']='AVAILABLE';out['overlaps']=_overlaps(item,out['frames'])
    return out
