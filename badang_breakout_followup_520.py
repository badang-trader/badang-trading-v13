"""Fixed-horizon breakout evidence, observational only; not trade outcomes."""
HORIZONS = (1,3,6)
BREAKOUT_DIRECTIONS = {'RESISTANCE_BREAK_CLOSE':1, 'SUPPORT_BREAK_CLOSE':-1}

def breakout_horizons(level, event, subsequent, step, state, dual_contact=False):
    """Measure only separately completed later candles at the frozen event zone.

    Directional excursions are extrema from the event close, not executable
    returns; candle highs/lows cannot establish intrabar order.
    """
    result={'status':'NOT_BREAKOUT','used_in_score':False,'horizons':{},
            'measure_from':'EVENT_CLOSE','horizon_order':list(HORIZONS)}
    direction=BREAKOUT_DIRECTIONS.get(state)
    if direction is None:
        return result
    if dual_contact:
        return dict(result,status='AMBIGUOUS_DUAL_CONTACT')
    event_close=event[4]
    lower,upper=level['lower'],level['upper']
    if event_close<=0 or not (event_close>upper if direction==1 else event_close<lower):
        return dict(result,status='INCONSISTENT_EVENT')
    result.update(status='OBSERVED_BREAKOUT_CLOSE',direction='UP' if direction==1 else 'DOWN',
                  event_close=event_close,event_close_ms=event[0]+step)
    # Never bridge a missing/intervening candle or borrow a different interval.
    contiguous=[]
    for i,b in enumerate(subsequent[:max(HORIZONS)],1):
        if b[0]!=event[0]+i*step:
            break
        contiguous.append(b)
    def position(price):
        if lower<=price<=upper: return 'INSIDE'
        return 'BEYOND_BREAKOUT_BOUNDARY' if (price>upper if direction==1 else price<lower) else 'OPPOSITE_SIDE'
    def change(p):
        return direction*(p/event_close-1)*100
    for n in HORIZONS:
        due=event[0]+(n+1)*step
        if len(contiguous)<n:
            result['horizons'][str(n)]={'status':'PENDING_OR_MISSING_CLOSED_BARS',
                    'required_bars':n,'available_bars':len(contiguous),'due_close_ms':due,
                    'close_position':None,'directional_close_pct':None,
                    'max_favorable_pct':None,'max_adverse_pct':None}
            continue
        window=contiguous[:n]; closes=[position(b[4]) for b in window]
        touches=[i for i,b in enumerate(window,1) if b[3]<=upper and b[2]>=lower]
        opposite=[i for i,p in enumerate(closes,1) if p=='OPPOSITE_SIDE']
        favorable=max([0.0]+[change(b[2] if direction==1 else b[3]) for b in window])
        adverse=max([0.0]+[-change(b[3] if direction==1 else b[2]) for b in window])
        result['horizons'][str(n)]={'status':'AVAILABLE','required_bars':n,
            'available_bars':n,'due_close_ms':due,'close':window[-1][4],
            'close_position':closes[-1],
            'directional_close_pct':round(change(window[-1][4]),5),
            'max_favorable_pct':round(favorable,5),'max_adverse_pct':round(adverse,5),
            'all_closes_beyond_breakout':all(p=='BEYOND_BREAKOUT_BOUNDARY' for p in closes),
            'first_opposite_close_bar':opposite[0] if opposite else None,
            'first_separate_touch_bar':touches[0] if touches else None}
    return result
