"""Freeze 5.41 EMA, price, volume and actual as-of OI evidence before outcomes.
No automatic orders, backfill or scheduled execution. Follow is separate.
"""
import argparse,concurrent.futures as cf,json,time
from pathlib import Path
from badang_oi_archive_536 import load_archive,verified_capture,augment,SYMBOLS
from badang_decision_427 import FRAME_MS
from badang_ema_context_539 import _parse_page
from research_ema_level_540 import prefix
from research_rebound_quality_537 import fetch,forward,outcome
from research_rebound_ema_541 import calculate,FRAMES,EXT,FOLLOW
def now():return int(time.time()*1000)
def freeze(sym,mode,tf,archive):
    step=FRAME_MS[tf];ref=now()//step*step;cursor=ref+step;idx={};hashes=[]
    for _ in range(4):
        raw,sha=fetch('/api/v2/mix/market/history-candles',dict(symbol=sym,productType='USDT-FUTURES',granularity=tf,limit=200,endTime=cursor))
        parsed=_parse_page(raw,tf,cursor)
        if not parsed:break
        for t,b in parsed.items():
            if t<ref and t in idx and idx[t]!=b:raise ValueError('conflicting closed candles')
            idx[t]=b
        hashes.append(sha);old=min(parsed)
        if old<=ref-EXT*step or old>=cursor:break
        cursor=old
    ts=now()
    if not ref<=ts<ref+step:raise ValueError('boundary crossed')
    series=prefix(idx,tf,ts,EXT)
    if not series or series[1][-1][0]+step!=ref:raise ValueError('exact EMA history missing')
    caps=[c for c in archive['captures'] if c.get('symbol')==sym and c.get('available_ms',0)<=ts and verified_capture(c)]
    cap=max(caps,key=lambda c:c['available_ms'],default=None)
    if not cap or not 0<=ts-cap['available_ms']<=step:raise ValueError('fresh verified OI capture missing')
    direct=verified_capture(cap);norm,diag=augment(direct,archive,sym,ts)
    value,why=calculate(sym,mode,tf,ts,series,direct,norm)
    record={'symbol':sym,'mode':mode,'frame':tf,'captured_ms':ts,'ref_ms':ref,'due_ms':ref+FOLLOW*step,
            'oi_capture_available_ms':cap['available_ms'],'oi_capture_cutoff_ms':cap['cutoff_ms'],
            'oi_source':diag.get('periods',{}).get('15m' if mode=='scalp' else '1h'),
            'candle_page_sha256':hashes,'outcome_status':'PENDING' if value else 'NO_VERIFIED_EPISODE'}
    return dict(record,**value) if value else dict(record,reason=why)
def follow_one(r):
    raw,sha=fetch('/api/v2/mix/market/history-candles',dict(symbol=r['symbol'],productType='USDT-FUTURES',granularity=r['frame'],limit=200,endTime=r['due_ms']+FRAME_MS[r['frame']]))
    step=FRAME_MS[r['frame']]
    if raw and max(int(b[0]) for b in raw)==r['due_ms']-step and now()>=r['due_ms']:
        last=max(raw,key=lambda b:int(b[0]))[4];raw=list(raw)+[[r['due_ms'],last,last,last,last,0]]
    future=forward(raw,r['frame'],r['ref_ms'],r['due_ms'])
    if not future:raise ValueError('missing exact closed bars')
    return {'symbol':r['symbol'],'mode':r['mode'],'ref_ms':r['ref_ms'],'observed_ms':now(),
            'outcome':outcome(r['quality']['episode'],future),'candle_page_sha256':sha}
def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);p.add_argument('--follow',type=Path);a=p.parse_args()
    if a.out.exists():raise ValueError('refuse overwrite of frozen or follow output')
    failures={};records=[]
    if a.follow:
        frozen=json.loads(a.follow.read_text())
        if frozen.get('version')!='5.41' or frozen.get('study')!='prospectively frozen EMA and OI':raise ValueError('wrong source')
        ready=[r for r in frozen['records'] if r['outcome_status']=='PENDING' and now()>=r['due_ms']]
        with cf.ThreadPoolExecutor(max_workers=3) as pool:
            tasks={pool.submit(follow_one,r):(r['symbol'],r['mode']) for r in ready}
            for f in cf.as_completed(tasks):
                try:records.append(f.result())
                except Exception as e:failures['/'.join(tasks[f])]=str(e)[:150]
        out={'version':'5.41','study':'forward outcomes only','frozen_source':a.follow.name,'results':records,'failures':failures,'not_yet_due':sum(r['outcome_status']=='PENDING' and now()<r['due_ms'] for r in frozen['records'])}
    else:
        archive=load_archive()
        with cf.ThreadPoolExecutor(max_workers=5) as pool:
            tasks={pool.submit(freeze,s,m,t,archive):(s,m) for s in SYMBOLS for m,t in FRAMES}
            for f in cf.as_completed(tasks):
                try:records.append(f.result())
                except Exception as e:failures['/'.join(tasks[f])]=str(e)[:150]
        out={'version':'5.41','study':'prospectively frozen EMA and OI','records':sorted(records,key=lambda r:(r['symbol'],r['mode'])),'failures':failures,'no_score_change':True}
    a.out.write_text(json.dumps(out,ensure_ascii=False,separators=(',',':')))
    print('records',len(records),'failures',failures)
if __name__=='__main__':main()
