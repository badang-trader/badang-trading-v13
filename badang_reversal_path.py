"""Conditional reversal zones, not probabilities or order signals."""
from badang_analysis_v13 import ema, rsi
from badang_decision_427 import FRAME_MS, closed_bars, confirmed_turns, _f
from badang_level_integrity_560 import exact_frame

CONFIRMATION_VERSION = '514-confirmation-2'

def reversal_path(item, frame_data, mode, now_ms):
    price = _f(item.get('analysis_reference_price'))
    frames = ('5m','15m','30m','1H') if mode == 'scalp' else ('1H','4H','1D')
    valid = {}; frame_issues = {}
    for tf in frames:
        bars, reason = exact_frame(frame_data.get(tf),tf,now_ms)
        if bars: valid[tf] = bars
        else: frame_issues[tf] = reason
    out = {'status':'UNAVAILABLE','reference_price':price,'probability_status':'NOT_BACKTEST_VALIDATED',
           'probability':None,'valid_frames':list(valid),'required_frames':list(frames),'paths':[],
           'history':[], 'score_is_probability':False, 'frame_issues_560':frame_issues}
    # Do not substitute a higher-timeframe price as the primary reference.
    base = frames[0]
    if base not in valid:
        return dict(out,reason='PRIMARY_CONFIRMED_CANDLE_UNVERIFIED')
    bars = valid[base]
    if len(bars) < 15:
        out['reason'] = 'INSUFFICIENT_ATR_HISTORY'
        return out
    tr = [max(bars[i][2]-bars[i][3],abs(bars[i][2]-bars[i-1][4]),abs(bars[i][3]-bars[i-1][4])) for i in range(1,len(bars))]
    atr = sum(tr[:14])/14
    for value in tr[14:]:
        atr = (13*atr+value)/14
    # Score-neutral candle geometry for every validated timeframe, not just base.
    out['candle_context_reference'] = {}
    for tf, series in valid.items():
        b = series[-1]
        span = b[2] - b[3]
        avg = sum(x[5] for x in series[-21:-1])/20 if len(series)>=21 else None
        out['candle_context_reference'][tf] = {
            'open_time_ms': b[0], 'close_time_ms': b[0]+FRAME_MS[tf],
            'direction': 'UP' if b[4]>b[1] else 'DOWN' if b[4]<b[1] else 'FLAT',
            'body_ratio': abs(b[4]-b[1])/span if span>0 else None,
            'upper_wick_ratio': (b[2]-max(b[1],b[4]))/span if span>0 else None,
            'lower_wick_ratio': (min(b[1],b[4])-b[3])/span if span>0 else None,
            'close_location': (b[4]-b[3])/span if span>0 else None,
            'relative_volume_20': b[5]/avg if avg and avg>0 else None,
            'chart_bars': [{'open_time_ms':x[0],'open':x[1],'high':x[2],'low':x[3],'close':x[4],'volume':x[5]} for x in series[-24:]],
            'recent_three_directions': ['UP' if x[4]>x[1] else 'DOWN' if x[4]<x[1] else 'FLAT' for x in series[-3:]],
            'recent_three_body_ratios': [abs(x[4]-x[1])/(x[2]-x[3]) if x[2]>x[3] else None for x in series[-3:]],
            'recent_three_close_change_pct': (b[4]/series[-3][4]-1)*100 if len(series)>=3 and series[-3][4]>0 else None,
            'source': 'BITGET_CLOSED_CANDLE', 'used_in_score': False,
        }
    # Extended EMA context is informational until independently validated.
    out['ema_context_reference'] = {}
    for tf, series in valid.items():
        values = {}
        for period in (20,50,120,200,365):
            if len(series)<period:
                values[str(period)] = None
                continue
            v = sum(x[4] for x in series[:period])/period
            trace = [v]
            for x in series[period:]:
                v += (x[4]-v)*2/(period+1)
                trace.append(v)
            prior = trace[-6] if len(trace)>=6 else None
            values[str(period)] = {'price':v,'distance_pct':(series[-1][4]/v-1)*100 if v>0 else None,
                'slope_5bar_pct':(v/prior-1)*100 if prior and prior>0 else None,
                'previous_5bar_price':prior,
                'chart_trace':[{'open_time_ms':x[0],'price':v} for x,v in zip(series[-min(24,len(trace)):],trace[-24:])]}

        current = [v['price'] for v in values.values() if v is not None]
        previous = [v['previous_5bar_price'] for v in values.values() if v is not None and v['previous_5bar_price'] is not None]
        spread = (max(current)/min(current)-1)*100 if len(current)==5 and min(current)>0 else None
        prior_spread = (max(previous)/min(previous)-1)*100 if len(previous)==5 and min(previous)>0 else None
        out['ema_context_reference'][tf] = {'values':values,'closed_bar_count':len(series),'used_in_score':False,
            'spread_pct':spread,'previous_5bar_spread_pct':prior_spread,
            'spread_change_pp':spread-prior_spread if spread is not None and prior_spread is not None else None}
    # Prior range excludes the evaluated candle; informational, not a trade signal.
    out['breakout_context_reference'] = {}
    for tf, series in valid.items():
        if len(series)<21:
            continue
        b=series[-1]
        prior=series[-21:-1]
        hi=max(x[2] for x in prior)
        lo=min(x[3] for x in prior)
        status=('UP_CLOSE_BREAK' if b[4]>hi else 'DOWN_CLOSE_BREAK' if b[4]<lo else
                'BOTH_WICK_PROBES' if b[2]>hi and b[3]<lo else
                'UP_WICK_PROBE' if b[2]>hi else 'DOWN_WICK_PROBE' if b[3]<lo else 'INSIDE_RANGE')
        out['breakout_context_reference'][tf]={'prior_high':hi,'prior_low':lo,
            'lookback_bars':20,'status':status,'close':b[4],
            'evaluated_close_ms':b[0]+FRAME_MS[tf],
            'candle_context':out['candle_context_reference'].get(tf),
            'used_in_score':False,'is_probability':False}
    # Descriptive breakout evidence, frozen at the evaluated closed candle.
    def breakout_evidence(series, i, level, sign):
        past=series[:i+1]
        tr=[max(b[2]-b[3],abs(b[2]-a[4]),abs(b[3]-a[4])) for a,b in zip(past,past[1:])]
        av=sum(tr[:14])/14 if len(tr)>=14 else None
        if av is not None:
            for v in tr[14:]: av=(13*av+v)/14
        trace=ema([b[4] for b in past],20)
        slope=sign*(trace[-1]-trace[-6]) if len(trace)>=25 else None
        avg=sum(b[5] for b in past[-21:-1])/20 if len(past)>=21 else None
        return {'width_atr':sign*(past[-1][4]-level)/av if av and av>0 else None,
                'relative_volume_20':past[-1][5]/avg if avg and avg>0 else None,
                'ema20_slope_aligned':slope>0 if slope is not None else None,
                'used_in_score':False,'status':'REFERENCE_ONLY','is_probability':False}
    for tf, series in valid.items():
        ctx=out['breakout_context_reference'].get(tf)
        if ctx and ctx['status'] in ('UP_CLOSE_BREAK','DOWN_CLOSE_BREAK'):
            sign=1 if ctx['status']=='UP_CLOSE_BREAK' else -1
            ctx['breakout_evidence']=breakout_evidence(series,len(series)-1,ctx['prior_high'] if sign>0 else ctx['prior_low'],sign)
    # Freeze the original breakout boundary; do not move it with subsequent candles.
    for tf, series in valid.items():
        ctx=out['breakout_context_reference'].get(tf)
        if ctx is None:
            continue
        for i in range(len(series)-2,max(19,len(series)-8),-1):
            past=series[i-20:i]
            if len(past)!=20:
                continue
            hi=max(x[2] for x in past); lo=min(x[3] for x in past)
            b=series[i]
            sign=1 if b[4]>hi else -1 if b[4]<lo else 0
            if not sign:
                continue
            level=hi if sign>0 else lo
            state='HOLDING_WITHOUT_RETEST'
            retest_time=None
            for x in series[i+1:]:
                if (x[4]-level)*sign<0:
                    state='CLOSE_BACK_INSIDE'
                    break
                if x[3]<=level<=x[2] and (x[4]-level)*sign>0:
                    state='RETEST_HELD'
                    retest_time=x[0]+FRAME_MS[tf]
                elif x[4]==level:
                    state='AT_BOUNDARY'
            ctx['recent_breakout_followup']={'direction':'UP' if sign>0 else 'DOWN',
                'level':level,'breakout_close_ms':b[0]+FRAME_MS[tf],
                'status':state,'retest_close_ms':retest_time,
                'observed_bars':len(series)-i-1,'used_in_score':False,
                'breakout_evidence':breakout_evidence(series,i,level,sign)}
            break
    out['atr14_wilder'] = atr
    if atr <= 0:
        return out
    out['history'] = [{'time':b[0],'price':b[4]} for b in bars[-24:]]
    out['scan_reference_price'] = price
    out['reference_time'] = bars[-1][0]
    out['reference_time_kind'] = 'CANDLE_OPEN'
    out['reference_close_ms'] = bars[-1][0] + FRAME_MS[base]
    out['history_timeframe'] = base
    out['reference_price'] = price = bars[-1][4]
    trends = item.get('timeframe_trends') or {}
    directions = {trends.get(tf) for tf in valid}
    direction = 'DOWN' if directions == {'DOWN'} else 'UP' if directions == {'UP'} else 'MIXED'
    out['trend'] = direction
    out['coverage_status'] = 'COMPLETE' if len(valid)==len(frames) else 'PARTIAL'
    out['missing_frames'] = [tf for tf in frames if tf not in valid]
    out['status'] = 'AVAILABLE'
    tol = atr * .25
    # Swing response zones must be separated at the higher-frame volatility scale.
    swing_gap = atr
    if mode == 'swing' and '4H' in valid:
        rr=valid['4H']
        tr4=[max(rr[i][2]-rr[i][3],abs(rr[i][2]-rr[i-1][4]),abs(rr[i][3]-rr[i-1][4])) for i in range(1,len(rr))]
        if len(tr4)>=14:
            swing_gap=sum(tr4[:14])/14
            for v in tr4[14:]: swing_gap=(13*swing_gap+v)/14
    out['zone_min_gap']=swing_gap if mode=='swing' else None
    nearby_ready = mode == 'swing' and base == '1H' and atr > 0 and price is not None and price > 0
    out['nearby_zone_min_gap'] = atr * .5 if nearby_ready else None
    out['nearby_status'] = 'REFERENCE_ONLY' if nearby_ready else 'INSUFFICIENT_1H_DATA' if mode == 'swing' else 'NOT_APPLICABLE'
    out['nearby_paths'] = []
    out['nearby_spacing_research'] = {'status':'UNVALIDATED','variants':{}} if nearby_ready else None
    points = {'DOWN':[], 'UP':[]}
    ema_levels = []
    fibs = []
    wave_targets = []
    all_turns = []
    historical_targets = []
    role_flips = []
    for tf, rows in valid.items():
        turns = confirmed_turns(rows[-160:])
        for t in turns:
            p=t['price']
            historical_targets.append((p,t['kind'],tf))
            later = rows[-160:][t['i']+1:]
            # A broken level is not an intact support/resistance. Role reversal
            # requires separate retest evidence, not merely a historical pivot.
            if t['kind']=='L' and p<price and not any(b[4]<p-tol for b in later):
                points['DOWN'].append((p,tf))
                all_turns.append((p,'L'))
            if t['kind']=='H' and p>price and not any(b[4]>p+tol for b in later):
                points['UP'].append((p,tf))
                all_turns.append((p,'H'))
            # A role flip requires a close beyond the level followed by a distinct retest.
            sign = 1 if t['kind']=='H' else -1
            broken = next((i for i,b in enumerate(later) if (b[4]-p)*sign>tol),None)
            if broken is not None:
                after=later[broken+1:]
                if after and any(b[3]<=p+tol and b[2]>=p-tol and (b[4]-p)*sign>tol for b in after) and all((b[4]-p)*sign>=-tol for b in after):
                    if (price-p)*sign>tol:
                        side='DOWN' if sign>0 else 'UP'
                        points[side].append((p,tf))
                        all_turns.append((p,'L' if sign>0 else 'H'))
                        role_flips.append((p,tf,side))
        # Retracement of the latest confirmed swing; no wave projection reused.
        if len(turns)>=2:
            start,end=turns[-2:]
            delta=end['price']-start['price']
            side='DOWN' if delta>0 else 'UP'
            if delta and all((b[4]-start['price'])*(1 if delta>0 else -1)>0 for b in rows[-160:][end['i']+1:]):
                for ratio in (.382,.5,.618,.786):
                    level=end['price']-delta*ratio
                    if level>0 and (level<price if side=='DOWN' else level>price):
                        fibs.append((level,side,tf))
        for period in (20,50,200):
            if len(rows)<period: continue
            v=sum(b[4] for b in rows[:period])/period
            for b in rows[period:]: v+=(b[4]-v)*2/(period+1)
            ema_levels.append((v,tf))
        structure=(item.get('structure_427') or {}).get(tf,{})
        if structure.get('status')!='OK' or structure.get('last_closed_time')!=rows[-1][0]:
            continue
        for w in (structure.get('wave') or {}).get('alternatives',[]):
            if w.get('stage')!='BREAKOUT_PROGRESS' or w.get('direction') not in ('UP','DOWN'):
                continue
            if w.get('reference_price')!=rows[-1][4]:
                continue
            sign=1 if w['direction']=='UP' else -1
            for target in w.get('future_targets',[]):
                p=_f(target.get('price'))
                if target.get('timeframe')!=tf or target.get('reached') is not False or p is None or p<=0 or (p-price)*sign<=0:
                    continue
                # Shared engine targets are hypotheses, not confirmed endings.
                wave_targets.append((p,w['direction'],tf))
    divergences=[dict(d, timeframe=tf, observable_close_ms=d['confirmed_at'] + FRAME_MS[tf])
                 for tf, rows in valid.items() for d in reversal_divergences(rows)]
    out['obv_divergence_reference']=[dict(d,timeframe=tf,observable_close_ms=d['confirmed_at']+FRAME_MS[tf])
                                     for tf,rows in valid.items() for d in obv_divergences(rows)]
    out['obv_reference_status']='REFERENCE_ONLY'
    # Never merge different timeframes, pivot timestamps or divergence types.
    joint={}
    for d in divergences+out['obv_divergence_reference']:
        key=(d['timeframe'],d['pivot_time'],d['side'],d['type'])
        joint.setdefault(key,[]).append(d)
    out['joint_divergence_reference']=[
        {'timeframe':tf,'pivot_time':stamp,'side':side,'type':typ,
         'price':ds[0]['price'],'indicators':sorted({d['indicator'] for d in ds}),
         'observable_close_ms':max(d['observable_close_ms'] for d in ds),
         'used_in_score':False}
        for (tf,stamp,side,typ),ds in joint.items()
        if len({d['indicator'] for d in ds})>=2]

    # Historical reactions are evidence available before the forecast.
    reactions = []
    for tf, rows in valid.items():
        for t in confirmed_turns(rows[-160:]):
            idx=len(rows)-min(160,len(rows))+t['i']
            if idx<20 or idx+3>=len(rows):
                continue
            p=t['price']
            sign=1 if t['kind']=='L' else -1
            prior=sum(b[5] for b in rows[idx-20:idx])/20
            later=rows[idx+1:idx+4]
            if prior>0 and rows[idx][5]>=1.5*prior and (later[-1][4]-p)*sign>=atr:
                if not any((b[4]-p)*sign < -tol for b in rows[idx+1:]):
                    reactions.append((p,'DOWN' if sign>0 else 'UP',tf))
    for side in ('DOWN','UP'):
        groups=[]
        for p,tf in sorted(points[side],reverse=side=='DOWN'):
            if groups and abs(p-groups[-1][-1][0])<=tol and abs(p-groups[-1][0][0])<=2*tol:
                groups[-1].append((p,tf))
            else: groups.append([(p,tf)])
        if nearby_ready:
            # Same causal pivot pool and zone width; vary spacing only.
            for factor in (.5,.75,1.0):
                selected=[]
                for p,tf in sorted(points[side],reverse=side=='DOWN'):
                    if tf!='1H' or p<=0 or (p>=price if side=='DOWN' else p<=price): continue
                    low=max(price*1e-9,p-tol/2); high=p+tol/2
                    if side=='DOWN': high=min(high,price)
                    else: low=max(low,price)
                    if selected:
                        prev=selected[-1]
                        gap=prev['low']-high if side=='DOWN' else low-prev['high']
                        if gap<atr*factor: continue
                    selected.append({'center':p,'low':low,'high':high})
                    if len(selected)>=5: break
                out['nearby_spacing_research']['variants'].setdefault(str(factor),{})[side]=selected
            nearby=[]
            for p,tf in sorted(points[side],reverse=side=='DOWN'):
                if tf != '1H' or p <= 0 or (p >= price if side == 'DOWN' else p <= price): continue
                lo=max(price*1e-9,p-tol/2); hi=p+tol/2
                if side=='DOWN': hi=min(hi,price)
                else: lo=max(lo,price)
                if nearby:
                    prev=nearby[-1]
                    gap=prev['low']-hi if side=='DOWN' else lo-prev['high']
                    if gap < atr*.5: continue
                matches_near=[d for d in divergences if d['type']=='REGULAR' and d['side']==side and lo<=d['price']<=hi]
                frames_near={d['timeframe'] for d in matches_near}
                conflicts_near=[d for d in divergences if d['type']=='REGULAR' and d['side']!=side and d['timeframe'] in frames_near]
                nearby.append({'divergence_reference':{'status':'CONFLICT' if conflicts_near else 'MATCH' if matches_near else 'NO_MATCH','matches':matches_near,'conflicts':conflicts_near,'used_in_score':False},'center':p,'low':lo,'high':hi,'timeframe':'1H','invalidation':lo if side=='DOWN' else hi,'source':'CONFIRMED_STRUCTURE','used_in_score':False,
                               'evidence': {'structure_frames': sorted({tf for v,tf in points[side] if lo<=v<=hi}),
                                            'ema_frames': sorted({tf for v,tf in ema_levels if lo<=v<=hi}),
                                            'fibonacci_frames': sorted({tf for v,d,tf in fibs if d==side and lo<=v<=hi}),
                                            'volume_reaction_frames': sorted({tf for v,d,tf in reactions if d==side and lo<=v<=hi}),
                                            'wave_target_frames': sorted({tf for v,d,tf in wave_targets if d==side and lo<=v<=hi})}})
                z=nearby[-1]
                e=z['evidence']
                # Reference strength uses the same fixed ceiling and evidence weights.
                c={'structure':min(20,8+6*(len(e['structure_frames'])-1)),
                   'wave':10 if e['wave_target_frames'] else 0,
                   'fibonacci':10 if e['fibonacci_frames'] and not e['wave_target_frames'] else 0,
                   'ema':10 if e['ema_frames'] else 0,
                   'volume':5 if e['volume_reaction_frames'] else 0,
                   'divergence':10 if matches_near and not conflicts_near else 0,
                   'candle':0}
                for rows in valid.values():
                    for b in rows[-40:]:
                        span=b[2]-b[3]
                        if span<=0 or not (b[3]<=hi and b[2]>=lo):continue
                        sign=1 if side=='DOWN' else -1
                        wick=min(b[1],b[4])-b[3] if sign>0 else b[2]-max(b[1],b[4])
                        if wick>=.5*span and (b[4]-b[1])*sign>0 and (b[4]>hi if sign>0 else b[4]<lo):
                            c['candle']=10
                if c['candle']:c['volume']=0
                z.update({'strength_score_100':max(0,min(100,round(sum(c.values())*100/60))),
                          'strength_score_max':100,'strength_score_is_probability':False,
                          'strength_components':c,'strength_status':'REFERENCE_ONLY'})
                if len(nearby)>=5: break
            out['nearby_paths'].append({'direction':side,'zones':nearby})
        zones=[]
        for group in groups:
            if len(zones)>=3: break
            vals=[p for p,_ in group]; center=sum(vals)/len(vals)
            lo=max(price*1e-9,min(vals)-tol/2); hi=max(vals)+tol/2
            if side=='DOWN': hi=min(hi,price)
            else: lo=max(lo,price)
            if mode=='swing' and zones:
                previous=zones[-1]
                gap=previous['low']-hi if side=='DOWN' else lo-previous['high']
                if gap<swing_gap: continue
            tfs=sorted(set(tf for _,tf in group))
            components={'structure':min(20,8+6*(len(tfs)-1)), 'wave':0,'fibonacci':0,'ema':0,'volume':0,'divergence':0,'candle':0}
            reasons=['확정 스윙 지지·저항: '+', '.join(tfs)]
            if any(s==side and lo<=p<=hi for p,_,s in role_flips):
                reasons.append('돌파 이후 재시험 확인된 역할 전환')
            # Wave and Fibonacci projections share the same anchors; do not double count.
            if any(s==side and lo<=p<=hi for p,s,_ in wave_targets):
                components['wave']=10; reasons.append('돌파 이후 파동 목표 가설 중첩 (종료 미확정)')
            elif any(s==side and lo<=p<=hi for p,s,_ in fibs):
                components['fibonacci']=10; reasons.append('최근 확정 스윙 피보나치 되돌림 중첩')
            if any(lo<=p<=hi for p,_ in ema_levels):
                components['ema']=10; reasons.append('현재 확정봉 EMA 중첩')
            volume_available=any(len(rows)>=24 and any(b[5]>0 for b in rows[-160:]) for rows in valid.values())
            if any(s==side and lo<=p<=hi for p,s,_ in reactions):
                components['volume']=5
                reasons.append('과거 확정 피벗 거래량 증가 및 가격 반응')
            matches=[d for d in divergences if d['type']=='REGULAR' and d['side']==side and lo<=d['price']<=hi]
            matching_frames = {d['timeframe'] for d in matches}
            conflicts = [d for d in divergences if d['type'] == 'REGULAR' and d['side'] != side
                         and d['timeframe'] in matching_frames]
            if conflicts:
                reasons.append('같은 시간봉에 상승·하락 반전 단서가 함께 있어 점수 보류')
            elif matches:
                components['divergence']=10
                reasons.append('유효한 일반 다이버전스: '+', '.join(sorted(set(d['indicator'] for d in matches))))
            # Historical rejection at this zone, distinct from volume evidence.
            candle_available=False
            for tf,rows in valid.items():
                for b in rows[-40:]:
                    span=b[2]-b[3]
                    if span<=0:continue
                    candle_available=True
                    if not (b[3]<=hi and b[2]>=lo):continue
                    sign=1 if side=='DOWN' else -1
                    wick=min(b[1],b[4])-b[3] if sign>0 else b[2]-max(b[1],b[4])
                    if wick>=.5*span and (b[4]-b[1])*sign>0 and (b[4]>hi if sign>0 else b[4]<lo):
                        components['candle']=10
            if components['candle']:
                reasons.append('과거 확정봉의 구간 가격 거부 반응')
            # Volume and candle rejection can describe the same event.
            if components['candle'] and components['volume']:
                components['volume']=0
                reasons=[r for r in reasons if r!='과거 확정 피벗 거래량 증가 및 가격 반응']
            ceiling=50+max(10 if candle_available else 0,5 if volume_available else 0)
            score=sum(components.values())
            zones.append({'low':lo,'high':hi,'center':center,'expected_score':score,
                          'confirmation_score':None,'expected_score_ceiling':ceiling,'components':components,'reasons':reasons,
                          'strength_score_100':max(0,min(100,round(score*100/60))),
                          'strength_score_max':100,'strength_score_is_probability':False,
                          'divergence_evidence':{
                              'status':'HELD_CONFLICT' if conflicts else 'APPLIED' if matches else 'NO_MATCH',
                              'points':components['divergence'], 'matches':matches, 'conflicts':conflicts,
                          },
                          'unverified':['구간 도달 후 반전 캔들','다이버전스','거래량 반전 확인'],
                          'probability':None,'change_pct':(center/price-1)*100,
                          'invalidation':lo if side=='DOWN' else hi,
                          'reversal_target':None,'next_target':None})
        for i,z in enumerate(zones):
            if i+1<len(zones): z['next_target']=zones[i+1]['center']
            opposite=[p for p,kind in all_turns if (kind=='H' and p>z['high']+tol if side=='DOWN' else kind=='L' and p<z['low']-tol)]
            # For deeper swing supports, intermediate historical opposing pivots
            # can be encountered before price returns to the current market.
            target_sources={}
            for p,kind,tf in historical_targets:
                if (kind=='H' and p>z['high']+tol if side=='DOWN' else kind=='L' and p<z['low']-tol):
                    target_sources.setdefault(p,set()).add(tf)
            if mode=='swing': opposite.extend(target_sources)
            targets=sorted(set(opposite),reverse=side=='UP')
            z['near_reversal_target']=targets[0] if targets else None
            z['major_reversal_target']=next((p for p in targets[1:] if abs(p-targets[0])>=atr),None) if targets else None
            # Ordered observed pivot targets; no invented extension when evidence is absent.
            ladder=[]
            for p in targets:
                if ladder and abs(p-ladder[-1]['price'])<(swing_gap if mode=='swing' else atr):
                    continue
                distance=abs(p-z['center'])/(swing_gap if mode=='swing' else atr)
                # Uncalibrated distance-adjusted technical strength, not probability.
                strength=round(100*z['expected_score']/60/(1+distance/4))
                # Keep the baseline score unchanged until independent calibration.
                # Report confluence separately: shared wave/Fibonacci anchors count once.
                target_side='UP' if side=='DOWN' else 'DOWN'
                wave_frames=sorted({tf for q,d,tf in wave_targets if d==target_side and abs(q-p)<=tol})
                fib_frames=sorted({tf for q,d,tf in fibs if d==target_side and abs(q-p)<=tol})
                target_evidence={'wave_frames':wave_frames,'fibonacci_frames':fib_frames,
                                 'shared_projection_confluence':bool(wave_frames or fib_frames),
                                 'score_bonus':0}
                ladder.append({'rank':len(ladder)+1,'price':p,
                               'strength_score':max(0,min(100,strength)),
                               'distance_atr':round(distance,2),
                               'distance_atr_timeframe':'4H' if mode=='swing' and '4H' in valid else base,
                               'probability':None,'target_evidence':target_evidence,'source_frames':sorted(target_sources.get(p,set())),
                               'basis':'OBSERVED_PIVOT_DISTANCE_HEURISTIC'})
                if len(ladder)==3: break
            z['target_ladder']=ladder
            z['reversal_target']=z['near_reversal_target']
            z['reversal_change_pct']=(z['reversal_target']/z['center']-1)*100 if z['reversal_target'] is not None else None
        out['paths'].append({'direction':side,'zones':zones})
    out['divergences']=divergences
    return out


def confirmation_review(zone, side, rows, touched_index):
    """Evaluate only candles observed after a recorded zone touch."""
    if touched_index is None:
        return {'confirmation_score':None,'state':'BEFORE_TOUCH'}
    if not 0<=touched_index<len(rows) or side not in ('DOWN','UP'):
        raise ValueError('invalid touch or direction')
    sign=1 if side=='DOWN' else -1
    lo,hi=zone['low'],zone['high']
    observed=rows[touched_index:]
    if not (observed[0][3]<=hi and observed[0][2]>=lo):
        raise ValueError('touch candle does not intersect zone')
    for b in observed:
        if (b[3]<=zone['invalidation'] if sign>0 else b[2]>=zone['invalidation']):
            return {'confirmation_score':None,'state':'INVALIDATED','invalidated_at':b[0]}
    b=observed[-1]
    # OBV is signed by close direction, not actual aggressor-side flow.
    obv_delta=sum((1 if y[4]>x[4] else -1 if y[4]<x[4] else 0)*y[5]
                  for x,y in zip(observed,observed[1:]))
    obv_volume=sum(y[5] for y in observed[1:])
    obv_context={'normalized_change':obv_delta/obv_volume if obv_volume>0 else None,
                 'bars':len(observed)-1,'direction_aligned':obv_delta*sign>0 if obv_volume>0 else None,
                 'source':'CLOSED_CANDLE_OBV','is_trade_side_flow':False,'used_in_score':False}
    span=b[2]-b[3]
    body=(b[4]-b[1])*sign
    wick=min(b[1],b[4])-b[3] if sign>0 else b[2]-max(b[1],b[4])
    outside=(b[4]>hi if sign>0 else b[4]<lo)
    components={'candle':0,'volume':0,'retest':0,'structure':0,'momentum':0}
    maxima={'candle':15,'volume':0,'retest':0,'structure':0,'momentum':0}
    if span>0 and body>0 and wick>=span*.35 and outside:
        components['candle']=15
    avg=None
    if len(rows)>=21:
        avg=sum(x[5] for x in rows[-21:-1])/20
        if avg>0:
            maxima['volume']=10
            if b[5]>=1.5*avg and body>0 and outside:
                components['volume']=10
    if len(observed)>=3:
        maxima['retest']=15
        if any((x[4]>hi if sign>0 else x[4]<lo) for x in observed[:-1]) and b[3]<=hi and b[2]>=lo and outside:
            components['retest']=15
        maxima['structure']=20
        if outside and (b[4]>max(x[2] for x in observed[-3:-1]) if sign>0 else b[4]<min(x[3] for x in observed[-3:-1])):
            components['structure']=20
    if len(observed)>=4:
        maxima['momentum']=10
        if (b[4]-observed[-2][4])*sign>max(0,(observed[-2][4]-observed[-4][4])*sign/2) and outside:
            components['momentum']=10
    maxima['divergence']=0
    components['divergence']=0
    matches, conflicts = [], []
    if len(rows)>=40:
        current_divergences = reversal_divergences(rows)
        matches=[d for d in current_divergences
                 if d['type']=='REGULAR' and d['side']==side
                 and d['pivot_time']>=observed[0][0]
                 and lo<=d['price']<=hi]
        conflicts = [d for d in current_divergences if d['type'] == 'REGULAR' and d['side'] != side
                     and d['pivot_time'] >= observed[0][0]]
        if matches and not conflicts:
            # Two oscillators on the same price pivot count as one event.
            components['divergence'] = 15
        maxima['divergence'] = 15
    obv_matches=[d for d in obv_divergences(rows) if d['pivot_time']>=observed[0][0]
                 and lo<=d['price']<=hi and d['side']==side]
    # Count distinct indicators only when they refer to the same confirmed pivot.
    joint={}
    for d in matches+obv_matches:
        if d['type']=='REGULAR':
            joint.setdefault(d['pivot_time'],set()).add(d['indicator'])
    joint_evidence=[{'pivot_time':t,'indicators':sorted(names),'used_in_score':False}
                    for t,names in sorted(joint.items()) if len(names)>=2]
    # Candle and volume can describe the same rejection event.
    if components['candle'] and components['volume']:
        components['volume']=0
    if maxima['candle'] and maxima['volume']:
        maxima['volume']=0
    # A touch candle cannot establish the order of touch and target.
    targets={}
    for key in ('near_reversal_target','major_reversal_target'):
        p=zone.get(key)
        targets[key]=next((x[0] for x in observed[1:] if p is not None and (x[2]>=p if sign>0 else x[3]<=p)),None)
    return {'confirmation_score':sum(components.values()),'confirmation_score_ceiling':sum(maxima.values()),
            'confirmation_components':components,'confirmation_maxima':maxima,
            'confirmation_divergence_evidence': {'matches': matches, 'conflicts': conflicts,
                'points': components['divergence'], 'status': ('INSUFFICIENT_HISTORY' if len(rows)<40 else
                    'CONFLICT' if matches and conflicts else 'AWARDED' if matches else 'NO_MATCH')},
            'confirmation_obv_evidence':obv_context,
            'confirmation_obv_divergences':obv_matches,
            'confirmation_joint_divergence_evidence':joint_evidence,
            'confirmation_joint_conflict':bool(conflicts),
            'confirmation_volume_evidence':{'relative_volume_20':b[5]/avg if avg and avg>0 else None,
                'close_location':(b[4]-b[3])/span if span>0 else None,
                'directional_body':body,'closed_outside_zone':outside,
                'points':components['volume'],'source':'CLOSED_CANDLE_OHLCV',
                'is_trade_side_flow':False},
            'confirmation_version':CONFIRMATION_VERSION,
            'state':'TOUCHED','touch_time':observed[0][0],'evaluated_at':b[0],
            'target_times':targets,'unverified':[],
            'flow_policy':{'oi':'OPTIONAL_REFERENCE','cvd':'NOT_REQUIRED','used_in_score':False},
            'score_is_probability':False}



def track_reversals(conn, symbol, mode, path, frame_data, now_ms):
    """Immutable forecasts and append-only candle evaluations in PostgreSQL."""
    import json
    import hashlib
    from psycopg2.extras import Json
    tf=path.get('history_timeframe')
    if not tf or path.get('status')!='AVAILABLE':
        return {'status':'NO_VALID_FRAME'}
    rows,_=closed_bars((frame_data.get(tf) or {}).get('candles'),tf,now_ms)
    if not rows or str((frame_data.get(tf) or {}).get('exchange','')).lower() != 'bitget':
        return {'status':'NO_VALID_FRAME'}
    if path.get('reference_time') != rows[-1][0]:
        return {'status':'REFERENCE_MISMATCH'}
    step = FRAME_MS[tf]
    with conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",('reversal514:'+symbol+':'+mode+':'+tf,))
            cur.execute("""CREATE TABLE IF NOT EXISTS badang_reversal_forecast_514 (
                id TEXT PRIMARY KEY, symbol TEXT NOT NULL, mode TEXT NOT NULL, tf TEXT NOT NULL,
                reference_ms BIGINT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                direction TEXT NOT NULL, forecast JSONB NOT NULL)""")
            cur.execute("""CREATE TABLE IF NOT EXISTS badang_reversal_event_514 (
                forecast_id TEXT REFERENCES badang_reversal_forecast_514(id),
                candle_ms BIGINT NOT NULL, result JSONB NOT NULL,
                PRIMARY KEY(forecast_id,candle_ms))""")
            cur.execute("""SELECT f.id,f.reference_ms,f.direction,f.forecast,e.candle_ms,e.result
                FROM badang_reversal_forecast_514 f LEFT JOIN LATERAL
                (SELECT candle_ms,result FROM badang_reversal_event_514 WHERE forecast_id=f.id ORDER BY candle_ms DESC LIMIT 1) e ON true
                WHERE f.symbol=%s AND f.mode=%s AND f.tf=%s
                AND COALESCE(e.result->>'state','') NOT IN ('INVALIDATED','EXPIRED','DATA_GAP','MAJOR_TARGET')""",(symbol,mode,tf))
            active=cur.fetchall()
            tracked=[]
            for fid,ref,side,z,last,prev in active:
                prev=prev or {}
                touch=prev.get('touch_time')
                cursor=last if last is not None else ref
                pending=[(i,b) for i,b in enumerate(rows) if b[0]>cursor]
                for i,b in pending:
                    if b[0]!=cursor+step:
                        result={'state':'DATA_GAP','touch_time':touch}
                    elif b[0]-ref>48*step:
                        result={'state':'EXPIRED','touch_time':touch}
                    else:
                        if touch is None and b[3]<=z['high'] and b[2]>=z['low']:
                            touch=b[0]
                        ti=next((j for j,x in enumerate(rows[:i+1]) if x[0]==touch),None)
                        if touch is not None and ti is None:
                            result={'state':'DATA_GAP','touch_time':touch}
                        elif (b[3]<=z['invalidation'] if side=='DOWN' else b[2]>=z['invalidation']):
                            result={'state':'INVALIDATED','touch_time':touch}
                        else:
                            result=confirmation_review(z,side,rows[:i+1],ti)
                            result['touch_time']=touch
                            old = (prev.get('confirmation_score')
                                   if prev.get('confirmation_version') == result.get('confirmation_version')
                                   else None)
                            new=result.get('confirmation_score')
                            result['previous_confirmation_score']=old
                            if old is not None and new is not None:
                                result['score_change']=new-old
                                result['state']='STRENGTHENING' if new>old else 'WEAKENING' if new<old else 'TOUCHED'
                            if (result.get('target_times') or {}).get('major_reversal_target') is not None:
                                result['state']='MAJOR_TARGET'
                    cur.execute("INSERT INTO badang_reversal_event_514 VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",(fid,b[0],Json(result)))
                    prev=result
                    cursor=b[0]
                    if result['state'] in ('INVALIDATED','EXPIRED','DATA_GAP','MAJOR_TARGET'):
                        break
                tracked.append({'id':fid,'forecast':z,'direction':side,'latest':prev})
            for p in path.get('paths',[]):
                side=p['direction']
                for z in p['zones']:
                    # Never backdate a forecast to a candle that has already touched it.
                    if (rows[-1][3]<=z['high'] if side=='DOWN' else rows[-1][2]>=z['low']):
                        continue
                    if any(a['direction']==side and a['latest'].get('state') not in ('INVALIDATED','EXPIRED','DATA_GAP','MAJOR_TARGET') and a['forecast']['low']<=z['high'] and a['forecast']['high']>=z['low'] for a in tracked):
                        continue
                    payload=dict(z,algorithm_version='514-track-2',reference_ms=rows[-1][0])
                    fid=hashlib.sha256(json.dumps([symbol,mode,tf,side,payload['reference_ms'],z['low'],z['high']],separators=(',',':')).encode()).hexdigest()
                    cur.execute("INSERT INTO badang_reversal_forecast_514(id,symbol,mode,tf,reference_ms,direction,forecast) VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",(fid,symbol,mode,tf,rows[-1][0],side,Json(payload)))
                    tracked.append({'id':fid,'forecast':payload,'direction':side,'latest':{'state':'BEFORE_TOUCH','confirmation_score':None}})
    return {'status':'SAVED','tracking_mode':'ON_SCAN','tracked':tracked}

def obv_divergences(rows):
    """Confirmed price pivots versus signed candle volume; score neutral."""
    if len(rows)<40:return []
    values=[0.0]
    for x,y in zip(rows,rows[1:]):
        values.append(values[-1]+(1 if y[4]>x[4] else -1 if y[4]<x[4] else 0)*y[5])
    turns=confirmed_turns(rows)
    out=[]
    for kind in ('L','H'):
        pivots=[t for t in turns if t['kind']==kind]
        if len(pivots)<2:continue
        a,b=pivots[-2:]
        sign=1 if kind=='L' else -1
        if len(rows)-1-(b['i']+3)>17 or not 5<=b['i']-a['i']<=65:continue
        if any((x[3 if sign>0 else 2]-b['price'])*sign<0 for x in rows[b['i']+1:]):continue
        dp=(b['price']-a['price'])*sign
        if abs(dp)/a['price']<.0012:continue
        volume=sum(x[5] for x in rows[a['i']+1:b['i']+1])
        if volume<=0:continue
        di=(values[b['i']]-values[a['i']])*sign/volume
        if abs(di)<.1:continue
        typ='REGULAR' if dp<0 and di>0 else 'HIDDEN' if dp>0 and di<0 else None
        if typ:out.append({'indicator':'OBV','type':typ,'side':'DOWN' if sign>0 else 'UP',
                           'price':b['price'],'pivot_time':b['time'],'confirmed_at':b['confirmed_at'],
                           'normalized_change':di,'used_in_score':False})
    return out


def reversal_divergences(rows):
    """Regular and hidden divergence on confirmed price pivots, using causal indicators."""
    if len(rows)<40:
        return []
    closes=[b[4] for b in rows]
    fast, slow = ema(closes, 12), ema(closes, 26)
    macd = [None if i < 25 else a - b for i, (a, b) in enumerate(zip(fast, slow))]
    rsi_values = rsi(closes)
    turns=confirmed_turns(rows)
    out=[]
    for kind in ('L','H'):
        pivots=[t for t in turns if t['kind']==kind]
        if len(pivots)<2:continue
        a,b=pivots[-2:]
        sign=1 if kind=='L' else -1
        if len(rows) - 1 - (b['i'] + 3) > 17 or not 5 <= b['i'] - a['i'] <= 65:continue
        if any((x[3 if sign>0 else 2]-b['price'])*sign<0 for x in rows[b['i']+1:]):continue
        dp=(b['price']-a['price'])*sign
        if abs(dp) / a['price'] < .0012:
            continue
        for name, values, threshold in (
            ('RSI', rsi_values, 3), ('MACD', macd, b['price'] * .0002)
        ):
            u,v=values[a['i']],values[b['i']]
            if u is None or v is None:continue
            di=(v-u)*sign
            if abs(di) < threshold:continue
            if dp<0 and di>0:typ='REGULAR'
            elif dp>0 and di<0:typ='HIDDEN'
            else:continue
            out.append({'indicator':name,'type':typ,'reversal_direction':'UP' if sign>0 else 'DOWN','side':'DOWN' if sign>0 else 'UP','price':b['price'],'pivot_time':b['time'],'confirmed_at':b['confirmed_at']})
    return out
