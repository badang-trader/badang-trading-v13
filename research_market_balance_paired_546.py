"""Retrospective, fixed-period paired directional audit of 5.44.
Not a live/forward test, not a strategy return. No score tuning.
Only pre-cutoff candles enter the technical snapshot. Historical as-of OI
does not exist for these periods and is explicitly absent, never backfilled.
"""
import argparse,concurrent.futures as cf,datetime,gzip,hashlib,json
from collections import Counter,defaultdict
from pathlib import Path
from badang_decision_427 import FRAME_MS,structure_review
from badang_ema_context_539 import ema_context,_parse_page
from badang_wave_timeline_542 import wave_timeline
from badang_technical_alignment_543 import technical_alignment
from badang_market_balance_544 import market_balance
from badang_oi_archive_536 import SYMBOLS
from research_ema_level_540 import prefix
from research_rebound_quality_537 import fetch
from research_market_balance_prospective_545 import DIRECTION_KEYS,MODES,HORIZON,cohort,sign,digest

def stamp(s):return int(datetime.datetime.fromisoformat(s+'T00:00:00+00:00').timestamp()*1000)
PERIODS={'A':(stamp('2026-12-08'),stamp('2026-12-11')),'B':(stamp('2026-12-20'),stamp('2026-12-23'))}
STRIDE=8
PRIMARY=349
EXTENDED=540
PROTOCOL={'version':'5.46','source':'5.44','kind':'fixed retrospective paired audit (not prospective)',
          'periods_utc_ms':{k:list(v) for k,v in PERIODS.items()},'symbols':list(SYMBOLS),'frames':MODES,
          'stride_bars':STRIDE,'horizon_bars':HORIZON,'history_primary':PRIMARY,'history_extended':EXTENDED,
          'future_start':'one full candle after analysis cutoff; same conservative wait as 5.45',
          'outcome':'future first candle open to fourth complete candle close direction',
          'baseline':'PRICE_4_BARS','comparison':'same exact cases where both indicator and baseline have UP/DOWN; flat outcomes separate',
          'historical_oi':'UNAVAILABLE_NO_AS_OF_CAPTURE','no_score_change':True,'no_profit_model':True}
def plan():
    for label,(start,end) in PERIODS.items():
        for s in SYMBOLS:
            for mode,tf in MODES.items():
                step=FRAME_MS[tf]
                for asof in range(start,end-(HORIZON+1)*step+1,STRIDE*step):
                    yield label,s,mode,tf,asof

def collect(label,s,tf,dest):
    start,end=PERIODS[label];step=FRAME_MS[tf];cursor=end;target=start-EXTENDED*step
    idx={};hashes=[]
    for _ in range(7):
        part,h=fetch('/api/v2/mix/market/history-candles',dict(symbol=s,productType='USDT-FUTURES',granularity=tf,limit=200,endTime=cursor))
        parsed=_parse_page(part,tf,cursor)
        if not parsed:break
        for k,v in parsed.items():
            # The whole fixed period is in the past. Reject contradictory duplicate data.
            if k in idx and idx[k]!=v:raise ValueError('conflicting duplicate history')
            idx[k]=v
        hashes.append(h);old=min(parsed)
        if old<=target:break
        if old>=cursor:raise ValueError('pagination did not advance')
        cursor=old
    path=dest/f'{label}_{s}_{tf}.json'
    path.write_text(json.dumps({'period':label,'symbol':s,'tf':tf,'rows':sorted(idx.values()),'hashes':hashes},separators=(',',':')))
    return label,s,tf,len(idx)

def snapshot(idx,s,mode,tf,asof):
    v=prefix(idx,tf,asof,PRIMARY);ext=prefix(idx,tf,asof,EXTENDED)
    if not v or not ext:return None,'INSUFFICIENT_HISTORY'
    step=FRAME_MS[tf]
    assert v[1][-1][0]+step==asof and ext[1][-1][0]+step==asof
    rec={'exchange':'bitget','symbol':s,'candles':v[0]};fr={tf:rec}
    x={'symbol':s,'mode':mode,'exchange':'bitget','analysis_as_of_ms':asof,
       'structure_427':{tf:structure_review(v[0],tf,asof)}}
    x['wave_timeline_542']=wave_timeline(x,fr,mode,asof)
    x['technical_alignment_543']=technical_alignment(x,fr,mode,asof)
    def fetcher(symbol,t,cursor):
        assert (symbol,t)==(s,tf)
        # The only local historical extension source has already been cut at asof.
        return [b for b in ext[1] if cursor-200*step<b[0]<=cursor][::-1]
    x['ema_context_539']=ema_context(x,fr,mode,asof,fetcher)
    f=market_balance(x,fr,mode,asof,{}, {})['frames'][tf]
    if f['status']!='AVAILABLE':return None,'FRAME_UNVERIFIED'
    assert f['reference_close_ms']==asof and f['reference_price']==idx[asof-step][4]
    assert f['oi_available_windows']==0 and all(w['oi_change_pct'] is None for w in f['windows'])
    return f,None

def observe_future(idx,tf,asof,ceiling):
    step=FRAME_MS[tf];start=asof+step;end=start+HORIZON*step
    if end>ceiling:return None
    bars=[idx.get(t) for t in range(start,end,step)]
    if len(bars)!=HORIZON or any(b is None for b in bars):return None
    a,b=bars[0][1],bars[-1][4]
    return {'future_start_open_ms':start,'future_end_close_ms':end,'future_first_open':a,'future_last_close':b,
            'movement':sign(b-a),'future_change_pct':(b/a-1)*100}

def compare(rows):
    summary=defaultdict(Counter);pairs=defaultdict(Counter);cohorts=defaultdict(Counter)
    for r in rows:
        ds=r['directions'];base=ds['PRICE_4_BARS'];move=r['movement']
        labels=('ALL',r['mode'],r['period'],r['period']+'/'+r['mode'])
        for label in labels:
            for name in DIRECTION_KEYS+('AGREEMENT_ONLY',):
                val=('UP' if r['cohort']=='UP_ONLY' else 'DOWN' if r['cohort']=='DOWN_ONLY' else 'UNKNOWN') if name=='AGREEMENT_ONLY' else ds.get(name,'UNKNOWN')
                c=summary[label+'/'+name];c['observations']+=1
                if val not in ('UP','DOWN'):c['abstain']+=1;continue
                c['direction_available']+=1
                c['match' if val==move else 'flat' if move=='FLAT' else 'opposed']+=1
                if name=='PRICE_4_BARS' or base not in ('UP','DOWN'):continue
                p=pairs[label+'/'+name];p['same_cases']+=1
                if move=='FLAT':p['flat']+=1;continue
                p['nonflat_cases']+=1
                p['indicator_match']+=int(val==move);p['baseline_match']+=int(base==move)
                p['both_match' if val==move and base==move else 'indicator_only' if val==move else 'baseline_only' if base==move else 'neither_match']+=1
            c=cohorts[label+'/'+r['cohort']];c[move]+=1
    return {'directional':{k:dict(v) for k,v in sorted(summary.items())},
            'paired':{k:dict(v) for k,v in sorted(pairs.items())},
            'cohorts':{k:dict(v) for k,v in sorted(cohorts.items())}}

def run(dest,out,detail,do_fetch):
    if out.exists() or detail.exists():raise ValueError('REFUSE_OVERWRITE')
    dest.mkdir(exist_ok=True,parents=True);failures={};sources={};raw={}
    if do_fetch:
        with cf.ThreadPoolExecutor(max_workers=5) as pool:
            tasks={pool.submit(collect,l,s,t,dest):(l,s,t) for l in PERIODS for s in SYMBOLS for t in MODES.values()}
            for f in cf.as_completed(tasks):
                try:print('FETCH',f.result(),flush=True)
                except Exception as e:failures['/'.join(tasks[f])]=str(e)[:200]
    for l in PERIODS:
        for s in SYMBOLS:
            for tf in MODES.values():
                k=(l,s,tf);path=dest/f'{l}_{s}_{tf}.json'
                if not path.exists():failures.setdefault('/'.join(k),'MISSING_SOURCE');continue
                d=json.loads(path.read_text());assert (d['period'],d['symbol'],d['tf'])==k
                raw[k]={int(b[0]):b for b in d['rows']};sources['/'.join(k)]={'rows':len(d['rows']),'page_sha256':d['hashes']}
    rows=[];counts=Counter();missing=Counter();checked=set()
    for l,s,m,tf,asof in plan():
        counts['planned']+=1;k=(l,s,tf);idx=raw.get(k)
        if not idx:missing['/'.join((l,m,'SOURCE_MISSING'))]+=1;continue
        f,why=snapshot(idx,s,m,tf,asof)
        if not f:missing['/'.join((l,m,why))]+=1;continue
        if k not in checked:
            cut={t:b for t,b in idx.items() if t<asof}
            assert snapshot(cut,s,m,tf,asof)[0]==f
            checked.add(k);counts['future_exclusion_checks']+=1
        o=observe_future(idx,tf,asof,PERIODS[l][1])
        if not o:missing['/'.join((l,m,'FUTURE_MISSING'))]+=1;continue
        r={'period':l,'symbol':s,'mode':m,'frame':tf,'as_of_ms':asof,'reference_price':f['reference_price'],
           'directions':f['directions'],'cohort':cohort(f['directions']),'volume_context':f['windows'][1]['volume_context'],
           'oi_status':'UNAVAILABLE_NO_AS_OF_CAPTURE',**o}
        rows.append(r);counts['complete']+=1;counts[l+'/'+m]+=1
    assert counts['planned']==counts['complete']+sum(missing.values())
    packed=json.dumps(rows,separators=(',',':'),sort_keys=True,allow_nan=False).encode()
    with detail.open('xb') as f:f.write(gzip.compress(packed,mtime=0))
    report={'version':'5.46','protocol':PROTOCOL,'protocol_sha256':digest(PROTOCOL),'counts':dict(counts),'missing':dict(missing),
            'sources':sources,'source_failures':failures,'detail_sha256':hashlib.sha256(packed).hexdigest(),**compare(rows)}
    with out.open('x') as f:json.dump(report,f,separators=(',',':'),sort_keys=True,allow_nan=False)
    print('RESULT',dict(counts),'missing',dict(missing),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--data-dir',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--detail',type=Path,required=True);p.add_argument('--fetch',action='store_true');a=p.parse_args();run(a.data_dir,a.out,a.detail,a.fetch)
