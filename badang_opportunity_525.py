"""Manual watch-list priority, distinct from the unchanged execution review gate.

Candidate priority is a heuristic checklist, not probability, expected return
or an order. OI is time-aligned explanatory context, never attribution of
position direction or unvalidated score bonus.
"""
import math
from badang_combined_score_524 import combined_score
from badang_summary_audit_521 import FRAMES, summary_audit
from badang_market_rolling_518 import WINDOWS
from badang_decision_427 import FRAME_MS

def number(v):
    return type(v) in (int,float) and math.isfinite(v)

def obj(v):
    return v if isinstance(v,dict) else {}

def oi_context(item):
    """Only show verified same-period, same-venue candle/OI observations."""
    d=obj(item.get('market_rolling_518'));mode=item.get('mode')
    result={'status':'UNAVAILABLE','label_ko':'미결제약정 구간 비교 미확인','windows':[],
            'used_in_opportunity_score':False,'used_in_technical_score':False,
            'source_exchange':'bitget','reason':'정합된 Bitget OI·가격 변화 자료 부족'}
    if mode not in WINDOWS or item.get('exchange')!='bitget' or item.get('derivatives_source_exchange')!='bitget' or obj(item.get('data_quality')).get('cross_exchange') is True:
        return result
    period,tf,horizons=WINDOWS[mode];anchor=d.get('anchor_ms');asof=item.get('analysis_as_of_ms')
    if (d.get('source_exchange')!='bitget' or d.get('oi_source_period')!=period or d.get('price_frame')!=tf
        or type(anchor) is not int or type(asof) is not int or anchor<=0 or not 0<=asof-anchor<=FRAME_MS[tf]+300000
        or d.get('as_of_ms')!=asof or not obj(obj(item.get('candle_freshness_416')).get(tf)).get('ok') is True):
        return result
    structure=obj(obj(item.get('structure_427')).get(tf))
    last=structure.get('last_closed_time')
    # Require the rolling endpoint to be the exact closed-candle reference.
    if type(last) is not int or last+FRAME_MS[tf]!=anchor:
        return result
    rows=[]
    for label,n in horizons:
        w=obj(obj(d.get('windows')).get(label))
        if (w.get('status')!='ALIGNED_CONTEXT_AVAILABLE' or w.get('source_exchange')!='bitget'
            or w.get('price_frame')!=tf or w.get('oi_source_period')!=period
            or w.get('end_ms')!=anchor or w.get('start_ms')!=anchor-n*FRAME_MS[tf]
            or not number(w.get('oi_change_pct')) or not number(w.get('price_change_pct'))):
            continue
        p,o=w['price_change_pct'],w['oi_change_pct']
        ps='상승' if p>0 else '하락' if p<0 else '보합'
        os='증가' if o>0 else '감소' if o<0 else '보합'
        rows.append({'window':label,'price_change_pct':p,'oi_change_pct':o,'label_ko':'가격 '+ps+' · OI '+os,
                     'start_ms':w['start_ms'],'end_ms':anchor})
    if rows:
        result.update(status='AVAILABLE' if len(rows)==len(horizons) else 'PARTIAL',
                      reason=None,label_ko='Bitget 미결제약정 · 가격과 동일 구간',windows=rows,anchor_ms=anchor)
    return result

def structure_room(item,side):
    """Nearest confirmed opposing level and same-primary pivot risk reference.

    Closest observed level only; no manufactured multiple-R target and no order.
    """
    result={'status':'UNAVAILABLE','used_in_order':False,'net_rr_reference':None}
    frames=FRAMES.get(item.get('mode'));p=item.get('analysis_reference_price')
    if not frames or not number(p) or p<=0:return result
    primary=frames[0];s=obj(obj(item.get('structure_427')).get(primary))
    atr=s.get('atr14');sign=1 if side=='LONG' else -1
    if s.get('status')!='OK' or not number(atr) or atr<=0:return result
    ts=s.get('last_closed_time');now=item.get('analysis_as_of_ms')
    if type(ts) is not int or type(now) is not int or not 0<=now-ts-FRAME_MS[primary]<=FRAME_MS[primary]+120000:return result
    target_key='resistance_levels' if sign>0 else 'support_levels'
    stop_key='support_levels' if sign>0 else 'resistance_levels'
    target=[];stops=[]
    for tf in frames[:2]:
        state=obj(obj(item.get('structure_427')).get(tf))
        t=state.get('last_closed_time')
        if state.get('status')!='OK' or type(t) is not int or not 0<=now-t-FRAME_MS[tf]<=FRAME_MS[tf]+120000:continue
        target.extend((v,tf) for v in state.get(target_key,[]) if number(v) and v>0 and (v-p)*sign>0)
    for v in s.get(stop_key,[]):
        if number(v) and v>0 and (p-v)*sign>0:stops.append(v)
    if not target or not stops:return result
    wall,tf=min(target,key=lambda x:abs(x[0]-p))
    pivot=min(stops,key=lambda v:abs(v-p))
    buffered=pivot-sign*.15*atr
    dist=abs(p-buffered)
    if buffered<=0 or dist<=0:return result
    cost=p*.0022 # same existing illustrative 0.12% + 0.10% round trip
    rr=(abs(wall-p)-cost)/(dist+cost)
    # Negative net room means costs exceed distance to the observed level.
    return dict(result,status='AVAILABLE',side=side,reference_price=p,
                near_level=wall,near_level_frame=tf,opposite_pivot=pivot,primary_frame=primary,
                reference_stop=buffered,room_pct=round(abs(wall-p)/p*100,4),
                risk_pct=round(dist/p*100,4),net_rr_reference=round(rr,3),
                cost_assumption_pct=.22,
                label_ko='가까운 저항' if side=='LONG' else '가까운 지지',
                method='NEAREST_OBSERVED_LEVEL_NOT_TARGET')

def opportunity_score(item):
    c=combined_score(item);a=summary_audit(item)
    out={'version':'5.25','status':'UNVERIFIED','label_ko':'후보 점수 확인 불가','score':None,
         'technical_score':c.get('technical_score'),'technical_side':c.get('technical_side'),
         'entry_readiness_score':c.get('score'),'review_eligible':False,'watch_candidate':False,
         'performance_validated':False,'score_is_probability':False,'order_authorized':False,
         'components':[],'gate_adjustment':0,'reasons':[],
         'oi':oi_context(item),'structure_room':{'status':'UNAVAILABLE','net_rr_reference':None}}
    if c.get('status')=='NEUTRAL':
        return dict(out,status='NEUTRAL',label_ko='방향 중립 · 관찰',reasons=c.get('reasons',[]))
    if c.get('score') is None:
        return dict(out,reasons=c.get('reasons',[]))
    side=c['technical_side'];score=c['technical_score']
    pts={r['key']:r['points'] for r in c['components']}
    loc=obj(a.get('price_location_522'));locstate=loc.get('status')
    # Absence of chase warning is not a proven support or resistance signal.
    locpoints=10 if locstate=='NO_EDGE_WARNING' else 3 if locstate in ('CHASE_LONG','CHASE_SHORT') else 0
    location_text={'NO_EDGE_WARNING':'최근 범위 내 추격 주의 조건 없음',
                   'CHASE_LONG':'추격 롱 주의','CHASE_SHORT':'추격 숏 주의',
                   'RANGE_OUTSIDE':'관찰 범위 이탈 · 돌파 확인 필요'}.get(locstate,'가격 위치 미확인')
    timing=5 if pts['TIMING']==20 else 4 if pts['TIMING']==14 else 2 if pts['TIMING']==8 else 0
    room=structure_room(item,side)
    rr=room.get('net_rr_reference');risk=room.get('risk_pct')
    # Provisional observation credits, not evidence of a validated new trade.
    room_ok=(number(rr) and rr>=1 and number(risk) and .1<=risk<=(2 if item.get('mode')=='scalp' else 3.5))
    riskpoints=5 if pts['RISK']==20 else 3 if room_ok else 0
    room_text=('기존 진입 계획 위험 조건 확인' if riskpoints==5 else '가까운 가격대까지 비용 반영 참고 손익비 1R 이상' if riskpoints==3 else '가까운 가격대까지 순손익 여유 부족 또는 미검증')
    components=[
        {'key':'DIRECTION','label_ko':'기술적 방향','points':int(score*.6+.5),'max':60,'detail_ko':f'기존 기술적 점수 {score}점 × 60%'},
        {'key':'TREND','label_ko':'시간봉·현재 구조','points':pts['TREND'],'max':20,'detail_ko':next(r['detail_ko'] for r in c['components'] if r['key']=='TREND')},
        {'key':'LOCATION','label_ko':'가격 위치','points':locpoints,'max':10,'detail_ko':location_text},
        {'key':'TIMING_RISK','label_ko':'시점·손익 여유','points':timing+riskpoints,'max':10,
         'detail_ko':next(r['detail_ko'] for r in c['components'] if r['key']=='TIMING')+' · '+room_text},
    ]
    raw=sum(r['points'] for r in components)
    ready=c['review_eligible'] is True
    total=raw if ready else min(89,raw)
    aligned=[r['timeframe'] for r in a['timeframes'] if r['aligned']]
    conflicting=[r['timeframe'] for r in a['timeframes'] if not r['aligned']]
    opposite=obj(item.get('price_action_45')).get('side') in ('LONG','SHORT') and obj(item.get('price_action_45')).get('side')!=side
    # This is a wider list for the user to inspect, not an alternative
    # executable/review gate. At least 2/3 matching frames, verified range,
    # sufficient technical evidence and no observed opposing entry action.
    watch=(not ready and score>=80 and len(aligned)>=2 and total>=75
           and locstate in ('NO_EDGE_WARNING','CHASE_LONG','CHASE_SHORT') and not opposite)
    if ready:status,label='REVIEW_ONLY','진입 검토 가능'
    elif watch and timing>=4:status,label='PRIORITY_REBOUND','우선 관찰 · 반등 근거'
    elif watch:status,label='PRIORITY_WATCH','우선 관찰 후보'
    elif c['status'] in ('PULLBACK_WATCH','PULLBACK_REBOUND'):status,label=c['status'],c['label_ko']
    else:status,label='OBSERVE','일반 관찰'
    reasons=[]
    if conflicting:reasons.append('방향 불일치: '+', '.join(conflicting))
    if not ready:reasons.append('기존 진입 검토 조건 미충족 · 직접 판단용 관찰 후보')
    if locstate!='NO_EDGE_WARNING':reasons.append(location_text)
    if room.get('status')=='AVAILABLE' and (not number(rr) or rr<1):
        reasons.append('현재가에서 '+room['label_ko']+'까지 비용 반영 손익 여유 부족')
    elif room.get('status')!='AVAILABLE':reasons.append('가까운 지지·저항 참고 손익비 미확인')
    if opposite:reasons.append('반대 방향 가격 행동 발생')
    return dict(out,status=status,label_ko=label,score=total,raw_score=raw,
                gate_adjustment=total-raw,review_eligible=ready,watch_candidate=watch,
                components=components,reasons=reasons,aligned_frames=aligned,
                conflicting_frames=conflicting,structure_room=room)
