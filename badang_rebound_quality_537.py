"""Causal evidence for the exact frozen rebound zone (never a rating or signal).
Pre-event observations end before the event starts; a later independent retest
requires a completely clear candle above the band before a new contact.
"""
from badang_decision_427 import FRAME_MS,closed_bars
from badang_level_reaction_519 import LOOKBACK
from badang_rebound_532 import _episode
from badang_level_strength_533 import _reactions
from badang_market_rolling_518 import WINDOWS
from badang_price_story_528 import obj,positive

def separate_retest(bars,lo,hi,step):
    """Only close-based facts. Consecutive touching candles are one contact.
    Restart the attempt at the last close below the frozen band.
    """
    if not bars:return None
    ref=bars[-1][4];below=[i for i,b in enumerate(bars) if b[4]<lo]
    last_below=below[-1] if below else -1
    reclaimed=next((i for i in range(last_below+1,len(bars)) if bars[i][4]>hi),None)
    result={'label':None,'first_above_close_ms':None,'last_below_close_ms':bars[last_below][0]+step if below else None,
            'separate_contacts':0,'last_contact_close_ms':None,'last_contact_result':None,'last_clear_close_ms':None,
            'above_band_now':ref>hi}
    if ref<lo:
        result['label']='BELOW_AFTER_ABOVE' if any(b[4]>hi for b in bars[:last_below]) else 'BELOW_BAND'
        return result
    if ref<=hi:
        result['label']='INSIDE_BAND';return result
    if reclaimed is None:return None
    result['first_above_close_ms']=bars[reclaimed][0]+step
    clear=False;active_contact=False
    # Include reclaim candle as a possible *fully* clear candle. It cannot
    # also count as the later contact. Gap/up already-above bar is just clear evidence.
    for i,b in enumerate(bars[reclaimed:],reclaimed):
        if b[3]>hi:
            clear=True;active_contact=False;result['last_clear_close_ms']=b[0]+step
            continue
        touch=b[3]<=hi and b[2]>=lo
        if i>reclaimed and clear and touch:
            result['separate_contacts']+=1
            result['last_contact_close_ms']=b[0]+step
            result['last_contact_result']='HELD' if b[4]>hi else 'INSIDE'
            clear=False;active_contact=True
        elif touch and active_contact and b[4]<=hi:
            # A later inside close within the same touch cluster invalidates
            # its earlier clean hold; no new separate contact was observed.
            result['last_contact_result']='INSIDE'
        elif not touch:
            clear=False;active_contact=False
    if result['last_contact_result']=='HELD':result['label']='ABOVE_SEPARATE_HELD'
    elif result['last_contact_result']=='INSIDE':result['label']='ABOVE_RETEST_UNCONFIRMED'
    else:result['label']='ABOVE_NOT_SEPARATELY_TESTED'
    return result

def rebound_quality(item,frame_data,mode,asof):
    out={'version':'5.37','status':'UNAVAILABLE','source_exchange':'bitget',
         'used_in_score':False,'entry_gate_changed':False,'order_authorized':False,
         'is_probability':False,'reason':'UNVERIFIED_EPISODE','episode':None,'prior':None,'recovery':None,'flow':None,'state':None}
    r=obj(item.get('rebound_532'));e=obj(r.get('episode'))
    a=obj(item.get('rebound_alignment_535'));ae=obj(a.get('episode'))
    reaction=obj(item.get('level_reaction_519'))
    if (mode not in WINDOWS or type(asof) is not int or item.get('analysis_as_of_ms')!=asof
        or item.get('exchange')!='bitget' or r.get('version')!='5.32' or a.get('version')!='5.35'
        or any(v.get('status')!='AVAILABLE' or v.get('source_exchange')!='bitget'
               or any(v.get(k) is not False for k in ('used_in_score','entry_gate_changed','order_authorized')) for v in (r,a))
        or a.get('is_probability') is not False or e.get('historical_band_not_current_level') is not True
        or any(ae.get(k)!=e.get(k) for k in ('stage','frame','lower','upper','reference_close_ms','reference_price',
                    'observed_low_close_ms','observed_low','event_close_ms'))):return out
    _,tf,_=WINDOWS[mode];step=FRAME_MS[tf];record=obj(frame_data.get(tf))
    if record.get('exchange')!='bitget' or tf!=e.get('frame'):return out
    bars,_=closed_bars(record.get('candles'),tf,asof)
    if not bars:return out
    end=bars[-1][0]+step;ref=bars[-1][4]
    if (e.get('reference_close_ms')!=end or e.get('reference_price')!=ref or not 0<=asof-end<=step+300000
        or reaction.get('status')!='AVAILABLE' or reaction.get('source_exchange')!='bitget'
        or reaction.get('used_in_score') is not False or reaction.get('timeframe')!=tf
        or reaction.get('last_closed_ms')!=end or reaction.get('last_closed_price')!=ref):return out
    selected,why=_episode(bars,step,reaction)
    if selected is None:return dict(out,reason=why or 'FROZEN_BAND_UNVERIFIED')
    i,level,origin=selected;lo,hi=level['lower'],level['upper'];known=level['known_at_ms']
    if (e.get('lower')!=lo or e.get('upper')!=hi or e.get('origin')!=origin
        or e.get('event_close_ms')!=bars[i][0]+step or not 0<known<=bars[i][0]
        or type(e.get('later_closed_bars')) is not int or e['later_closed_bars']!=len(bars)-1-i):return out
    episode=bars[i:];observed=min(episode,key=lambda b:(b[3],-b[0]))
    if (observed[3]!=e.get('observed_low') or observed[0]+step!=e.get('observed_low_close_ms')
        or observed[4]!=e.get('low_candle_close')):return out
    # Use the same 64-bar pre-event window. Only reactions after pivot became
    # observable count; after a failure earlier confirmations no longer count.
    prior=bars[i-LOOKBACK:i];hits,broken=_reactions(prior,step,lo,hi,'SUPPORT',known)
    p={'label':'PRIOR_REPEATED' if len(hits)>=2 else 'PRIOR_ONCE' if len(hits)==1 else 'PRIOR_BROKEN' if broken is not None else 'PIVOT_ONLY',
       'known_at_ms':known,'pre_event_end_ms':bars[i][0],'lookback_bars':LOOKBACK,
       'separate_reactions':len(hits),'last_reaction_close_ms':hits[-1] if hits else None,'last_break_close_ms':broken,
       'same_frame_only':True,'historical_band_not_current_level':True}
    rec=separate_retest(episode,lo,hi,step)
    if rec is None:return dict(out,reason='RECOVERY_EVIDENCE_MISMATCH')
    f=obj(a.get('flow'));d=obj(a.get('divergence'));old=obj(r.get('flow'))
    aligned=(f.get('status') in ('PRICE_VOLUME_AVAILABLE','ALIGNED_CONTEXT_AVAILABLE')
        and f.get('source_exchange')=='bitget' and f.get('used_in_score') is False and f.get('price_frame')==tf
        and f.get('start_ms')==e['observed_low_close_ms'] and f.get('end_ms')==end and f['start_ms']<end
        and f.get('start_close')==observed[4] and f.get('end_close')==ref
        and all(f.get(k)==old.get(k) for k in ('status','start_ms','end_ms','price_change_pct','oi_change_pct','volume_ratio')))
    data={'price_direction':f.get('price_direction','UNKNOWN') if aligned else 'UNKNOWN',
          'volume_context':f.get('volume_context','UNKNOWN') if aligned else 'UNKNOWN',
          'oi_direction':f.get('oi_direction','UNKNOWN') if aligned and f.get('status')=='ALIGNED_CONTEXT_AVAILABLE'
                         and f.get('oi_value_kind')=='LAST_OBSERVATION_WITHIN_BUCKET' else 'UNKNOWN',
          'divergence_status':d.get('status','UNKNOWN') if d.get('used_in_score') is False and d.get('observed_low_open_ms')==observed[0] else 'UNKNOWN'}
    label=rec['label']
    if label=='ABOVE_SEPARATE_HELD':
        state='STRUCTURE_AND_FLOW_OBSERVED' if (data['price_direction']=='UP' and data['volume_context']=='ABOVE'
            and data['oi_direction']=='UP' and data['divergence_status']=='MATCHED_BULLISH') else 'SEPARATE_SUPPORT_HELD'
    elif label.startswith('ABOVE'):state='ABOVE_RETEST_NOT_CONFIRMED'
    else:state='SUPPORT_NOT_RECOVERED'
    return dict(out,status='AVAILABLE',reason=None,episode={k:ae[k] for k in ('stage','frame','lower','upper','reference_close_ms',
                'reference_price','observed_low_close_ms','observed_low','event_close_ms')},
                prior=p,recovery=rec,flow=data,state=state)
