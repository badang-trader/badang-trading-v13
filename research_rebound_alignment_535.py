"""Fixed nonoverlapping observation windows, not a backtested trading strategy.
Causal frozen band and same-low divergence; OI only if proven at the cutoff.
Latest OI API has limited history; no imputation or backward extrapolation.
"""
import argparse,json,concurrent.futures as cf,urllib.request,urllib.parse,hashlib,time
from collections import Counter,defaultdict
from pathlib import Path
from badang_decision_427 import FRAME_MS,closed_bars
from badang_market_context_517 import candle_index
from badang_level_reaction_519 import level_reactions
from badang_rebound_532 import rebound_context
from badang_oi_direct_516 import parse_history,normalize_history
from badang_rebound_alignment_535 import rebound_alignment
from research_level_strength_replay_534 import prefix

SYMBOLS=('BTCUSDT','ETHUSDT','SOLUSDT','STRKUSDT','XRPUSDT','SUIUSDT','DOGEUSDT','AVAXUSDT','ADAUSDT','LINKUSDT')
START=1798416000000;END=1798538400000 # Dec28 09:00 to Dec29 19:00 KST
FRAMES=('15m','1H','OI-5m','OI-15m','OI-1h')
FOLLOW=3;STRIDE=4
BASE='https://api.bitget.com'

def fetch(path,params):
    for trial in range(2):
        try:
            with urllib.request.urlopen(BASE+path+'?'+urllib.parse.urlencode(params),timeout=25) as resp:d=json.load(resp)
            if d['code']!='00000':raise ValueError(str(d))
            raw=d['data'];return raw,hashlib.sha256(json.dumps(raw,separators=(',',':')).encode()).hexdigest(),d.get('requestTime')
        except Exception:
            if trial:raise
            time.sleep(1.1)

def collect(sym,tf,dest):
    hashes=[]
    if tf.startswith('OI-'):
        d,h,t=fetch('/api/v3/market/open-interest-history',dict(symbol=sym,period=tf[3:]));obj={'data':d,'hashes':[h],'retrieved_ms':t}
    else:
        step=FRAME_MS[tf];before=END+step;rows={}
        for _ in range(4):
            d,h,t=fetch('/api/v2/mix/market/history-candles',dict(symbol=sym,productType='USDT-FUTURES',granularity=tf,limit=200,endTime=before))
            if not d:break
            hashes.append(h);old=min(int(b[0]) for b in d);rows.update({int(b[0]):b for b in d})
            if old<=START-200*step or old>=before:break
            before=old;time.sleep(.15)
        obj={'data':sorted(rows.values(),key=lambda b:int(b[0])),'hashes':hashes,'retrieved_ms':t}
    obj.update(start=START,end=END,symbol=sym,frame=tf)
    (dest/f'{sym}_{tf}.json').write_text(json.dumps(obj))

def forward(raw,tf,asof):
    step=FRAME_MS[tf];idx={int(b[0]):b for b in raw}
    if asof+FOLLOW*step>END:return None
    rows=[idx.get(asof+(i-64)*step) for i in range(64+FOLLOW+1)]
    if any(x is None for x in rows):return None
    bars,_=closed_bars(rows,tf,asof+FOLLOW*step)
    return bars[-FOLLOW:] if bars else None

def outcome(ep,bars):
    lo,hi=ep['lower'],ep['upper'];ref=ep['reference_price']
    if ref>hi:
        return 'BREAK' if any(b[4]<lo for b in bars) else 'HELD' if bars[-1][4]>hi else 'INSIDE'
    return 'RECOVERED' if bars[-1][4]>hi else 'BELOW' if bars[-1][4]<lo else 'INSIDE'

def replay(sym,mode,raw,oi):
    tf='15m' if mode=='scalp' else '1H';step=FRAME_MS[tf];records=[];missing=Counter()
    # Reverse anchor makes the last eligible snapshot exactly three closes before END.
    for asof in range(END-FOLLOW*step,START-1,-STRIDE*step):
        frame={tf:{'exchange':'bitget','candles':prefix(raw,tf,asof)}}
        idx=candle_index(frame,asof)
        if tf not in idx:missing['FRAME_UNVERIFIED']+=1;continue
        norm,checks=normalize_history(oi,asof)
        reactions=level_reactions(frame,idx,norm,mode,asof)
        rb=rebound_context(frame,idx,norm,mode,asof,reactions)
        item={'exchange':'bitget','analysis_as_of_ms':asof,'rebound_532':rb}
        a=rebound_alignment(item,frame,idx,norm,mode,asof)
        if a['status']!='AVAILABLE':
            missing['NO_EPISODE:'+str(rb.get('reason') or a.get('reason'))]+=1;continue
        ep=a['episode'];flow=a['flow'] or {};d=a['divergence']
        assert ep['reference_close_ms']==asof and ep['observed_low_close_ms']<=asof
        if d['observable_close_ms'] is not None:assert d['observable_close_ms']<=asof
        if flow:
            assert flow['start_ms']==ep['observed_low_close_ms'] and flow['end_ms']==asof
            if flow.get('oi_change_pct') is not None:
                key='15m' if mode=='scalp' else '1h'
                assert flow['start_ms'] in norm[key] and flow['end_ms'] in norm[key]
        bars=forward(raw,tf,asof)
        if bars is None:missing['FUTURE_DATA_GAP']+=1;continue
        records.append({'symbol':sym,'mode':mode,'asof_ms':asof,'episode':ep,'state':a['context_state'],
            'price_direction':flow.get('price_direction','UNKNOWN'),'volume_context':flow.get('volume_context','UNKNOWN'),
            'volume_ratio':flow.get('volume_ratio'),'oi_direction':flow.get('oi_direction','UNKNOWN'),
            'oi_change_pct':flow.get('oi_change_pct'),'divergence_status':d['status'],
            'divergence_indicators':d['indicators'],'outcome_3':outcome(ep,bars),'outcome_close_ms':bars[-1][0]+step})
    return records,missing

def summarize(records):
    by=defaultdict(Counter)
    for r in records:
        ep=r['episode'];group='ABOVE_BAND' if ep['position']=='ABOVE' else 'NOT_ABOVE_BAND'
        # Only rising-from-low close cases can test evidence of an actual price rebound.
        if r['price_direction']!='UP':continue
        for partition in (r['mode'],'ALL'):
            for label,key in [('ALL','ALL'),('VOL',r['volume_context']),('OI',r['oi_direction']),('DIV',r['divergence_status']),('CONTEXT',r['state'])]:
                by['/'.join((partition,group,label,key))][r['outcome_3']]+=1
    return {k:dict(v) for k,v in sorted(by.items())}

def main():
    p=argparse.ArgumentParser();p.add_argument('--data-dir',required=True,type=Path);p.add_argument('--out',required=True,type=Path);p.add_argument('--fetch',action='store_true');args=p.parse_args()
    args.data_dir.mkdir(parents=True,exist_ok=True);fails={}
    if args.fetch:
        with cf.ThreadPoolExecutor(max_workers=6) as pool:
            fs={pool.submit(collect,s,t,args.data_dir):(s,t) for s in SYMBOLS for t in FRAMES}
            for f,job in fs.items():
                try:f.result()
                except Exception as exc:fails['/'.join(job)]=str(exc)
    records=[];missing=Counter();sources={}
    for sym in SYMBOLS:
        raw={};oi={}
        for tf in FRAMES:
            k=sym+'_'+tf
            try:
                d=json.loads((args.data_dir/(k+'.json')).read_text())
                if d['start']!=START or d['end']!=END or d['symbol']!=sym or d['frame']!=tf:raise ValueError('source mismatch')
                if tf.startswith('OI-'):
                    # At each replay cutoff normalization is repeated using only completed buckets.
                    rows=parse_history(d['data'],sym,tf[3:],END);oi[tf[3:]]=rows
                    count=len(d['data']['list'])
                else:
                    raw[tf]=d['data'];count=len(raw[tf])
                sources[k]={'count':count,'page_sha256':d['hashes'],'retrieved_ms':d['retrieved_ms']}
            except Exception as exc:fails[k]=str(exc)
        for mode,tf in [('scalp','15m'),('swing','1H')]:
            if tf not in raw:missing['MISSING_CANDLES']+=1;continue
            r,m=replay(sym,mode,raw[tf],oi);records+=r;missing.update(m)
    result={'study':'BADANG 5.35 same-window rebound evidence','start_ms':START,'end_ms':END,
        'symbols':SYMBOLS,'snapshots_planned':len(SYMBOLS)*sum(len(range(END-FOLLOW*FRAME_MS[tf],START-1,-STRIDE*FRAME_MS[tf])) for tf in ('15m','1H')),
        'available_rebound_snapshots':len(records),'missing':dict(missing),'summary':summarize(records),
        'coverage':dict(Counter('OI_AVAILABLE' if r['oi_change_pct'] is not None else 'OI_MISSING' for r in records)),
        'sources':sources,'fetch_failures':fails,'records':records,'no_score_change':True,
        'no_threshold_tuning':True,'not_strategy_backtest':True,'cross_symbol_and_mode_dependence_possible':True,
        'oi_asof_semantics_verified_per_snapshot':True,'outcome_window_bars':FOLLOW,'stride_bars':STRIDE}
    args.out.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':')))
    print(json.dumps({k:v for k,v in result.items() if k not in ('records','sources')},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
