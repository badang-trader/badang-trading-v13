"""Current closed-candle wave timeline, separate from legacy and scoring.

Confirmed historical swing endpoints are immutable facts, while labels remain
hypotheses. The latest closed price and observed post-pivot range are not
confirmed Elliott endpoints. No forecast geometry or synthetic candle.
"""
from badang_decision_427 import FRAME_MS,closed_bars,confirmed_turns
from badang_level_strength_533 import FRAMES
from badang_price_story_528 import obj,positive

LOOKBACK=64
WINDOW=3

def chart_frame(record,structure,tf,symbol,asof):
    fallback={'status':'UNAVAILABLE','timeframe':tf,'reason':'UNVERIFIED_FRAME'}
    if record.get('exchange')!='bitget' or record.get('symbol')!=symbol or structure.get('status')!='OK' or structure.get('timeframe')!=tf:return fallback
    bars,_=closed_bars(record.get('candles'),tf,asof)
    if not bars:return fallback
    step=FRAME_MS[tf];end=bars[-1][0]+step;ref=bars[-1][4]
    if (not 0<=asof-end<step or structure.get('last_closed_time')!=end-step
        or structure.get('last_closed_price')!=ref):return dict(fallback,reason='STALE_OR_DIFFERENT_REFERENCE')
    recent=bars[-LOOKBACK:];turns=confirmed_turns(recent,window=WINDOW)
    pts=[{'open_ms':t['time'],'close_ms':t['time']+step,'price':t['price'],'kind':t['kind'],
          'confirmed_close_ms':t['confirmed_at']+step,'bars_since_pivot':(end-t['time']-step)//step} for t in turns]
    assert all(p['confirmed_close_ms']<=end for p in pts)
    plot=[{'open_ms':b[0],'high':b[2],'low':b[3],'close':b[4]} for b in recent]
    def range_after(p):
        # The pivot candle itself is excluded; we don't know intrabar order.
        after=[b for b in recent if b[0]>p['open_ms']]
        if not after:return None
        hi=max(after,key=lambda b:(b[2],b[0]));lo=min(after,key=lambda b:(b[3],-b[0]))
        return {'from_close_ms':p['close_ms'],'to_close_ms':end,'bar_count':len(after),
                'high':hi[2],'high_close_ms':hi[0]+step,'low':lo[3],'low_close_ms':lo[0]+step}
    out=dict(fallback,status='AVAILABLE',reason=None,reference_open_ms=end-step,reference_close_ms=end,reference_price=ref,
             bars=plot,confirmed_points=pts,current_range=range_after(pts[-1]) if pts else None,
             candidates=[],candidate_rejections=0)
    # Display only the actual last validated turns underlying the shipped
    # hypothesis. Do not reuse legacy broad-radius historical candidates.
    for c in obj(structure.get('wave')).get('alternatives',[]):
        if not isinstance(c,dict):out['candidate_rejections']+=1;continue
        wave=c.get('wave');direction=c.get('direction')
        if wave not in (3,5) or direction not in ('UP','DOWN') or len(pts)<wave:out['candidate_rejections']+=1;continue
        p=pts[-wave:]
        if (c.get('reference_price')!=ref or c.get('pivot_times')!=[t['open_ms'] for t in p]
            or c.get('pivot_prices')!=[round(t['price'],8) for t in p]
            or c.get('last_pivot_time')!=p[-1]['open_ms']
            or c.get('last_pivot_confirmed_close_ms')!=p[-1]['confirmed_close_ms']
            or c.get('invalidation')!=round(p[-1]['price'],8)
            or c.get('active_leg_invalidation')!=round(p[-1]['price'],8)):
            out['candidate_rejections']+=1;continue
        sign=1 if direction=='UP' else -1
        if p[-1]['kind']!=('L' if sign==1 else 'H') or (ref-p[-1]['price'])*sign<=0:
            out['candidate_rejections']+=1;continue
        ran=range_after(p[-1])
        if not ran or ((ran['low'] if sign==1 else ran['high'])-p[-1]['price'])*sign<=0:
            out['candidate_rejections']+=1;continue
        ext=ran['high'] if sign==1 else ran['low']
        ext_time=ran['high_close_ms'] if sign==1 else ran['low_close_ms']
        ext_age=(end-ext_time)//step
        out['candidates'].append({'wave':wave,'direction':direction,'stage':c.get('stage'),
             'points':p,'observed_extreme':ext,'observed_extreme_close_ms':ext_time,
             'observed_extreme_age_bars':ext_age,'extreme_is_confirmed_pivot':False,
             'latest_to_extreme_pct':(ref/ext-1)*100,'active_leg_invalidation':p[-1]['price'],
             'structural_invalidation':p[0]['price'] if wave==3 else p[1]['price'],
             'bars_since_last_confirmed_pivot':p[-1]['bars_since_pivot'],
             'bars_since_pivot_confirmation':(end-p[-1]['confirmed_close_ms'])//step})
    return out

def wave_timeline(item,frame_data,mode,asof):
    out={'version':'5.42','status':'UNAVAILABLE','source_exchange':'bitget','symbol':item.get('symbol'),
         'as_of_ms':asof,'used_in_score':False,'entry_gate_changed':False,'order_authorized':False,
         'is_probability':False,'lookback':LOOKBACK,'pivot_confirmation_bars':WINDOW,'frames':{}}
    if (mode not in FRAMES or type(asof) is not int or item.get('analysis_as_of_ms')!=asof
        or item.get('exchange')!='bitget' or not isinstance(item.get('symbol'),str)):return out
    for tf in FRAMES[mode]:
        out['frames'][tf]=chart_frame(obj(frame_data.get(tf)),obj(obj(item.get('structure_427')).get(tf)),tf,item['symbol'],asof)
    if any(f['status']=='AVAILABLE' for f in out['frames'].values()):out['status']='AVAILABLE'
    return out
