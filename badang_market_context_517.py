"""Time-aligned, read-only price/volume/OI context; never a trading signal."""
import math
from badang_decision_427 import FRAME_MS, closed_bars

BASELINE_BARS = 20

def _finite(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)

def candle_index(frame_data, as_of_ms):
    """Reuse the scanner's strict confirmed-candle validator, never its final marker."""
    out = {}
    for tf,record in frame_data.items():
        if tf not in FRAME_MS or not isinstance(record,dict) or str(record.get('exchange','')).lower()!='bitget':
            continue
        bars,reason = closed_bars(record.get('candles'),tf,as_of_ms)
        if bars is not None:
            step=FRAME_MS[tf]
            out[tf]={b[0]+step:(b[4],b[5]) for b in bars}
    return out

def direction(value):
    if not _finite(value): return 'UNKNOWN'
    return 'UP' if value>0 else 'DOWN' if value<0 else 'FLAT'

def interval_context(index, start, end, as_of_ms, *, preferred_tf=None, oi_evidence=None):
    """Compare CLOSE to CLOSE; use (start,end] volume and strictly prior baseline.
    No interpolation, no different time endpoints, no lookahead, and no score.
    """
    result={'status':'PRICE_INTERVAL_UNAVAILABLE','start_ms':start,'end_ms':end,
            'price_change_pct':None,'volume_ratio':None,'oi_change_pct':None,
            'price_direction':'UNKNOWN','oi_direction':'UNKNOWN',
            'volume_context':'UNKNOWN','used_in_score':False,
            'source_exchange':'bitget','baseline_bars':BASELINE_BARS}
    if not all(isinstance(t,int) and not isinstance(t,bool) for t in (start,end,as_of_ms)) or not 0<start<end<=as_of_ms:
        result['status']='INVALID_OR_FUTURE_INTERVAL'
        return result
    # Coarsest exact series within interval; a named wave must use its own candles.
    frames=[preferred_tf] if preferred_tf else sorted(index,key=lambda tf:FRAME_MS[tf],reverse=True)
    for tf in frames:
        if tf not in index: continue
        points = index[tf]; step=FRAME_MS[tf]
        if (end-start)%step or start not in points or end not in points: continue
        count=(end-start)//step
        if not 0<count<=5000: continue
        stamps=range(start+step,end+1,step)
        if any(t not in points for t in stamps): continue
        first,last=points[start][0],points[end][0]
        if not (_finite(first) and first>0 and _finite(last) and last>0): continue
        change=(last/first-1)*100
        if not math.isfinite(change): continue
        vols=[points[t][1] for t in stamps]
        if not all(_finite(v) and v>=0 for v in vols): continue
        mean=sum(vols)/count
        if not math.isfinite(mean): continue
        result.update(status='PRICE_VOLUME_AVAILABLE',price_frame=tf,
                      start_close=first,end_close=last,bar_count=count,
                      price_change_pct=round(change,5),price_direction=direction(round(change,5)),
                      interval_volume_mean=mean)
        baseline_stamps=range(start-(BASELINE_BARS-1)*step,start+1,step)
        if all(t in points for t in baseline_stamps):
            base=[points[t][1] for t in baseline_stamps]
            if all(_finite(v) and v>=0 for v in base):
                baseline=sum(base)/BASELINE_BARS
                if math.isfinite(baseline) and baseline>0:
                    ratio=mean/baseline
                    if math.isfinite(ratio):
                        result.update(volume_ratio=round(ratio,5),baseline_volume_mean=baseline,
                                      volume_context='ABOVE' if ratio>1 else 'BELOW' if ratio<1 else 'EQUAL')
        break
    # OI evidence is allowed only for identical, verified completed bucket ends.
    if (isinstance(oi_evidence,dict) and oi_evidence.get('start_ms')==start
            and oi_evidence.get('end_ms')==end
            and oi_evidence.get('timestamp_kind')=='COMPLETED_BUCKET_END'
            and oi_evidence.get('value_kind')=='LAST_OBSERVATION_WITHIN_BUCKET'
            and _finite(oi_evidence.get('oi_change_pct'))):
        oi=oi_evidence['oi_change_pct']
        result.update(oi_change_pct=oi,oi_direction=direction(oi),
                      oi_value_kind='LAST_OBSERVATION_WITHIN_BUCKET')
        if result['status']=='PRICE_VOLUME_AVAILABLE':
            result['status']='ALIGNED_CONTEXT_AVAILABLE'
    return result

def recent_context(index, snapshot, as_of_ms):
    """Existing OI periods only; never align to the current quote or a nearby timestamp."""
    result={}
    for label in ('5m','15m','1h','4h','24h'):
        h=(snapshot.get('oi_history') or {}).get(label)
        if not isinstance(h,dict):
            result[label]={'status':'OI_INTERVAL_UNAVAILABLE','used_in_score':False,
                           'reason':(snapshot.get('errors') or {}).get('oi_history_'+label,'NO_VERIFIED_HISTORY')}
            continue
        result[label]=interval_context(index,h.get('start_ms'),h.get('end_ms'),as_of_ms,oi_evidence=h)
    return result
