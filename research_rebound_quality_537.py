"""Fixed, new historical observation period; no strategy, trades or tuning.
Separate future outcomes from causal frozen support/price/volume evidence.
"""
import argparse,concurrent.futures as cf, datetime,hashlib,json,time,urllib.request,urllib.parse
from collections import Counter,defaultdict
from pathlib import Path
from badang_decision_427 import FRAME_MS,closed_bars
from badang_market_context_517 import candle_index
from badang_level_reaction_519 import level_reactions
from badang_rebound_532 import rebound_context
from badang_rebound_alignment_535 import rebound_alignment
from research_level_strength_replay_534 import prefix
from research_rebound_alignment_535 import outcome
SYMBOLS=('BTCUSDT','ETHUSDT','SOLUSDT','STRKUSDT','XRPUSDT','SUIUSDT','DOGEUSDT','AVAXUSDT','ADAUSDT','LINKUSDT')
def ts(s):return int(datetime.datetime.fromisoformat(s+'T00:00:00+00:00').timestamp()*1000)
START=ts('2026-12-13');MID=ts('2026-12-16');END=ts('2026-12-19')
STRIDE=16;FOLLOW=3
BASE='https://api.bitget.com'
def fetch(path,params):
    for trial in range(2):
        try:
            with urllib.request.urlopen(BASE+path+'?'+urllib.parse.urlencode(params),timeout=20) as r:d=json.load(r)
            if d.get('code')!='00000':raise ValueError('Bitget response error')
            data=d['data'];return data,hashlib.sha256(json.dumps(data,separators=(',',':')).encode()).hexdigest()
        except Exception:
            if trial:raise
            time.sleep(.8)
def collect(sym,tf,dest,start=START,end=END):
    step=FRAME_MS[tf];before=end+step;rows={};hashes=[]
    for _ in range(7):
        part,h=fetch('/api/v2/mix/market/history-candles',dict(symbol=sym,productType='USDT-FUTURES',granularity=tf,limit=200,endTime=before))
        if not part:break
        hashes.append(h);old=min(int(b[0]) for b in part)
        for b in part:
            t=int(b[0])
            # Refuse inconsistent duplicates, no silent overwrite of revised data.
            # For endTime at a boundary the latest open row is disposable.
            if t in rows and t<end and rows[t]!=b:raise ValueError('conflicting candle duplicate')
            rows[t]=b
        if old<=start-200*step or old>=before:break
        before=old;time.sleep(.12)
    d={'symbol':sym,'tf':tf,'start':start,'end':end,'rows':sorted(rows.values(),key=lambda b:int(b[0])),
       'page_hashes':hashes,'retrieved_ms':int(time.time()*1000)}
    (dest/f'{sym}_{tf}.json').write_text(json.dumps(d,separators=(',',':')))
    return d
def forward(raw,tf,asof,ceiling):
    step=FRAME_MS[tf];idx={int(b[0]):b for b in raw}
    if asof+FOLLOW*step>ceiling:return None
    rows=[idx.get(asof+(i-64)*step) for i in range(64+FOLLOW+1)]
    if any(r is None for r in rows):return None
    bars,_=closed_bars(rows,tf,asof+FOLLOW*step)
    return bars[-FOLLOW:] if bars else None
def run(args):
    args.data_dir.mkdir(parents=True,exist_ok=True)
    failures={}
    if args.fetch:
        with cf.ThreadPoolExecutor(max_workers=5) as pool:
            fs={pool.submit(collect,s,t,args.data_dir):(s,t) for s in SYMBOLS for t in ('15m','1H')}
            for f in cf.as_completed(fs):
                try:d=f.result();print('FETCH',fs[f],len(d['rows']),flush=True)
                except Exception as e:failures['/'.join(fs[f])]=type(e).__name__+':'+str(e)[:120]
    if args.fetch_only:
        print('FAILURES',failures,flush=True);return
    from badang_rebound_quality_537 import rebound_quality
    records=[];missing=Counter();sources={};planned=0
    for sym in SYMBOLS:
        for mode,tf in [('scalp','15m'),('swing','1H')]:
            step=FRAME_MS[tf]
            times=[t for t in range(START,END-FOLLOW*step+1,STRIDE*step) if not t<MID<t+FOLLOW*step]
            planned+=len(times)
            try:
                d=json.loads((args.data_dir/f'{sym}_{tf}.json').read_text())
                if (d['symbol'],d['tf'],d['start'],d['end'])!=(sym,tf,START,END):raise ValueError('source mismatch')
                raw=d['rows'];sources[sym+'/'+tf]={'count':len(raw),'sha256':d['page_hashes'],'retrieved_ms':d['retrieved_ms']}
            except Exception as e:failures[sym+'/'+tf]=str(e);missing['SOURCE_MISSING']+=len(times);continue
            for asof in times:
                partition='A' if asof<MID else 'B'
                frame={tf:{'exchange':'bitget','candles':prefix(raw,tf,asof)}}
                idx=candle_index(frame,asof)
                if tf not in idx:missing['FRAME_UNVERIFIED']+=1;continue
                # No OI capture was available in this independent historical period.
                # Archive collected later is NOT supplied retroactively.
                reactions=level_reactions(frame,idx,{},mode,asof)
                rb=rebound_context(frame,idx,{},mode,asof,reactions)
                item={'symbol':sym,'exchange':'bitget','analysis_as_of_ms':asof,'rebound_532':rb,'level_reaction_519':reactions}
                a=rebound_alignment(item,frame,idx,{},mode,asof);item['rebound_alignment_535']=a
                q=rebound_quality(item,frame,mode,asof)
                if q['status']!='AVAILABLE':missing['EPISODE:'+str(rb.get('reason') or q.get('reason'))]+=1;continue
                ep=q['episode'];assert ep['reference_close_ms']==asof
                assert q['prior']['known_at_ms']<=ep['event_close_ms']-step
                future=forward(raw,tf,asof,MID if partition=='A' else END)
                if future is None:missing['FUTURE_GAP']+=1;continue
                f=q['flow'];records.append({'symbol':sym,'mode':mode,'partition':partition,'asof_ms':asof,
                    'episode':ep,'prior':q['prior'],'recovery':q['recovery'],'flow':f,'state':q['state'],
                    'outcome_3':outcome(ep,future),'outcome_close_ms':future[-1][0]+step})
    result={'version':'5.37','study':'new fixed period pre-event support evidence and subsequent three closes',
        'start_ms':START,'mid_ms':MID,'end_ms':END,'stride_bars':STRIDE,'follow_bars':FOLLOW,'planned':planned,
        'available':len(records),'missing':dict(missing),'sources':sources,'failures':failures,'records':records,
        'summary':summarize(records),'no_score_change':True,'no_threshold_tuning':True,'not_strategy_backtest':True,
        'oi_not_available_historical':True,'cross_market_and_mode_dependence_possible':True}
    args.out.write_text(json.dumps(result,separators=(',',':'),ensure_ascii=False))
    print(json.dumps({k:v for k,v in result.items() if k not in ('records','sources','summary')},indent=2),flush=True)
def summarize(records):
    by=defaultdict(Counter)
    # Compare within current price position; no pooled held-vs-recovered success rate.
    for r in records:
        if r['flow']['price_direction']!='UP':continue
        pos='ABOVE' if r['episode']['reference_price']>r['episode']['upper'] else 'NOT_ABOVE'
        for part in ('ALL',r['partition'],r['mode']):
            for k,v in [('ALL','ALL'),('PRIOR',r['prior']['label']),('RECOVERY',r['recovery']['label']),
                         ('VOL',r['flow']['volume_context']),('DIV',r['flow']['divergence_status']),('STATE',r['state'])]:
                by['/'.join((part,pos,k,v))][r['outcome_3']]+=1
    return {k:dict(v) for k,v in sorted(by.items())}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--data-dir',required=True,type=Path);p.add_argument('--out',required=True,type=Path)
    p.add_argument('--fetch',action='store_true');p.add_argument('--fetch-only',action='store_true');run(p.parse_args())
