"""Freshness contract shared by price-zone generation and evidence grading."""
from badang_decision_427 import FRAME_MS, closed_bars

def latest_close(tf, asof):
    step=FRAME_MS[tf]
    offset=16*FRAME_MS['1H'] if tf=='1D' else 0
    return ((asof-offset)//step)*step+offset

def exact_frame(record,tf,asof):
    """No substitution of older completed bars or unverified exchanges."""
    if not isinstance(record,dict) or record.get('exchange')!='bitget':
        return None,'EXCHANGE_UNVERIFIED'
    if type(asof) is not int or asof<0:
        return None,'REFERENCE_TIME_UNVERIFIED'
    bars,reason=closed_bars(record.get('candles'),tf,asof)
    if not bars:return None,'CANDLES_UNVERIFIED'
    if bars[-1][0]+FRAME_MS[tf]!=latest_close(tf,asof):
        return None,'LATEST_CONFIRMED_CANDLE_MISSING'
    return bars,None
