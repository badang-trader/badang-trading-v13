"""5.56: maturity-gated 12h/24h continuation of immutable 5.51/5.54 evidence.
No scores, orders, or performance calibration. Exact prefixes must agree before
an outcome can enter the evidence set. Missing/mismatching symbols are retained.
"""
import argparse
import concurrent.futures as cf
import hashlib
import json
import math
from pathlib import Path
from statistics import median

import research_swing_follow_554 as prev
from research_swing_prospective_551 import (HOUR, SYMBOLS, digest, read_gz,
    write_gz, evaluate, validate, now)
from badang_ema_context_539 import _parse_page

FOUR_FILE='d2aa07a702e12f5c27d32609cb683cc64b0c498ba7c6721570e4b5ddfd729a2f'
FOUR_CANONICAL='1ad176a7c13d22ea19fd82f6af39949c638e254fec8be1561074f7b7f4e2a6de'
FRAMES={'1H':HOUR,'30m':HOUR//2}

def pin(path,sha):
    if not prev.sha_ok(sha) or hashlib.sha256(path.read_bytes()).hexdigest()!=sha:
        raise ValueError('ARCHIVE_FILE_HASH')
    return read_gz(path)

def read_four(d,path):
    four=pin(path,FOUR_FILE)
    if four['result_sha256']!=FOUR_CANONICAL:raise ValueError('FOUR_CANONICAL_HASH')
    prev.verify(d,four)
    return four

def window(d,h,cut):
    if h not in (12,24):raise ValueError('UNSUPPORTED_STAGE')
    start=d['future_start_open_ms'];end=start+h*HOUR
    if cut<end:raise ValueError('STAGE_NOT_DUE')
    if h==12 and cut>=start+24*HOUR:raise ValueError('MISSED_12H_CHECKPOINT')
    return start,end

def cross(bars,half):
    if len(half)!=2*len(bars):raise ValueError('CROSS_LENGTH')
    results=[]
    for i,b in enumerate(bars):
        a,c=half[2*i:2*i+2]
        if a[0]!=b[0] or c[0]!=b[0]+FRAMES['30m']:raise ValueError('CROSS_TIME')
        ohlc=(a[1],max(a[2],c[2]),min(a[3],c[3]),c[4])
        results.append({'open_ms':b[0],'ohlc_equal':tuple(b[1:5])==ohlc,
            'volume_equal':math.isclose(b[5],a[5]+c[5],rel_tol=1e-9,abs_tol=1e-8)})
    return results

def old_sources(four):
    return {r['symbol']:{'1H':r['outcomes']['4']['bars'] if '4' in r['outcomes'] else None,
                          '30m':four['half_hour_sources'].get(r['symbol'],{}).get('bars')}
            for r in four['original_follow']['rows']}

def parents(d,h,four,twelve):
    prev.verify(d,four)
    if h==12:
        if twelve is not None:raise ValueError('UNEXPECTED_12H_PARENT')
        return {'4':four['result_sha256']}
    if h!=24 or twelve is None:raise ValueError('REQUIRED_12H_PARENT')
    if twelve['stage_hours']!=12:raise ValueError('WRONG_12H_PARENT')
    verify(d,four,twelve)
    return {'4':four['result_sha256'],'12':twelve['result_sha256']}

def fetch_source(symbol,tf,start,end,fetcher,clock):
    if clock()<end:raise ValueError('SOURCE_NOT_DUE')
    raw,sha=fetcher('/api/v2/mix/market/history-candles',dict(symbol=symbol,
        productType='USDT-FUTURES',granularity=tf,limit=200,endTime=end))
    idx=_parse_page(raw,tf,end);seen=clock()
    target_times=[int(float(row[0])) for row in raw if start<=float(row[0])<end]
    if len(target_times)!=len(set(target_times)):raise ValueError('DUPLICATE_TARGET_CANDLE')
    bars=prev.grid([idx[t] for t in range(start,end,FRAMES[tf])],tf,start,end)
    if not prev.sha_ok(sha) or seen<end:raise ValueError('SOURCE_PROVENANCE')
    return {'bars':bars,'bars_sha256':digest(bars),'page_sha256':sha,'observed_ms':seen}

def collect(d,four,h,fetcher,clock=now,twelve=None):
    validate(d);cut=clock();start,end=window(d,h,cut);links=parents(d,h,four,twelve)
    if cut<four['finished_ms'] or (twelve and cut<twelve['finished_ms']):raise ValueError('PARENT_OBSERVATION_TIME')
    sources={s:{} for s in SYMBOLS};errors={s:{} for s in SYMBOLS}
    with cf.ThreadPoolExecutor(max_workers=3) as ex:
        jobs={ex.submit(fetch_source,s,tf,start,end,fetcher,clock):(s,tf) for s in SYMBOLS for tf in FRAMES}
        for job in cf.as_completed(jobs):
            s,tf=jobs[job]
            try:sources[s][tf]=job.result()
            except Exception as exc:errors[s][tf]=str(exc)[:200] or type(exc).__name__
    result={'version':'5.56','stage_hours':h,'freeze_sha256':d['freeze_sha256'],
        'parents':links,'cutoff_ms':cut,'finished_ms':clock(),'sources':sources,'errors':errors,
        'not_trade_return':True,'used_in_score':False,'order_authorized':False}
    result['audit']=verify(d,four,result,twelve,require_audit=False)
    result['result_sha256']=digest(result)
    return result

def prefix_status(earlier,current):
    if earlier is None:return 'MISSING_PARENT'
    return 'MATCH' if digest(earlier)==digest(current[:len(earlier)]) else 'CHANGED'

def verify(d,four,result,twelve=None,require_audit=True):
    validate(d);h=result['stage_hours'];cut=result['cutoff_ms'];start,end=window(d,h,cut)
    links=parents(d,h,four,twelve) if h==24 else parents(d,h,four,None)
    if h==12 and twelve is not None:raise ValueError('UNEXPECTED_12H_PARENT')
    if (result['version'],result['freeze_sha256'],result['parents'])!=('5.56',d['freeze_sha256'],links):raise ValueError('RESULT_ID')
    if not (result['not_trade_return'] is True and result['used_in_score'] is False and result['order_authorized'] is False):raise ValueError('SCOPE_CHANGED')
    if cut<four['finished_ms'] or (twelve and cut<twelve['finished_ms']) or result['finished_ms']<cut:raise ValueError('OBSERVATION_TIME')
    if require_audit and result['result_sha256']!=digest({k:v for k,v in result.items() if k!='result_sha256'}):raise ValueError('RESULT_HASH')
    src=result['sources'];err=result['errors'];prior=old_sources(four)
    if set(src)!=set(SYMBOLS) or set(err)!=set(SYMBOLS):raise ValueError('SYMBOL_COVERAGE')
    checked=[];quality=[];counts={tf:0 for tf in FRAMES}
    prior12_verified={r['symbol'] for r in twelve['audit']['verified_rows']} if twelve else set()
    prior4_verified={r['symbol'] for r in four['audit']['verified_rows']}
    for r in d['records']:
        s=r['symbol'];bars={};prefixes={};details=[];issues=[]
        if set(src[s])&set(err[s]) or set(src[s])|set(err[s])!=set(FRAMES):raise ValueError('FRAME_COVERAGE')
        for tf in FRAMES:
            if tf not in src[s]:issues.append('MISSING_'+tf);continue
            q=src[s][tf];b=prev.grid(q['bars'],tf,start,end)
            if q['bars_sha256']!=digest(b) or not prev.sha_ok(q['page_sha256']) or not cut<=q['observed_ms']<=result['finished_ms']:raise ValueError('SOURCE_PROVENANCE')
            counts[tf]+=len(b);bars[tf]=b
            prefixes['4h_'+tf]=prefix_status(prior[s][tf],b)
            if twelve:prefixes['12h_'+tf]=prefix_status(twelve['sources'][s].get(tf,{}).get('bars'),b)
        if any(v!='MATCH' for v in prefixes.values()):issues.append('PREFIX_MISMATCH_OR_MISSING')
        if s not in prior4_verified or (twelve and s not in prior12_verified):issues.append('UNVERIFIED_PARENT')
        if len(bars)==2:
            details=cross(bars['1H'],bars['30m'])
            if not all(x['ohlc_equal'] for x in details):issues.append('OHLC_MISMATCH')
            if not all(x['volume_equal'] for x in details):issues.append('VOLUME_MISMATCH')
        quality.append({'symbol':s,'status':'VERIFIED' if not issues else 'EXCLUDED',
                        'issues':issues,'prefixes':prefixes,'comparisons':details})
        if issues:continue
        o=evaluate(r,bars['1H'],h,src[s]['1H']['observed_ms'])
        checked.append({'symbol':s,'movement':o['movement'],'directions':prev.directions(d,r),
            'signed_pct':o['signed_pct'],'adverse_pct':o['adverse_pct'],'favorable_pct':o['favorable_pct'],
            'wave_touches':sum(w['touched'] for w in o['wave_boundary_touches']),
            'wave_candidates':len(o['wave_boundary_touches'])})
    paired=[r for r in checked if r['directions']['PULLBACK'] in prev.DIRECTIONAL and r['directions']['EMA'] in prev.DIRECTIONAL and r['movement'] in prev.DIRECTIONAL]
    adverse=[r['adverse_pct'] for r in checked if r['adverse_pct'] is not None]
    report={'stage_hours':h,'planned':len(SYMBOLS),'verified':len(checked),'excluded':len(SYMBOLS)-len(checked),
        'pending_later_horizons':len(SYMBOLS) if h==12 else 0,'bar_counts':counts,'quality':quality,'verified_rows':checked,
        'comparator_metrics':{k:prev.calc_metrics(checked,k) for k in prev.RULES},
        'paired_pullback_n':len(paired),'paired_comparators':{k:prev.calc_metrics(paired,k) for k in prev.RULES},
        'median_adverse_pct':median(adverse) if adverse else None,'adverse_ge_1pct':sum(v>=1 for v in adverse),
        'wave_boundary_touch_count':sum(r['wave_touches'] for r in checked),'wave_candidate_count':sum(r['wave_candidates'] for r in checked),
        'time_clusters':int(bool(checked)), 'note':'Same 5.51 time cluster, nested horizons; not independent samples or trade returns; no calibration.'}
    if require_audit and digest(report)!=digest(result['audit']):raise ValueError('AUDIT_RECALC')
    return report

def main():
    p=argparse.ArgumentParser();p.add_argument('--frozen',type=Path,required=True);p.add_argument('--four',type=Path,required=True)
    p.add_argument('--stage',type=int,choices=(12,24),required=True);p.add_argument('--twelve',type=Path);p.add_argument('--twelve-sha256')
    x=p.add_mutually_exclusive_group(required=True);x.add_argument('--out',type=Path);x.add_argument('--verify',type=Path);a=p.parse_args()
    d=prev.read_frozen(a.frozen);four=read_four(d,a.four)
    twelve=pin(a.twelve,a.twelve_sha256) if a.twelve else None
    if a.stage==24 and twelve is None:raise ValueError('REQUIRED_12H_PARENT')
    if a.stage==12 and twelve is not None:raise ValueError('UNEXPECTED_12H_PARENT')
    if a.verify:result=read_gz(a.verify)
    else:
        # A previously collected observation must never be overwritten, even on retry.
        if a.out.exists():raise FileExistsError(a.out)
        window(d,a.stage,now()) # before importing the live API fetcher
        from research_rebound_quality_537 import fetch
        result=collect(d,four,a.stage,fetch,twelve=twelve);write_gz(a.out,result)
        result=read_gz(a.out)
    if result['stage_hours']!=a.stage:raise ValueError('STAGE_MISMATCH')
    report=verify(d,four,result,twelve)
    print(json.dumps(report,ensure_ascii=False,allow_nan=False),flush=True)
    if report['excluded']:raise SystemExit('INCOMPLETE_OR_MISMATCHED_FOLLOW')
if __name__=='__main__':main()
