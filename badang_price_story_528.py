"""Explain current confirmed price landmarks and prior breakout observations.

Current levels and frozen historical bands are intentionally separate.
No order, entry, score, target, or probability changes.
"""
import math
from badang_decision_427 import FRAME_MS
from badang_summary_audit_521 import FRAMES

def obj(x):return x if isinstance(x,dict) else {}
def finite(x):return type(x) in (int,float) and math.isfinite(x)
def positive(x):return finite(x) and x>0

def _current(item,mode,ref,asof):
    frames=FRAMES[mode][:2];structure=obj(item.get('structure_427'));fresh=obj(item.get('candle_freshness_416'))
    verified=[]
    for f in frames:
        st=obj(structure.get(f));t=st.get('last_closed_time');p=st.get('last_closed_price')
        if (st.get('status')!='OK' or st.get('timeframe')!=f or obj(fresh.get(f)).get('ok') is not True
            or type(t) is not int or not 0<=asof-t-FRAME_MS[f]<=FRAME_MS[f]+120000 or not positive(p)):
            continue
        if f==frames[0] and abs(p/ref-1)>1e-9:continue
        verified.append((f,st,t+FRAME_MS[f]))
    if not verified or verified[0][0]!=frames[0]:return None
    support=[];resistance=[]
    for f,st,end in verified:
        for name,values,sign in [('support_levels',support,-1),('resistance_levels',resistance,1)]:
            raw=st.get(name)
            if not isinstance(raw,list):continue
            values.extend({'price':v,'frame':f,'closed_ms':end} for v in raw if positive(v) and (v-ref)*sign>0)
    nearest=lambda seq:min(seq,key=lambda r:abs(r['price']-ref),default=None)
    return {'reference_price':ref,'reference_close_ms':verified[0][2],'reference_frame':frames[0],
            'verified_frames':[r[0] for r in verified],'support':nearest(support),'resistance':nearest(resistance)}

def _prior(item,mode,asof,current):
    r=obj(item.get('level_reaction_519'));tf=FRAMES[mode][0];step=FRAME_MS[tf]
    end=r.get('last_closed_ms')
    if (not current or r.get('status')!='AVAILABLE' or r.get('source_exchange')!='bitget'
        or r.get('used_in_score') is not False or r.get('timeframe')!=tf or type(end) is not int
        or end!=current['reference_close_ms'] or not 0<=asof-end<=step+300000
        or not positive(r.get('last_closed_price')) or abs(r['last_closed_price']/current['reference_price']-1)>1e-9):return None
    events=[]
    for key,direction,state,sign in [('RESISTANCE','UP','RESISTANCE_BREAK_CLOSE',1),('SUPPORT','DOWN','SUPPORT_BREAK_CLOSE',-1)]:
        e=obj(obj(r.get('latest_breakouts')).get(key));l=obj(e.get('level'));bh=obj(e.get('breakout_horizons_520'))
        opened,closed=e.get('open_ms'),e.get('close_ms');lo,hi=l.get('lower'),l.get('upper');bar=obj(e.get('ohlcv'));p=bar.get('close')
        if (e.get('state')!=state or e.get('both_zones_touched') is not False or l.get('side')!=key
            or type(opened) is not int or type(closed) is not int or closed!=opened+step or not 0<=end-closed<=11*step
            or l.get('frozen_at_ms')!=opened or type(l.get('known_at_ms')) is not int or l['known_at_ms']>opened
            or not positive(lo) or not positive(hi) or lo>=hi or not positive(p)
            or not positive(bar.get('low')) or not positive(bar.get('high')) or bar['low']>hi or bar['high']<lo
            or (p-hi<=0 if sign==1 else p-lo>=0)
            or bh.get('status')!='OBSERVED_BREAKOUT_CLOSE' or bh.get('direction')!=direction or bh.get('event_close_ms')!=closed
            or bh.get('event_close')!=p or bh.get('used_in_score') is not False):continue
        outcome=None;windows=obj(bh.get('horizons'))
        for n in (1,3,6):
            v=obj(windows.get(str(n)));due=closed+n*step
            if due>end:break
            # Do not bridge a missing completed horizon.
            if (v.get('status')!='AVAILABLE' or v.get('required_bars')!=n or v.get('available_bars')!=n
                or v.get('due_close_ms')!=due or not positive(v.get('close'))):break
            c=v['close'];pos='INSIDE' if lo<=c<=hi else 'BEYOND_BREAKOUT_BOUNDARY' if (c>hi if sign==1 else c<lo) else 'OPPOSITE_SIDE'
            if v.get('close_position')!=pos:break
            held=v.get('all_closes_beyond_breakout');opp=v.get('first_opposite_close_bar')
            if type(held) is not bool or (opp is not None and (type(opp) is not int or not 1<=opp<=n)):break
            if held and (pos!='BEYOND_BREAKOUT_BOUNDARY' or opp is not None):break
            if pos=='OPPOSITE_SIDE' and opp is None:break
            kind='ALL_HELD' if held else 'OUTSIDE_AGAIN' if pos=='BEYOND_BREAKOUT_BOUNDARY' else 'INSIDE_AGAIN' if pos=='INSIDE' else 'OPPOSITE_CLOSE'
            outcome={'status':kind,'bars':n,'observed_until_ms':due,'close':c,'opposite_close_seen':opp is not None}
        # If at least one later bar should exist but no evidence is validated,
        # distinguish missing data from a genuine zero-after-event situation.
        if outcome is None:
            outcome={'status':'PENDING' if end==closed else 'UNAVAILABLE','bars':0,'observed_until_ms':closed}
        events.append({'kind':key,'direction':direction,'event_close_ms':closed,'frame':tf,
                       'lower':lo,'upper':hi,'event_close':p,'followup':outcome,
                       'historical_band_not_current_level':True})
    if not events:return None
    # Latest verifiable historical breakout, not whichever later did best.
    latest=sorted(events,key=lambda e:e['event_close_ms'],reverse=True)
    if len(latest)>1 and latest[0]['event_close_ms']==latest[1]['event_close_ms']:return None
    return latest[0]

def price_story(item):
    out={'version':'5.28','status':'UNAVAILABLE','current':None,'prior_breakout':None,
         'used_in_score':False,'entry_gate_changed':False,'order_authorized':False}
    if not isinstance(item,dict):return out
    mode=item.get('mode');q=obj(item.get('data_quality'));ref=item.get('analysis_reference_price');asof=item.get('analysis_as_of_ms')
    if (mode not in FRAMES or item.get('exchange')!='bitget' or q.get('candles')!='VERIFIED'
        or q.get('cross_exchange') is True or not positive(ref) or item.get('entry_reference')!=ref
        or type(asof) is not int):return out
    current=_current(item,mode,ref,asof)
    if current is None:return out
    event=_prior(item,mode,asof,current)
    return dict(out,status='AVAILABLE',current=current,prior_breakout=event)
