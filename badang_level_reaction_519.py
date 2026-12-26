"""Read-only, point-in-time pivot reactions; not the strategy's current levels."""
import math
from badang_decision_427 import FRAME_MS, closed_bars, confirmed_turns
from badang_oi_direct_516 import endpoint_change
from badang_market_context_517 import interval_context
from badang_market_rolling_518 import describe_context, WINDOWS
from badang_breakout_followup_520 import breakout_horizons, BREAKOUT_DIRECTIONS

LOOKBACK = 64
RECENT = 12
PIVOT_WINDOW = 3
BAND_ATR_FRACTION = 0.15

def frozen_levels(prior, step):
    """Only bars closed by the event open; no event or later bars."""
    if len(prior) < LOOKBACK:
        return {}
    prior = prior[-LOOKBACK:]
    tr = [max(b[2]-b[3], abs(b[2]-a[4]), abs(b[3]-a[4]))
          for a,b in zip(prior[-15:-1], prior[-14:])]
    atr = sum(tr)/14
    half = atr * BAND_ATR_FRACTION
    if not math.isfinite(half) or half <= 0:
        return {}
    ref = prior[-1][4]
    levels = {}
    turns = confirmed_turns(prior, window=PIVOT_WINDOW)
    for side,kind in [('SUPPORT','L'),('RESISTANCE','H')]:
        eligible = [p for p in turns if p['kind']==kind and p['price']>half
                    and (p['price']+half<ref if side=='SUPPORT' else p['price']-half>ref)]
        if eligible:
            p = min(eligible, key=lambda p:(abs(p['price']-ref),-p['time']))
            levels[side] = {'side':side,'pivot_price':p['price'],
                            'lower':p['price']-half,'upper':p['price']+half,
                            'pivot_open_ms':p['time'],
                            'known_at_ms':p['confirmed_at']+step,
                            'frozen_at_ms':prior[-1][0]+step,
                            'reference_close':ref, 'prior_mean_tr14':atr}
    return levels

def classify(level, bar):
    _,o,h,l,c,_ = bar
    lo,hi = level['lower'],level['upper']
    hit = l<=hi and h>=lo
    if hit:
        if lo<=c<=hi:
            return 'INSIDE_CLOSE'
        if level['side']=='SUPPORT':
            return 'SUPPORT_REACTION_CLOSE' if c>hi else 'SUPPORT_BREAK_CLOSE'
        return 'RESISTANCE_REACTION_CLOSE' if c<lo else 'RESISTANCE_BREAK_CLOSE'
    # A price gap across the entire band is not an observed touch.
    if (level['side']=='SUPPORT' and h<lo) or (level['side']=='RESISTANCE' and l>hi):
        return 'GAP_ACROSS_WITHOUT_TOUCH'
    return 'NO_CONTACT'

LABELS = {
    'INSIDE_CLOSE':'가격대 내부에서 마감',
    'SUPPORT_REACTION_CLOSE':'지지 가격대 접촉 후 상단 위에서 마감',
    'SUPPORT_BREAK_CLOSE':'지지 가격대 하단 아래에서 마감',
    'RESISTANCE_REACTION_CLOSE':'저항 가격대 접촉 후 하단 아래에서 마감',
    'RESISTANCE_BREAK_CLOSE':'저항 가격대 상단 위에서 마감',
    'GAP_ACROSS_WITHOUT_TOUCH':'가격대 거래 범위 접촉 없이 건너뜀',
    'NO_CONTACT':'접촉 관측 없음',
}
def follow_up(level, event, subsequent, step):
    """Describe first *separate* later contact and latest close, not intrabar order."""
    if not subsequent:
        return {'status':'NO_LATER_CLOSED_BAR','closed_bars':0,'first_later_touch':None}
    lo,hi = level['lower'],level['upper']
    def position(c):
        return 'ABOVE' if c>hi else 'BELOW' if c<lo else 'INSIDE'
    first = next((b for b in subsequent if b[3]<=hi and b[2]>=lo),None)
    latest = subsequent[-1]
    return {'status':'LATER_CLOSED_BARS_AVAILABLE','closed_bars':len(subsequent),
            'event_close_position':position(event[4]),
            'latest_close_position':position(latest[4]),
            'latest_close_ms':latest[0]+step,'latest_close':latest[4],
            'first_later_touch':None if first is None else {
                'close_ms':first[0]+step,'close':first[4],
                'close_position':position(first[4])}}

def level_reactions(frame_data, index, series, mode, as_of_ms):
    out={'status':'UNAVAILABLE','source_exchange':'bitget','used_in_score':False,
         'lookback_bars':LOOKBACK,'recent_bars':RECENT,'pivot_window':PIVOT_WINDOW,
         'band_fraction_of_prior_mean_tr14':BAND_ATR_FRACTION,
         'latest_levels':{},'latest_events':{},'latest_breakouts':{}, 'latest_states':{}}
    if mode not in WINDOWS:
        return dict(out,reason='INVALID_MODE')
    period,tf,_=WINDOWS[mode]; step=FRAME_MS[tf]
    out.update(timeframe=tf,oi_source_period=period)
    record=frame_data.get(tf)
    if not isinstance(record,dict) or str(record.get('exchange','')).lower()!='bitget':
        return dict(out,reason='BITGET_FRAME_MISSING')
    bars,reason=closed_bars(record.get('candles'),tf,as_of_ms)
    if bars is None:
        return dict(out,reason=reason)
    if len(bars)<=LOOKBACK:
        return dict(out,reason='INSUFFICIENT_PRIOR_BARS')
    end=bars[-1][0]+step
    if as_of_ms-end>step+300000:
        return dict(out,reason='CONFIRMED_FRAME_STALE')
    recent=range(max(LOOKBACK,len(bars)-RECENT),len(bars))
    out.update(status='AVAILABLE',reason=None,last_closed_ms=end,
               evaluated_bars=len(recent),last_closed_price=bars[-1][4],
               eligible_bars_by_side={'SUPPORT':0,'RESISTANCE':0})
    for i in recent:
        b=bars[i]
        levels=frozen_levels(bars[:i],step)
        states={side:classify(level,b) for side,level in levels.items()}
        for side in levels:
            out['eligible_bars_by_side'][side]+=1
        contacts=sum(v not in ('NO_CONTACT','GAP_ACROSS_WITHOUT_TOUCH') for v in states.values())
        if i==len(bars)-1:
            out.update(latest_levels=levels,latest_states=states,
                       latest_dual_contact=contacts>1)
        for side,state in states.items():
            if state=='NO_CONTACT':
                continue
            level=levels[side]
            oi=endpoint_change(series.get(period,{}),b[0],b[0]+step)
            context=interval_context(index,b[0],b[0]+step,as_of_ms,
                                     preferred_tf=tf,oi_evidence=oi)
            context.update(description_ko=describe_context(context),
                           oi_source_period=period,
                           oi_missing_reason=None if oi else 'EXACT_EVENT_OI_ENDPOINT_MISSING')
            out['latest_events'][side]={'state':state,'label_ko':LABELS[state],
                'level':level,'open_ms':b[0],'close_ms':b[0]+step,
                'ohlcv':dict(zip(('open','high','low','close','volume'),b[1:])),
                'both_zones_touched':contacts>1,
                'market_context':context,
                'follow_up':follow_up(level,b,bars[i+1:],step),
                'breakout_horizons_520':breakout_horizons(level,b,bars[i+1:],step,state,contacts>1)}
            # A later ordinary touch must not erase the previous breakout's follow-up.
            if state in BREAKOUT_DIRECTIONS:
                out['latest_breakouts'][side]=out['latest_events'][side]
    if not out['latest_levels'] and not out['latest_events']:
        out.update(status='PARTIAL',reason='NO_ELIGIBLE_CONFIRMED_PIVOTS')
    return out
