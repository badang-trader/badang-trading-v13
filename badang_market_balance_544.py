"""Same latest completed bar: price, unsigned volume, verified OI, EMA, momentum, ATR.

No order, score, probability or position-side inference. Exact OI endpoints only.
"""
import math
from badang_analysis_v13 import ema,rsi
from badang_decision_427 import FRAME_MS,closed_bars
from badang_ema_context_539 import METHOD,PERIODS
from badang_level_strength_533 import FRAMES
from badang_market_context_517 import candle_index,interval_context,direction
from badang_oi_direct_516 import PERIOD_MS,endpoint_change
from badang_price_story_528 import obj,positive
from badang_wave_timeline_542 import chart_frame

def finite(v):return type(v) in (int,float) and math.isfinite(v)
def same(a,b):return finite(a) and finite(b) and math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-8)
def trusted(root,version,symbol,asof):
    return (root.get('version')==version and root.get('status')=='AVAILABLE' and root.get('symbol')==symbol
        and root.get('source_exchange')=='bitget' and root.get('as_of_ms')==asof
        and all(root.get(k) is False for k in ('used_in_score','entry_gate_changed','order_authorized','is_probability')))

def exact_oi(direct,merged,start,end,asof):
    result={'status':'UNAVAILABLE','reason':'NO_VERIFIED_SERIES','latest_compatible_end_ms':None,'evidence':None}
    if not 0<start<end<=asof:return dict(result,reason='INVALID_INTERVAL')
    possible=[];latest=[];any_series=False;compatible=False;conflict=False
    for period,step in PERIOD_MS.items():
        if step>end-start or start%step or end%step:continue
        compatible=True
        def safe(raw):
            return {t:v for t,v in obj(raw).items() if type(t) is int and 0<t<=asof and not t%step and finite(v) and v>=0}
        d=safe(direct.get(period));m=safe(merged.get(period))
        if not d:continue # archived-only never establishes live trust
        any_series=True
        overlap=set(d)&set(m)
        # Recheck merge trust even though upstream archive already applies this.
        if any(not same(d[t],m[t]) for t in overlap):
            conflict=True; m={}
        usable=dict(d)
        if len(overlap)>=2 and m:usable.update({t:v for t,v in m.items() if t not in d})
        latest.extend(t for t in usable if t<=end)
        ev=endpoint_change(usable,start,end)
        if ev is not None:
            possible.append(dict(ev,source_period=period,source='DIRECT' if start in d and end in d else 'ARCHIVE_SUPPLEMENTED'))
    result['latest_compatible_end_ms']=max(latest,default=None)
    if not compatible:return dict(result,reason='BOUNDARY_MISMATCH')
    if not possible:
        return dict(result,reason='ARCHIVE_CONFLICT' if conflict else 'NO_VERIFIED_SERIES' if not any_series else
                    'LATEST_BUCKET_MISSING' if end not in latest else 'EXACT_START_MISSING')
    # Overlapping verified granularities should describe identical last observations.
    # If they disagree, don't select the more convenient answer.
    first=possible[0]
    if any(not same(v['start_oi'],first['start_oi']) or not same(v['end_oi'],first['end_oi']) for v in possible):
        return dict(result,reason='CONFLICTING_VERIFIED_SERIES')
    chosen=max(possible,key=lambda v:(v['source']=='DIRECT',PERIOD_MS[v['source_period']]))
    return dict(result,status='AVAILABLE',reason=None,evidence=chosen,confirming_series=[v['source_period'] for v in possible])

def ema_evidence(root,tf,bars,end,asof,symbol):
    fallback={'status':'UNAVAILABLE','direction':'UNKNOWN','values':{}}
    f=obj(obj(root.get('frames')).get(tf));step=FRAME_MS[tf];ref=bars[-1][4]
    if (not trusted(root,'5.39',symbol,asof) or root.get('method')!=METHOD or root.get('periods')!=list(PERIODS)
        or f.get('status')!='AVAILABLE' or f.get('timeframe')!=tf or f.get('reference_close_ms')!=end
        or f.get('reference_price')!=ref or f.get('base_closed_count')!=len(bars)):return fallback
    count=f.get('closed_bar_count')
    if type(count) is not int or not len(bars)<=count<=5000 or f.get('first_open_ms')!=end-count*step:return fallback
    values={}
    for k in (20,50,200):
        v=obj(obj(f.get('values')).get(str(k)));trace=v.get('chart_trace')
        if count<k or not isinstance(trace,list) or len(trace)!=min(24,count-k+1):continue
        if not all(isinstance(t,dict) and t.get('open_time_ms')==end-(len(trace)-i)*step and positive(t.get('price')) for i,t in enumerate(trace)):continue
        if trace[-1]['price']!=v.get('price') or v.get('warmup_after_seed')!=count-k:continue
        # Independently validate the supplied EMA recursion on actual recent closes.
        recent=bars[-len(trace):]
        if any(not math.isclose(trace[i]['price'],trace[i-1]['price']+(recent[i][4]-trace[i-1]['price'])*2/(k+1),rel_tol=1e-10,abs_tol=1e-15) for i in range(1,len(trace))):continue
        val=trace[-1]['price'];prior=trace[-6]['price'] if len(trace)>=6 else None
        if prior!=v.get('previous_5bar_price'):continue
        values[str(k)]={'price':val,'previous_5bar_price':prior,'slope_5bar_pct':(val/prior-1)*100 if prior else None,'position':direction(ref-val)}
    if not values:return fallback
    a,b=values.get('20'),values.get('50');d='UNKNOWN'
    if a and b and a['previous_5bar_price'] is not None:
        d='UP' if ref>a['price']>b['price'] and a['price']>a['previous_5bar_price'] else 'DOWN' if ref<a['price']<b['price'] and a['price']<a['previous_5bar_price'] else 'MIXED'
    return {'status':'AVAILABLE','direction':d,'values':values}

def momentum(bars):
    c=[b[4] for b in bars];rs=rsi(c);mac=[a-b for a,b in zip(ema(c,12),ema(c,26))];hist=[a-b for a,b in zip(mac,ema(mac,9))]
    def trend(v,prior,mid):
        return 'UP' if v>mid and v>prior else 'DOWN' if v<mid and v<prior else 'MIXED'
    tr=[max(bars[i][2]-bars[i][3],abs(bars[i][2]-bars[i-1][4]),abs(bars[i][3]-bars[i-1][4])) for i in range(1,len(bars))]
    atr=sum(tr[:14])/14;previous=atr
    for v in tr[14:]:
        previous=atr;atr=(13*atr+v)/14
    return {'rsi14':rs[-1],'rsi14_prior4':rs[-5],'rsi_direction':trend(rs[-1],rs[-5],50),
            'macd_histogram':hist[-1],'macd_histogram_prior4':hist[-5],'macd_direction':trend(hist[-1],hist[-5],0),
            'atr14':atr,'previous_atr14':previous,'true_range':tr[-1],'range_vs_prior_atr':tr[-1]/previous if previous>0 else None}

def frame_balance(item,record,tf,asof,direct,merged):
    fallback={'status':'UNAVAILABLE','timeframe':tf,'reason':'UNVERIFIED_LATEST_FRAME'}
    symbol=item.get('symbol');st=obj(obj(item.get('structure_427')).get(tf));root=obj(item.get('wave_timeline_542'))
    timeline=obj(obj(root.get('frames')).get(tf))
    if not trusted(root,'5.42',symbol,asof) or timeline.get('status')!='AVAILABLE' or timeline!=chart_frame(record,st,tf,symbol,asof):return fallback
    bars,_=closed_bars(record.get('candles'),tf,asof)
    if not bars:return fallback
    step=FRAME_MS[tf];end=timeline['reference_close_ms'];ref=timeline['reference_price']
    index=candle_index({tf:record},asof);windows=[]
    for n in (1,4):
        start=end-n*step;oi=exact_oi(direct,merged,start,end,asof)
        flow=interval_context(index,start,end,asof,preferred_tf=tf,oi_evidence=oi['evidence'])
        if flow['status'] not in ('PRICE_VOLUME_AVAILABLE','ALIGNED_CONTEXT_AVAILABLE'):return fallback
        windows.append(dict(flow,oi=oi))
    em=ema_evidence(obj(item.get('ema_context_539')),tf,bars,end,asof,symbol)
    m=momentum(bars)
    if round(m['atr14'],8)!=st.get('atr14'):return dict(fallback,reason='ATR_REFERENCE_MISMATCH')
    # Directional descriptions are not weighted votes. OI, volume and ATR are
    # non-directional. Prior-turn divergence stays in the 5.43 panel.
    directions={'PRICE_4_BARS':windows[1]['price_direction'],'EMA_20_50':em['direction'],
                'RSI_14':m['rsi_direction'],'MACD_HISTOGRAM':m['macd_direction'],
                'PRICE_VS_EMA_200':em['values'].get('200',{}).get('position','UNKNOWN')}
    tech=obj(item.get('technical_alignment_543'));ta=obj(obj(tech.get('frames')).get(tf))
    if trusted(tech,'5.43',symbol,asof) and ta.get('status')=='AVAILABLE' and ta.get('reference_close_ms')==end and ta.get('reference_price')==ref:
        for d in ta.get('divergences',[]):
            if d.get('is_latest_turn') is True and d.get('direction') in ('UP','DOWN') and any(q.get('status')=='UNBROKEN' for q in d.get('indicators',[])):
                directions['LATEST_PIVOT_DIVERGENCE_'+d['direction']]=d['direction']
    return dict(fallback,status='AVAILABLE',reason=None,reference_close_ms=end,reference_price=ref,windows=windows,
                ema=em,momentum=m,directions=directions,opposing_evidence='UP' in directions.values() and 'DOWN' in directions.values(),
                oi_available_windows=sum(w['oi']['status']=='AVAILABLE' for w in windows),history_bars=len(bars))

def market_balance(item,frame_data,mode,asof,direct,merged):
    out={'version':'5.44','status':'UNAVAILABLE','symbol':item.get('symbol'),'source_exchange':'bitget','as_of_ms':asof,
         'used_in_score':False,'entry_gate_changed':False,'order_authorized':False,'is_probability':False,'frames':{}}
    if mode not in FRAMES or type(asof) is not int or item.get('analysis_as_of_ms')!=asof or item.get('exchange')!='bitget':return out
    # Direct histories are normalized by the source gate before being passed here.
    for tf in FRAMES[mode]:
        out['frames'][tf]=frame_balance(item,obj(frame_data.get(tf)),tf,asof,obj(direct),obj(merged))
    if any(f['status']=='AVAILABLE' for f in out['frames'].values()):out['status']='AVAILABLE'
    return out
