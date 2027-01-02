"""Single-screen reconciliation of the existing technical score and review gate.

No score changes, win probability estimates, order authorization or new buy/sell
rules. The report is fail-closed for malformed/inconsistent evidence.
"""
import math
from collections import defaultdict

FRAMES={'swing':('1H','4H','1D'),'scalp':('15m','30m','1H')}
FAMILY_ORDER=('EMA','MACD','RSI','VOLUME','TRENDLINE','FUNDING','OI','OTHER')
CHECK_LABELS={
    'closed_candle_pattern':'확정봉 가격 행동',
    'data_integrity':'확정봉 데이터',
    'timeframe_alignment':'시간봉 방향 정합',
    'score_direction':'가격 행동·점수 방향',
    'stop_target_geometry':'진입·손절·목표 순서',
    'risk_distance':'손절 거리',
    'reward_risk':'가격 기준 손익비',
    'current_structure_420':'현재 가격·EMA 구조',
}

def _num(v):
    return isinstance(v,(float,int)) and not isinstance(v,bool) and math.isfinite(v)

def _dict(v):
    return v if isinstance(v,dict) else {}

def _strings(v):
    return [str(s)[:250] for s in v if isinstance(s,str) and s.strip()] if isinstance(v,list) else []

def _score_breakdown(item):
    ev=_dict(item.get('score_evidence_521'))
    comps=_dict(ev.get('components'))
    raw=_dict(ev.get('raw_scores')); display=_dict(ev.get('display_scores'))
    if ev.get('baseline')!=50 or ev.get('cap')!=100 or ev.get('score_is_probability') is not False:
        return None
    family_by_side={}
    for side,key in [('LONG','long_score'),('SHORT','short_score')]:
        rows=comps.get(side)
        if not isinstance(rows,list) or len(rows)>20:
            return None
        sums=defaultdict(int); total=50
        for row in rows:
            if not isinstance(row,dict) or row.get('family') not in FAMILY_ORDER:
                return None
            p=row.get('points')
            if type(p) is not int or not 0<p<=30 or not isinstance(row.get('reason'),str):
                return None
            sums[row['family']]+=p;total+=p
        if raw.get(side)!=total or display.get(side)!=min(total,100) or item.get(key)!=min(total,100):
            return None
        family_by_side[side]={'raw_score':total,'display_score':min(100,total),
           'capped_points':max(0,total-100),
           'families':[{'family':f,'points':sums[f]} for f in FAMILY_ORDER if f in sums]}
    return family_by_side

def price_location_522(item, side):
    """Expose the existing 20% range-edge warning, not a new signal.

    Uses the technical direction even if entry is WAIT. Price range is the
    scanner's previous-candles description, not a proven support/resistance zone.
    """
    result={'status':'UNAVAILABLE','label_ko':'가격 위치 판단 보류',
            'direction':side if side in ('LONG','SHORT') else None,
            'position_pct':None,'used_in_score':False,'edge_threshold_pct':20,
            'reason':'RANGE_OR_CANDLE_EVIDENCE_MISSING'}
    if side not in ('LONG','SHORT'):
        return dict(result,status='DIRECTION_UNKNOWN',reason='TECHNICAL_DIRECTION_UNKNOWN')
    item=_dict(item); mode=item.get('mode'); primary=FRAMES.get(mode,())
    quality=_dict(item.get('data_quality')); freshness=_dict(item.get('candle_freshness_416'))
    if (not primary or item.get('exchange')!='bitget' or quality.get('candles')!='VERIFIED'
            or quality.get('cross_exchange') is True or _dict(freshness.get(primary[0])).get('ok') is not True):
        return dict(result,reason='PRIMARY_CANDLES_NOT_VERIFIED')
    result['timeframe']=primary[0]
    raw=_dict(item.get('structure_levels'))
    lo,hi,price=raw.get('support_reference'),raw.get('resistance_reference'),item.get('entry_reference')
    count=raw.get('lookback_used')
    if (raw.get('status')!='AVAILABLE' or raw.get('method')!='PREVIOUS_CANDLES_RANGE'
            or raw.get('excludes_latest_candle') is not True
            or type(count) is not int or not 20<=count<=40
            or not all(_num(v) and v>0 for v in (lo,hi,price)) or hi<=lo):
        return result
    ref=item.get('analysis_reference_price')
    if not _num(ref) or ref<=0 or ref!=price:
        return dict(result,reason='ANALYSIS_REFERENCE_PRICE_MISMATCH')
    recommendation=item.get('recommendation')
    if recommendation in ('LONG','SHORT') and recommendation!=side:
        return dict(result,reason='TECHNICAL_AND_CANDIDATE_SIDE_CONFLICT')
    pct=(price-lo)/(hi-lo)*100
    if not math.isfinite(pct):
        return result
    result.update(position_pct=round(pct,3),range_low=lo,range_high=hi,
                  reference_price=price,lookback_used=count,reason=None,
                  direction_basis='TECHNICAL_SIDE')
    if pct<0 or pct>100:
        return dict(result,status='RANGE_OUTSIDE',label_ko='범위 이탈 · 돌파 확인 필요')
    if side=='LONG' and pct>=80:
        return dict(result,status='CHASE_LONG',label_ko='추격 롱 주의')
    if side=='SHORT' and pct<=20:
        return dict(result,status='CHASE_SHORT',label_ko='추격 숏 주의')
    return dict(result,status='NO_EDGE_WARNING',label_ko='가격 범위 가장자리 주의 조건 미해당')

def summary_audit(item):
    """Describe score and the authoritative existing gates side by side."""
    item=_dict(item)
    result={'status':'UNVERIFIED','label_ko':'종합 판단 확인 불가',
        'technical_score':None,'technical_side':'NEUTRAL','score_over_90':None,
        'probability':None,'score_is_probability':False,'used_in_score':False,
        'order_authorized':False,'entry_check_status':'UNKNOWN',
        'reasons':[],'checks':[],'timeframes':[],
        'score_breakdown':None,
        'price_location_522':price_location_522({},None),
        'note_ko':'기술적 점수는 지표 일치 점수이며 승률·매매 성공 확률이 아닙니다.'}
    score=item.get('technical_score');long=item.get('long_score');short=item.get('short_score')
    side=item.get('technical_side')
    if not all(_num(v) and 0<=v<=100 for v in (score,long,short)):
        result['reasons']=['기술적 점수 누락 또는 범위 오류'];return result
    expected='LONG' if long>short else 'SHORT' if short>long else 'NEUTRAL'
    if side!=expected or score!=max(long,short):
        result['reasons']=['롱·숏 점수와 우세 방향 불일치'];return result
    result.update(technical_score=score,technical_side=side,score_over_90=score>90,
                  long_score=long,short_score=short,score_gap=abs(long-short))
    result['price_location_522']=price_location_522(item,side)
    breakdown=_score_breakdown(item)
    result['score_breakdown']=breakdown
    score_ev=_dict(item.get('score_evidence_521'))
    result['funding_in_score']=score_ev.get('funding_input_used') if breakdown else None
    result['oi_in_score']=score_ev.get('oi_input_used') if breakdown else None
    precision=_dict(item.get('signal_precision_418'))
    decision=_dict(item.get('decision_427'))
    audit=_dict(item.get('integrated_audit_439'))
    quality=_dict(item.get('data_quality'))
    freshness=_dict(item.get('candle_freshness_416'))
    trends=_dict(item.get('timeframe_trends'))
    required=FRAMES.get(item.get('mode'),())
    direction='UP' if side=='LONG' else 'DOWN' if side=='SHORT' else None
    result['timeframes']=[{'timeframe':tf,'direction':trends.get(tf,'UNAVAILABLE'),
          'aligned':direction is not None and trends.get(tf)==direction,
          'verified':_dict(freshness.get(tf)).get('ok') is True} for tf in required]
    checks=_dict(precision.get('checks'))
    for key,label in CHECK_LABELS.items():
        c=_dict(checks.get(key))
        state='PENDING' if c.get('applicable') is False else 'PASS' if c.get('passed') is True else 'FAIL' if c.get('passed') is False else 'UNKNOWN'
        result['checks'].append({'key':key,'label_ko':label,'status':state,'reason':str(c.get('reason') or '')[:250]})
    # Existing gates alone are never an order authorization. Validate consistency
    # so an unexpected field cannot show a green review caption by accident.
    reasons=[]
    if not breakdown:reasons.append('점수 가산 근거 합계 검증 불가')
    if not required:reasons.append('분석 모드 미확인')
    if side=='NEUTRAL':reasons.append('롱·숏 기술 점수 동점')
    if quality.get('candles')!='VERIFIED' or item.get('exchange')!='bitget' or quality.get('cross_exchange') is True:
        reasons.append('Bitget 확정봉 출처·연속성 검증 미충족')
    if not all(f['verified'] for f in result['timeframes']):reasons.append('기준 시간봉 최신성 미확인')
    if not all(f['aligned'] for f in result['timeframes']):reasons.append('기준 시간봉 추세가 기술적 우세 방향과 불일치')
    if precision.get('status')!='CANDIDATE':
        reasons.extend(_strings(item.get('entry_blockers')))
        reasons.extend(_strings(precision.get('blockers')))
        if not reasons:reasons.append('확정봉 진입 조건 미확인')
    if decision.get('state')!='READY_REVIEW':
        reasons.extend(_strings(decision.get('reasons')) or ['최종 진입 판단 보류'])
    if audit.get('status')!='REVIEW_ONLY':
        reasons.extend(_strings(audit.get('reasons')) or ['통합 검증 미확인'])
    if decision.get('state')=='READY_REVIEW' and (decision.get('side')!=side or audit.get('direction')!=side or item.get('recommendation')!=side):
        reasons.append('최종 판단과 기술적 우세 방향 불일치')
    if any(c['status']!='PASS' for c in result['checks']):
        reasons.extend(c['reason'] or c['label_ko']+' 검증 미확인' for c in result['checks'] if c['status']!='PASS')
    # For a WAIT, emphasize actionable existing price-action blocker before general caveats.
    result['reasons']=list(dict.fromkeys(_strings(item.get('entry_blockers'))+reasons))
    result['entry_check_status']=precision.get('status','UNKNOWN')
    result['missing_flow']=_strings(audit.get('missing_flow'))
    result['rr1_net_estimate']=None
    if not result['reasons']:
        rr=_dict(decision.get('plan')).get('rr1_net_estimate')
        if _num(rr) and rr>=1.5:
            result.update(status='REVIEW_ONLY',label_ko='기존 진입 조건 통과 · 수동 검토',rr1_net_estimate=rr)
            return result
        result['reasons']=['비용 반영 1차 손익비 미확인']
    result.update(status='WAIT',label_ko='진입 대기 — 점수만으로 조건 충족 아님')
    return result
