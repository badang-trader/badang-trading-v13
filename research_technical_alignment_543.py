"""Fixed Dec 26-29 UTC causal synchronization audit. Not a trading backtest."""
import argparse, concurrent.futures as cf, datetime, json
from collections import Counter
from pathlib import Path
from badang_decision_427 import FRAME_MS, structure_review
from badang_wave_timeline_542 import chart_frame
from badang_technical_alignment_543 import frame_alignment, RATIOS
from research_ema_level_540 import prefix, _parse_page
from research_rebound_quality_537 import fetch
SYMBOLS=('BTCUSDT','ETHUSDT','SOLUSDT','STRKUSDT','XRPUSDT','SUIUSDT')
FRAMES=('15m','1H')
START=int(datetime.datetime(2026,12,26,tzinfo=datetime.timezone.utc).timestamp()*1000)
END=START+3*86400000
def collect(s,t,dest):
    step=FRAME_MS[t];cursor=END+step;target=START-350*step;idx={};hashes=[]
    for _ in range(7):
        part,h=fetch('/api/v2/mix/market/history-candles',dict(symbol=s,productType='USDT-FUTURES',granularity=t,limit=200,endTime=cursor))
        parsed=_parse_page(part,t,cursor)
        for k,v in parsed.items():
            if k in idx and idx[k]!=v:raise ValueError('conflicting duplicate')
            idx[k]=v
        hashes.append(h);old=min(parsed)
        if old<=target:break
        if old>=cursor:raise ValueError('no progress')
        cursor=old
    (dest/f'{s}_{t}.json').write_text(json.dumps(dict(symbol=s,tf=t,rows=sorted(idx.values()),hashes=hashes)))
def run(dest,out,do_fetch):
    dest.mkdir(exist_ok=True,parents=True);sources={};counts=Counter();frames=Counter();examples=[]
    if do_fetch:
        with cf.ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(lambda p:collect(*p,dest),[(s,t) for s in SYMBOLS for t in FRAMES]))
    for s in SYMBOLS:
        for tf in FRAMES:
            step=FRAME_MS[tf];d=json.loads((dest/f'{s}_{tf}.json').read_text());assert (d['symbol'],d['tf'])==(s,tf)
            idx={int(b[0]):b for b in d['rows']};sources[s+'/'+tf]={'rows':len(idx),'hashes':d['hashes']}
            old=None
            for t in range(START,END,4*step):
                counts['planned']+=1
                v=prefix(idx,tf,t,349)
                if not v:counts['missing']+=1;old=None;continue
                raw,bars=v;rec={'exchange':'bitget','symbol':s,'candles':raw}
                st=structure_review(raw,tf,t);wave=chart_frame(rec,st,tf,s,t)
                a=frame_alignment(rec,st,wave,tf,s,t)
                if a['status']!='AVAILABLE':counts['unavailable']+=1;old=None;continue
                counts['available']+=1;frames[tf]+=1
                assert a['reference_close_ms']==t and a['reference_price']==idx[t-step][4]
                z=a['fibonacci']
                if z['status']=='AVAILABLE':
                    counts['fib_available']+=1;counts['fib_'+z['direction']]+=1
                    assert [z['origin'],z['end']]==wave['confirmed_points'][-2:]
                    for l,r in zip(z['levels'],RATIOS):
                        assert l['ratio']==r and l['price']==z['end']['price']-(z['end']['price']-z['origin']['price'])*r
                    counts['origin_'+z['origin_status']]+=1
                    counts['end_extended']+=z['end_extended']
                    if old and old.get('status')=='AVAILABLE' and old['end']['open_ms']==z['end']['open_ms'] and old['origin']['open_ms']==z['origin']['open_ms']:
                        counts['same_anchors']+=1
                        assert old['levels']==z['levels']
                        if old['current_retracement']!=z['current_retracement']:counts['same_anchors_changed_position']+=1
                else:counts['fib_unavailable']+=1
                old=z
                counts['opposing_evidence']+=a['opposing_evidence']
                for q in a['divergences']:
                    if q['status']=='UNAVAILABLE':counts['missing_same_kind_pair']+=1;continue
                    assert q['latest']['confirmed_close_ms']<=t and q['prior']['open_ms']<q['latest']['open_ms']
                    assert q['latest']['price']==idx[q['latest']['open_ms']][3 if q['direction']=='UP' else 2]
                    for k in q['indicators']:
                        counts['div_'+k['indicator']+'_'+k['status']]+=1
                        if k['status']=='UNBROKEN':
                            counts['div_active']+=1
                            counts['div_active_previous_turn']+=not q['is_latest_turn']
                        if k['status']=='BROKEN' and len(examples)<8:
                            examples.append({'symbol':s,'timeframe':tf,'asof':t,'direction':q['direction'],'indicator':k['indicator'],'pivot':q['latest'],'breached_extreme':q['post_pivot_extreme']})
                # Disposable forming row may contain arbitrary valid OHLCV: never influence evidence.
                altered=raw[:-1]+[[t,1,999999,.000001,5,999999]]
                assert frame_alignment(dict(rec,candles=altered),st,wave,tf,s,t)==a
                counts['forming_bar_invariance']+=1
    payload={'version':'5.43','study':'causal shared pivot evidence; not predictive accuracy','start_ms':START,'end_exclusive_ms':END,'stride_bars':4,
             'counts':dict(counts),'frames':dict(frames),'sources':sources,'examples':examples,'score_changed':False}
    out.write_text(json.dumps(payload,ensure_ascii=False,separators=(',',':')));print(json.dumps(dict(counts),indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--data-dir',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--fetch',action='store_true');a=p.parse_args();run(a.data_dir,a.out,a.fetch)
