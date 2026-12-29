"""Compare two live capture rounds and archive provenance; not a strategy test."""
import argparse,json
from collections import Counter
from pathlib import Path
from badang_oi_archive_536 import (load_archive,verified_capture,augment,append_captures,
    archive_status,PERIOD_MS,MAX_ARCHIVE_BYTES)
from badang_oi_direct_516 import endpoint_change

def compare(first,second):
    records=[];totals={p:Counter() for p in PERIOD_MS}
    for c in second['captures']:
        if c['origin']!='LIVE_CAPTURE':continue
        direct=verified_capture(c);asof=c['available_ms']
        merged,r=augment(direct,first,c['symbol'],asof)
        for p,d in r['periods'].items():
            cur=direct.get(p,{});allp=merged.get(p,{})
            # Direct samples are the independently collected second capture,
            # no interpolation. A longer endpoint comparison is NOT a trade.
            common_end=max(cur,default=None)
            added=sorted(set(allp)-set(cur))
            candidate=next((t for t in added if common_end is not None and t<common_end
                  and endpoint_change(allp,t,common_end)),None)
            example=None
            if candidate is not None:
                assert endpoint_change(cur,candidate,common_end) is None
                ex=endpoint_change(allp,candidate,common_end)
                example={'start_ms':candidate,'end_ms':common_end,'oi_change_pct':ex['oi_change_pct'],
                         'continuous_coverage_verified':False}
            records.append({'symbol':c['symbol'],'period':p,'as_of_ms':asof,**d,'extra_exact_comparison':example})
            totals[p].update({'symbols':1,'added_buckets':d['added_count'],'matching_overlap':d['matching_overlap'],
                     'conflicts':d['conflicting_overlap'],'extended_symbols':int(d['added_count']>0),
                     'extra_exact_comparisons':int(example is not None)})
    t=max(c['available_ms'] for c in first['captures']+second['captures'])
    combined=append_captures(first,second['captures'],t)
    return {'version':'5.36','test':'separate archived and live direct rounds; no historical backdating',
        'before':archive_status(first,t),'after':archive_status(combined,t),
        'second_captures':len(second['captures']),'as_of_ms':t,'periods':{p:dict(v) for p,v in totals.items()},
        'records':records,'no_score_change':True,'not_strategy_backtest':True},combined

def main():
    p=argparse.ArgumentParser();p.add_argument('--first',required=True,type=Path);p.add_argument('--second',required=True,type=Path)
    p.add_argument('--report',required=True,type=Path);p.add_argument('--combined',required=True,type=Path);a=p.parse_args()
    report,combined=compare(load_archive(a.first),load_archive(a.second))
    data=json.dumps(combined,separators=(',',':'),sort_keys=True)
    if len(data.encode())>MAX_ARCHIVE_BYTES:raise ValueError('archive too big')
    a.report.write_text(json.dumps(report,separators=(',',':'),sort_keys=True))
    a.combined.write_text(data)
    print(json.dumps({k:v for k,v in report.items() if k!='records'},indent=2))
if __name__=='__main__':main()
