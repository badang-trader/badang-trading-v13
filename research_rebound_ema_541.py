"""Fixed historical observations 5.41; no tuning, OI backfill or returns.
The 5.37 frozen episode and 5.39 same-frame EMA are evaluated at each cutoff.
"""
import argparse,datetime,concurrent.futures as cf,json
from pathlib import Path
from collections import Counter,defaultdict
from badang_decision_427 import FRAME_MS
from badang_market_context_517 import candle_index
from badang_level_reaction_519 import level_reactions
from badang_rebound_532 import rebound_context
from badang_rebound_alignment_535 import rebound_alignment
from badang_rebound_quality_537 import rebound_quality
from badang_rebound_ema_541 import rebound_ema
from badang_ema_context_539 import metrics,_parse_page,METHOD,PERIODS
from research_rebound_quality_537 import fetch,forward,outcome
from research_ema_level_540 import prefix,SYMBOLS
START=int(datetime.datetime(2026,12,6,tzinfo=datetime.timezone.utc).timestamp()*1000)
END=START+7*86400000
MID=START+84*3600000
STRIDE=16;FOLLOW=3;BASE=349;EXT=540
FRAMES=(('scalp','15m'),('swing','1H'))

def collect(sym,tf,dest):
    step=FRAME_MS[tf];cursor=END+step;target=START-(EXT+1)*step;idx={};hashes=[];errors=[]
    for _ in range(12):
        try:
            raw,sha=fetch('/api/v2/mix/market/history-candles',dict(symbol=sym,productType='USDT-FUTURES',granularity=tf,limit=200,endTime=cursor))
            part=_parse_page(raw,tf,cursor)
            if not part:raise ValueError('empty page')
            for t,b in part.items():
                if t in idx and idx[t]!=b:raise ValueError('conflicting duplicate')
                idx[t]=b
            hashes.append(sha);prev=min(part)
            if prev<=target:break
            if prev>=cursor:raise ValueError('no progress')
            cursor=prev
        except Exception as exc:errors.append(str(exc)[:150]);break
    d=dict(symbol=sym,tf=tf,start=START,end=END,rows=sorted(idx.values()),hashes=hashes,errors=errors)
    (dest/f'{sym}_{tf}.json').write_text(json.dumps(d,separators=(',',':')))
    return sym,tf,len(idx),errors

def calculate(sym,mode,tf,asof,series,direct=None,normalized=None):
    # series: already checked exact contiguous prefix, only disposable row after last close.
    raw,bars=series;step=FRAME_MS[tf]
    frame={tf:{'symbol':sym,'exchange':'bitget','candles':raw[-(BASE+1):]}}
    idx=candle_index(frame,asof)
    if tf not in idx:return None,'FRAME_UNVERIFIED'
    direct=direct or {};normalized=normalized or {}
    r=level_reactions(frame,idx,direct,mode,asof);rb=rebound_context(frame,idx,normalized,mode,asof,r)
    item={'symbol':sym,'exchange':'bitget','mode':mode,'analysis_as_of_ms':asof,'rebound_532':rb,'level_reaction_519':r}
    item['rebound_alignment_535']=rebound_alignment(item,frame,idx,normalized,mode,asof)
    item['rebound_quality_537']=q=rebound_quality(item,frame,mode,asof)
    if q['status']!='AVAILABLE':return None,'EPISODE:'+str(rb.get('reason') or q.get('reason'))
    # Exact history equivalent to 5.39 on 1H/15m with 349+191 closed bars.
    em={'version':'5.39','status':'AVAILABLE','source_exchange':'bitget','symbol':sym,'as_of_ms':asof,
        'used_in_score':False,'entry_gate_changed':False,'order_authorized':False,'is_probability':False,
        'method':METHOD,'periods':list(PERIODS),'target_closed_bars':EXT,
        'frames':{tf:{'status':'AVAILABLE','timeframe':tf,'reference_close_ms':bars[-1][0]+step,
                'reference_price':bars[-1][4],'first_open_ms':bars[0][0],'closed_bar_count':len(bars),
                'base_closed_count':min(BASE,len(bars)),'added_count':max(len(bars)-BASE,0),'pages':1,**metrics(bars)}}}
    item['ema_context_539']=em
    v=rebound_ema(item,frame,mode,asof)
    if v['status']!='AVAILABLE':return None,'EMA:'+v['reason']
    assert v['episode']['reference_close_ms']==bars[-1][0]+step
    assert v['episode']['observed_low_close_ms']<=v['episode']['reference_close_ms']<=asof
    return {'quality':q,'context':v},None

def summarize(records):
    by=defaultdict(Counter)
    # Compare on same price position and only real upward recovery; don't pool
    # separate modes or market conditions when claiming anything predictive.
    for r in records:
        v=r['context'];f=v['flow'];pos=v['episode']['position'];a=v['ema'].get('20',{})
        if f['price_direction']!='UP':continue
        vol=f['volume_context'];tran=a.get('transition','UNKNOWN')
        for part in ('ALL',r['split'],r['mode']):
            for axis,group in [('ALL','ALL'),('EMA20',tran),('EMA20_DIRECTION',a.get('direction','UNKNOWN')),
                            ('VOL',vol),('EMA20_VOL',tran+'/'+vol),('LOW_BAND','YES' if v['low_band_periods'] else 'NO'),
                            ('RECOVERY',r['quality']['recovery']['label'])]:
                by['/'.join((part,pos,axis,group))][r['outcome']]+=1
    return {k:dict(v) for k,v in sorted(by.items())}
def main():
    p=argparse.ArgumentParser();p.add_argument('--data-dir',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--fetch',action='store_true');a=p.parse_args()
    a.data_dir.mkdir(parents=True,exist_ok=True)
    if a.fetch:
        with cf.ThreadPoolExecutor(max_workers=5) as pool:
            for res in pool.map(lambda st:collect(*st,a.data_dir),[(s,t) for s in SYMBOLS for _,t in FRAMES]):print(res,flush=True)
    records=[];missing=Counter();sources={};planned=0
    for sym in SYMBOLS:
        for mode,tf in FRAMES:
            step=FRAME_MS[tf]
            ts=[t for t in range(START,END-FOLLOW*step+1,STRIDE*step) if not t<MID<t+FOLLOW*step]
            planned+=len(ts)
            d=json.loads((a.data_dir/f'{sym}_{tf}.json').read_text())
            if (d['symbol'],d['tf'],d['start'],d['end'])!=(sym,tf,START,END):raise ValueError('source mismatch')
            idx={int(b[0]):b for b in d['rows']};sources[sym+'/'+tf]={'count':len(idx),'hashes':d['hashes'],'errors':d['errors']}
            for t in ts:
                series=prefix(idx,tf,t,EXT)
                if not series:missing['EXACT_HISTORY_MISSING']+=1;continue
                v,why=calculate(sym,mode,tf,t,series)
                if v is None:missing[why]+=1;continue
                assert v['context']['flow']['oi_direction']=='UNKNOWN'
                future=forward(d['rows'],tf,t,MID if t<MID else END)
                if not future:missing['FUTURE_GAP']+=1;continue
                records.append({'symbol':sym,'mode':mode,'split':'A' if t<MID else 'B','cutoff_ms':t,
                                **v,'outcome':outcome(v['quality']['episode'],future),'outcome_close_ms':future[-1][0]+step})
    out={'version':'5.41','study':'fixed historical same-window EMA20 and volume observation','start_ms':START,'mid_ms':MID,'end_ms':END,
         'stride_bars':STRIDE,'follow_bars':FOLLOW,'base_closed_bars':BASE,'ema_closed_bars':EXT,
         'planned':planned,'available':len(records),'missing':dict(missing),'sources':sources,'records':records,'summary':summarize(records),
         'historical_oi_not_available':True,'no_score_change':True,'not_a_strategy_backtest':True,'no_threshold_tuning':True,
         'period_not_claimed_independent_of_all_prior_studies':True,'cross_market_and_mode_dependence_possible':True}
    a.out.write_text(json.dumps(out,separators=(',',':'),ensure_ascii=False))
    print('planned',planned,'available',len(records),'missing',dict(missing),flush=True)
    for k,v in out['summary'].items():
        if k.startswith('ALL/'):print(k,v)
if __name__=='__main__':main()
