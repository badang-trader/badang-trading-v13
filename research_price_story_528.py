"""Point-in-time breakout persistence on a new, fixed analysis interval.

No signal or score modification. Uses 5.20 six-bar non-overlap selection.
The first later completed candle is an observation, not a buy/sell signal.
Strictly separate incomplete outcomes instead of treating them as failures.
"""
import argparse,json,hashlib
from pathlib import Path
from research_breakout_replay_520 import replay,validate_archive,summarize

def condition(rows,first,last):
    """Condition on an earlier observation, evaluate a strictly later close."""
    if first>=last:raise ValueError('Later outcome must follow observation')
    groups={k:{'observed':0,'complete':0,'pending':0,'outside':0,'inside':0,'opposite':0}
            for k in ('HELD','RETURNED','EARLY_PENDING')}
    for e in rows:
        a=e['outcome']['horizons'][str(first)];b=e['outcome']['horizons'][str(last)]
        state='EARLY_PENDING' if a['status']!='AVAILABLE' else 'HELD' if a.get('all_closes_beyond_breakout') is True else 'RETURNED'
        g=groups[state];g['observed']+=1
        if b['status']!='AVAILABLE':g['pending']+=1;continue
        if state=='EARLY_PENDING':raise ValueError('Later outcome without earlier bar')
        g['complete']+=1
        g[{'BEYOND_BREAKOUT_BOUNDARY':'outside','INSIDE':'inside','OPPOSITE_SIDE':'opposite'}[b['close_position']]]+=1
    return groups

def main():
    p=argparse.ArgumentParser();p.add_argument('archive');p.add_argument('--out',required=True);args=p.parse_args()
    root=Path(args.archive);meta=json.loads((root/'meta.json').read_text());parts=[];hashes={}
    for sym,frame in meta['pairs']:
        path=root/f'{sym}_{frame}.json';raw=path.read_bytes();hashes[path.name]=hashlib.sha256(raw).hexdigest()
        record=json.loads(raw);v=validate_archive(record)
        if record['end_ms']>meta['cutoff']:raise ValueError('future data')
        parts.append(replay(record,record['start_ms'],record['end_ms'],validated=v))
    summary={}
    for frame in ('15m','1H','ALL'):
        rs=[p for p in parts if frame=='ALL' or p['timeframe']==frame];rows=[e for p in rs for e in p['events']]
        summary[frame]={'candidate_breakouts':sum(p['candidate_breakouts'] for p in rs),'selected':len(rows),
                        'horizons':summarize(rows),'first_to_third':condition(rows,1,3),'third_to_sixth':condition(rows,3,6)}
    out={'meta':meta,'summary':summary,'parts':parts,'source_sha256':hashes,'score_changed':False,'oi_validated':False,
         'not_a_strategy_backtest':True,'nonoverlap_within_market_frame':True,'cross_market_dependence_possible':True}
    Path(args.out).write_text(json.dumps(out,ensure_ascii=False,indent=2))
    print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
