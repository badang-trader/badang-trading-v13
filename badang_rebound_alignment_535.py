"""Same-window rebound observations, not a trade signal, score or probability.

Price/volume/OI share the low-candle CLOSE to latest confirmed close interval.
Regular bullish divergence must be confirmed on the very same observed low;
a different low or an unconfirmed pivot is not evidence for this rebound.
"""
from badang_decision_427 import FRAME_MS,closed_bars
from badang_market_context_517 import interval_context
from badang_market_rolling_518 import WINDOWS
from badang_oi_direct_516 import endpoint_change
from badang_price_story_528 import obj,positive
from badang_reversal_path import reversal_divergences

def rebound_alignment(item,frame_data,index,normalized_oi,mode,asof):
    out={'version':'5.35','status':'UNAVAILABLE','source_exchange':'bitget',
         'used_in_score':False,'entry_gate_changed':False,'order_authorized':False,
         'is_probability':False,'reason':'UNVERIFIED_EPISODE','episode':None,
         'flow':None,'divergence':None,'context_state':None}
    r=obj(item.get('rebound_532'));e=obj(r.get('episode'));asof_item=item.get('analysis_as_of_ms')
    if (mode not in WINDOWS or type(asof) is not int or asof!=asof_item
        or item.get('exchange')!='bitget' or r.get('version')!='5.32' or r.get('status')!='AVAILABLE'
        or r.get('source_exchange')!='bitget' or r.get('used_in_score') is not False
        or r.get('entry_gate_changed') is not False or r.get('order_authorized') is not False
        or e.get('historical_band_not_current_level') is not True):return out
    period,tf,_=WINDOWS[mode];step=FRAME_MS[tf];record=obj(frame_data.get(tf))
    if record.get('exchange')!='bitget' or e.get('frame')!=tf:return out
    bars,_=closed_bars(record.get('candles'),tf,asof)
    if not bars:return out
    end=bars[-1][0]+step;ref=bars[-1][4];event=e.get('event_close_ms');low_end=e.get('observed_low_close_ms')
    if (e.get('reference_close_ms')!=end or e.get('reference_price')!=ref
        or not 0<=asof-end<=step+300000 or type(event) is not int or type(low_end) is not int
        or not 0<event<=low_end<=end or (end-event)%step
        or not positive(e.get('lower')) or not positive(e.get('upper')) or e['lower']>=e['upper']):return out
    episode=[b for b in bars if event<=b[0]+step<=end]
    later=e.get('later_closed_bars')
    if type(later) is not int or not 0<=later<=11 or not episode or episode[0][0]+step!=event or len(episode)!=later+1:return out
    lowbar=min(episode,key=lambda b:(b[3],-b[0]))
    if (lowbar[0]+step!=low_end or lowbar[3]!=e.get('observed_low') or lowbar[4]!=e.get('low_candle_close')):
        return dict(out,reason='OBSERVED_LOW_MISMATCH')
    # A confirmed pivot requires three subsequent same-frame closes.
    d={'status':'PIVOT_PENDING' if end-low_end<3*step else 'NO_MATCHED_BULLISH',
       'indicators':[],'opposing_indicators':[],'observed_low_open_ms':lowbar[0],
       'observable_close_ms':None,'used_in_score':False}
    matches=[];opposed=[]
    for v in reversal_divergences(bars):
        if v.get('type')!='REGULAR' or v.get('indicator') not in ('RSI','MACD'):continue
        pivot=v.get('pivot_time');known=v.get('confirmed_at')
        if (type(pivot) is not int or type(known) is not int
            or not event-step<=pivot<=known<end or known-pivot!=3*step
            or known+step>end):continue
        if v.get('reversal_direction')=='UP' and pivot==lowbar[0] and v.get('price')==lowbar[3]:
            matches.append(v)
        elif v.get('reversal_direction')=='DOWN':opposed.append(v)
    d['indicators']=sorted({v['indicator'] for v in matches})
    d['opposing_indicators']=sorted({v['indicator'] for v in opposed})
    if matches:
        d['status']='CONFLICT' if opposed else 'MATCHED_BULLISH'
        d['observable_close_ms']=max(v['confirmed_at']+step for v in matches)
    elif opposed and d['status']!='PIVOT_PENDING':d['status']='OPPOSING_ONLY'
    flow=None
    if low_end<end:
        evidence=endpoint_change(normalized_oi.get(period,{}),low_end,end)
        f=interval_context(index,low_end,end,asof,preferred_tf=tf,oi_evidence=evidence)
        if f.get('status') in ('PRICE_VOLUME_AVAILABLE','ALIGNED_CONTEXT_AVAILABLE') and f.get('start_close')==lowbar[4] and f.get('end_close')==ref:
            flow=f
    if low_end==end:state='WAIT_NEXT_CLOSE'
    elif flow is None:state='INTERVAL_UNAVAILABLE'
    elif flow['price_direction']!='UP':state='NO_PRICE_RECOVERY'
    elif (flow['volume_context']=='ABOVE' and flow['oi_direction']=='UP' and d['status']=='MATCHED_BULLISH'):
        state='OBSERVED_CONFLUENCE'
    else:state='PRICE_RECOVERY_PARTIAL'
    return dict(out,status='AVAILABLE',reason=None,episode={
        'stage':e.get('stage'),'frame':tf,'lower':e['lower'],'upper':e['upper'],
        'reference_close_ms':end,'reference_price':ref,'observed_low_close_ms':low_end,
        'observed_low':lowbar[3],'event_close_ms':event,
        'position':'ABOVE' if ref>e['upper'] else 'BELOW' if ref<e['lower'] else 'INSIDE'},
        flow=flow,divergence=d,context_state=state)
