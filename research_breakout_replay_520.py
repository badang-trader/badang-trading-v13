"""Chronological, read-only replay of 5.19 frozen levels and 5.20 outcomes.
Input: documented Bitget historical candles, strictly contiguous and complete.
The two archive partitions are chosen before examining outcomes; not a live
forward test. A fixed volume split is descriptive, not trained or scored.
"""
import argparse
import json
from badang_decision_427 import FRAME_MS, closed_bars
from badang_breakout_followup_520 import HORIZONS, BREAKOUT_DIRECTIONS, breakout_horizons
from badang_level_reaction_519 import LOOKBACK, frozen_levels, classify
from badang_market_context_517 import interval_context
from badang_oi_direct_516 import endpoint_change

def validate_archive(record):
    if record.get('source_exchange')!='bitget':
        raise ValueError('BITGET_ONLY')
    tf=record.get('timeframe')
    if tf not in ('1H','15m'):
        raise ValueError('UNSUPPORTED_FRAME')
    step=FRAME_MS[tf]
    start,end=record['start_ms'],record['end_ms']
    raw=record['raw_candles']
    if not isinstance(start,int) or not isinstance(end,int) or not 0<start<end or (end-start)%step:
        raise ValueError('INVALID_ARCHIVE_BOUNDS')
    if not isinstance(raw,list) or len(raw)!=(end-start)//step+LOOKBACK:
        raise ValueError('ARCHIVE_LENGTH_OR_WARMUP')
    # Closed archive has no live trailing candle. Explicitly add a disposable
    # validator marker, which is never passed to evidence calculations.
    try:
        if int(raw[0][0])!=start-LOOKBACK*step or int(raw[-1][0])+step!=end:
            raise ValueError('ARCHIVE_BOUNDARY_MISMATCH')
        close=raw[-1][4]
        marker=[end,close,close,close,close,0]
    except (TypeError,IndexError,KeyError) as exc:
        raise ValueError('ARCHIVE_FORMAT') from exc
    bars,reason=closed_bars(raw+[marker],tf,end)
    if bars is None:
        raise ValueError(reason)
    return bars,step

def replay(record, start, end, oi_points=None, *, validated=None):
    """Greedy event selection; skip overlapping six-bar windows per instrument.
    End is an exclusive event-open boundary and an inclusive outcome close
    cutoff. Events at the tail remain pending, never counted as failures.
    OI data, if present, must be normalized verified exact bucket endpoints.
    """
    bars,step=validated if validated is not None else validate_archive(record)
    if not record['start_ms']<=start<end<=record['end_ms'] or start%step or end%step:
        raise ValueError('PARTITION_BOUNDS')
    tf=record['timeframe']
    period='1h' if tf=='1H' else '15m'
    index={tf:{b[0]+step:(b[4],b[5]) for b in bars if b[0]+step<=end}}
    stats={'candidate_breakouts':0,'ambiguous_skipped':0,'overlap_skipped':0,
           'selected':0,'events':[],'symbol':record['symbol'],'timeframe':tf,
           'start_ms':start,'end_ms':end,'used_in_score':False}
    blocked_until=-1
    for i in range(LOOKBACK,len(bars)):
        event=bars[i];t=event[0]
        if t<start: continue
        if t>=end: break
        levels=frozen_levels(bars[:i],step)
        states={s:classify(l,event) for s,l in levels.items()}
        candidates=[(s,state) for s,state in states.items() if state in BREAKOUT_DIRECTIONS]
        if not candidates: continue
        stats['candidate_breakouts']+=len(candidates)
        contacts=sum(v not in ('NO_CONTACT','GAP_ACROSS_WITHOUT_TOUCH') for v in states.values())
        if contacts>1 or len(candidates)>1:
            stats['ambiguous_skipped']+=len(candidates);continue
        if i<=blocked_until:
            stats['overlap_skipped']+=len(candidates);continue
        side,state=candidates[0]
        blocked_until=i+max(HORIZONS)
        level=levels[side]
        assert level['known_at_ms']<=level['frozen_at_ms']==t
        # Subsequent candles are outcome-only and capped at partition cutoff.
        subsequent=[b for b in bars[i+1:i+1+max(HORIZONS)] if b[0]+step<=end]
        oi=endpoint_change(oi_points or {},t,t+step)
        context=interval_context(index,t,t+step,t+step,preferred_tf=tf,oi_evidence=oi)
        volume=context.get('volume_ratio')
        cohort={'ABOVE':'AT_LEAST_PRIOR_MEAN','EQUAL':'AT_LEAST_PRIOR_MEAN',
                'BELOW':'BELOW_PRIOR_MEAN'}.get(context.get('volume_context'),'UNKNOWN')
        stats['events'].append({'event_open_ms':t,'event_close_ms':t+step,
            'state':state,'level':level,'event_close':event[4],
            'volume_ratio':volume,'volume_cohort':cohort,'oi_change_pct':context.get('oi_change_pct'),
            'oi_source_period':period,'outcome':breakout_horizons(level,event,subsequent,step,state)})
    stats['selected']=len(stats['events'])
    assert stats['candidate_breakouts']==stats['ambiguous_skipped']+stats['overlap_skipped']+stats['selected']
    return stats

def summarize(events):
    summary={}
    for n in HORIZONS:
        rows=[e['outcome']['horizons'][str(n)] for e in events]
        complete=[r for r in rows if r['status']=='AVAILABLE']
        outside=sum(r['close_position']=='BEYOND_BREAKOUT_BOUNDARY' for r in complete)
        inside=sum(r['close_position']=='INSIDE' for r in complete)
        opposite=sum(r['close_position']=='OPPOSITE_SIDE' for r in complete)
        summary[str(n)]={'complete':len(complete),'pending':len(rows)-len(complete),
            'outside':outside,'inside':inside,'opposite':opposite,
            'any_opposite_close':sum(r['first_opposite_close_bar'] is not None for r in complete),
            'all_closes_outside':sum(r['all_closes_beyond_breakout'] for r in complete)}
    return summary

def main():
    p=argparse.ArgumentParser()
    p.add_argument('files',nargs='+')
    p.add_argument('--split-ms',required=True,type=int)
    args=p.parse_args()
    results=[]
    for path in args.files:
        with open(path,encoding='utf-8') as f: record=json.load(f)
        validated=validate_archive(record)
        for label,start,end in [('EARLIER',record['start_ms'],args.split_ms),
                                ('LATER',args.split_ms,record['end_ms'])]:
            result=replay(record,start,end,validated=validated);result['partition']=label
            results.append(result)
    summaries={}
    for label in ('EARLIER','LATER'):
        events=[e for r in results if r['partition']==label for e in r['events']]
        summaries[label]={group:summarize([e for e in events if group=='ALL' or e['volume_cohort']==group])
                          for group in ('ALL','AT_LEAST_PRIOR_MEAN','BELOW_PRIOR_MEAN','UNKNOWN')}
    print(json.dumps({'partitions':results,'summary':summaries,'score_effect':None},ensure_ascii=False,indent=2))
if __name__=='__main__': main()
