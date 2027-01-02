"""Compare the exact displayed levels within each ladder, using confirmed
multi-timeframe evidence. No proximity weight, probability, score or orders.
Separate same-frame reaction counts; never sum overlapping timeframe events.
"""
from badang_decision_427 import FRAME_MS,closed_bars,confirmed_turns
from badang_level_strength_533 import FRAMES,_reactions,ORDER
from badang_price_story_528 import obj,positive
from badang_level_integrity_560 import exact_frame, latest_close

LOOKBACK=160
GROUPS=('paths','nearby_paths')
def _zone(side,z,ordinal,ref,series,turns,complete):
    lo,hi=z.get('low'),z.get('high')
    if not positive(lo) or not positive(hi) or lo>=hi:return None
    pivots={tf:[p for p in ps if p['kind']==('L' if side=='SUPPORT' else 'H') and lo<=p['price']<=hi]
            for tf,ps in turns.items()}
    known=min((p['confirmed_at']+FRAME_MS[tf] for tf,ps in pivots.items() for p in ps),default=None)
    observations={tf:_reactions(bars,FRAME_MS[tf],lo,hi,side,known) if known is not None else ([],None)
                  for tf,bars in series.items()}
    # A subsequent close through the band in any verified frame invalidates
    # older reactions, even where the previous pivot was on another timeframe.
    last_break=max((broken for hits,broken in observations.values() if broken is not None),default=None)
    evidence={}
    for tf,(hits,broken) in observations.items():
        # When the break happened inside a coarser reaction candle, the
        # intrabar order is unknowable. Only wholly subsequent candles count.
        hits=[t for t in hits if last_break is None or t-FRAME_MS[tf]>=last_break]
        evidence[tf]={'pivot_count':len(pivots[tf]),'reactions':len(hits),
                      'last_reaction_ms':hits[-1] if hits else None,
                      'last_break_ms':broken,'closed_bars':len(series[tf])}
    pivot_frames=[tf for tf,v in evidence.items() if v['pivot_count']]
    reaction_frames=[tf for tf,v in evidence.items() if v['reactions']]
    max_hits=max((v['reactions'] for v in evidence.values()),default=0)
    reaction_frame=max(reaction_frames,key=lambda tf:(evidence[tf]['reactions'],FRAME_MS[tf]),default=None)
    pos=('INSIDE' if lo<=ref<=hi else 'EXPECTED_SIDE' if (ref>hi if side=='SUPPORT' else ref<lo) else 'OPPOSITE_SIDE')
    if pos!='EXPECTED_SIDE':grade='CONTACT' if pos=='INSIDE' else 'WRONG_SIDE'
    elif last_break is not None and not max_hits:grade='RECHECK'
    elif complete and pivot_frames and (max_hits>=2 or (len(pivot_frames)>=2 and max_hits>=1)):grade='STRONG'
    elif max_hits or len(pivot_frames)>=2:grade='WATCH'
    elif pivot_frames:grade='BASIC'
    else:grade='LIMITED'
    # Tie-break only by actual structure/reaction evidence. No proximity or ordinal.
    key=(ORDER[grade],max_hits,max((FRAME_MS[tf] for tf in reaction_frames),default=0),
         max((FRAME_MS[tf] for tf in pivot_frames),default=0),len(pivot_frames))
    return {'ordinal':ordinal,'side':side,'low':lo,'high':hi,'position':pos,'grade':grade,
            'pivot_frames':pivot_frames,'reaction_frames':reaction_frames,'max_separate_reactions':max_hits,
            'reaction_count_frame':reaction_frame,'by_frame':evidence,'first_known_ms':known,'last_break_ms':last_break,
            'distance_pct':round(max(lo-ref,ref-hi,0)/ref*100,6),'evidence_key':list(key)}

def _rank(zones):
    eligible=[z for z in zones if z['position']=='EXPECTED_SIDE' and ORDER[z['grade']]>=ORDER['BASIC']]
    key=max((tuple(z['evidence_key']) for z in eligible),default=None)
    best=[z['ordinal'] for z in eligible if tuple(z['evidence_key'])==key] if key else []
    return {'zones':zones,'best_ordinals':best,'has_strong':any(z['grade']=='STRONG' for z in zones),
            'tie':len(best)>1}

def level_rank(item,frame_data,mode,asof):
    r=obj(item.get('reversal_path_514'))
    out={'version':'5.38','status':'UNAVAILABLE','source_exchange':'bitget','used_in_score':False,
         'entry_gate_changed':False,'order_authorized':False,'is_probability':False,
         'lookback_bars':LOOKBACK,'ranking_basis':'CONFIRMED_MULTIFRAME_NO_DISTANCE',
         'groups':{},'reason':'UNVERIFIED_REFERENCE'}
    if mode not in FRAMES or type(asof) is not int or item.get('exchange')!='bitget' or item.get('analysis_as_of_ms')!=asof or r.get('status')!='AVAILABLE' or r.get('score_is_probability') is not False:return out
    frames=FRAMES[mode];base=frames[0];end=r.get('reference_close_ms');ref=r.get('reference_price')
    if r.get('history_timeframe')!=base or not positive(ref) or type(end) is not int or end!=latest_close(base,asof):return out
    series={};turns={};frame_issues={}
    for tf in frames:
        bars,reason=exact_frame(frame_data.get(tf),tf,asof)
        if not bars:
            frame_issues[tf]=reason;continue
        step=FRAME_MS[tf];bars=[b for b in bars if b[0]+step<=end][-LOOKBACK:]
        if len(bars)<64 or bars[-1][0]+step!=latest_close(tf,end):
            frame_issues[tf]='REFERENCE_FRAME_UNVERIFIED';continue
        series[tf]=bars;turns[tf]=confirmed_turns(bars,window=3)
    out['frame_issues_560']=frame_issues
    # A price ladder that declares a now-excluded source frame is not safe to rank.
    if isinstance(r.get('valid_frames'),list) and any(tf not in series for tf in r['valid_frames']):
        return dict(out,reason='PRICE_LADDER_SOURCE_UNVERIFIED')
    if base not in series or series[base][-1][0]+FRAME_MS[base]!=end or series[base][-1][4]!=ref:return dict(out,reason='REFERENCE_CANDLE_MISMATCH')
    complete=len(series)==len(frames)
    groups={}
    for group in GROUPS:
        paths=r.get(group)
        if not isinstance(paths,list):continue
        results={}
        for side,direction in [('SUPPORT','DOWN'),('RESISTANCE','UP')]:
            matching=[p for p in paths if isinstance(p,dict) and p.get('direction')==direction]
            if len(matching)!=1:continue
            zs=matching[0].get('zones')
            if not isinstance(zs,list) or len(zs)>(3 if group=='paths' else 5):continue
            zones=[]
            for i,z in enumerate(zs,1):
                v=_zone(side,obj(z),i,ref,series,turns,complete)
                if v is None:break
                zones.append(v)
            # Don't silently renumber, skip, or pick from a partial ladder.
            if len(zones)!=len(zs) or len({(v['low'],v['high']) for v in zones})!=len(zones):continue
            results[side]=_rank(zones)
        if results:groups[group]=results
    if not any(v['zones'] for g in groups.values() for v in g.values()):return dict(out,reason='NO_EXISTING_ZONES')
    return dict(out,status='AVAILABLE',reason=None,reference_frame=base,reference_price=ref,
                reference_close_ms=end,verified_frames=list(series),required_frames=list(frames),
                complete_coverage=complete,groups=groups,
                verified_close_ms_560={tf:bars[-1][0]+FRAME_MS[tf] for tf,bars in series.items()})
