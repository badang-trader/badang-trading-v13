"""Exploratory 5.47 robustness diagnosis of the fixed 5.46 EMA comparison.

Market observations at the same time are not independent. Keep all coins and
both modes together in UTC day blocks. Six days are too few for a reliable
confidence interval; the resampling range is descriptive, not a significance
test or an out-of-sample result. No score tuning, order or prediction.
"""
import argparse,gzip,hashlib,itertools,json,math,statistics
from collections import Counter,defaultdict
from datetime import datetime,timezone
from pathlib import Path
from research_market_balance_paired_546 import PROTOCOL as SOURCE_PROTOCOL,PERIODS,compare,plan
from research_market_balance_prospective_545 import digest,sign

BASELINE='PRICE_4_BARS'
INDICATOR='EMA_20_50'
DAY_MS=86400000
SOURCE_DETAIL_SHA='c9acaf191bf143cb3e5eb7b6e59b9fc52c5d51c3eafd40e3f72fc7ffd4890505'
PROTOCOL={'version':'5.47','kind':'exploratory retrospective robustness sensitivity of 5.46; not new independent evidence',
          'source_detail_sha256':SOURCE_DETAIL_SHA,'indicator':INDICATOR,'baseline':BASELINE,
          'eligible':'same 5.46 cases with both UP/DOWN and nonflat future result',
          'day_blocks':'UTC day of cutoff; all symbols and both modes together; require entire outcome in same day',
          'time_clusters':'period/mode/cutoff; summarize each mode separately; modes may overlap',
          'resampling':'enumerate all ordered day resamples with replacement separately within each of the two periods',
          'sensitivity_range':'central 95% descriptive percentiles, not a confidence interval',
          'leave_one_out':['UTC day','symbol'],'no_score_change':True,'no_trading_returns':True}

def load_source(summary,detail):
    report=json.loads(summary.read_text());packed=gzip.decompress(detail.read_bytes())
    if (report.get('version')!='5.46' or report.get('protocol')!=SOURCE_PROTOCOL or report.get('protocol_sha256')!=digest(SOURCE_PROTOCOL)
        or report.get('detail_sha256')!=SOURCE_DETAIL_SHA or hashlib.sha256(packed).hexdigest()!=SOURCE_DETAIL_SHA):
        raise ValueError('SOURCE_PROTOCOL_OR_HASH_MISMATCH')
    rows=json.loads(packed);expected={(l,s,m,t,a) for l,s,m,t,a in plan()}
    ids={(r['period'],r['symbol'],r['mode'],r['frame'],r['as_of_ms']) for r in rows}
    if len(rows)!=len(ids) or ids!=expected or len(rows)!=report['counts']['complete']:raise ValueError('SOURCE_COVERAGE_MISMATCH')
    if any(r['oi_status']!='UNAVAILABLE_NO_AS_OF_CAPTURE' or r['movement']!=sign(r['future_last_close']-r['future_first_open'])
           or not math.isclose(r['future_change_pct'],(r['future_last_close']/r['future_first_open']-1)*100,abs_tol=1e-12)
           for r in rows):raise ValueError('SOURCE_OUTCOME_MISMATCH')
    s=compare(rows)
    if any(s[k]!=report[k] for k in s):raise ValueError('SOURCE_PAIR_RECALCULATION_MISMATCH')
    return report,rows
def unit(r):
    d=r['directions'];a=d.get(INDICATOR);b=d.get(BASELINE);m=r['movement']
    if a not in ('UP','DOWN') or b not in ('UP','DOWN') or m not in ('UP','DOWN'):return None
    start=r['as_of_ms']//DAY_MS*DAY_MS
    end=r['future_end_close_ms']
    if end>start+DAY_MS or r['future_start_open_ms']<r['as_of_ms']:raise ValueError('CROSS_DAY_OR_INVALID_OUTCOME')
    label=datetime.fromtimestamp(start/1000,timezone.utc).strftime('%Y-%m-%d')
    return {'period':r['period'],'mode':r['mode'],'symbol':r['symbol'],'as_of_ms':r['as_of_ms'],'day':label,
            'ema_direction':a,'baseline_direction':b,'move':m,'ema_match':int(a==m),'base_match':int(b==m),
            'difference':int(a==m)-int(b==m)}
def totals(rows):
    c=Counter()
    for r in rows:
        a,b=r['ema_match'],r['base_match']
        c.update(n=1,ema_match=a,baseline_match=b,difference=a-b,disagree=int(r['ema_direction']!=r['baseline_direction']))
        c['both_match' if a and b else 'ema_only' if a else 'baseline_only' if b else 'neither_match']+=1
    n=c['n'];return {**{k:c[k] for k in ('n','ema_match','baseline_match','difference','disagree','both_match','ema_only','baseline_only','neither_match')},
                     'difference_pp':c['difference']/n*100 if n else None}
def combine(blocks):
    n=sum(b['n'] for b in blocks);d=sum(b['difference'] for b in blocks)
    return {'n':n,'difference':d,'difference_pp':d/n*100 if n else None}
def quantile(sorted_v,q):
    if not sorted_v:return None
    i=(len(sorted_v)-1)*q;lo=math.floor(i);hi=math.ceil(i)
    return sorted_v[lo]+(sorted_v[hi]-sorted_v[lo])*(i-lo)
def stratified_range(days):
    groups=defaultdict(list)
    for d in days:groups[d['period']].append(d)
    if set(groups)!=set(PERIODS) or any(len(v)!=3 for v in groups.values()):raise ValueError('EXPECTED_THREE_DAYS_PER_PERIOD')
    lists=[list(itertools.product(v,repeat=len(v))) for _,v in sorted(groups.items())]
    resampled=[]
    for parts in itertools.product(*lists):
        c=combine([b for p in parts for b in p])
        if c['n']:resampled.append(c['difference_pp'])
    resampled.sort()
    return {'resamples':len(resampled),'p025_pp':quantile(resampled,.025),'p50_pp':quantile(resampled,.5),'p975_pp':quantile(resampled,.975),
            'min_pp':resampled[0],'max_pp':resampled[-1],'nonpositive_resamples':sum(v<=0 for v in resampled),
            'descriptive_only':True}
def grouped(rows,key):
    g=defaultdict(list)
    for r in rows:g[key(r)].append(r)
    return g
def leave_one(rows,key):
    g=grouped(rows,key);result=[]
    for k in sorted(g):
        others=[r for r in rows if key(r)!=k]
        result.append({'excluded':k,**totals(others)})
    return result
def analyze(rows):
    units=[v for r in rows if (v:=unit(r)) is not None]
    all_=totals(units)
    days=[]
    for (p,day),r in sorted(grouped(units,lambda r:(r['period'],r['day'])).items()):
        days.append({'period':p,'day':day,**totals(r),'modes':{m:totals(v) for m,v in sorted(grouped(r,lambda r:r['mode']).items())}})
    bymode={}
    for m,r in sorted(grouped(units,lambda r:r['mode']).items()):
        blocks=[totals(v) for v in grouped(r,lambda q:(q['period'],q['as_of_ms'])).values()]
        bymode[m]={'totals':totals(r),'eligible_clusters':len(blocks),'positive_clusters':sum(v['difference']>0 for v in blocks),
            'negative_clusters':sum(v['difference']<0 for v in blocks),'tied_clusters':sum(v['difference']==0 for v in blocks),
            'equal_cluster_mean_pp':statistics.mean(v['difference_pp'] for v in blocks),
            'day_leave_one_out':leave_one(r,lambda q:q['day'])}
    day_loo=leave_one(units,lambda r:r['day']);symbol_loo=leave_one(units,lambda r:r['symbol'])
    return {'all':all_,'planned_observations':len(rows),'eligible':len(units),'not_eligible':len(rows)-len(units),
            'day_blocks':days,'positive_days':sum(v['difference']>0 for v in days),'negative_days':sum(v['difference']<0 for v in days),
            'tied_days':sum(v['difference']==0 for v in days),'equal_day_mean_pp':statistics.mean(v['difference_pp'] for v in days),
            'day_leave_one_out':day_loo,'symbol_leave_one_out':symbol_loo,'stratified_block_range':stratified_range(days),
            'time_clusters_by_mode':bymode,'polarity':{d:totals(v) for d,v in sorted(grouped(units,lambda r:r['ema_direction']).items())},
            'disagreements_only':totals([r for r in units if r['ema_direction']!=r['baseline_direction']]),
            'leave_one_day_sign_reversal_count':sum(v['difference']<0 for v in day_loo)}
def run(summary,detail,out):
    if out.exists():raise ValueError('REFUSE_OVERWRITE')
    source,rows=load_source(summary,detail);a=analyze(rows)
    p=source['paired']['ALL/'+INDICATOR]
    for k,sk in [('n','nonflat_cases'),('ema_match','indicator_match'),('baseline_match','baseline_match'),
                 ('ema_only','indicator_only'),('baseline_only','baseline_only')]:
        assert a['all'][k]==p[sk]
    report={'version':'5.47','protocol':PROTOCOL,'protocol_sha256':digest(PROTOCOL),'source_summary_sha256':hashlib.sha256(summary.read_bytes()).hexdigest(),
            'source_record_sha256':SOURCE_DETAIL_SHA,'analysis':a}
    with out.open('x') as f:json.dump(report,f,sort_keys=True,separators=(',',':'),allow_nan=False)
    print(json.dumps({k:a[k] for k in ('all','positive_days','negative_days','equal_day_mean_pp','stratified_block_range','leave_one_day_sign_reversal_count')},indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--summary',type=Path,required=True);p.add_argument('--detail',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();run(a.summary,a.detail,a.out)
