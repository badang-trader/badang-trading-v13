"""5.53: score-neutral cross-timeframe wave validity, using closed Bitget candles.

An unchanged boundary is not a confirmed pattern, forecast or trading signal.
Only the latest upper candle and the exact subsequent closed 1H sequence count.
"""
from badang_decision_427 import FRAME_MS, closed_bars, structure_review
from math import isfinite

HOUR = FRAME_MS['1H']
PARENTS = ('4H', '1D')


def boundary(tf, asof):
    step = FRAME_MS[tf]
    offset = 16 * HOUR if tf == '1D' else 0
    return (asof-offset)//step*step+offset


def verified_frame(record, tf, symbol, asof):
    if not isinstance(record, dict) or record.get('exchange') != 'bitget' or record.get('symbol') != symbol:
        return None
    bars, _ = closed_bars(record.get('candles'), tf, asof)
    if not bars or bars[-1][0]+FRAME_MS[tf] != boundary(tf, asof):
        return None
    return bars


def first_hit(bars, level, index, predicate):
    for bar in bars:
        price = bar[index]
        if predicate(price, level):
            return {'close_ms': bar[0]+HOUR, 'observed_price': price, 'level': level}
    return None


def valid_price(x):
    return type(x) in (float, int) and isfinite(x) and x > 0


def check_candidate(candidate, kind, end, bars):
    direction = candidate['direction']
    wave = candidate['wave']
    known = candidate['known_at_ms'] if kind == 'PULLBACK' else candidate['last_pivot_confirmed_close_ms']
    origin = candidate['structural_invalidation']
    trigger = origin if kind == 'PULLBACK' else candidate['active_leg_invalidation']
    extension = candidate['pivot_prices'][-1] if kind == 'PULLBACK' else None
    if (direction not in ('UP','DOWN') or wave not in ((2,4) if kind=='PULLBACK' else (3,5))
        or type(known) is not int or not 0 < known <= end
        or not all(valid_price(p) for p in (trigger,origin))
        or (kind=='PULLBACK' and (not valid_price(extension) or
            (extension-origin)*(1 if direction=='UP' else -1)<=0))):
        raise ValueError('INVALID_CANDIDATE')
    up = direction == 'UP'
    touch = (lambda p,l:p<=l) if up else (lambda p,l:p>=l)
    advance = (lambda p,l:p>l) if up else (lambda p,l:p<l)
    broken = first_hit(bars,trigger,3 if up else 2,touch)
    structural = first_hit(bars,origin,3 if up else 2,touch)
    extended = first_hit(bars,extension,2 if up else 3,advance) if extension is not None else None
    state = ('BROKEN_ORIGIN' if broken else 'EXTENDED_PAST_END' if extended else
             'ACTIVE_HYPOTHESIS' if bars else 'NO_NEWER_CLOSED_1H')
    return {'kind':kind,'wave':wave,'direction':direction,'known_at_ms':known,
            'state':state,'trigger_level':trigger,'structural_level':origin,'wave_end':extension,
            'first_trigger_touch':broken,'first_structural_touch':structural,
            'first_end_extension':extended,
            'same_candle_both':bool(broken and extended and broken['close_ms']==extended['close_ms'])}


def candidate_signature(st):
    # Compare immutable parent interpretation fields, ignoring optional flow
    # annotations the app adds to the original structure after calculation.
    return [(kind, tuple(c[k] for k in keys)) for kind, cs, keys in (
        ('IMPULSE',st['wave']['alternatives'],
         ('wave','direction','pivot_prices','pivot_times','last_pivot_confirmed_close_ms',
          'active_leg_invalidation','structural_invalidation','reference_price')),
        ('PULLBACK',st['pullback_wave_candidates'],
         ('wave','direction','pivot_prices','known_at_ms','structural_invalidation')))
        for c in cs]


def parent_result(item, frames, tf, child, asof):
    end=boundary(tf,asof)
    latest=boundary('1H',asof)
    out={'timeframe':tf,'status':'UNAVAILABLE','reason':'PARENT_UNVERIFIED',
         'reference_close_ms':end,'child_reference_close_ms':latest,
         'expected_child_bars':(latest-end)//HOUR,'checked_child_bars':None,'candidates':[]}
    parent=verified_frame(frames.get(tf),tf,item['symbol'],asof)
    if parent is None:return out
    supplied=(item.get('structure_427') or {}).get(tf)
    if not isinstance(supplied,dict) or supplied.get('status')!='OK':return out
    try:
        actual=structure_review(frames[tf]['candles'],tf,asof)
        if (actual.get('status')!='OK' or supplied.get('timeframe')!=tf or
            supplied.get('last_closed_time')!=parent[-1][0] or
            supplied.get('last_closed_price')!=parent[-1][4] or
            candidate_signature(supplied)!=candidate_signature(actual)):
            return dict(out,reason='PARENT_STRUCTURE_MISMATCH')
    except (KeyError,TypeError,ValueError):
        return dict(out,reason='PARENT_STRUCTURE_MISMATCH')
    if child is None:return dict(out,reason='CHILD_UNVERIFIED')
    newer=[b for b in child if end<=b[0]<latest]
    if [b[0] for b in newer]!=list(range(end,latest,HOUR)):
        return dict(out,reason='CHILD_COVERAGE_MISSING')
    # Validate the parent candle against the same venue's closed 1H OHLC.
    # Volume is not part of this check; no inferred trades or intrabar order.
    overlap=[b for b in child if end-FRAME_MS[tf]<=b[0]<end]
    if [b[0] for b in overlap]!=list(range(end-FRAME_MS[tf],end,HOUR)):
        return dict(out,reason='PARENT_CHILD_COVERAGE_MISSING')
    aggregate=(overlap[0][1],max(b[2] for b in overlap),min(b[3] for b in overlap),overlap[-1][4])
    if aggregate!=tuple(parent[-1][1:5]):
        return dict(out,reason='PARENT_CHILD_OHLC_MISMATCH')
    try:
        candidates=[check_candidate(c,kind,end,newer) for kind,cs in (
            ('IMPULSE',actual['wave']['alternatives']),
            ('PULLBACK',actual['pullback_wave_candidates'])) for c in cs]
    except (KeyError,TypeError,ValueError):
        return dict(out,reason='CANDIDATE_UNVERIFIED')
    return dict(out,status='AVAILABLE',reason=None,checked_child_bars=len(newer),candidates=candidates)


def wave_validity(item, frame_data, mode, asof):
    out={'version':'5.53','status':'UNAVAILABLE','symbol':item.get('symbol'),
         'source_exchange':'bitget','as_of_ms':asof,'mode':mode,'used_in_score':False,
         'entry_gate_changed':False,'order_authorized':False,'performance_validated':False,'frames':{}}
    if mode!='swing':
        return dict(out,status='NOT_APPLICABLE')
    if (type(asof) is not int or asof<=0 or item.get('analysis_as_of_ms')!=asof
        or item.get('exchange')!='bitget' or item.get('mode')!=mode
        or not isinstance(item.get('symbol'),str)):
        return out
    child=verified_frame(frame_data.get('1H'),'1H',item['symbol'],asof)
    out['frames']={tf:parent_result(item,frame_data,tf,child,asof) for tf in PARENTS}
    if any(f['status']=='AVAILABLE' for f in out['frames'].values()):out['status']='AVAILABLE'
    return out
