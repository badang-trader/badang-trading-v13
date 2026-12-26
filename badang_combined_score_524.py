"""Entry-readiness checklist, not a probability, order, or score-engine rewrite.

Each point is earned from observed evidence. Existing technical score and
authoritative manual-review gate remain unchanged. A waiting candidate can
never be displayed at 90 or more on this new scale.
"""
import math
from badang_summary_audit_521 import FRAMES, summary_audit

WEIGHTS={'DIRECTION':40,'TREND':20,'TIMING':20,'RISK':20}


def _number(x):
    return type(x) in (int,float) and math.isfinite(x)


def _dict(x):
    return x if isinstance(x,dict) else {}


def _pass(checks,key):
    c=_dict(checks.get(key))
    return c.get('passed') is True and c.get('applicable') is not False


def _risk(plan,checks,side,mode):
    """Reproduce the existing geometry, distance and cost assumptions."""
    entry,stop,tp1,tp2=(plan.get(k) for k in ('entry','stop','tp1','tp2'))
    prices=(entry,stop,tp1,tp2)
    geom=(all(_number(v) and v>0 for v in prices) and
          (stop<entry<tp1<tp2 if side=='LONG' else tp2<tp1<entry<stop))
    if not geom or not _pass(checks,'stop_target_geometry'):
        return 0, ['진입·손절·목표 가격 계획 미검증'],None
    points=5; pending=[]
    distance=abs(entry-stop)/entry*100
    if .1-1e-9<=distance<=(2.0 if mode=='scalp' else 3.5)+1e-9 and _pass(checks,'risk_distance'):
        points+=5
    else:
        pending.append('손절 거리 기준 미충족')
    fee,slip=(plan.get(k) for k in ('fee_assumption_roundtrip_pct','slippage_assumption_roundtrip_pct'))
    rr1,rr2=(plan.get(k) for k in ('rr1_net_estimate','rr2_net_estimate'))
    consistent=False
    if all(_number(v) for v in (fee,slip,rr1,rr2)) and fee>=0 and slip>=0 and fee+slip<=5:
        cost=entry*(fee+slip)/100
        risk=abs(entry-stop)
        expected1=round(max(0,abs(tp1-entry)-cost)/(risk+cost),2)
        expected2=round(max(0,abs(tp2-entry)-cost)/(risk+cost),2)
        consistent=(abs(rr1-expected1)<=.011 and abs(rr2-expected2)<=.011)
    if consistent and rr1>=1.5 and _pass(checks,'reward_risk'):
        points+=10
    else:
        pending.append('비용 반영 1차 손익비 1.5R 또는 기존 목표 검증 미충족')
    return points,pending,rr1 if consistent else None


def combined_score(item):
    """100-point, fail-closed summary with one score and explicit deficiencies."""
    item=_dict(item)
    a=summary_audit(item)
    mode=item.get('mode');frames=FRAMES.get(mode)
    out={'version':'5.24','status':'UNVERIFIED','label_ko':'종합 판단 확인 불가',
         'score':None,'raw_score':None,'review_eligible':False,'order_authorized':False,
         'score_is_probability':False,'performance_validated':False,
         'technical_score':a.get('technical_score'),'technical_side':a.get('technical_side'),
         'components':[],'gate_adjustment':0,'reasons':[],
         'existing_gate':a.get('status'),'rr1_net_estimate':None}
    side=a.get('technical_side');q=_dict(item.get('data_quality'))
    # No numeric readiness if provenance/technical evidence is missing.
    if (not frames or side not in ('LONG','SHORT','NEUTRAL') or not a.get('score_breakdown')
        or not _number(a.get('technical_score')) or item.get('exchange')!='bitget'
        or q.get('candles')!='VERIFIED' or q.get('cross_exchange') is True
        or len(a.get('timeframes',[]))!=3 or not all(f.get('verified') is True for f in a['timeframes'])
        or any(f.get('direction') not in ('UP','DOWN','NEUTRAL') for f in a['timeframes'])):
        return dict(out,reasons=['방향 또는 Bitget 확정봉·점수 근거 미검증']+a.get('reasons',[])[:3])
    if side=='NEUTRAL':
        return dict(out,status='NEUTRAL',label_ko='방향 중립 · 관찰',reasons=['롱·숏 기술적 점수 동점 · 방향 판단 보류'])
    checks=_dict(_dict(item.get('signal_precision_418')).get('checks'))
    action=_dict(item.get('price_action_45'))
    plan=_dict(item.get('decision_plan_425'))
    direction_points=int(a['technical_score']*0.4+0.5)
    # All three trend checks plus the active price/EMA structure (5 each).
    active='15m' if mode=='scalp' else '4H'
    current=_dict(_dict(item.get('current_wave_context_420')).get(active)).get('current_structure')
    expected='UP' if side=='LONG' else 'DOWN'
    current_ok=current in (expected,'MIXED')
    same_action=action.get('side')==side
    if same_action and not _pass(checks,'current_structure_420'):
        current_ok=False
    aligned=[f['timeframe'] for f in a['timeframes'] if f.get('aligned') is True]
    trend_points=5*len(aligned)+5*int(current_ok)
    trend_missing=[f['timeframe']+' 방향 불일치' for f in a['timeframes'] if not f.get('aligned')]
    if not current_ok:trend_missing.append(active+' 현재 가격·EMA 구조 미검증 또는 반대')
    # Existing closed-candle trigger and experimental pullback are mutually exclusive
    # timing credits. A pullback cannot manufacture an entry plan or override WAIT.
    full_trigger=same_action and _pass(checks,'closed_candle_pattern')
    watch=_dict(item.get('pullback_watch_523'))
    watch_valid=(side=='LONG' and watch.get('direction')=='LONG' and watch.get('used_in_entry_gate') is False
                 and watch.get('used_in_score') is False and watch.get('order_authorized') is False)
    watch_state=watch.get('status') if watch_valid else None
    timing_points=20 if full_trigger else 14 if watch_state=='PULLBACK_REBOUND' else 8 if watch_state=='PULLBACK_WATCH' else 0
    timing_text=('기존 확정봉 가격 행동 확인' if full_trigger else
                 '눌림목 확정봉 반등 관찰 · 기존 진입 신호 미충족' if timing_points==14 else
                 '눌림목 관찰 · 반등 확인 대기' if timing_points==8 else
                 '같은 방향의 확정봉 진입 신호 미확인')
    risk_points=0;risk_pending=['같은 방향의 진입 계획 미확인'];rr1=None
    if full_trigger and plan.get('side')==side:
        risk_points,risk_pending,rr1=_risk(plan,checks,side,mode)
    components=[
        {'key':'DIRECTION','label_ko':'기술적 방향','points':direction_points,'max':40,
         'detail_ko':f"기존 방향 점수 {a['technical_score']}점 × 40%"},
        {'key':'TREND','label_ko':'시간봉·현재 구조','points':trend_points,'max':20,
         'detail_ko':' · '.join(trend_missing) if trend_missing else '세 기준봉 방향 및 현재 구조 확인'},
        {'key':'TIMING','label_ko':'진입 시점','points':timing_points,'max':20,'detail_ko':timing_text},
        {'key':'RISK','label_ko':'손절·손익비','points':risk_points,'max':20,
         'detail_ko':' · '.join(risk_pending) if risk_pending else '기존 가격·손절 거리·비용 가정 손익비 확인'},
    ]
    raw=sum(c['points'] for c in components)
    existing_ready=(a['status']=='REVIEW_ONLY' and item.get('recommendation')==side
                    and _dict(item.get('decision_427')).get('state')=='READY_REVIEW'
                    and _dict(item.get('integrated_audit_439')).get('status')=='REVIEW_ONLY')
    # A malformed or inconsistent "ready" record is never given a numerical
    # readiness classification. The live scanner should satisfy all four.
    if existing_ready and not (a['technical_score']>=80 and trend_points==20 and full_trigger and risk_points==20):
        return dict(out,components=components,reasons=['기존 진입 검토와 통합 근거 불일치 · 판단 보류'])
    ready=existing_ready
    score=raw if ready else min(raw,89)
    if ready:status,label='REVIEW_ONLY','진입 검토 가능 · 수동 확인'
    elif full_trigger:status,label='CONDITION_WAIT','진입 조건 보완 필요'
    elif watch_state=='PULLBACK_REBOUND':status,label='PULLBACK_REBOUND','눌림목 반등 관찰'
    elif watch_state=='PULLBACK_WATCH':status,label='PULLBACK_WATCH','눌림목 반등 대기'
    elif len(aligned)<3:status,label='DIRECTION_WAIT','시간봉 방향 확인 대기'
    else:status,label='TIMING_WAIT','진입 시점 확인 대기'
    pending=[c['detail_ko'] for c in components[1:] if c['points']<c['max']]
    if score<raw:pending.append('기존 진입 검증 미통과: 89점 상한 적용')
    return dict(out,status=status,label_ko=label,score=score,raw_score=raw,
                review_eligible=ready,components=components,gate_adjustment=score-raw,
                reasons=list(dict.fromkeys(pending+a.get('reasons',[]))),
                rr1_net_estimate=rr1)
