"""Point-in-time contact study, not a strategy backtest or an OI study.
Predeclared 3/6/12-bar outcomes and per-market 12-bar nonoverlap.
"""
import argparse,json,hashlib
from pathlib import Path
from badang_level_reaction_519 import LOOKBACK,frozen_levels,classify
from badang_price_reaction_529 import position
from research_breakout_replay_520 import validate_archive

HORIZONS=(3,6,12)
def group(state):
    if state=='INSIDE_CLOSE':return 'INSIDE'
    if state.endswith('_REACTION_CLOSE'):return 'REACTION'
    if state.endswith('_BREAK_CLOSE'):return 'BREAK'
    return None

def replay_contacts(record,start,end):
    bars,step=validate_archive(record)
    if not record['start_ms']<=start<end<=record['end_ms'] or start%step or end%step:
        raise ValueError('PARTITION_BOUNDS')
    out={'symbol':record['symbol'],'timeframe':record['timeframe'],'start_ms':start,'end_ms':end,
         'candidate_contacts':0,'dual_skipped':0,'overlap_skipped':0,'events':[]}
    block=-1
    for i in range(LOOKBACK,len(bars)):
        b=bars[i];t=b[0]
        if t<start:continue
        if t>=end:break
        levels=frozen_levels(bars[:i],step)
        candidates=[(s,classify(l,b)) for s,l in levels.items()]
        candidates=[(s,state) for s,state in candidates if group(state)]
        if not candidates:continue
        out['candidate_contacts']+=len(candidates)
        if len(candidates)>1:out['dual_skipped']+=len(candidates);continue
        if i<=block:out['overlap_skipped']+=len(candidates);continue
        side,state=candidates[0];level=levels[side];lo,hi=level['lower'],level['upper']
        assert level['known_at_ms']<=level['frozen_at_ms']==t
        block=i+max(HORIZONS)
        favorable='ABOVE' if side=='SUPPORT' else 'BELOW'
        results={}
        for n in HORIZONS:
            due=t+(n+1)*step
            if due>end or i+n>=len(bars):
                results[str(n)]={'status':'PENDING','due_close_ms':due}
                continue
            close=bars[i+n][4];assert bars[i+n][0]+step==due
            pos=position(close,lo,hi)
            results[str(n)]={'status':'AVAILABLE','due_close_ms':due,'close':close,
                'relative_to_reaction':'REACTION_SIDE' if pos==favorable else 'INSIDE' if pos=='INSIDE' else 'BREAK_SIDE'}
        out['events'].append({'open_ms':t,'close_ms':t+step,'side':side,'state':state,'group':group(state),
             'lower':lo,'upper':hi,'known_at_ms':level['known_at_ms'],'close':b[4],'results':results})
    assert out['candidate_contacts']==out['dual_skipped']+out['overlap_skipped']+len(out['events'])
    return out

def summarize(rows):
    out={}
    for g in ('REACTION','BREAK','INSIDE'):
        events=[e for e in rows if e['group']==g]
        out[g]={'selected':len(events),'horizons':{}}
        for n in HORIZONS:
            results=[e['results'][str(n)] for e in events]
            complete=[r for r in results if r['status']=='AVAILABLE']
            out[g]['horizons'][str(n)]={'complete':len(complete),'pending':len(results)-len(complete),
               **{k.lower():sum(r['relative_to_reaction']==k for r in complete) for k in ('REACTION_SIDE','INSIDE','BREAK_SIDE')}}
    return out

def main():
    p=argparse.ArgumentParser();p.add_argument('archive');p.add_argument('--out',required=True);args=p.parse_args()
    root=Path(args.archive);meta=json.loads((root/'meta.json').read_text());parts=[];hashes={}
    for partition,start,end in meta['parts']:
        for sym,tf in meta['pairs']:
            label='OLDER' if partition.startswith('OLDER') else 'RECENT'
            path=root/f'{label}_{sym}_{tf}.json';raw=path.read_bytes();hashes[path.name]=hashlib.sha256(raw).hexdigest()
            record=json.loads(raw)
            # Cut each partition's outcome clock at the last completed bar.
            _,step=validate_archive(record);end1=end//step*step
            if end1>meta['cutoff']:raise ValueError('future data')
            part=replay_contacts(record,start,end1);part['partition']=partition;parts.append(part)
    summary={}
    for label,_,_ in meta['parts']:
        summary[label]={}
        for tf in ('15m','1H','ALL'):
            rows=[e for p in parts if p['partition']==label and (tf=='ALL' or p['timeframe']==tf) for e in p['events']]
            summary[label][tf]=summarize(rows)
    # Save audit rows including frozen bounds + horizon close, not raw exchange candles.
    out={'meta':meta,'summary':summary,'parts':parts,'source_sha256':hashes,'score_changed':False,
         'not_a_strategy_backtest':True,'oi_validated':False,'nonoverlap_per_market_partition':True,
         'cross_market_dependence_possible':True,'recent_period_overlaps_528':True}
    Path(args.out).write_text(json.dumps(out,ensure_ascii=False,separators=(',',':')))
    print(json.dumps({label:v['ALL'] for label,v in summary.items()},indent=2))
if __name__=='__main__':main()
