"""Actual captured OI as of availability, paired with exact Bitget closed candles.

Audit coverage/consistency only. Capture-time and unique frame/window counts
are both retained; overlapping captures are not independent trading outcomes.
"""
import argparse,concurrent.futures as cf,json
from collections import Counter
from pathlib import Path
from badang_oi_archive_536 import load_archive,verified_capture,augment,SYMBOLS
from badang_decision_427 import FRAME_MS,structure_review
from badang_wave_timeline_542 import wave_timeline
from badang_technical_alignment_543 import technical_alignment
from badang_ema_context_539 import ema_context,_parse_page
from badang_market_balance_544 import market_balance
from research_rebound_quality_537 import fetch
from research_ema_level_540 import prefix
FRAMES=('15m','1H')
CAPTURE_CEILING_MS=1798562502248  # freeze this audit across later archive appends
def collect(s,tf,dest,earliest,latest):
    step=FRAME_MS[tf];cursor=latest//step*step;target=earliest//step*step-550*step
    path=dest/f'{s}_{tf}.json';idx={};hashes=[]
    # Optional existing verified raw pages, preserved provenance hashes.
    if path.exists():
        x=json.loads(path.read_text());assert (x['symbol'],x['tf'])==(s,tf)
        idx={int(b[0]):tuple(b) for b in x['rows']};hashes=x['hashes']
    for _ in range(5):
        if idx and min(idx)<=target and all(t in idx for t in range(target,latest//step*step,step)):break
        part,h=fetch('/api/v2/mix/market/history-candles',dict(symbol=s,productType='USDT-FUTURES',granularity=tf,limit=200,endTime=cursor));parsed=_parse_page(part,tf,cursor)
        for k,v in parsed.items():
            if k in idx and idx[k]!=v:raise ValueError('conflicting duplicate')
            idx[k]=v
        hashes.append(h);old=min(parsed)
        if min(idx)<=target and all(t in idx for t in range(target,latest//step*step,step)):break
        if old>=cursor:raise ValueError('no progress')
        cursor=old
    path.write_text(json.dumps(dict(symbol=s,tf=tf,rows=sorted(idx.values()),hashes=hashes)))
def run(archive,dest,out,do_fetch):
    a=load_archive(archive);caps=[c for c in a['captures'] if c['available_ms']<=CAPTURE_CEILING_MS];a=dict(a,captures=caps);earliest=min(c['available_ms'] for c in caps);latest=max(c['available_ms'] for c in caps)
    dest.mkdir(exist_ok=True,parents=True)
    if do_fetch:
        with cf.ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(lambda p:collect(*p,dest,earliest,latest),[(s,t) for s in SYMBOLS for t in FRAMES]))
    src={};raw={};counts=Counter();unique={};examples=[]
    for s in SYMBOLS:
        for tf in FRAMES:
            d=json.loads((dest/f'{s}_{tf}.json').read_text());assert (d['symbol'],d['tf'])==(s,tf)
            raw[s,tf]={int(b[0]):b for b in d['rows']};src[s+'/'+tf]={'rows':len(d['rows']),'hashes':d['hashes']}
    for cap in caps:
        asof=cap['available_ms'];s=cap['symbol'];direct=verified_capture(cap);merged,_=augment(direct,a,s,asof)
        counts['captures']+=1
        for tf,mode in [('15m','scalp'),('1H','swing')]:
            counts['planned']+=1;step=FRAME_MS[tf];idx=raw[s,tf]
            v=prefix(idx,tf,asof,349);ext=prefix(idx,tf,asof,540)
            if not v or not ext:counts['missing_history']+=1;continue
            rec={'exchange':'bitget','symbol':s,'candles':v[0]};frame={tf:rec}
            st=structure_review(v[0],tf,asof);x={'symbol':s,'exchange':'bitget','analysis_as_of_ms':asof,'structure_427':{tf:st}}
            x['wave_timeline_542']=wave_timeline(x,frame,mode,asof)
            x['technical_alignment_543']=technical_alignment(x,frame,mode,asof)
            def fetcher(symbol,t,cursor):
                assert (symbol,t)==(s,tf)
                return [b for b in ext[1] if cursor-200*step<b[0]<=cursor][::-1]
            x['ema_context_539']=ema_context(x,frame,mode,asof,fetcher)
            z=market_balance(x,frame,mode,asof,direct,merged)['frames'][tf]
            if z['status']!='AVAILABLE':counts['unavailable']+=1;continue
            counts['available']+=1;counts['ema_available']+=z['ema']['status']=='AVAILABLE';counts['opposing_evidence']+=z['opposing_evidence']
            end=z['reference_close_ms'];assert z['reference_price']==idx[end-step][4] and end<=asof
            key=(s,tf,end); # repeated capture-time observations can differ in OI coverage, never label as independent
            unique.setdefault(key,{'available_oi':set(),'conflict':False})
            unique[key]['conflict']|=z['opposing_evidence']
            for i,w in enumerate(z['windows']):
                n=(1,4)[i];counts['windows']+=1
                assert w['start_ms']==end-n*step and w['end_ms']==end and w['price_frame']==tf
                p0=idx[w['start_ms']-step][4];p1=idx[end-step][4]
                assert w['price_change_pct']==round((p1/p0-1)*100,5)
                baseline=[idx[t-step][5] for t in range(w['start_ms']-19*step,w['start_ms']+step,step)]
                vol=[idx[t-step][5] for t in range(w['start_ms']+step,end+step,step)]
                if sum(baseline)>0:assert w['volume_ratio']==round((sum(vol)/n)/(sum(baseline)/20),5)
                oi=w['oi'];counts['oi_'+(oi['evidence']['source'] if oi['status']=='AVAILABLE' else oi['reason'])]+=1
                if oi['status']=='AVAILABLE':
                    ev=oi['evidence'];p=ev['source_period'];src_series=direct[p] if ev['source']=='DIRECT' else merged[p]
                    assert ev['start_oi']==src_series[w['start_ms']] and ev['end_oi']==src_series[end]
                    assert w['oi_change_pct']==round((ev['end_oi']/ev['start_oi']-1)*100,5)
                    unique[key]['available_oi'].add(n)
                else:assert w['oi_change_pct'] is None
                if len(examples)<10 and oi['status']=='UNAVAILABLE':
                    examples.append({'symbol':s,'tf':tf,'asof':asof,'end':end,'n':n,'reason':oi['reason'],'latest_compatible_end_ms':oi['latest_compatible_end_ms']})
            altered=v[0][:-1]+[[end,1,999999,.000001,5,999999]]
            assert market_balance(x,{tf:dict(rec,candles=altered)},mode,asof,direct,merged)['frames'][tf]==z
            counts['forming_bar_invariance']+=1
    counts['unique_symbol_frame_closes']=len(unique)
    counts['unique_windows_with_oi']=sum(len(v['available_oi']) for v in unique.values())
    counts['unique_opposing_frames']=sum(v['conflict'] for v in unique.values())
    payload={'version':'5.44','study':'capture-time alignment and coverage, not prediction','archive_capture_count':len(caps),'earliest_available_ms':earliest,'latest_available_ms':latest,
             'counts':dict(counts),'sources':src,'examples':examples,'score_changed':False}
    out.write_text(json.dumps(payload,separators=(',',':'))); print(json.dumps(counts,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--archive',type=Path,required=True);p.add_argument('--data-dir',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--fetch',action='store_true')
    q=p.parse_args();run(q.archive,q.data_dir,q.out,q.fetch)
