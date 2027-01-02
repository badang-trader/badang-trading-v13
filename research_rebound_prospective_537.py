"""Freeze real-time observations before future closes exist. Read-only, manual."""
import argparse,concurrent.futures as cf,json,time
from pathlib import Path
from badang_oi_archive_536 import load_archive,verified_capture,augment
from badang_rebound_quality_537 import rebound_quality
from research_rebound_quality_537 import (fetch,FRAME_MS,closed_bars,candle_index,level_reactions,
    rebound_context,rebound_alignment,prefix,SYMBOLS,FOLLOW,forward,outcome)
def now():return int(time.time()*1000)
def freeze(sym,mode,tf,cap,archive):
    step=FRAME_MS[tf];ref=now()//step*step
    raw,sha=fetch('/api/v2/mix/market/history-candles',dict(symbol=sym,productType='USDT-FUTURES',granularity=tf,limit=200,endTime=ref+step))
    ts=now()
    if not ref<=ts<ref+step:raise ValueError('boundary crossed')
    rows=sorted((b for b in raw if int(b[0])<=ref),key=lambda b:int(b[0]))
    if rows and int(rows[-1][0])==ref-step:
        last=rows[-1][4];rows.append([ref,last,last,last,last,0])
    if not rows or int(rows[-1][0])!=ref:raise ValueError('missing exact latest reference')
    frame={tf:{'exchange':'bitget','candles':prefix(rows,tf,ref)}}
    if not cap or cap['available_ms']>ts:raise ValueError('no contemporaneous capture')
    direct=verified_capture(cap);norm,diag=augment(direct,archive,sym,ts)
    idx=candle_index(frame,ts)
    if tf not in idx:raise ValueError('unverified candles')
    reactions=level_reactions(frame,idx,direct,mode,ts)
    rb=rebound_context(frame,idx,norm,mode,ts,reactions)
    item={'symbol':sym,'exchange':'bitget','analysis_as_of_ms':ts,'rebound_532':rb,'level_reaction_519':reactions}
    item['rebound_alignment_535']=rebound_alignment(item,frame,idx,norm,mode,ts)
    q=rebound_quality(item,frame,mode,ts)
    if q['status']=='AVAILABLE' and q['episode']['reference_close_ms']!=ref:raise ValueError('reference mismatch')
    return {'symbol':sym,'mode':mode,'frame':tf,'captured_ms':ts,'oi_capture_available_ms':cap['available_ms'],
            'ref_ms':ref,'due_ms':ref+FOLLOW*step,'candle_page_sha256':sha,'quality':q,
            'oi_source':diag.get('periods',{}).get('15m' if mode=='scalp' else '1h'),
            'outcome_status':'PENDING' if q['status']=='AVAILABLE' else 'NO_VERIFIED_EPISODE'}
def main():
    p=argparse.ArgumentParser();p.add_argument('--capture',type=Path);p.add_argument('--out',type=Path,required=True);p.add_argument('--follow',type=Path);a=p.parse_args()
    if a.out.exists():raise ValueError('refuse overwrite of frozen observations')
    failures={}
    if a.follow:
        frozen=json.loads(a.follow.read_text());results=[]
        for r in frozen['records']:
            if r['outcome_status']!='PENDING' or now()<r['due_ms']:continue
            try:
                raw,sha=fetch('/api/v2/mix/market/history-candles',dict(symbol=r['symbol'],productType='USDT-FUTURES',granularity=r['frame'],limit=200,endTime=r['due_ms']+FRAME_MS[r['frame']]))
                # History endpoint may return only completed candles. Permit a
                # disposable boundary marker, but never fabricate an outcome bar.
                step=FRAME_MS[r['frame']]
                if raw and max(int(b[0]) for b in raw)==r['due_ms']-step and now()>=r['due_ms']:
                    last=max(raw,key=lambda b:int(b[0]))[4]
                    raw=list(raw)+[[r['due_ms'],last,last,last,last,0]]
                future=forward(raw,r['frame'],r['ref_ms'],r['due_ms'])
                if not future:raise ValueError('missing exact closed bars')
                results.append({'symbol':r['symbol'],'mode':r['mode'],'ref_ms':r['ref_ms'],'observed_ms':now(),
                    'outcome':outcome(r['quality']['episode'],future),'candle_page_sha256':sha})
            except Exception as e:failures[r['symbol']+'/'+r['mode']]=str(e)[:120]
        report={'version':'5.37','study':'forward outcomes only','frozen_source':a.follow.name,'results':results,'failures':failures}
    else:
        caps={c['symbol']:c for c in load_archive(a.capture)['captures']};archive=load_archive();records=[]
        with cf.ThreadPoolExecutor(max_workers=5) as pool:
            futures={pool.submit(freeze,s,m,t,caps.get(s),archive):(s,m) for s in SYMBOLS for m,t in [('scalp','15m'),('swing','1H')]}
            for f in cf.as_completed(futures):
                try:records.append(f.result())
                except Exception as e:failures['/'.join(futures[f])]=str(e)[:120]
        report={'version':'5.37','study':'prospectively frozen','records':sorted(records,key=lambda r:(r['symbol'],r['mode'])),'failures':failures,'no_score_change':True}
    a.out.write_text(json.dumps(report,separators=(',',':'),ensure_ascii=False));print({k:len(v) for k,v in report.items() if isinstance(v,(dict,list))})
if __name__=='__main__':main()
