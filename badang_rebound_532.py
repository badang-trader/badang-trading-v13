"""Point-in-time rebound stages at a frozen Bitget support band.

Price structure is independent of OI availability. OI and volume describe the
same confirmed close-to-close interval, never predict direction or alter scores.
"""
from badang_decision_427 import FRAME_MS, closed_bars
from badang_level_reaction_519 import classify, frozen_levels, RECENT, LOOKBACK
from badang_market_context_517 import interval_context
from badang_market_rolling_518 import WINDOWS
from badang_oi_direct_516 import endpoint_change
from badang_price_story_528 import positive, obj

STATES = {
    'BELOW_SUPPORT', 'BOUNCE_BELOW_SUPPORT', 'RECOVERY_IN_BAND',
    'RECLAIMED', 'RETEST_PENDING', 'RETEST_HELD', 'RECLAIM_FAILED',
    'SUPPORT_BOUNCE', 'SUPPORT_TESTING', 'SUPPORT_RETEST_HELD',
}

def _episode(bars, step, reaction):
    # Use the most recent observed support break (even if a newer lower
    # support bounced) so the lost band is not silently moved downward.
    newest = obj(obj(reaction.get('latest_events')).get('SUPPORT'))
    broken = obj(obj(reaction.get('latest_breakouts')).get('SUPPORT'))
    if not newest:
        return None, 'NO_SUPPORT_EVENT'
    if newest.get('state') == 'GAP_ACROSS_WITHOUT_TOUCH' or newest.get('both_zones_touched') is not False:
        return None, 'AMBIGUOUS_OR_GAP'
    event = broken or newest
    state = event.get('state')
    if state not in ('SUPPORT_BREAK_CLOSE', 'SUPPORT_REACTION_CLOSE'):
        return None, 'NO_BREAK_OR_REACTION'
    if event.get('both_zones_touched') is not False:
        return None, 'AMBIGUOUS_OR_GAP'
    i = next((i for i,b in enumerate(bars) if b[0]==event.get('open_ms')),None)
    if i is None or i<LOOKBACK or len(bars)-i>RECENT:
        return None, 'EVENT_OUTSIDE_RECENT_WINDOW'
    b=bars[i]
    levels=frozen_levels(bars[:i],step); level=levels.get('SUPPORT')
    if (not level or event.get('level')!=level or event.get('close_ms')!=b[0]+step
        or classify(level,b)!=state or event.get('ohlcv')!=dict(zip(('open','high','low','close','volume'),b[1:]))
        or (levels.get('RESISTANCE') and classify(levels['RESISTANCE'],b) not in ('NO_CONTACT','GAP_ACROSS_WITHOUT_TOUCH'))):
        return None, 'EVENT_EVIDENCE_MISMATCH'
    # A later touch/break of the *same confirmed pivot* must not reset
    # the episode and erase a prior reclaim/failure. Freeze its first band
    # in the bounded observation window; never merge unrelated pivots.
    for j in range(max(LOOKBACK,len(bars)-RECENT),i):
        prior=frozen_levels(bars[:j],step); candidate=prior.get('SUPPORT')
        if (candidate and candidate['pivot_open_ms']==level['pivot_open_ms']
            and candidate['pivot_price']==level['pivot_price']
            and classify(candidate,bars[j])==state
            and (not prior.get('RESISTANCE') or classify(prior['RESISTANCE'],bars[j]) in ('NO_CONTACT','GAP_ACROSS_WITHOUT_TOUCH'))):
            return (j,candidate,state),None
    return (i,level,state),None

def rebound_context(frame_data, index, normalized_series, mode, as_of_ms, reaction):
    out={'version':'5.32','status':'UNAVAILABLE','source_exchange':'bitget',
         'used_in_score':False,'entry_gate_changed':False,'order_authorized':False,
         'episode':None,'flow':None,'before_flow':None,'reason':None}
    if mode not in WINDOWS or type(as_of_ms) is not int:
        return dict(out,reason='INVALID_MODE_OR_CUTOFF')
    period,tf,_=WINDOWS[mode];step=FRAME_MS[tf]
    record=obj(frame_data.get(tf))
    if record.get('exchange')!='bitget':
        return dict(out,reason='BITGET_FRAME_MISSING')
    bars,why=closed_bars(record.get('candles'),tf,as_of_ms)
    if bars is None:return dict(out,reason=why)
    end=bars[-1][0]+step;ref=bars[-1][4]
    r=obj(reaction)
    if (not 0<=as_of_ms-end<=step+300000 or r.get('status')!='AVAILABLE'
        or r.get('source_exchange')!='bitget' or r.get('used_in_score') is not False
        or r.get('timeframe')!=tf or r.get('last_closed_ms')!=end or r.get('last_closed_price')!=ref):
        return dict(out,reason='STALE_OR_UNVERIFIED_REACTION')
    selected,why=_episode(bars,step,r)
    if selected is None:return dict(out,reason=why)
    i,level,origin=selected
    episode=bars[i:];lo,hi=level['lower'],level['upper']
    # Any later close below the band begins a new recovery attempt; a prior
    # reclaim never remains labelled successful after a later failure.
    below=[j for j,b in enumerate(episode) if b[4]<lo]
    if below:
        last_below=below[-1]
        reclaimed=next((j for j in range(last_below+1,len(episode)) if episode[j][4]>hi),None)
        previously_reclaimed=any(b[4]>hi for b in episode[:last_below])
        if reclaimed is not None:
            later=episode[reclaimed+1:]
            held=any(b[3]<=hi and b[2]>=lo and b[4]>hi for b in later)
            if ref<=hi:stage='RETEST_PENDING'
            elif held:stage='RETEST_HELD'
            else:stage='RECLAIMED'
        elif previously_reclaimed:
            stage='RECLAIM_FAILED'
        elif ref>=lo:
            stage='RECOVERY_IN_BAND'
        else:
            stage='BELOW_SUPPORT'
    else:
        reclaimed=0
        if ref<=hi:stage='SUPPORT_TESTING'
        elif any(b[3]<=hi and b[2]>=lo and b[4]>hi for b in episode[1:]):
            stage='SUPPORT_RETEST_HELD'
        else:stage='SUPPORT_BOUNCE'
    # Track the most recent occurrence of the lowest *observed* low over
    # this frozen episode. This is not a swing low confirmed by future bars.
    low_idx=min(range(len(episode)),key=lambda j:(episode[j][3],-j))
    lowbar=episode[low_idx];low=lowbar[3];low_end=lowbar[0]+step
    if stage=='BELOW_SUPPORT' and low_idx<len(episode)-1 and ref>lowbar[4]:
        stage='BOUNCE_BELOW_SUPPORT'
    def aligned(start,stop,basis):
        if start>=stop:return None
        oi=endpoint_change(normalized_series.get(period,{}),start,stop)
        context=interval_context(index,start,stop,as_of_ms,preferred_tf=tf,oi_evidence=oi)
        # Do not show a detached OI reading without the exact matching price window.
        if context['status'] not in ('PRICE_VOLUME_AVAILABLE','ALIGNED_CONTEXT_AVAILABLE'):
            return None
        context.update(oi_source_period=period,basis=basis)
        return context
    flow=aligned(low_end,end,'LOW_CANDLE_CLOSE_TO_LATEST_CLOSE')
    before=aligned(episode[0][0],low_end,'EVENT_OPEN_TO_LOW_CANDLE_CLOSE') if origin=='SUPPORT_BREAK_CLOSE' else None
    return dict(out,status='AVAILABLE',reason=None,episode={
        'stage':stage,'origin':origin,'frame':tf,'lower':lo,'upper':hi,
        'event_close_ms':episode[0][0]+step,'reference_close_ms':end,
        'reference_price':ref,'observed_low':low,'observed_low_close_ms':low_end,
        'low_candle_close':lowbar[4],'from_low_pct':round((ref/low-1)*100,5),
        'later_closed_bars':len(episode)-1,'reclaim_close_ms':None if reclaimed is None else episode[reclaimed][0]+step,
        'historical_band_not_current_level':True},flow=flow,before_flow=before)
