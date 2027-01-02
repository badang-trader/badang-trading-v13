"""Experimental, read-only LONG pullback watchlist; not the existing entry gate."""
import math
from badang_analysis_v13 import ema
from badang_decision_427 import closed_bars, FRAME_MS
from badang_summary_audit_521 import FRAMES, price_location_522

CANDIDATE_STATES = ('PULLBACK_WATCH', 'PULLBACK_REBOUND')


def pullback_geometry(bars):
    """Pre-contact EMA and ATR are frozen; only confirmed bars are inputs.

    The prior high is observed resistance context, never a projected target.
    """
    if len(bars) < 64:
        return {'status':'UNAVAILABLE','reason':'완료봉 부족'}
    closes = [b[4] for b in bars]
    fast, slow = ema(closes,20), ema(closes,50)
    now = bars[-1]
    # Evaluate recent contacts, most recent first. The prior peak must precede
    # the contact; the contact cannot use a future high or a hindsight pivot.
    for i in range(len(bars)-1, len(bars)-5, -1):
        b = bars[i]
        prior = bars[i-21:i]
        atr = sum(max(x[2]-x[3],abs(x[2]-p[4]),abs(x[3]-p[4]))
                  for p,x in zip(prior[-15:-1],prior[-14:]))/14
        if not math.isfinite(atr) or atr <= 0:
            continue
        peak = max(x[2] for x in bars[i-20:i])
        for period,center in ((20,fast[i-1]),(50,slow[i-1])):
            low, high = center-.25*atr, center+.25*atr
            if low<=0 or peak-b[3]<.75*atr or not(low<=b[3]<=high):
                continue
            # A deep break or subsequent close below the observed band ends it.
            if any(x[4]<low for x in bars[i:]) or now[4]<slow[-1]:
                continue
            if now[4]>center+1.5*atr or now[4]>=peak:
                continue
            threshold=max(b[2], bars[-2][2]) if i<len(bars)-1 else b[2]
            # A same-bar reclaim is allowed only as a close above the
            # preceding high; no assumption about intrabar touch/entry order.
            trigger=bars[-2][2] if i==len(bars)-1 else threshold
            rebound=(now[4]>trigger and now[4]>high and now[4]-now[1]>=.15*atr)
            if not rebound:
                trigger=max(b[2], now[2])
                if trigger>=peak:
                    continue
            return {'status':'PULLBACK_REBOUND' if rebound else 'PULLBACK_WATCH',
                    'reason':None,'support_basis':'EMA'+str(period),
                    'zone_low':low,'zone_high':high,'support_reference':center,
                    'contact_open_ms':b[0],'bars_since_contact':len(bars)-1-i,
                    'previous_high':peak,'rebound_reference':trigger,
                    'reference_price':now[4],'atr_prior':atr,
                    'invalidation_reference':low}
    return {'status':'NO_SETUP','reason':'최근 EMA 눌림·지지 관측 조건 미충족'}


def pullback_watch(item, frame_data, as_of_ms):
    out={'status':'UNAVAILABLE','reason':'Bitget 확정봉 검증 미충족',
         'used_in_score':False,'used_in_entry_gate':False,'order_authorized':False,
         'performance_validated':False,'direction':'LONG'}
    mode=item.get('mode'); frames=FRAMES.get(mode)
    if not frames or item.get('exchange')!='bitget' or item.get('data_quality',{}).get('candles')!='VERIFIED' or item.get('data_quality',{}).get('cross_exchange') is True:
        return out
    raw={}
    for tf in frames:
        rec=frame_data.get(tf,{})
        if rec.get('exchange')!='bitget' or item.get('candle_freshness_416',{}).get(tf,{}).get('ok') is not True:
            return out
        rows,reason=closed_bars(rec.get('candles'),tf,as_of_ms)
        if rows is None or as_of_ms-(rows[-1][0]+FRAME_MS[tf])>FRAME_MS[tf]+120000:
            return dict(out,reason=reason if rows is None else '확정봉 최신성 미충족')
        raw[tf]=rows
    primary=frames[0]
    out.update(timeframe=primary,as_of_close_ms=raw[primary][-1][0]+FRAME_MS[primary],
               upper_frames=list(frames[1:]))
    if raw[primary][-1][4]!=item.get('analysis_reference_price'):
        return dict(out,reason='분석 종가와 원자료 불일치')
    for tf in frames[1:]:
        c=[x[4] for x in raw[tf]]
        if not ema(c,20)[-1]>ema(c,50)[-1] or item.get('timeframe_trends',{}).get(tf)!='UP':
            return dict(out,status='TREND_CONFLICT',reason='상위 두 시간봉 상승 추세 미충족')
    # A lower-timeframe correction is permitted. Do not promote a strong
    # opposing technical side, and do not require the usual 80-point filter.
    long,short=item.get('long_score'),item.get('short_score')
    if not all(type(v) in (int,float) and math.isfinite(v) and 0<=v<=100 for v in (long,short)):
        return dict(out,reason='기술적 점수 미확인')
    if long<70 or long<=short or item.get('technical_side')!='LONG':
        return dict(out,status='NO_SETUP',reason='롱 기술적 근거 70점 및 상대 우위 미충족')
    loc=price_location_522(item,'LONG')
    if loc['status'] not in ('NO_EDGE_WARNING','CHASE_LONG'):
        return dict(out,status='CHASE_CAUTION' if loc['status']=='RANGE_OUTSIDE' else 'UNAVAILABLE',
                    reason='가격 범위 이탈 또는 위치 미검증')
    # The old 40-bar edge warning is descriptive, not a veto on an EMA
    # pullback in a rising range. Surface both flags, never promote to entry.
    return dict(out,location_status=loc['status'],**pullback_geometry(raw[primary]))


def watch_candidate(item):
    return (item.get('pullback_watch_523') or {}).get('status') in CANDIDATE_STATES
