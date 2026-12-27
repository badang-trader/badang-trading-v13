"""Latest point-in-time contact, kept separate from today's nearest levels.
Read-only; do not infer intrabar order, future outcome or change any score.
"""
from badang_price_story_528 import price_story, obj, positive
from badang_decision_427 import FRAME_MS
from badang_level_reaction_519 import classify

STATES={'SUPPORT_REACTION_CLOSE','RESISTANCE_REACTION_CLOSE','INSIDE_CLOSE'}

def position(close,lo,hi):
    return 'ABOVE' if close>hi else 'BELOW' if close<lo else 'INSIDE'

def price_reaction(item):
    out={'version':'5.29','status':'UNAVAILABLE','event':None,
         'used_in_score':False,'entry_gate_changed':False,'order_authorized':False}
    story=price_story(item)
    if story['status']!='AVAILABLE':return out
    cur=story['current'];tf=cur['reference_frame'];end=cur['reference_close_ms'];ref=cur['reference_price'];step=FRAME_MS[tf]
    r=obj(item.get('level_reaction_519'))
    if (r.get('status')!='AVAILABLE' or r.get('source_exchange')!='bitget'
        or r.get('used_in_score') is not False or r.get('timeframe')!=tf
        or r.get('last_closed_ms')!=end or r.get('last_closed_price')!=ref):return out
    events=obj(r.get('latest_events'))
    seen=[(s,obj(events.get(s))) for s in ('SUPPORT','RESISTANCE') if isinstance(events.get(s),dict)]
    if not seen:return dict(out,status='NO_OBSERVED_CONTACT')
    if any(type(e.get('close_ms')) is not int or not 0<=end-e['close_ms']<=11*step for s,e in seen):return out
    seen.sort(key=lambda pair:pair[1]['close_ms'],reverse=True)
    side,e=seen[0]
    if len(seen)>1 and seen[1][1]['close_ms']==e['close_ms']:return dict(out,status='AMBIGUOUS')
    if e.get('both_zones_touched') is not False:return dict(out,status='AMBIGUOUS')
    # Do not display an earlier favorable reaction after a later breakout or gap.
    state=e.get('state')
    if state not in STATES:return dict(out,status='OTHER_LATEST_EVENT')
    lohi=obj(e.get('level'));lo,hi=lohi.get('lower'),lohi.get('upper')
    opened,closed=e.get('open_ms'),e.get('close_ms');bar=obj(e.get('ohlcv'))
    if (type(opened) is not int or closed!=opened+step or (end-closed)%step
        or lohi.get('side')!=side or lohi.get('frozen_at_ms')!=opened
        or type(lohi.get('known_at_ms')) is not int or lohi['known_at_ms']>opened
        or not positive(lo) or not positive(hi) or lo>=hi
        or not all(positive(bar.get(k)) for k in ('open','high','low','close'))
        or bar['low']>min(bar['open'],bar['close']) or bar['high']<max(bar['open'],bar['close'])
        or bar['low']>bar['high']):return out
    if classify(lohi,[opened,bar['open'],bar['high'],bar['low'],bar['close'],0])!=state:return out
    n=(end-closed)//step;follow=obj(e.get('follow_up'))
    if n==0:
        if follow.get('status')!='NO_LATER_CLOSED_BAR' or follow.get('closed_bars')!=0 or bar['close']!=ref:return out
    else:
        if (follow.get('status')!='LATER_CLOSED_BARS_AVAILABLE' or follow.get('closed_bars')!=n
            or follow.get('latest_close_ms')!=end or follow.get('latest_close')!=ref
            or follow.get('latest_close_position')!=position(ref,lo,hi)
            or follow.get('event_close_position')!=position(bar['close'],lo,hi)):return out
    return dict(out,status='AVAILABLE',event={'side':side,'state':state,'frame':tf,
        'event_close_ms':closed,'event_close':bar['close'],'lower':lo,'upper':hi,
        'later_closed_bars':n,'latest_close_ms':end,'latest_close':ref,
        'latest_position':position(ref,lo,hi),'historical_band_not_current_level':True})
