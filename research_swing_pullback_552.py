"""5.52 fixed retrospective swing continuation/pullback audit.

Separate from the frozen 5.51 prospective cohort. All observation windows are
chosen in code before historical outcome retrieval; they predate 5.50 and
5.46, but may overlap older project research. Not an independent forward test.
No live settings, scores or trades.
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean, median
from badang_decision_427 import FRAME_MS, structure_review
from badang_ema_context_539 import _parse_page
from research_swing_alignment_550 import SYMBOLS,FRAMES,HOUR,DAY,HISTORY,HORIZONS,boundary,prefix,relation,digest,ms
from research_swing_prospective_551 import enrich,evaluate,write_gz,read_gz,now

PERIODS={'A':(ms('2026-11-03'),ms('2026-11-10')),
         'B':(ms('2026-11-20'),ms('2026-11-27')),
         'C':(ms('2026-12-01'),ms('2026-12-08'))}
PROTOCOL={'version':'5.52','kind':'fixed retrospective paired pullback study (not prospective or independent of all older studies)',
          'periods_utc_ms':{k:list(v) for k,v in PERIODS.items()},'symbols':list(SYMBOLS),'frames':list(FRAMES),
          'history_bars':HISTORY,'stride_hours':24,'horizons_hours':list(HORIZONS),'wait_hours':1,
          'base':'same 5.51 1H EMA20/50 direction, group labels and exact closed cutoffs',
          'pullback':'existing 4.27 wave 2/4 hypotheses; same-direction alternatives retained, opposite ambiguous, later 1H may invalidate origin or already extend beyond wave end',
          'conditional_groups':'all 5.51 groups, pullback direction relation, one-candidate Fib buckets <.382/.382-.618/>.618, correction unsigned volume ratio >=1 or <1, directional candle body >0',
          'paired':'pullback direction vs 1H EMA on identical nonflat cases, by timeframe; equal day and same day/polarity-stratum differences',
          'wave_risk':'boundary touch in observed future path only, no stop/fill simulation',
          'raw_sources':'normalized exact closed candles persisted separately; pages hashed; missing explicit',
          'no_tuning':True,'no_oi_backfill':True,'no_orders':True,'no_live_score_change':True,'not_trade_return':True}
def cutoffs(label):
    a,b=PERIODS[label];return tuple(range(a,b-(max(HORIZONS)+1)*HOUR+1,DAY))

def collect_range(label,symbol,tf,fetcher):
    a,b=PERIODS[label];step=FRAME_MS[tf]
    first=boundary(tf,a)-HISTORY*step;end=boundary(tf,b);cursor=end;index={};hashes=[]
    for _ in range(6):
        page,sha=fetcher('/api/v2/mix/market/history-candles',dict(symbol=symbol,productType='USDT-FUTURES',granularity=tf,limit=200,endTime=cursor))
        part=_parse_page(page,tf,cursor)
        if not part:raise ValueError('EMPTY_HISTORY')
        for t,row in part.items():
            if t==end:continue
            if t+step>end:raise ValueError('OUT_OF_RANGE_CANDLE')
            if t in index and index[t]!=row:raise ValueError('CONFLICTING_DUPLICATE')
            index[t]=row
        hashes.append(sha);old=min(part)
        if old<=first:break
        if old>=cursor:raise ValueError('PAGINATION_NOT_ADVANCING')
        cursor=old
    expected=range(first,end,step)
    if any(t not in index for t in expected):raise ValueError('EXACT_RANGE_MISSING')
    bars=[index[t] for t in expected]
    return {'period':label,'symbol':symbol,'frame':tf,'first_open_ms':first,'end_close_ms':end,'page_hashes':hashes,
            'bars_sha256':digest(bars),'bars':bars}

def verified_index(source,label,symbol,tf):
    a,b=PERIODS[label];step=FRAME_MS[tf];first=boundary(tf,a)-HISTORY*step;end=boundary(tf,b)
    if (source['period'],source['symbol'],source['frame'],source['first_open_ms'],source['end_close_ms'])!=(label,symbol,tf,first,end):raise ValueError('SOURCE_ID_OR_RANGE')
    raw=source['bars'];expected=list(range(first,end,step))
    if len(raw)!=len(expected) or digest(raw)!=source['bars_sha256'] or not source['page_hashes']:raise ValueError('SOURCE_HASH_OR_LENGTH')
    index={}
    for t,row in zip(expected,raw):
        p=_parse_page([row],tf,end-1)
        if t not in p:raise ValueError('SOURCE_CANDLE_OR_CHRONOLOGY')
        index[t]=p[t]
    return index

def pullback_evidence(idx,tf,asof,base_bars):
    bars=prefix(idx,tf,asof);slot=boundary(tf,asof);last=bars[-1][4]
    st=structure_review(bars+[(slot,last,last,last,last,0)],tf,asof)
    if st.get('status')!='OK' or st['last_closed_time']+FRAME_MS[tf]!=slot:raise ValueError('PULLBACK_CUTOFF')
    child=[b for b in base_bars if slot<=b[0]<asof]
    if len(child)!=(asof-slot)//HOUR:raise ValueError('CHILD_COVERAGE')
    candidates=[]
    for w in st['pullback_wave_candidates']:
        sign=1 if w['direction']=='UP' else -1
        if w['direction'] not in ('UP','DOWN') or w['known_at_ms']>slot:raise ValueError('PULLBACK_PROVENANCE')
        orig=w['structural_invalidation'];end=w['pivot_prices'][-1]
        if min(orig,end)<=0 or (end-orig)*sign<=0:raise ValueError('PULLBACK_LEVEL')
        broken=any((b[3]<=orig if sign==1 else b[2]>=orig) for b in child)
        extended=any((b[2]>end if sign==1 else b[3]<end) for b in child)
        state='BROKEN_ORIGIN' if broken else 'EXTENDED_PAST_END' if extended else 'ACTIVE_HYPOTHESIS'
        candidates.append({'direction':w['direction'],'wave':w['wave'],'known_at_ms':w['known_at_ms'],
                           'origin':orig,'wave_end':end,'parent_retracement':w['retrace_ratio'],
                           'correction_volume_ratio':w['volume_context']['ratio'],
                           'parent_directional_body':w['reaction_context']['directional_body'],'state':state})
    return candidates

def pb_group(candidates,base):
    active=[x for x in candidates if x['state']=='ACTIVE_HYPOTHESIS'];ds={x['direction'] for x in active}
    d=next(iter(ds)) if len(ds)==1 else 'MIXED' if ds else 'UNKNOWN'
    g={'relation':relation(base,d),'presence':'ACTIVE' if len(ds)==1 else 'AMBIGUOUS' if ds else 'NONE'}
    if len(active)==1:
        a=active[0];v=a['parent_retracement'];vol=a['correction_volume_ratio']
        g['retracement']='LT_382' if v<.382 else '382_TO_618' if v<=.618 else 'GT_618'
        g['correction_volume']='UNAVAILABLE' if vol is None else 'BELOW_IMPULSE' if vol<1 else 'AT_LEAST_IMPULSE'
        g['reaction_body']='DIRECTIONAL' if a['parent_directional_body']>0 else 'NON_DIRECTIONAL'
    else:
        g.update({k:'NO_SINGLE_CANDIDATE' for k in ('retracement','correction_volume','reaction_body')})
    return d,g

def observe(label,symbol,asof,sources,indices,observed):
    source_prefix={}
    for tf in FRAMES:
        bars=prefix(indices[tf],tf,asof)
        source_prefix[tf]={'bars':bars,'bars_sha256':digest(bars),'page_hashes':sources[tf]['page_hashes']}
    r=enrich(symbol,asof,source_prefix);r['period']=label;r['pullbacks']={}
    base_bars=source_prefix['1H']['bars']
    for tf in FRAMES:
        c=pullback_evidence(indices[tf],tf,asof,base_bars);d,g=pb_group(c,r['base_direction'])
        r['pullbacks'][tf]={'candidates':c,'direction':d,'groups':g}
        for k,v in g.items():r['groups'][tf+'_pullback_'+k]=v
    r['outcomes']={}
    for h in HORIZONS:
        due=r['due_ms'][str(h)]
        if due>PERIODS[label][1]:raise ValueError('OUTCOME_OUTSIDE_PERIOD')
        bars=[indices['1H'][t] for t in range(r['future_start_open_ms'],due,HOUR)]
        o=evaluate(r,bars,h,observed)
        # Retain future price-path extrema and the exact bars hash, not duplicate
        # the already retained source series for every overlapping horizon.
        raw=o.pop('bars');op=raw[0][1];lo=min(x[3] for x in raw);hi=max(x[2] for x in raw)
        o.update(first_open=op,last_close=raw[-1][4],path_low=lo,path_high=hi)
        o['pullback_boundary_touches']=[{'frame':tf,'direction':w['direction'],'wave':w['wave'],'origin':w['origin'],
            'touched':lo<=w['origin'] if w['direction']=='UP' else hi>=w['origin']}
            for tf,p in r['pullbacks'].items() for w in p['candidates'] if w['state']=='ACTIVE_HYPOTHESIS']
        r['outcomes'][str(h)]=o
    return r

def rate_stats(rows,h,direction=lambda r:r['base_direction']):
    ds=[(r,direction(r),r['outcomes'][str(h)]) for r in rows if direction(r) in ('UP','DOWN')]
    ev=[(r,d,o) for r,d,o in ds if o['movement']!='FLAT']
    matches=sum(d==o['movement'] for r,d,o in ev)
    days=defaultdict(list)
    for r,d,o in ev:days[r['asof_ms']].append(d==o['movement'])
    adverse=[max(0,(1-o['path_low']/o['first_open'])*100 if d=='UP' else (o['path_high']/o['first_open']-1)*100) for r,d,o in ds]
    return {'observed':len(rows),'directional':len(ds),'nonflat':len(ev),'match':matches,
            'accuracy':matches/len(ev) if ev else None,'time_clusters':len(days),
            'equal_cluster_accuracy':mean(mean(v) for v in days.values()) if days else None,
            'median_adverse_pct':median(adverse) if adverse else None,
            'adverse_ge_1pct':sum(x>=1 for x in adverse),'up':sum(d=='UP' for r,d,o in ds),'down':sum(d=='DOWN' for r,d,o in ds)}

def paired_groups(rows,h,tf):
    pb=lambda r:r['pullbacks'][tf]['direction']
    eligible=[r for r in rows if r['base_direction'] in ('UP','DOWN') and pb(r) in ('UP','DOWN') and r['outcomes'][str(h)]['movement'] in ('UP','DOWN')]
    def delta(r):
        y=r['outcomes'][str(h)]['movement']
        return int(pb(r)==y)-int(r['base_direction']==y)
    days=defaultdict(list);polar=defaultdict(list)
    for r in eligible:
        days[r['asof_ms']].append(delta(r));polar[(r['asof_ms'],r['base_direction'])].append(delta(r))
    return {'paired_n':len(eligible),'coverage':len(eligible)/len(rows) if rows else 0,
            'ema':rate_stats(eligible,h),'pullback':rate_stats(eligible,h,pb),
            'pullback_only_match':sum(delta(r)==1 for r in eligible),'ema_only_match':sum(delta(r)==-1 for r in eligible),
            'mean_difference_pp':100*mean([delta(r) for r in eligible]) if eligible else None,
            'equal_day_difference_pp':100*mean(mean(v) for v in days.values()) if days else None,
            'equal_day_polarity_difference_pp':100*mean(mean(v) for v in polar.values()) if polar else None,
            'day_polarity_strata':len(polar),'day_clusters':len(days),
            'day_differences':[{'asof_ms':t,'n':len(v),'delta_pp':100*mean(v)} for t,v in sorted(days.items())],
            'polarities':{d:{'n':sum(r['base_direction']==d for r in eligible),'delta_pp':100*mean(x) if (x:=[delta(r) for r in eligible if r['base_direction']==d]) else None} for d in ('UP','DOWN')}}
def summarize(rows):
    if len({(r['symbol'],r['asof_ms']) for r in rows})!=len(rows):raise ValueError('DUPLICATE_OBSERVATION')
    groups=defaultdict(list)
    for r in rows:
        groups['ALL'].append(r)
        groups['PERIOD/'+r['period']].append(r)
        for k,v in r['groups'].items():groups[k+'/'+v].append(r)
    return {str(h):{'groups':{k:dict(rate_stats(v,h),coverage=len(v)/len(rows)) for k,v in sorted(groups.items())},
                    'pullback_paired':{tf:paired_groups(rows,h,tf) for tf in FRAMES},
                    'pullback_paired_by_period':{l:{tf:paired_groups([r for r in rows if r['period']==l],h,tf) for tf in FRAMES} for l in PERIODS}}
            for h in HORIZONS}

def run(dest,fetcher):
    dest.mkdir(parents=True,exist_ok=True);all_sources=defaultdict(dict);errors={};missing={};rows=[];observed=now()
    if observed<max(b for a,b in PERIODS.values()):raise ValueError('RETROSPECTIVE_NOT_COMPLETE')
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        fs={pool.submit(collect_range,l,s,t,fetcher):(l,s,t) for l in PERIODS for s in SYMBOLS for t in FRAMES}
        for f in cf.as_completed(fs):
            l,s,t=fs[f];key=l+'/'+s+'/'+t
            try:all_sources[l][s+'/'+t]=f.result()
            except Exception as e:errors[key]=str(e)[:200]
    for l in PERIODS:
        # Save original normalized source archive even if coverage is incomplete.
        write_gz(dest/f'swing_pullback_552_sources_{l}.json.gz',{'protocol_sha256':digest(PROTOCOL),'period':l,'sources':all_sources[l]})
        for s in SYMBOLS:
            try:
                sources={t:all_sources[l][s+'/'+t] for t in FRAMES}
                indices={t:verified_index(sources[t],l,s,t) for t in FRAMES}
            except Exception as e:
                for a in cutoffs(l):missing[f'{l}/{s}/{a}']=str(e)[:200]
                continue
            for a in cutoffs(l):
                try:rows.append(observe(l,s,a,sources,indices,now()))
                except Exception as e:missing[f'{l}/{s}/{a}']=str(e)[:200]
    planned=sum(len(cutoffs(l))*len(SYMBOLS) for l in PERIODS)
    if len(rows)+len(missing)!=planned:raise ValueError('COHORT_COVERAGE')
    d={'protocol':PROTOCOL,'protocol_sha256':digest(PROTOCOL),'planned':planned,'observed':len(rows),'missing':missing,'source_errors':errors,
       'records':rows,'summary':summarize(rows)}
    write_gz(dest/'swing_pullback_552_results.json.gz',d)
    summary={'protocol_sha256':d['protocol_sha256'],'planned':planned,'observed':len(rows),'missing':missing,'source_errors':errors,
             'summary':d['summary'],'records_sha256':digest(rows)}
    with (dest/'swing_pullback_552_summary.json').open('x') as out:json.dump(summary,out,indent=2,allow_nan=False)
    print(json.dumps({'planned':planned,'observed':len(rows),'missing':missing,'source_errors':errors,
        'paired':{h:{tf:{k:v[k] for k in ('paired_n','coverage','mean_difference_pp','equal_day_difference_pp','day_clusters','pullback_only_match','ema_only_match')} for tf,v in d['summary'][h]['pullback_paired'].items()} for h in d['summary']}},allow_nan=False))
    if missing or errors:raise SystemExit('INCOMPLETE_FIXED_COHORT')
if __name__=='__main__':
    from research_rebound_quality_537 import fetch
    p=argparse.ArgumentParser();p.add_argument('--out-dir',required=True,type=Path);run(p.parse_args().out_dir,fetch)
