"""Fixed historical observations of exact 5.38 bands and 5.39 EMA overlap.
No score tuning, prediction, order or strategy return. Every band is retained.
"""
import argparse, concurrent.futures as cf, json, math, datetime
from pathlib import Path
from collections import Counter,defaultdict
from badang_decision_427 import FRAME_MS,closed_bars,structure_review
from badang_reversal_path import reversal_path
from badang_level_rank_538 import level_rank
from badang_ema_context_539 import metrics,_overlaps,_parse_page
from research_rebound_quality_537 import fetch
from research_level_strength_replay_534 import observe
SYMBOLS=('BTCUSDT','ETHUSDT','SOLUSDT','STRKUSDT','XRPUSDT','SUIUSDT')
FRAMES=('1H','4H','1D')
START=int(datetime.datetime(2026,12,19,tzinfo=datetime.timezone.utc).timestamp()*1000)
END=START+7*86400000
SPLIT=START+84*3600000
BASE={'1H':349,'4H':349,'1D':269}
EXT={'1H':540,'4H':540,'1D':449}
STRIDE=12;HORIZON=8;FOLLOW=3
def collect(sym,tf,dest):
    step=FRAME_MS[tf];cursor=END+step;target=START-(EXT[tf]+1)*step
    idx={};hashes=[];errors=[]
    for _ in range(12):
        try:
            part,sha=fetch('/api/v2/mix/market/history-candles',dict(symbol=sym,productType='USDT-FUTURES',granularity=tf,limit=200,endTime=cursor))
            if not part:raise ValueError('empty page')
            parsed=_parse_page(part,tf,cursor)
            for t,b in parsed.items():
                if t in idx and idx[t]!=b:raise ValueError('conflicting duplicate')
                idx[t]=b
            hashes.append(sha)
            old=min(parsed)
            if old<=target:break
            if old>=cursor:raise ValueError('no progress')
            cursor=old
        except Exception as e:
            errors.append(str(e)[:180]);break
    out={'symbol':sym,'tf':tf,'rows':sorted(idx.values()),'hashes':hashes,'errors':errors}
    (dest/f'{sym}_{tf}.json').write_text(json.dumps(out))
    return sym,tf,len(idx),errors
def prefix(idx,tf,asof,count):
    step=FRAME_MS[tf];offset=16*3600000 if tf=='1D' else 0
    slot=(asof-offset)//step*step+offset
    rows=[idx.get(slot-j*step) for j in range(count,0,-1)]
    if any(b is None for b in rows):return None
    last=rows[-1][4]
    rows.append([slot,last,last,last,last,0])
    bars,_=closed_bars(rows,tf,asof)
    return (rows,bars) if bars else None
def distance_bucket(d):
    return '0-1ATR' if d<=1 else '1-3ATR' if d<=3 else '3+ATR'
def replay(sym,raw):
    records=[];miss=Counter();step=FRAME_MS['1H']
    for asof in range(START,END-(HORIZON+FOLLOW)*step+1,STRIDE*step):
        partial={tf:prefix(raw[tf],tf,asof,EXT[tf]) for tf in FRAMES}
        if not all(partial.values()):miss['MISSING_EXTENDED_HISTORY']+=1;continue
        frame={tf:{'exchange':'bitget','symbol':sym,'candles':partial[tf][0][-(BASE[tf]+1):]} for tf in FRAMES}
        st={tf:structure_review(v['candles'],tf,asof) for tf,v in frame.items()}
        if any(s.get('status')!='OK' for s in st.values()):miss['STRUCTURE_UNVERIFIED']+=1;continue
        ref=st['1H']['last_closed_price']
        item={'symbol':sym,'exchange':'bitget','analysis_as_of_ms':asof,'structure_427':st,'analysis_reference_price':ref}
        item['reversal_path_514']=path=reversal_path(item,frame,'swing',asof)
        item['level_rank_538']=rank=level_rank(item,frame,'swing',asof)
        if rank['status']!='AVAILABLE' or not rank['complete_coverage'] or rank['reference_close_ms']!=asof:
            miss['RANK_UNAVAILABLE']+=1;continue
        ctx={tf:{'status':'AVAILABLE','reference_close_ms':bars[-1][0]+FRAME_MS[tf],**metrics(bars)} for tf,(_,bars) in partial.items()}
        match=_overlaps(item,ctx).get('paths',{})
        later=prefix(raw['1H'],'1H',asof+(HORIZON+FOLLOW)*step,64+HORIZON+FOLLOW)
        if not later:miss['OUTCOME_GAP']+=1;continue
        future=later[1][-(HORIZON+FOLLOW):]
        assert future[0][0]==asof
        for side,g in rank['groups'].get('paths',{}).items():
            zones=match.get(side)
            if zones is None or len(zones)!=len(g['zones']):miss['OVERLAP_UNVERIFIED']+=1;continue
            for z,m in zip(g['zones'],zones):
                if z['position']!='EXPECTED_SIDE':miss[z['position']]+=1;continue
                assert z['first_known_ms'] is None or z['first_known_ms']<=asof
                assert all(v['reference_close_ms']<=asof for v in m['matches'])
                atr=path['atr14_wilder'];dist=max(z['low']-ref,ref-z['high'],0)/atr
                o=observe(z,ref,'1H',future,HORIZON,atr)
                slope=[ctx[v['frame']]['values'][str(v['period'])]['slope_5bar_pct'] for v in m['matches']]
                directions={('ALIGNED' if (s>0 if side=='SUPPORT' else s<0) else 'OPPOSED' if s!=0 else 'FLAT') if s is not None else 'UNKNOWN' for s in slope}
                records.append({'symbol':sym,'cutoff_ms':asof,'split':'A' if asof<SPLIT else 'B','side':side,'ordinal':z['ordinal'],'grade':z['grade'],'band':[z['low'],z['high']],'distance_atr':dist,'distance_bucket':distance_bucket(dist),'overlap':bool(m['matches']),'matches':m['matches'],'slope_context':sorted(directions),**o})
    return records,miss
def summarize(records):
    by=defaultdict(Counter)
    for r in records:
        overlap='YES' if r['overlap'] else 'NO'
        for dims in [('ALL',),('SIDE',r['side']),('SPLIT',r['split']),('DISTANCE',r['distance_bucket']),('GRADE',r['grade']),('SIDE_DISTANCE',r['side'],r['distance_bucket']),('SIDE_DISTANCE_GRADE',r['side'],r['distance_bucket'],r['grade'])]:
            by['/'.join((*dims,overlap))][r['status']]+=1
    return {k:dict(v) for k,v in sorted(by.items())}
def main():
    p=argparse.ArgumentParser();p.add_argument('--data-dir',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--fetch',action='store_true');a=p.parse_args()
    a.data_dir.mkdir(parents=True,exist_ok=True)
    if a.fetch:
        with cf.ThreadPoolExecutor(max_workers=5) as pool:
            for result in pool.map(lambda st:collect(*st,a.data_dir),[(s,t) for s in SYMBOLS for t in FRAMES]):print(result,flush=True)
    records=[];missing=Counter();sources={}
    for s in SYMBOLS:
        raw={}
        for t in FRAMES:
            d=json.loads((a.data_dir/f'{s}_{t}.json').read_text())
            if d['symbol']!=s or d['tf']!=t:raise ValueError('source mismatch')
            raw[t]={int(b[0]):b for b in d['rows']};sources[s+'/'+t]={'count':len(d['rows']),'page_sha256':d['hashes'],'errors':d['errors']}
        r,m=replay(s,raw);records+=r;missing.update(m)
    out={'study':'5.40 fixed EMA overlap observation','start_ms':START,'end_ms':END,'split_ms':SPLIT,'symbols':SYMBOLS,'frames':FRAMES,'base_closed_count':BASE,'ema_closed_count':EXT,'stride_hours':STRIDE,'horizon_hours':HORIZON,'follow_bars':FOLLOW,'summary':summarize(records),'missing':dict(missing),'sources':sources,'records':records,'score_changed':False,'no_threshold_tuning':True,'not_a_strategy_backtest':True,'sample_period_not_independent_of_all_prior_studies':True,'multiple_bands_and_markets_dependent':True}
    a.out.write_text(json.dumps(out,separators=(',',':'),ensure_ascii=False))
    print('records',len(records),'missing',dict(missing),flush=True)
    for k,v in out['summary'].items():
        if not k.startswith('SIDE_DISTANCE_GRADE'):print(k,v)
if __name__=='__main__':main()
