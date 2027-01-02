"""Fixed-window Bitget reversal-band observation study, not a trading backtest.
Uses shipped 5.33 grade and price path from causal closed-bar prefixes. No tuning.
Nearest band is primary, evidence-ranked band is separately reported; pairing
does not make the samples independent. No orders, fees or profit assumptions.
"""
import argparse,concurrent.futures as cf,hashlib,json,time,urllib.request,urllib.parse
from collections import Counter,defaultdict
from pathlib import Path
from badang_decision_427 import FRAME_MS,closed_bars,structure_review
from badang_reversal_path import reversal_path
from badang_level_strength_533 import level_strength,FRAMES

SYMBOLS=('BTCUSDT','ETHUSDT','SOLUSDT','STRKUSDT','XRPUSDT','SUIUSDT')
START=1798243200000 # 2026-12-26 00:00 UTC
END=1798416000000   # 2026-12-28 00:00 UTC, exclusive outcome ceiling
FRAMES_ALL=('5m','15m','30m','1H','4H','1D')
# Each evaluation and follow-up fits before the next evaluation in that same symbol/mode.
PLAN={'scalp':(18,12),'swing':(12,8)}
FOLLOW=3

def collect(sym,tf,dest):
    step=FRAME_MS[tf];before=END+step;rows={};hashes=[];errors=[]
    target=START-(100 if tf=='1D' else 210)*step
    for _ in range(10):
        q=urllib.parse.urlencode(dict(symbol=sym,productType='USDT-FUTURES',granularity=tf,limit=200,endTime=before))
        for trial in range(2):
            try:
                with urllib.request.urlopen('https://api.bitget.com/api/v2/mix/market/history-candles?'+q,timeout=25) as resp:
                    data=json.load(resp)
                if data.get('code')!='00000':raise ValueError(str(data))
                part=data['data'];break
            except Exception as exc:
                if trial==1:errors.append(str(exc));part=[]
                else:time.sleep(1.2)
        if not part:break
        hashes.append(hashlib.sha256(json.dumps(part,separators=(',',':')).encode()).hexdigest())
        old=min(int(b[0]) for b in part)
        rows.update({int(b[0]):b for b in part})
        if old<=target or old>=before:break
        before=old
        time.sleep(.2)
    path=dest/f'{sym}_{tf}.json'
    path.write_text(json.dumps({'rows':sorted(rows.values(),key=lambda b:int(b[0])),'hashes':hashes,'errors':errors,'end':END,'start':START}))
    return str(path)

def prefix(raw,tf,asof):
    # Mask disposable row: its historical OHLCV would contain later information.
    rows=sorted((b for b in raw if int(b[0])<=asof),key=lambda b:int(b[0]))[-201:]
    if len(rows)<65:return []
    last=rows[-2][4]
    return rows[:-1]+[[rows[-1][0],last,last,last,last,0]]

def future_rows(raw,tf,asof,count):
    step=FRAME_MS[tf];idx={int(b[0]):b for b in raw}
    rows=[idx.get(asof+i*step) for i in range(count+1)]
    if any(b is None for b in rows) or asof+count*step>END:return None
    # Validate all future bars using the same integrity check, with a prior warmup.
    # Only the independently selected look-forward rows will be used for outcomes.
    first=asof-64*step
    check=[idx.get(first+i*step) for i in range(64+count+1)]
    if any(b is None for b in check):return None
    bars,_=closed_bars(check,tf,asof+count*step)
    return bars[-count:] if bars else None

def observe(zone,ref,tf,forward,horizon,atr):
    """First touch within horizon, then exactly FOLLOW later closes.
    GAP is separate. Any close through the far boundary counts as a break,
    even if price subsequently recovers. Intrabar sequencing never inferred.
    """
    low,high=zone['low'],zone['high'];side=zone['side'];step=FRAME_MS[tf]
    if side not in ('SUPPORT','RESISTANCE') or not low<high or not atr>0:return {'status':'UNAVAILABLE'}
    sign=1 if side=='SUPPORT' else -1
    def pos(p):return (1 if p>high else -1 if p<low else 0)*sign
    if pos(ref)!=1 or len(forward)<horizon+FOLLOW:return {'status':'UNAVAILABLE'}
    for i,b in enumerate(forward[:horizon]):
        touch=b[3]<=high and b[2]>=low
        if not touch:
            if pos(b[4])==-1:return {'status':'GAP_ACROSS','event_close_ms':b[0]+step}
            continue
        later=forward[i+1:i+1+FOLLOW]
        assert len(later)==FOLLOW
        closes=[pos(c[4]) for c in [b]+later]
        state='BREAK_CLOSE' if -1 in closes else 'HELD_AT_3' if closes[-1]==1 else 'INSIDE_AT_3'
        # These are ranges after first touch candle CLOSE, not executable returns.
        movement=[sign*(p-b[4])/atr for c in later for p in (c[2],c[3])]
        return {'status':state,'touch_close_ms':b[0]+step,'evaluation_close_ms':later[-1][0]+step,
                'first_touch_position':closes[0],'mfe_after_touch_atr':round(max([0]+movement),6),
                'mae_after_touch_atr':round(max([0]+[-m for m in movement]),6)}
    return {'status':'UNTOUCHED'}

def replay(sym,mode,raw):
    base=FRAMES[mode][0];step=FRAME_MS[base];stride,horizon=PLAN[mode];records=[];miss=Counter()
    for asof in range(START,END-(horizon+FOLLOW)*step+1,stride*step):
        frame={tf:{'exchange':'bitget','candles':prefix(raw[tf],tf,asof)} for tf in FRAMES[mode]}
        structures={tf:structure_review(v['candles'],tf,asof) for tf,v in frame.items()}
        if any(v.get('status')!='OK' for v in structures.values()):
            miss['FRAME_UNVERIFIED']+=1;continue
        ref=structures[base]['last_closed_price']
        item={'exchange':'bitget','analysis_as_of_ms':asof,'structure_427':structures,'analysis_reference_price':ref}
        item['reversal_path_514']=r=reversal_path(item,frame,mode,asof)
        l=level_strength(item,frame,mode,asof)
        if l['status']!='AVAILABLE' or not l['complete_coverage']:
            miss[l.get('reason') or 'PARTIAL']+=1;continue
        assert l['reference_close_ms']==asof and l['reference_price']==ref
        forward=future_rows(raw[base],base,asof,horizon+FOLLOW)
        if forward is None:miss['FUTURE_DATA_GAP']+=1;continue
        for side,s in l['sides'].items():
            for selection in ('nearest','best'):
                z=s[selection]
                if not z:miss[selection.upper()+'_MISSING']+=1;continue
                assert z['first_known_ms'] is None or z['first_known_ms']<=asof
                assert z['last_reaction_ms'] is None or z['last_reaction_ms']<=asof
                o=observe(z,ref,base,forward,horizon,r['atr14_wilder'])
                records.append({'symbol':sym,'mode':mode,'cutoff_ms':asof,'side':side,'selection':selection,
                    'grade':z['grade'],'distance_pct':z['distance_pct'],'band':[z['low'],z['high']],
                    'distance_atr':max(z['low']-ref,ref-z['high'],0)/r['atr14_wilder'],
                    'same_as_nearest':bool(s['nearest'] and s['nearest']['low']==z['low'] and s['nearest']['high']==z['high']),
                    **o})
    return records,miss

def summarize(records):
    by=defaultdict(Counter)
    for r in records:
        for key in ((r['selection'],'ALL',r['grade']),(r['selection'],r['mode'],r['grade'])):
            by['/'.join(key)][r['status']]+=1
    return {k:dict(v) for k,v in sorted(by.items())}

def main():
    p=argparse.ArgumentParser();p.add_argument('--data-dir',required=True,type=Path);p.add_argument('--out',required=True,type=Path);p.add_argument('--fetch',action='store_true');args=p.parse_args()
    args.data_dir.mkdir(parents=True,exist_ok=True)
    if args.fetch:
        with cf.ThreadPoolExecutor(max_workers=6) as pool:list(pool.map(lambda a:collect(*a,args.data_dir),[(s,t) for s in SYMBOLS for t in FRAMES_ALL]))
    records=[];missing=Counter();sources={};failures={}
    for sym in SYMBOLS:
        raw={}
        for tf in FRAMES_ALL:
            name=f'{sym}_{tf}'
            try:
                d=json.loads((args.data_dir/(name+'.json')).read_text())
                if d['start']!=START or d['end']!=END:raise ValueError('date mismatch')
                raw[tf]=d['rows']
                sources[name]={'count':len(d['rows']),'page_sha256':d['hashes'],'errors':d['errors']}
            except Exception as exc:failures[name]=str(exc)
        for mode in FRAMES:
            if not all(tf in raw for tf in FRAMES[mode]):missing['MISSING_FETCH']+=1;continue
            rows,miss=replay(sym,mode,raw);records+=rows;missing.update(miss)
    result={'study':'BADANG 5.34 frozen band forward observation','start_ms':START,'end_ms':END,'symbols':SYMBOLS,
        'plan':PLAN,'follow_bars':FOLLOW,'history_prefix_max_closed_bars':200,
        'summary':summarize(records),'missing':dict(missing),'sources':sources,'fetch_failures':failures,'records':records,
        'score_changed':False,'not_a_strategy_backtest':True,'no_training_or_threshold_tuning':True,
        'cross_market_and_mode_dependence_possible':True,'near_and_best_can_overlap':True,
        'sample_period_not_claimed_independent_of_previous_research':True}
    args.out.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':')))
    print(json.dumps({k:v for k,v in result.items() if k not in ('records','sources')},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
