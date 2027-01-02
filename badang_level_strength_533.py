"""Readable evidence ranking for existing reversal price bands.

No new prices, score changes, entry gates, or probabilities. The grade describes
observed evidence at a closed-candle snapshot, not the chance a level will hold.
"""
from badang_decision_427 import FRAME_MS, closed_bars, confirmed_turns
from badang_price_story_528 import obj, positive

FRAMES={'scalp':('5m','15m','30m','1H'),'swing':('1H','4H','1D')}
LOOKBACK=96
PIVOT_WINDOW=3

def _reactions(bars,step,lo,hi,side,known):
    """Count separate touches approached from the expected side, after a known pivot.
    Consecutive touching candles count at most once. A close beyond the opposite
    boundary discards earlier confirmations. No claim about intrabar order.
    """
    hits=[];last_break=None;active=False;approached=False;counted=False
    def pos(p):
        return (1 if p>hi else -1 if p<lo else 0)*(1 if side=='SUPPORT' else -1)
    for prev,b in zip(bars,bars[1:]):
        if b[0]<known:continue
        end=b[0]+step;touch=b[3]<=hi and b[2]>=lo
        if pos(b[4])==-1:
            if pos(prev[4])!=-1:last_break=end
            # A band breached even without a printed contact cannot be strong.
            if last_break is None:last_break=end
            hits=[];active=False;approached=False;counted=False
            continue
        if not touch:
            active=False;approached=False;counted=False
            continue
        if not active:
            active=True;approached=pos(prev[4])==1;counted=False
        if approached and not counted and pos(b[4])==1:
            hits.append(end);counted=True
    return hits,last_break

def _zone(side,low,high,ref,series,turns,base,complete):
    pivots=[]
    for tf,values in turns.items():
        for p in values:
            if p['kind']==('L' if side=='SUPPORT' else 'H') and low<=p['price']<=high:
                pivots.append({'frame':tf,'price':p['price'],'known_ms':p['confirmed_at']+FRAME_MS[tf]})
    frames=[tf for tf in series if any(p['frame']==tf for p in pivots)]
    first=min((p['known_ms'] for p in pivots),default=None)
    hits,broken=_reactions(series[base],FRAME_MS[base],low,high,side,first) if first is not None else ([],None)
    # Current close must lie on the expected side, not in/through the band.
    position=('INSIDE' if low<=ref<=high else
              'EXPECTED_SIDE' if (ref>high if side=='SUPPORT' else ref<low) else 'OPPOSITE_SIDE')
    if position!='EXPECTED_SIDE':
        grade='CONTACT' if position=='INSIDE' else 'WRONG_SIDE'
    elif broken is not None and not hits:
        grade='RECHECK'
    elif complete and frames and (len(hits)>=2 or (len(frames)>=2 and len(hits)>=1)):
        grade='STRONG'
    elif len(frames)>=2 or hits:
        grade='WATCH'
    elif frames:
        grade='BASIC'
    else:
        grade='LIMITED'
    return {'side':side,'low':low,'high':high,'grade':grade,'position':position,
            'pivot_frames':frames,'pivot_count':len(pivots),'first_known_ms':first,
            'separate_reactions':len(hits),'last_reaction_ms':hits[-1] if hits else None,
            'last_break_ms':broken,'distance_pct':round((max(low-ref,ref-high,0)/ref)*100,6)}

ORDER={'STRONG':4,'WATCH':3,'BASIC':2,'LIMITED':1,'RECHECK':0,'CONTACT':-1,'WRONG_SIDE':-2}

def level_strength(item,frame_data,mode,as_of_ms):
    r=obj(item.get('reversal_path_514'))
    out={'version':'5.33','status':'UNAVAILABLE','used_in_score':False,
         'entry_gate_changed':False,'order_authorized':False,'is_probability':False,
         'source_exchange':'bitget','lookback_bars':LOOKBACK,'sides':{},'reason':None}
    if (mode not in FRAMES or type(as_of_ms) is not int or item.get('exchange')!='bitget'
        or item.get('analysis_as_of_ms')!=as_of_ms or r.get('status')!='AVAILABLE'
        or r.get('score_is_probability') is not False):
        return dict(out,reason='UNVERIFIED_REFERENCE')
    frames=FRAMES[mode];base=frames[0];ref=r.get('reference_price');end=r.get('reference_close_ms')
    if (r.get('history_timeframe')!=base or not positive(ref) or type(end) is not int
        or not 0<=as_of_ms-end<=FRAME_MS[base]+300000):
        return dict(out,reason='UNVERIFIED_REFERENCE')
    series={};turns={}
    for tf in frames:
        rec=obj(frame_data.get(tf))
        if rec.get('exchange')!='bitget':continue
        bars,_=closed_bars(rec.get('candles'),tf,as_of_ms)
        if bars is None:continue
        step=FRAME_MS[tf]
        bars=[b for b in bars if b[0]+step<=end][-LOOKBACK:]
        if len(bars)<64 or not 0<=end-bars[-1][0]-step<=step+120000:continue
        series[tf]=bars
        turns[tf]=confirmed_turns(bars,window=PIVOT_WINDOW)
    if base not in series or series[base][-1][0]+FRAME_MS[base]!=end or series[base][-1][4]!=ref:
        return dict(out,reason='REFERENCE_CANDLE_MISMATCH')
    complete=len(series)==len(frames)
    sides={'SUPPORT':{},'RESISTANCE':{}}
    for group in ('paths','nearby_paths'):
        paths=r.get(group)
        if not isinstance(paths,list):continue
        for p in paths:
            p=obj(p);side={'DOWN':'SUPPORT','UP':'RESISTANCE'}.get(p.get('direction'))
            if not side or not isinstance(p.get('zones'),list):continue
            for z in p['zones'][:12]:
                z=obj(z);lo,hi=z.get('low'),z.get('high')
                if not positive(lo) or not positive(hi) or lo>=hi:continue
                key=(lo,hi)
                if key not in sides[side]:
                    sides[side][key]=_zone(side,lo,hi,ref,series,turns,base,complete)
                    sides[side][key]['sources']=[]
                if group not in sides[side][key]['sources']:sides[side][key]['sources'].append(group)
    if not any(sides.values()):return dict(out,reason='NO_EXISTING_ZONES')
    results={}
    for side,records in sides.items():
        zs=sorted(records.values(),key=lambda z:z['distance_pct'])
        # Nearest is a price/location distinction, not strongest evidence.
        eligible=[z for z in zs if z['position']=='EXPECTED_SIDE']
        ranked=sorted(eligible,key=lambda z:(-ORDER[z['grade']],-len(z['pivot_frames']),
                      -z['separate_reactions'],z['distance_pct']))
        # Do not manufacture a strongest zone from no confirmed evidence.
        best=ranked[0] if ranked and ORDER[ranked[0]['grade']]>=2 else None
        results[side]={'zones':zs,'nearest':eligible[0] if eligible else None,'best':best}
    return dict(out,status='AVAILABLE',reason=None,reference_frame=base,reference_price=ref,
                reference_close_ms=end,verified_frames=list(series),required_frames=list(frames),
                complete_coverage=complete,sides=results)
