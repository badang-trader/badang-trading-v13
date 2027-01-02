"""Same-low-to-reference closed-candle EMA/flow facts, independent of scoring.
EMA values at the low candle CLOSE are not intrabar support prices.
"""
import math
from badang_decision_427 import FRAME_MS,closed_bars
from badang_market_rolling_518 import WINDOWS
from badang_ema_context_539 import PERIODS,METHOD
from badang_price_story_528 import obj,positive

def finite(v):
    return not isinstance(v,bool) and isinstance(v,(int,float)) and math.isfinite(v)
def direction(v):
    return 'UP' if v>0 else 'DOWN' if v<0 else 'FLAT'
def transition(start_price,end_price,start_ema,end_ema):
    above_start=start_price>start_ema;above_end=end_price>end_ema
    return ('HELD_ABOVE' if above_start else 'RECOVERED') if above_end else ('LOST' if above_start else 'NOT_ABOVE')

def rebound_ema(item,frame_data,mode,asof):
    out={'version':'5.41','status':'UNAVAILABLE','source_exchange':'bitget','symbol':item.get('symbol'),
         'as_of_ms':asof,'used_in_score':False,'entry_gate_changed':False,'order_authorized':False,
         'is_probability':False,'reason':'UNVERIFIED_EPISODE','episode':None,'flow':None,
         'ema':{},'low_band_periods':[],'current_band_periods':[]}
    def trusted(v,version):
        return (v.get('version')==version and v.get('status')=='AVAILABLE' and v.get('source_exchange')=='bitget'
                and all(v.get(k) is False for k in ('used_in_score','entry_gate_changed','order_authorized','is_probability')))
    if mode not in WINDOWS or type(asof) is not int or item.get('analysis_as_of_ms')!=asof or item.get('exchange')!='bitget':return out
    q=obj(item.get('rebound_quality_537'));e=obj(q.get('episode'))
    a=obj(item.get('rebound_alignment_535'));ae=obj(a.get('episode'));r=obj(item.get('rebound_532'));re=obj(r.get('episode'))
    if not trusted(q,'5.37') or not trusted(a,'5.35') or r.get('version')!='5.32' or r.get('status')!='AVAILABLE' or r.get('source_exchange')!='bitget' or any(r.get(k) is not False for k in ('used_in_score','entry_gate_changed','order_authorized')):return out
    keys=('stage','frame','lower','upper','reference_close_ms','reference_price','observed_low_close_ms','observed_low','event_close_ms')
    if any(e.get(k)!=ae.get(k) or e.get(k)!=re.get(k) for k in keys):return out
    _,tf,_=WINDOWS[mode];step=FRAME_MS[tf];rec=obj(frame_data.get(tf))
    if e.get('frame')!=tf or rec.get('exchange')!='bitget' or rec.get('symbol')!=item.get('symbol'):return out
    bars,_=closed_bars(rec.get('candles'),tf,asof)
    if not bars:return out
    end=bars[-1][0]+step;price=bars[-1][4];start=e.get('observed_low_close_ms');lo=e.get('lower');hi=e.get('upper')
    if (e.get('reference_close_ms')!=end or e.get('reference_price')!=price or type(start) is not int
        or not 0<start<=end or not 0<=end-start<=11*step or (end-start)%step
        or not 0<=asof-end<=step+120000 or not positive(lo) or not positive(hi) or lo>=hi):return out
    low=next((b for b in bars if b[0]+step==start),None)
    if low is None or low[3]!=e.get('observed_low') or low[4]!=re.get('low_candle_close'):return out
    em=obj(item.get('ema_context_539'));v=obj(obj(em.get('frames')).get(tf))
    if (not trusted(em,'5.39') or em.get('symbol')!=item.get('symbol') or em.get('as_of_ms')!=asof
        or em.get('method')!=METHOD or em.get('periods')!=list(PERIODS)
        or v.get('status')!='AVAILABLE' or v.get('timeframe')!=tf or v.get('reference_close_ms')!=end
        or v.get('reference_price')!=price or v.get('base_closed_count')!=len(bars)):
        return dict(out,reason='SAME_FRAME_EMA_UNVERIFIED')
    count=v.get('closed_bar_count')
    if type(count) is not int or not len(bars)<=count<=5000 or v.get('first_open_ms')!=end-count*step:return dict(out,reason='SAME_FRAME_EMA_UNVERIFIED')
    values={};low_band=[];current_band=[]
    for k in PERIODS:
        b=obj(obj(v.get('values')).get(str(k)));trace=b.get('chart_trace')
        if count<k or not isinstance(trace,list) or len(trace)!=min(24,count-k+1):continue
        if not all(isinstance(t,dict) and t.get('open_time_ms')==end-(len(trace)-i)*step and positive(t.get('price')) for i,t in enumerate(trace)):continue
        last=trace[-1]['price'];at_low=next((t['price'] for t in trace if t['open_time_ms']==start-step),None)
        if last!=b.get('price') or not positive(at_low):continue
        val={'period':k,'low_close_ema':at_low,'reference_close_ema':last,
             'change_pct':(last/at_low-1)*100,'direction':direction(last-at_low),
             'transition':transition(low[4],price,at_low,last) if start<end else 'WAIT_NEXT_CLOSE',
             'low_in_band':lo<=at_low<=hi,'current_in_band':lo<=last<=hi}
        if val['low_in_band']:low_band.append(k)
        if val['current_in_band']:current_band.append(k)
        values[str(k)]=val
    if not values:return dict(out,reason='EMA_TRACE_UNVERIFIED')
    # Same interval, inherited from the independently checked 5.35 and 5.37.
    f=obj(a.get('flow'));old=obj(r.get('flow'));qf=obj(q.get('flow'))
    same=(start<end and f.get('status') in ('PRICE_VOLUME_AVAILABLE','ALIGNED_CONTEXT_AVAILABLE')
          and f.get('source_exchange')=='bitget' and f.get('used_in_score') is False
          and f.get('price_frame')==tf and f.get('start_ms')==start and f.get('end_ms')==end
          and f.get('start_close')==low[4] and f.get('end_close')==price
          and all(f.get(k)==old.get(k) for k in ('status','start_ms','end_ms','price_change_pct','volume_ratio','oi_change_pct')))
    pc=f.get('price_change_pct');vol=f.get('volume_ratio');oi=f.get('oi_change_pct')
    pd=direction(pc) if same and finite(pc) and abs(pc-round((price/low[4]-1)*100,5))<1e-8 else 'UNKNOWN'
    vd=f.get('volume_context') if same and finite(vol) and vol>=0 and f.get('volume_context') in ('ABOVE','BELOW','EQUAL') else 'UNKNOWN'
    od=direction(oi) if same and f.get('status')=='ALIGNED_CONTEXT_AVAILABLE' and f.get('oi_value_kind')=='LAST_OBSERVATION_WITHIN_BUCKET' and finite(oi) else 'UNKNOWN'
    flow={'price_direction':pd if pd==qf.get('price_direction') else 'UNKNOWN',
          'volume_context':vd if vd==qf.get('volume_context') else 'UNKNOWN',
          'oi_direction':od if od==qf.get('oi_direction') else 'UNKNOWN'}
    flow.update(price_change_pct=pc if flow['price_direction']!='UNKNOWN' else None,
                volume_ratio=vol if flow['volume_context']!='UNKNOWN' else None,
                oi_change_pct=oi if flow['oi_direction']!='UNKNOWN' else None)
    return dict(out,status='AVAILABLE',reason=None,episode={k:e[k] for k in keys}|{'low_close_price':low[4],
         'position':'ABOVE' if price>hi else 'BELOW' if price<lo else 'INSIDE'},
         flow=flow,ema=values,low_band_periods=low_band,current_band_periods=current_band,
         window_status='WAIT_NEXT_CLOSE' if start==end else 'OBSERVED',bars_since_low=(end-start)//step)
