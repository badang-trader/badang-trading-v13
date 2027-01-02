"""Synchronized technical evidence, not a new signal or a score adjustment."""
from math import isfinite
from badang_analysis_v13 import ema, rsi
from badang_decision_427 import FRAME_MS, closed_bars
from badang_level_strength_533 import FRAMES
from badang_price_story_528 import obj
from badang_wave_timeline_542 import chart_frame

RATIOS=(.236,.382,.5,.618,.786)

def fib_context(points,bars,ref):
    if len(points)<2:return {'status':'UNAVAILABLE','reason':'TWO_CONFIRMED_TURNS_REQUIRED'}
    a,b=points[-2:];start,end=a['price'],b['price']
    sign=1 if a['kind']=='L' and b['kind']=='H' else -1
    if (end-start)*sign<=0:return {'status':'UNAVAILABLE','reason':'INVALID_SWING'}
    after=[x for x in bars if x[0]>b['open_ms']]
    lo=min(x[3] for x in after);hi=max(x[2] for x in after)
    origin_extreme=lo if sign==1 else hi;end_extreme=hi if sign==1 else lo
    origin='BROKEN' if (origin_extreme-start)*sign<0 else 'TOUCHED' if origin_extreme==start else 'UNBROKEN'
    extension=(end_extreme-end)*sign>0
    ratio=(end-ref)/(end-start)
    return {'status':'AVAILABLE','direction':'UP' if sign==1 else 'DOWN','origin':a,'end':b,
            'levels':[{'ratio':r,'price':end-(end-start)*r} for r in RATIOS],
            'current_retracement':ratio,'current_position':'BEYOND_END' if ratio<0 else 'AT_END' if ratio==0 else 'INSIDE_RANGE' if ratio<1 else 'AT_ORIGIN' if ratio==1 else 'BEYOND_ORIGIN',
            'origin_status':origin,'origin_extreme':origin_extreme,'end_extended':extension,
            'post_end_extreme':end_extreme,'post_end_low':lo,'post_end_high':hi}

def divergence_context(points,bars,step,end):
    bytime={x[0]:i for i,x in enumerate(bars)}
    closes=[x[4] for x in bars]
    rs=rsi(closes)
    mac=[None if i<25 else a-b for i,(a,b) in enumerate(zip(ema(closes,12),ema(closes,26)))]
    out=[]
    for kind in ('L','H'):
        pivots=[p for p in points if p['kind']==kind]
        side='UP' if kind=='L' else 'DOWN';sign=1 if kind=='L' else -1
        if len(pivots)<2:
            out.append({'direction':side,'status':'UNAVAILABLE','reason':'TWO_SAME_KIND_TURNS_REQUIRED','indicators':[]});continue
        a,b=pivots[-2:];i,j=bytime[a['open_ms']],bytime[b['open_ms']]
        after=bars[j+1:];extreme=min(x[3] for x in after) if sign==1 else max(x[2] for x in after)
        breach=(extreme-b['price'])*sign<0
        age=(end-b['confirmed_close_ms'])//step;distance=j-i
        dp=(b['price']-a['price'])*sign
        indicators=[]
        for name,values,minimum in (('RSI',rs,3),('MACD',mac,b['price']*.0002)):
            u,v=values[i],values[j]
            evidence={'indicator':name,'prior_value':u,'latest_value':v,'type':None,'status':'UNAVAILABLE'}
            if u is not None and v is not None and isfinite(u) and isfinite(v):
                di=(v-u)*sign
                typ='REGULAR' if dp<0 and di>0 else 'HIDDEN' if dp>0 and di<0 else None
                strong=bool(typ and abs(dp)/a['price']>=.0012 and abs(di)>=minimum and 5<=distance<=65)
                evidence.update(type=typ,status=('NOT_OBSERVED' if not typ else 'BELOW_EXISTING_FILTER' if not strong else 'BROKEN' if breach else 'OLDER_THAN_FILTER' if age>17 else 'UNBROKEN'),passes_existing_geometry_filter=strong)
            indicators.append(evidence)
        out.append({'direction':side,'status':'AVAILABLE','prior':a,'latest':b,
                    'is_latest_turn':b==points[-1],'bars_since_confirmation':age,'distance_bars':distance,
                    'boundary_status':'BROKEN' if breach else 'TOUCHED' if extreme==b['price'] else 'UNBROKEN',
                    'post_pivot_extreme':extreme,'indicators':indicators})
    return out

def frame_alignment(record,structure,timeline,tf,symbol,asof):
    fallback={'status':'UNAVAILABLE','timeframe':tf,'reason':'UNVERIFIED_SHARED_TIMELINE'}
    if timeline.get('status')!='AVAILABLE' or timeline!=chart_frame(record,structure,tf,symbol,asof):return fallback
    bars,_=closed_bars(record.get('candles'),tf,asof)
    if not bars:return fallback
    points=timeline['confirmed_points'];end=timeline['reference_close_ms'];ref=timeline['reference_price']
    div=divergence_context(points,bars,FRAME_MS[tf],end)
    current_directions=[p['direction'] for p in div if any(i['status']=='UNBROKEN' for i in p['indicators'])]
    return dict(fallback,status='AVAILABLE',reason=None,reference_close_ms=end,reference_price=ref,
        latest_turn=points[-1] if points else None,fibonacci=fib_context(points,bars,ref),divergences=div,
        divergence_directions=current_directions,opposing_evidence=len(current_directions)>1,
        oscillator_source={'RSI':'Wilder RSI14','MACD':'EMA12 minus EMA26 (line, not histogram)','history_bars':len(bars)},
        thresholds={'price_change_fraction':.0012,'rsi_change':3,'macd_change_price_fraction':.0002,'pivot_distance_bars':[5,65],'max_age_after_confirmation_bars':17})

def technical_alignment(item,frame_data,mode,asof):
    out={'version':'5.43','status':'UNAVAILABLE','symbol':item.get('symbol'),'source_exchange':'bitget',
         'as_of_ms':asof,'used_in_score':False,'entry_gate_changed':False,'order_authorized':False,
         'is_probability':False,'frames':{}}
    wave=obj(item.get('wave_timeline_542'))
    if (mode not in FRAMES or type(asof) is not int or item.get('analysis_as_of_ms')!=asof or item.get('exchange')!='bitget'
        or wave.get('symbol')!=item.get('symbol') or wave.get('as_of_ms')!=asof or wave.get('source_exchange')!='bitget'):return out
    for tf in FRAMES[mode]:
        out['frames'][tf]=frame_alignment(obj(frame_data.get(tf)),obj(obj(item.get('structure_427')).get(tf)),
            obj(obj(wave.get('frames')).get(tf)),tf,item['symbol'],asof)
    if any(f['status']=='AVAILABLE' for f in out['frames'].values()):out['status']='AVAILABLE'
    return out
