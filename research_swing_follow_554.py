"""First 5.51 prospective follow-up, with independent 30m OHLC replay.
Read-only research. Does not change the frozen cohort or any live score.
"""
import argparse
import concurrent.futures as cf
import hashlib
import json
import math
from pathlib import Path
from statistics import median

import research_swing_prospective_551 as frozen
from research_swing_pullback_552 import pullback_evidence,pb_group
from research_swing_pullback_robustness_552 import antecedent,opposite
from badang_ema_context_539 import _parse_page

HOUR=frozen.HOUR
HALF=HOUR//2
H=4
FROZEN_HASH='ab36cb15fbd53c688f63467266a3d629651786ba0a88515d451d4c51493ba05f'
FILE_HASH='987cf408d45c4d1011dadaedae271dcdaec0bf81a12d8374c060b1ed160c03d1'
ASOF=1798797600000
RULES=('EMA','4H_EMA','1D_EMA','PULLBACK','OPPOSITE_EMA','PRIOR4_PRICE','OPPOSITE_PRIOR4','ALWAYS_UP','ALWAYS_DOWN')
DIRECTIONAL=('UP','DOWN')
def read_frozen(path):
    if hashlib.sha256(path.read_bytes()).hexdigest()!=FILE_HASH:raise ValueError('PINNED_FILE_HASH')
    d=frozen.read_gz(path)
    if d['freeze_sha256']!=FROZEN_HASH or d['asof_ms']!=ASOF:raise ValueError('PINNED_FREEZE')
    return frozen.validate(d)

def sha_ok(x):
    return isinstance(x,str) and len(x)==64 and all(c in '0123456789abcdef' for c in x)

def grid(raw,tf,start,end):
    step=frozen.FRAME_MS[tf]
    if len(raw)!=(end-start)//step:raise ValueError('EXACT_BAR_COUNT')
    # Reject duplicates even if they have identical prices; canonical order.
    expected=list(range(start,end,step))
    rows=[]
    for t,b in zip(expected,raw):
        idx=_parse_page([b],tf,end-1)
        if list(idx)!=[t]:raise ValueError('EXACT_BAR_TIME')
        rows.append(idx[t])
    return rows

def half_hour(r,fetcher,clock):
    start=r['future_start_open_ms'];end=r['due_ms'][str(H)]
    if clock()<end:raise ValueError('NOT_DUE')
    page,sha=fetcher('/api/v2/mix/market/history-candles',
        dict(symbol=r['symbol'],productType='USDT-FUTURES',granularity='30m',limit=200,endTime=end))
    idx=_parse_page(page,'30m',end);seen=clock()
    rows=grid([idx[t] for t in range(start,end,HALF)],'30m',start,end)
    if not sha_ok(sha) or seen<end:raise ValueError('HALF_SOURCE_PROVENANCE')
    return {'bars':rows,'bars_sha256':frozen.digest(rows),'observed_ms':seen,'page_sha256':sha}

def cross(whole,part):
    if len(whole)!=4 or len(part)!=8:raise ValueError('CROSS_LENGTH')
    details=[]
    for i,b in enumerate(whole):
        a,c=part[2*i:2*i+2]
        if a[0]!=b[0] or c[0]!=b[0]+HALF:raise ValueError('CROSS_TIME')
        agg=(a[1],max(a[2],c[2]),min(a[3],c[3]),c[4])
        vol=a[5]+c[5]
        details.append({'open_ms':b[0],'ohlc_equal':tuple(b[1:5])==agg,
                        'base_volume_equal':math.isclose(b[5],vol,rel_tol=1e-9,abs_tol=1e-8),
                        'base_volume_delta':b[5]-vol})
    return details

def directions(d,r):
    # Rules in 5.52 and its sensitivity study existed before outcome start;
    # computed here from frozen data, not a newly preregistered cohort.
    a=r['asof_ms'];s=d['sources'][r['symbol']]['1H']
    idx=frozen.check_source(s,'1H',a);bars=frozen.prefix(idx,'1H',a)
    pbs=pullback_evidence(idx,'1H',a,bars);pb,_=pb_group(pbs,r['base_direction'])
    q=antecedent(idx,a);e=r['base_direction']
    return dict(zip(RULES,(e,r['frames']['4H']['ema_direction'],r['frames']['1D']['ema_direction'],
                          pb,opposite(e),q,opposite(q),'UP','DOWN')))

def collect(d,fetcher,clock=frozen.now):
    frozen.validate(d);cut=clock();due=d['records'][0]['due_ms']
    # This artifact is only the first checkpoint; no later requests.
    if not due['4']<=cut<due['12']:raise ValueError('OUTSIDE_FIRST_CHECKPOINT')
    # Anchor the due set once, even if validation or requests straddle
    # the next maturity. All observed timestamps still use the real clock.
    first=True
    def anchored_clock():
        nonlocal first
        if first:
            first=False
            return cut
        return clock()
    f=frozen.follow(d,fetcher,anchored_clock)
    if f['cutoff_ms']!=cut:raise ValueError('FOLLOW_CUTOFF_MOVED')
    half={};errors={}
    with cf.ThreadPoolExecutor(max_workers=3) as ex:
        fs={ex.submit(half_hour,r,fetcher,clock):r['symbol'] for r in d['records']}
        for x in cf.as_completed(fs):
            s=fs[x]
            try:half[s]=x.result()
            except Exception as exc:errors[s]=str(exc)[:200]
    result={'version':'5.54','stage_hours':H,'freeze_sha256':d['freeze_sha256'],
            'original_follow':f,'half_hour_sources':half,'half_hour_errors':errors,
            'finished_ms':clock(),'not_trade_return':True,'used_in_score':False,
            'order_authorized':False}
    # Verify and aggregate from raw data before saving.
    result['audit']=verify(d,result,require_audit=False)
    result['result_sha256']=frozen.digest(result)
    return result

def calc_metrics(rows,k):
    eligible=[r for r in rows if r['directions'][k] in DIRECTIONAL and r['movement'] in DIRECTIONAL]
    return {'n':len(eligible),'correct':sum(r['directions'][k]==r['movement'] for r in eligible),
            'accuracy':sum(r['directions'][k]==r['movement'] for r in eligible)/len(eligible) if eligible else None}

def verify(d,result,require_audit=True):
    frozen.validate(d)
    if (result['version'],result['stage_hours'],result['freeze_sha256'])!=('5.54',H,d['freeze_sha256']):raise ValueError('RESULT_ID')
    if result['not_trade_return'] is not True or result['used_in_score'] is not False or result['order_authorized'] is not False:raise ValueError('SCOPE_CHANGED')
    if require_audit and result['result_sha256']!=frozen.digest({k:v for k,v in result.items() if k!='result_sha256'}):raise ValueError('RESULT_HASH')
    f=result['original_follow'];half=result['half_hour_sources'];err=result['half_hour_errors'];cut=f['cutoff_ms'];finished=result['finished_ms']
    records={r['symbol']:r for r in d['records']};rows=f['rows'];due=next(iter(records.values()))['due_ms']
    if f['protocol_sha256']!=d['protocol_sha256'] or f['freeze_sha256']!=d['freeze_sha256'] or f['not_trade_return'] is not True:raise ValueError('FOLLOW_ID')
    if not due['4']<=cut<due['12'] or not cut<=finished:raise ValueError('FOLLOW_TIME')
    if len(rows)!=len(records) or {r['symbol'] for r in rows}!=set(records):raise ValueError('FOLLOW_COVERAGE')
    if set(half)&set(err) or set(half)|set(err)!=set(records):raise ValueError('HALF_COVERAGE')
    checked=[];quality=[];done=bad=pending=0
    for row in rows:
        s=row['symbol'];r=records[s];start=r['future_start_open_ms'];end=r['due_ms']['4']
        if (row['asof_ms'],row['base_direction'],row['groups'])!=(r['asof_ms'],r['base_direction'],r['groups']):raise ValueError('FROZEN_ROW_CHANGED')
        if row['pending_hours']!=[12,24] or set(row['outcomes'])&set(row['errors']) or set(row['outcomes'])|set(row['errors'])!={'4'}:raise ValueError('HORIZON_COVERAGE')
        o=row['outcomes'].get('4');rawhalf=half.get(s)
        pending+=2
        if o is None:bad+=1
        else:
            done+=1;bars=grid(o['bars'],'1H',start,end)
            if not cut<=o['observed_ms']<=finished or not sha_ok(o['page_sha256']):raise ValueError('HOURLY_PROVENANCE')
            e=frozen.evaluate(r,bars,H,o['observed_ms'])
            if frozen.digest(e)!=frozen.digest({k:v for k,v in o.items() if k!='page_sha256'}):raise ValueError('OUTCOME_RECALC')
        if rawhalf is not None:
            b=grid(rawhalf['bars'],'30m',start,end)
            if (rawhalf['bars_sha256']!=frozen.digest(b) or not sha_ok(rawhalf['page_sha256'])
                or not cut<=rawhalf['observed_ms']<=finished):raise ValueError('HALF_PROVENANCE')
        if o is None or rawhalf is None:
            quality.append({'symbol':s,'status':'MISSING_HOURLY' if o is None else 'MISSING_30M'})
            continue
        detail=cross(bars,b)
        good=all(x['ohlc_equal'] for x in detail)
        quality.append({'symbol':s,'status':'OHLC_MATCH' if good else 'OHLC_MISMATCH','comparisons':detail})
        # Report unverified prices separately; do not count them as directional evidence.
        if not good:continue
        ds=directions(d,r)
        checked.append({'symbol':s,'movement':o['movement'],'directions':ds,
                        'signed_pct':o['signed_pct'],'adverse_pct':o['adverse_pct'],
                        'favorable_pct':o['favorable_pct'],
                        'wave_touches':sum(w['touched'] for w in o['wave_boundary_touches']),
                        'wave_candidates':len(o['wave_boundary_touches'])})
    if (done,bad,pending)!=(f['completed'],f['failed'],f['pending']) or frozen.digest(frozen.summarize(rows))!=frozen.digest(f['summary']):raise ValueError('FOLLOW_SUMMARY_RECALC')
    paired=[r for r in checked if r['directions']['EMA'] in DIRECTIONAL and r['directions']['PULLBACK'] in DIRECTIONAL and r['movement'] in DIRECTIONAL]
    adv=[r['adverse_pct'] for r in checked if r['adverse_pct'] is not None]
    report={'planned':len(records),'hourly_completed':done,'hourly_failed':bad,'pending_later_horizons':pending,
            'ohlc_cross_verified':len(checked),'hourly_bar_count':sum(len(r['outcomes']['4']['bars']) for r in rows if '4' in r['outcomes']),
            'half_hour_bar_count':sum(len(x['bars']) for x in half.values()),
            'ohlc_comparison_count':sum(len(x.get('comparisons',[])) for x in quality),
            'volume_comparison_mismatch':sum(not c['base_volume_equal'] for q in quality for c in q.get('comparisons',[])),
            'quality':quality,'verified_rows':checked,
            'all_verified_comparators':{k:calc_metrics(checked,k) for k in RULES},
            'paired_pullback_n':len(paired),'paired_comparators':{k:calc_metrics(paired,k) for k in RULES},
            'movements':{k:sum(r['movement']==k for r in checked) for k in ('UP','DOWN','FLAT')},
            'median_adverse_pct':median(adv) if adv else None,'adverse_ge_1pct':sum(v>=1 for v in adv),
            'wave_boundary_touch_count':sum(r['wave_touches'] for r in checked),
            'wave_candidate_count':sum(r['wave_candidates'] for r in checked),
            'time_clusters':int(bool(checked)),
            'note':'one frozen observation cluster; pullback/comparators reconstructed from immutable predictors and prior code, not independent new prospective preregistration; not trade returns'}
    if require_audit and frozen.digest(report)!=frozen.digest(result['audit']):raise ValueError('AUDIT_RECALC')
    return report

def main():
    p=argparse.ArgumentParser();p.add_argument('--frozen',type=Path,required=True);p.add_argument('--out',type=Path);p.add_argument('--verify',type=Path);a=p.parse_args()
    d=read_frozen(a.frozen)
    if a.verify:
        result=frozen.read_gz(a.verify);report=verify(d,result)
    else:
        if not a.out:raise ValueError('OUT_REQUIRED')
        from research_rebound_quality_537 import fetch
        result=collect(d,fetch);frozen.write_gz(a.out,result);report=verify(d,frozen.read_gz(a.out))
    print(json.dumps(report,ensure_ascii=False,allow_nan=False),flush=True)
    if report['hourly_completed']!=len(frozen.SYMBOLS) or report['ohlc_cross_verified']!=len(frozen.SYMBOLS):
        raise SystemExit('INCOMPLETE_OR_MISMATCHED_FOLLOW')
if __name__=='__main__':main()
