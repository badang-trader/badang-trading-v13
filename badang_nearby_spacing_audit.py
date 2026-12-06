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
