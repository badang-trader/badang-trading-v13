"""Read-only rolling observations at one verified common close, no scoring."""
import math
from badang_oi_direct_516 import endpoint_change, PERIOD_MS
from badang_market_context_517 import interval_context

WINDOWS = {
    'swing': ('1h','1H',(('1h',1),('4h',4),('24h',24))),
    'scalp': ('15m','15m',(('15m',1),('1h',4),('4h',16))),
}

def _finite(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)

def describe_context(c):
    """Explain observed changes only, without claiming position-side attribution."""
    p,o=c.get('price_change_pct'),c.get('oi_change_pct')
    ratio=c.get('volume_ratio')
    def label(x):
        return '증가' if x>0 else '감소' if x<0 else '변화 없음'
    if _finite(p) and _finite(o):
        ps='상승' if p>0 else '하락' if p<0 else '보합'
        os=label(o)
        if p>0 and o>0:
            meaning='가격 상승과 미결제 규모 증가가 함께 나타났습니다.'
        elif p<0 and o<0:
            meaning='가격 하락과 미결제 규모 감소가 함께 나타났습니다.'
        elif p>0 and o<0:
            meaning='가격은 올랐지만 미결제 규모는 줄었습니다.'
        elif p<0 and o>0:
            meaning='가격은 내려갔지만 미결제 규모는 늘었습니다.'
        else:
            meaning='가격 '+ps+', 미결제약정 '+os+'가 관측됐습니다.'
    elif _finite(p):
        meaning=('가격은 '+('상승' if p>0 else '하락' if p<0 else '보합')+
                 '했지만 같은 구간 OI는 확인하지 못했습니다.')
    elif _finite(o):
        meaning='OI '+label(o)+'는 확인했지만 같은 구간 종가를 대조하지 못했습니다.'
    else:
        meaning='같은 구간의 가격과 OI를 비교할 자료가 부족합니다.'
    if _finite(ratio) and ratio>=0:
        r=round(ratio,3)
        if r>1:
            volume='봉당 거래량은 구간 전 평균보다 많았습니다.'
        elif r<1:
            volume='봉당 거래량은 구간 전 평균보다 적었습니다.'
        else:
            volume='봉당 거래량은 구간 전 평균과 비슷했습니다.'
    else:
        volume='직전 20봉 평균과 거래량을 비교할 자료가 부족합니다.'
    return meaning+' '+volume


def rolling_context(index, normalized_series, mode, as_of_ms):
    """Use one OI granularity and one common verified candle-end timestamp.
    The OI value is the last observation in a completed bucket, not an exact fill.
    A missing longer history never gets silently replaced by a different ending time.
    """
    output={'status':'UNAVAILABLE','source_exchange':'bitget','used_in_score':False,
            'anchor_ms':None,'as_of_ms':as_of_ms,'windows':{},
            'reason':'NO_COMMON_VERIFIED_ENDPOINT'}
    if mode not in WINDOWS or not isinstance(as_of_ms,int) or isinstance(as_of_ms,bool):
        output['reason']='INVALID_MODE_OR_CUTOFF'
        return output
    period,tf,horizons=WINDOWS[mode]; step=PERIOD_MS[period]
    output.update(oi_source_period=period,price_frame=tf,window_order=[k for k,_ in horizons])
    series=normalized_series.get(period,{})
    prices=index.get(tf,{})
    if not series or not prices:
        output['reason']='OI_OR_CONFIRMED_CANDLE_SERIES_MISSING'
        return output
    ends=[t for t,v in series.items() if isinstance(t,int) and 0<t<=as_of_ms
          and t in prices and _finite(v) and v>=0]
    if not ends:
        return output
    anchor=max(ends)
    if as_of_ms-anchor>step+300000:
        output.update(reason='COMMON_ENDPOINT_STALE',last_common_end_ms=anchor)
        return output
    output.update(anchor_ms=anchor,anchor_age_minutes=round((as_of_ms-anchor)/60000,2),
                  reason=None)
    for label,count in horizons:
        start=anchor-count*step
        # Both values from one normalized series, compare exact boundaries.
        oi=endpoint_change(series,start,anchor)
        c=interval_context(index,start,anchor,as_of_ms,preferred_tf=tf,oi_evidence=oi)
        if oi is None:
            c['reason']='ROLLING_OI_ENDPOINT_MISSING'
        elif c['status']!='ALIGNED_CONTEXT_AVAILABLE':
            c['reason']='ROLLING_PRICE_INTERVAL_MISSING'
        elif c.get('volume_ratio') is None:
            c['reason']='VOLUME_BASELINE_UNAVAILABLE'
        else:
            c['reason']=None
        c['description_ko']=describe_context(c)
        c['oi_source_period']=period
        c['duration_ms']=count*step
        output['windows'][label]=c
    aligned=sum(c['status']=='ALIGNED_CONTEXT_AVAILABLE' for c in output['windows'].values())
    output['aligned_window_count']=aligned
    output['complete_window_count']=sum(c['status']=='ALIGNED_CONTEXT_AVAILABLE' and c.get('volume_ratio') is not None for c in output['windows'].values())
    output['status']='AVAILABLE' if output['complete_window_count']==len(horizons) else 'PARTIAL'
    return output
