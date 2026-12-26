"""Plain-language candidate context. No new score, filter or order permission."""
import math

def _number(v):
    return type(v) in (int,float) and math.isfinite(v)

def candidate_context(item):
    o=item.get('opportunity_525')
    out={'version':'5.26','status':'UNAVAILABLE','room_status':'UNAVAILABLE',
         'room_label_ko':'가까운 가격대까지 여유 미확인','room_pct':None,
         'cost_pct':None,'net_room_pct':None,'net_rr_reference':None,
         'level':None,'level_frame':None,'next_check_ko':'검증된 지지·저항 자료 확인',
         'oi_status':'UNAVAILABLE','oi_label_ko':'동일 구간 가격·OI 미확인','oi_window':None,
         'score_changed':False,'entry_gate_changed':False,'order_authorized':False}
    if not isinstance(o,dict) or o.get('version')!='5.25' or o.get('order_authorized') is not False:
        return out
    side=o.get('technical_side')
    if side not in ('LONG','SHORT') or not _number(o.get('score')):return out
    out['status']='AVAILABLE'
    room=o.get('structure_room') or {}
    if not isinstance(room,dict):room={}
    v=[room.get(k) for k in ('reference_price','near_level','room_pct','cost_assumption_pct','net_rr_reference','risk_pct')]
    if (room.get('status')=='AVAILABLE' and room.get('side')==side and all(_number(x) for x in v)
        and room.get('near_level_frame') in ('15m','30m','1H','4H','1D')
        and v[0]>0 and v[1]>0 and v[2]>=0 and v[3]>=0 and v[5]>0
        and (v[1]-v[0])*(1 if side=='LONG' else -1)>0
        and abs(abs(v[1]-v[0])/v[0]*100-v[2])<=.00011):
        reference,level,distance,cost,rr,risk=v
        # Validate independently against underlying price distance and rounded risk.
        if abs((distance-cost)/(risk+cost)-rr)<=.002:
            label='저항' if side=='LONG' else '지지'
            direction='상향' if side=='LONG' else '하향'
            if distance<=cost:
                status='COST_EXCEEDS_ROOM';message='가까운 '+label+'까지 가격 폭이 비용 가정 이하'
            elif rr<1:
                status='LOW_ROOM';message='가까운 '+label+'까지 비용 반영 손익 여유 1R 미만'
            else:
                status='ROOM_AT_LEAST_1R';message='가까운 '+label+'까지 참고 손익 여유 1R 이상'
            check=('해당 가격대 '+direction+' 돌파·유지 여부를 다음 확정봉에서 다시 확인' if status!='ROOM_AT_LEAST_1R'
                  else '현재 방향 유지와 가격대 도달 전 무효화 여부 확인')
            out.update(room_status=status,room_label_ko=message,room_pct=distance,cost_pct=cost,
                       net_room_pct=round(distance-cost,4),net_rr_reference=rr,
                       level=level,level_frame=room['near_level_frame'],next_check_ko=check)
    oi=o.get('oi') or {}
    if not isinstance(oi,dict):oi={}
    # Only consume the time-aligned context already audited by 5.25.
    # Prefer the common 1h observation for both modes, never invent a window.
    expected='1h'
    if oi.get('status') in ('AVAILABLE','PARTIAL') and oi.get('source_exchange')=='bitget' and oi.get('used_in_opportunity_score') is False:
        for w in oi.get('windows',[]):
            if not isinstance(w,dict) or w.get('window')!=expected:continue
            p,z=w.get('price_change_pct'),w.get('oi_change_pct')
            if not (_number(p) and _number(z) and type(w.get('start_ms')) is int and type(w.get('end_ms')) is int
                    and w['end_ms']-w['start_ms']==3600000 and w['end_ms']==oi.get('anchor_ms')):continue
            price='상승' if p>0 else '하락' if p<0 else '보합'
            change='증가' if z>0 else '감소' if z<0 else '보합'
            relation='분석 방향과 같은 가격 움직임' if p*(1 if side=='LONG' else -1)>0 else '분석 방향과 반대 가격 움직임' if p!=0 else '가격 보합'
            out.update(oi_status='AVAILABLE',oi_label_ko=f'{relation} · 미결제 규모 {change}',
                       oi_window={'window':expected,'price_change_pct':p,'oi_change_pct':z,'price_direction_ko':price,'oi_direction_ko':change,
                                  'start_ms':w['start_ms'],'end_ms':w['end_ms']})
            break
    return out
