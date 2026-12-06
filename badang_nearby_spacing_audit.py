"""Research only: evaluate frozen zones on subsequent closed candles."""
def evaluate_zone(zone, side, future, atr, horizon=12):
    if side not in ('UP','DOWN') or atr<=0 or horizon<1:
        raise ValueError('invalid audit inputs')
    lo,hi=zone['low'],zone['high']
    if not 0<lo<=hi:
        raise ValueError('invalid zone')
    touched=False
    for i,b in enumerate(future[:horizon]):
        high,low,close=b[2],b[3],b[4]
        if not touched:
            if low<=hi and high>=lo:
                touched=True
                # Intrabar ordering on the first touch is unknown.
                if (side=='DOWN' and (high>=hi+atr or low<lo)) or (side=='UP' and (low<=lo-atr or high>hi)):
                    return 'AMBIGUOUS_TOUCH'
                continue
            if (side=='DOWN' and high<lo) or (side=='UP' and low>hi):
                return 'GAP_THROUGH'
            continue
        bounce=high>=hi+atr if side=='DOWN' else low<=lo-atr
        breach=close<lo if side=='DOWN' else close>hi
        if bounce and breach:return 'AMBIGUOUS'
        if breach:return 'BREACH'
        if bounce:return 'REACTION'
    if len(future)<horizon:return 'CENSORED'
    return 'TOUCHED_UNRESOLVED' if touched else 'NOT_TOUCHED'

def paired_audit(snapshots, horizon=12):
    """Each snapshot must contain strictly subsequent 1H closed bars.
    Compare equal forecast origins; never treat untouched zones as failures.
    """
    from collections import Counter
    counts={k:Counter() for k in ('0.5','0.75','1.0')}
    origins=0
    for snap in snapshots:
        variants=snap['variants']
        if not all(k in variants for k in counts):continue
        future=snap['future']
        origin=snap['origin_ms']
        if any(b[0]<=origin for b in future) or any(b[0]-a[0]!=3600000 for a,b in zip(future,future[1:])):
            raise ValueError('noncausal or discontinuous candles')
        if future and future[0][0]!=origin+3600000:raise ValueError('missing first forward bar')
        origins+=1
        for k,c in counts.items():
            for side in ('UP','DOWN'):
                zones=variants[k].get(side,[])
                c['FORECASTS']+=len(zones)
                if not zones:c['EMPTY_SIDE']+=1
                for z in zones:c[evaluate_zone(z,side,future,snap['atr'],horizon)]+=1
    return {'origins':origins,'counts':{k:dict(v) for k,v in counts.items()},'status':'RESEARCH_ONLY'}


def strength_audit(snapshots, horizon=12):
    """Report observed outcomes by frozen strength band, not predicted probability."""
    from collections import Counter
    bands={k:Counter() for k in ('0-39','40-59','60-79','80-100','UNSCORED')}
    origins=set()
    for snap in snapshots:
        origin=snap['origin_ms']
        key=(snap['symbol'],origin)
        if key in origins: raise ValueError('duplicate forecast origin')
        origins.add(key)
        future=snap['future']
        if any(b[0]!=origin+(i+1)*3600000 for i,b in enumerate(future)):
            raise ValueError('noncausal or discontinuous candles')
        for path in snap['nearby_paths']:
            for z in path['zones']:
                score=z.get('strength_score_100')
                band=('UNSCORED' if score is None else
                      '0-39' if 0<=score<40 else '40-59' if 40<=score<60 else
                      '60-79' if 60<=score<80 else '80-100' if 80<=score<=100 else None)
                if band is None: raise ValueError('invalid strength score')
                c=bands[band]
                c['FORECASTS']+=1
                c[evaluate_zone(z,path['direction'],future,snap['atr'],horizon)]+=1
    results={}
    for band,c in bands.items():
        resolved=c['REACTION']+c['BREACH']
        results[band]={'counts':dict(c),'resolved':resolved,
                       'observed_reaction_fraction':c['REACTION']/resolved if resolved else None,
                       'status':'DESCRIPTIVE_ONLY' if resolved else 'NO_RESOLVED_SAMPLE'}
    return {'origins':len(origins),'bands':results,'status':'RESEARCH_ONLY',
            'warning':'Overlapping forecasts are dependent; resolved-only fraction is not calibrated probability.'}


def multi_horizon_strength_audit(snapshots, horizons=(12,24,48)):
    """Use identical fully observed forecast origins across horizons."""
    snapshots=list(snapshots)
    if not horizons or any(h<1 for h in horizons):
        raise ValueError('invalid horizons')
    longest=max(horizons)
    eligible=[s for s in snapshots if len(s['future'])>=longest]
    return {'input_origins':len(snapshots),'eligible_origins':len(eligible),
            'excluded_incomplete_origins':len(snapshots)-len(eligible),
            'horizons':{str(h):strength_audit(eligible,h) for h in horizons},
            'status':'RESEARCH_ONLY'}
