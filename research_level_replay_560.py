"""Fixed retrospective audit of exact displayed 5.38 support AND resistance bands.
No tuning, order simulations, live weights, outcome-derived band generation or
claim of prospective independence. Price zones are frozen before future input.
"""
import argparse, concurrent.futures as cf, datetime as dt, gzip, hashlib, importlib.util
import json, math, time, urllib.parse, urllib.request
from collections import Counter, defaultdict
from pathlib import Path
from badang_decision_427 import FRAME_MS,structure_review
from badang_level_integrity_560 import latest_close,exact_frame
from badang_level_rank_538 import level_rank
from badang_reversal_path import reversal_path
from badang_level_strength_533 import FRAMES
from badang_ema_context_539 import _parse_page
SYMBOLS=('BTCUSDT','ETHUSDT','SOLUSDT','STRKUSDT','XRPUSDT','SUIUSDT','DOGEUSDT','AVAXUSDT','ADAUSDT','LINKUSDT')
ALL_FRAMES=('5m','15m','30m','1H','4H','1D')
def ms(d):return int(dt.datetime.fromisoformat(d+'T00:00:00+00:00').timestamp()*1000)
PERIODS={'A':(ms('2026-12-20'),ms('2026-12-23')),'B':(ms('2026-12-30'),ms('2027-01-01'))}
# stride, max touch search, follow bars (plus one full base-candle observation buffer).
PLAN={'scalp':(24,12,6),'swing':(12,7,4)}
HISTORY=260
BASELINE_SHA='5cf48098b50fbb1889c7bd339eed83c39af31870'
PROTOCOL={'version':'5.60','study':'fixed historical diagnostic; not prospective or independent of all prior project research',
 'source':'Bitget USDT perpetual historical OHLCV','periods':PERIODS,'symbols':SYMBOLS,'frames':FRAMES,
 'plan':PLAN,'history_bars':HISTORY,'analysis_delay_bars':1,'baseline_rank_blob':BASELINE_SHA,
 'same_zone_comparison':'old and corrected rank on identical new price ladder with exact closed input',
 'outcome':'first future contact; one full base bar buffer, earlier contact/gap excluded separately; gap across not rebound; evaluate contact close plus fixed follow bars; break takes precedence; rebound >=0.5 frozen ATR favorable close from near edge and final expected side; weaker hold/inside/untouched separate',
 'strata':'mode,side,group,grade; fixed distance <1,1-3,>=3 ATR; width and overlap retained; time clusters, no pooling correlated bands as independent trials',
 'no_trade_return':True,'no_probability':True,'no_live_score_change':True,'no_order':True,'threshold_fit':False}
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def blob_sha(raw):return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
def load_baseline(path):
    raw=Path(path).read_bytes()
    if blob_sha(raw)!=BASELINE_SHA:raise ValueError('BASELINE_BLOB_MISMATCH')
    spec=importlib.util.spec_from_file_location('level_rank_538_before_560',path)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod.level_rank
def write_gz(path,data):
    path.write_bytes(gzip.compress(json.dumps(data,separators=(',',':'),sort_keys=True,allow_nan=False).encode(),mtime=0))
def read_gz(path):return json.loads(gzip.decompress(path.read_bytes()))
def fetch(symbol,tf,end):
    query=urllib.parse.urlencode(dict(symbol=symbol,productType='USDT-FUTURES',granularity=tf,limit=200,endTime=end))
    for attempt in range(3):
        try:
            with urllib.request.urlopen('https://api.bitget.com/api/v2/mix/market/history-candles?'+query,timeout=20) as r:
                body=r.read()
            d=json.loads(body)
            if d.get('code')!='00000':raise ValueError('BITGET_RESPONSE:'+str(d.get('code')))
            return d['data'],hashlib.sha256(body).hexdigest()
        except Exception:
            if attempt==2:raise
            time.sleep(1+attempt)
def collect(period,symbol,tf,fetcher=fetch):
    start,end=PERIODS[period];step=FRAME_MS[tf];slot=latest_close(tf,end);target=latest_close(tf,start)-HISTORY*step
    cursor=slot;idx={};hashes=[]
    for _ in range((slot-target)//step//199+4):
        data,sha=fetcher(symbol,tf,cursor);part=_parse_page(data,tf,cursor)
        if not part:raise ValueError('EMPTY_HISTORY')
        for t,b in part.items():
            if t+step>slot:continue
            if t in idx and idx[t]!=b:raise ValueError('CONFLICTING_CLOSED_DUPLICATE')
            idx[t]=b
        hashes.append(sha)
        old=min(part)
        if old<=target:break
        if old>=cursor:raise ValueError('NONADVANCING_HISTORY')
        cursor=old
        time.sleep(.10)
    bars=[idx.get(t) for t in range(target,slot,step)]
    # Record absent slots rather than interpolate; replay can keep exact remaining windows.
    good=[b for b in bars if b is not None]
    return {'period':period,'symbol':symbol,'tf':tf,'target_open_ms':target,'end_close_ms':slot,
            'bars':good,'missing_open_ms':[t for t in range(target,slot,step) if t not in idx],
            'bars_sha256':digest(good),'page_hashes':hashes}
def checked_index(source,period,symbol,tf):
    start,end=PERIODS[period];step=FRAME_MS[tf];slot=latest_close(tf,end);target=latest_close(tf,start)-HISTORY*step
    if (source['period'],source['symbol'],source['tf'],source['target_open_ms'],source['end_close_ms'])!=(period,symbol,tf,target,slot) or digest(source['bars'])!=source['bars_sha256'] or not source['page_hashes']:raise ValueError('SOURCE_ID_OR_HASH')
    idx={}
    for row in source['bars']:
        p=_parse_page([row],tf,slot)
        t=int(row[0])
        if t in idx or t<target or t+step>slot:raise ValueError('SOURCE_BOUNDARY_OR_DUPLICATE')
        idx[t]=p[t]
    if list(idx)!=sorted(idx) or [t for t in range(target,slot,step) if t not in idx]!=source['missing_open_ms']:
        raise ValueError('SOURCE_GAP_LEDGER')
    return idx
def exact_prefix(idx,tf,asof):
    step=FRAME_MS[tf];slot=latest_close(tf,asof)
    raw=[idx.get(t) for t in range(slot-HISTORY*step,slot,step)]
    if any(b is None for b in raw):raise ValueError('PREFIX_GAP:'+tf)
    p=raw[-1][4]
    rec={'exchange':'bitget','candles':raw+[(slot,p,p,p,p,0)]}
    bars,reason=exact_frame(rec,tf,asof)
    if bars!=raw:raise ValueError('PREFIX_INVALID:'+str(reason))
    return rec
def position(price,low,high,side):
    return (1 if price>high else -1 if price<low else 0)*(1 if side=='SUPPORT' else -1)
def outcome(z,side,ref,atr,forward,step,horizon,follow):
    if len(forward)!=1+horizon+follow or not math.isfinite(atr) or atr<=0:raise ValueError('OUTCOME_INPUT')
    lo,hi=z['low'],z['high']
    if position(ref,lo,hi,side)!=1:return {'status':'NOT_EXPECTED_SIDE'}
    def event(b):return ('GAP_ACROSS' if position(b[1],lo,hi,side)==-1 or (not (b[3]<=hi and b[2]>=lo) and position(b[4],lo,hi,side)==-1) else 'TOUCH' if b[3]<=hi and b[2]>=lo else None)
    if event(forward[0]):return {'status':'BEFORE_WINDOW','event_close_ms':forward[0][0]+step}
    for i,b in enumerate(forward[1:1+horizon],1):
        e=event(b)
        if e=='GAP_ACROSS':return {'status':e,'event_close_ms':b[0]+step}
        if e!='TOUCH':continue
        observed=forward[i:i+follow+1];positions=[position(v[4],lo,hi,side) for v in observed]
        signed=lambda p:(p-hi)/atr if side=='SUPPORT' else (lo-p)/atr
        favorable=max(signed(v[4]) for v in observed)
        adverse=max(0,max((lo-v[3])/atr if side=='SUPPORT' else (v[2]-hi)/atr for v in observed))
        status='BREAK_CLOSE' if -1 in positions else 'REBOUND_HELD' if positions[-1]==1 and favorable>=.5 else 'HELD_WEAK' if positions[-1]==1 else 'INSIDE_END'
        return {'status':status,'touch_close_ms':b[0]+step,'evaluation_close_ms':observed[-1][0]+step,
                'max_favorable_close_atr':round(favorable,6),'max_adverse_wick_atr':round(adverse,6)}
    return {'status':'UNTOUCHED'}
def snapshot(symbol,mode,asof,idx,baseline):
    # Future access impossible here: the function materializes only the prefix.
    frame={tf:exact_prefix(idx[tf],tf,asof) for tf in FRAMES[mode]}
    base=FRAMES[mode][0];ref=frame[base]['candles'][-2][4]
    structures={tf:structure_review(rec['candles'],tf,asof) for tf,rec in frame.items()}
    if any(v.get('status')!='OK' for v in structures.values()):raise ValueError('STRUCTURE_UNVERIFIED')
    x={'exchange':'bitget','symbol':symbol,'mode':mode,'analysis_as_of_ms':asof,'analysis_reference_price':ref,'structure_427':structures}
    x['reversal_path_514']=path=reversal_path(x,frame,mode,asof)
    old=baseline(x,frame,mode,asof);new=level_rank(x,frame,mode,asof)
    if not (old['status']==new['status']=='AVAILABLE' and old['complete_coverage'] and new['complete_coverage']):
        raise ValueError('RANK_UNAVAILABLE')
    if old['reference_close_ms']!=asof or new['reference_close_ms']!=asof:raise ValueError('REFERENCE_MISMATCH')
    return ref,path['atr14_wilder'],old,new
def replay_one(period,symbol,mode,idx,baseline):
    start,end=PERIODS[period];base=FRAMES[mode][0];step=FRAME_MS[base];stride,horizon,follow=PLAN[mode]
    rows=[];miss=Counter();windows=0
    for a in range(start,end-(1+horizon+follow)*step+1,stride*step):
        windows+=1
        try:
            ref,atr,old,new=snapshot(symbol,mode,a,idx,baseline)
            # Future rows are separated and accessed only after grade freeze.
            future=[idx[base].get(t) for t in range(a,a+(1+horizon+follow)*step,step)]
            if any(b is None for b in future):raise ValueError('FUTURE_GAP')
            for group,gs in new['groups'].items():
                for side,g in gs.items():
                    previous=old['groups'][group][side]
                    for z in g['zones']:
                        before=previous['zones'][z['ordinal']-1]
                        if (before['low'],before['high'])!=(z['low'],z['high']):raise RuntimeError('BAND_IDENTITY_MISMATCH')
                        if z['last_break_ms'] is not None and z['last_break_ms']>a:raise RuntimeError('FUTURE_BREAK')
                        if any(v['last_reaction_ms'] is not None and v['last_reaction_ms']>a for v in z['by_frame'].values()):raise RuntimeError('FUTURE_REACTION')
                        distance=max(z['low']-ref,ref-z['high'],0)/atr
                        overlap=any(q['ordinal']!=z['ordinal'] and max(q['low'],z['low'])<=min(q['high'],z['high']) for q in g['zones'])
                        rows.append({'period':period,'symbol':symbol,'mode':mode,'side':side,'group':group,'asof_ms':a,
                            'ordinal':z['ordinal'],'band':[z['low'],z['high']],'grade':z['grade'],'old_grade':before['grade'],
                            'new_best':z['ordinal'] in g['best_ordinals'],'old_best':z['ordinal'] in previous['best_ordinals'],
                            'new_reactions':z['max_separate_reactions'],'old_reactions':before['max_separate_reactions'],
                            'overlap':overlap,'atr':atr,'distance_atr':distance,'width_atr':(z['high']-z['low'])/atr,
                            'distance_bucket':'LT1' if distance<1 else '1_TO_3' if distance<3 else 'GE3',
                            **outcome(z,side,ref,atr,future,step,horizon,follow)})
        except ValueError as e:miss[str(e)]+=1
    return rows,windows,dict(miss)
def summarize(rows):
    counters=defaultdict(Counter);clusters=defaultdict(set);changes=Counter();overlap=Counter()
    for r in rows:
        root='/'.join(r[k] for k in ('mode','side','group'))
        for key in (root+'/'+r['grade'],root+'/'+r['distance_bucket']+'/'+r['grade']):
            counters[key][r['status']]+=1
            if r['status'] in ('BREAK_CLOSE','REBOUND_HELD','HELD_WEAK','INSIDE_END'):clusters[key].add(r['asof_ms'])
        if r['grade']!=r['old_grade']:changes[root+'/'+r['old_grade']+'->'+r['grade']+'/'+r['status']]+=1
        if r['overlap']:overlap[root]+=1
    return {'counts':{k:dict(v,contact_time_clusters=len(clusters[k])) for k,v in sorted(counters.items())},
            'grade_changes':dict(sorted(changes.items())),'overlapping_bands':dict(overlap),
            'no_independent_event_count_claim':True}
def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out-dir',type=Path,required=True);parser.add_argument('--baseline',type=Path,required=True);parser.add_argument('--reuse-source',type=Path);args=parser.parse_args()
    base=load_baseline(args.baseline);out=args.out_dir;out.mkdir(parents=True,exist_ok=True)
    sources={};errors={}
    tasks=[(p,s,tf) for p in PERIODS for s in SYMBOLS for tf in ALL_FRAMES]
    if args.reuse_source:
        src=read_gz(args.reuse_source)
        if digest(src['protocol'])!=digest(PROTOCOL):raise ValueError('PROTOCOL_MISMATCH')
        sources=src['sources'];errors=src['fetch_errors']
    else:
        with cf.ThreadPoolExecutor(max_workers=4) as pool:
            jobs={pool.submit(collect,*t):t for t in tasks}
            for f in cf.as_completed(jobs):
                k='/'.join(jobs[f])
                try:sources[k]=f.result()
                except Exception as e:errors[k]=str(e)[:200]
    src={'protocol':PROTOCOL,'sources':sources,'fetch_errors':errors};write_gz(out/'sources.json.gz',src)
    rows=[];coverage={}
    for p in PERIODS:
        for s in SYMBOLS:
            for mode,tfs in FRAMES.items():
                key='/'.join((p,s,mode))
                try:idx={tf:checked_index(sources['/'.join((p,s,tf))],p,s,tf) for tf in tfs}
                except (KeyError,ValueError) as e:coverage[key]={'windows':0,'missing_source':str(e)};continue
                r,w,m=replay_one(p,s,mode,idx,base);rows+=r;coverage[key]={'windows':w,'missing':m,'bands':len(r)}
    res={'protocol':PROTOCOL,'source_sha256':digest(src),'coverage':coverage,'records':rows,'summary':summarize(rows)}
    write_gz(out/'results.json.gz',res)
    summary={'protocol':PROTOCOL,'records_sha256':digest(rows),'source_sha256':digest(src),'sources':len(sources),'fetch_errors':errors,
             'coverage':coverage,'bands':len(rows),'summary':res['summary']}
    (out/'summary.json').write_text(json.dumps(summary,indent=2,sort_keys=True))
    print(json.dumps({'sources':len(sources),'fetch_errors':errors,'bands':len(rows),'mode_side_group_counts':{k:v for k,v in res['summary']['counts'].items() if k.count('/')==3},'grade_changes':res['summary']['grade_changes'],'overlap':res['summary']['overlapping_bands']},sort_keys=True))
    if not rows:raise RuntimeError('NO_VALID_OBSERVATIONS')
if __name__=='__main__':main()
