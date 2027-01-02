"""Post-hoc sensitivity of 5.52, deliberately separate from fixed protocol.

A high apparent lift over a weak EMA baseline does not establish that the
pullback hypothesis is better than simple contrarian or price-direction rules.
No new market data, threshold changes, or live signal rules.
"""
import argparse,json
from collections import Counter,defaultdict
from pathlib import Path
from statistics import mean
from research_swing_pullback_552 import FRAMES,PERIODS,HORIZONS,HOUR,read_gz,digest,verified_index
from verify_swing_pullback_552 import verify
from research_swing_alignment_550 import side

COMPARATORS=('EMA','PULLBACK','OPPOSITE_EMA','PRIOR4_PRICE','OPPOSITE_PRIOR4','ALWAYS_UP','ALWAYS_DOWN')
def opposite(d):return 'DOWN' if d=='UP' else 'UP' if d=='DOWN' else 'FLAT'
def antecedent(index,asof):
    bars=[index.get(t) for t in range(asof-4*HOUR,asof,HOUR)]
    if len(bars)!=4 or any(b is None for b in bars):raise ValueError('PRIOR_CANDLE_GAP')
    return side(bars[-1][4],bars[0][1])
def metrics(rows,h,name):
    valid=[r for r in rows if r['directions'][name] in ('UP','DOWN')]
    flags=[int(r['directions'][name]==r['movement']) for r in valid];days=defaultdict(list)
    for r,b in zip(valid,flags):days[r['asof_ms']].append(b)
    return {'n':len(valid),'match':sum(flags),'accuracy':mean(flags) if flags else None,'time_clusters':len(days),
            'equal_day_accuracy':mean(mean(v) for v in days.values()) if days else None}
def delta(rows,comp):
    valid=[r for r in rows if r['directions'][comp] in ('UP','DOWN')]
    def d(r):return int(r['directions']['PULLBACK']==r['movement'])-int(r['directions'][comp]==r['movement'])
    if not valid:return {'n':0}
    byday=defaultdict(list)
    for r in valid:byday[r['asof_ms']].append(d(r))
    def loo(key):
        ans=[]
        for k in sorted({r[key] for r in valid}):
            left=[d(r) for r in valid if r[key]!=k]
            if left:ans.append(100*mean(left))
        return [min(ans),max(ans)] if ans else None
    return {'n':len(valid),'difference_pp':100*mean(d(r) for r in valid),
            'equal_day_difference_pp':100*mean(mean(v) for v in byday.values()),
            'positive_days':sum(sum(v)>0 for v in byday.values()),'negative_days':sum(sum(v)<0 for v in byday.values()),
            'tied_days':sum(sum(v)==0 for v in byday.values()),'leave_one_day_range_pp':loo('asof_ms'),
            'leave_one_symbol_range_pp':loo('symbol')}
def build(root):
    checked=verify(root);d=read_gz(root/'swing_pullback_552_results.json.gz');priors={}
    for label in PERIODS:
        src=read_gz(root/f'swing_pullback_552_sources_{label}.json.gz')['sources']
        for r in d['records']:
            if r['period']!=label:continue
            s=r['symbol'];a=r['asof_ms']
            if s not in priors.get(label,{}):priors.setdefault(label,{})[s]=verified_index(src[s+'/1H'],label,s,'1H')
    out={}
    for h in HORIZONS:
        rows=[]
        for r in d['records']:
            p=r['pullbacks']['1H']['direction'];e=r['base_direction'];move=r['outcomes'][str(h)]['movement']
            if p not in ('UP','DOWN') or e not in ('UP','DOWN') or move not in ('UP','DOWN'):continue
            q=antecedent(priors[r['period']][r['symbol']],r['asof_ms'])
            rows.append({'period':r['period'],'symbol':r['symbol'],'asof_ms':r['asof_ms'],'movement':move,
                         'directions':dict(zip(COMPARATORS,(e,p,opposite(e),q,opposite(q),'UP','DOWN')))})
        # Every comparison must retain the same eligible rows when the comparator
        # is directional; neutral prior-price cases are kept as explicit missing.
        out[str(h)]={'n':len(rows),'movements':dict(Counter(r['movement'] for r in rows)),
            'comparators':{k:metrics(rows,h,k) for k in COMPARATORS},
            'pullback_minus_comparator':{k:delta(rows,k) for k in COMPARATORS if k!='PULLBACK'}}
    return {'scope':'post-hoc, descriptive only, not independent, no recommendation or score change',
            'prior4_price':'last closed hour close vs first open of 4 preceding closed hourly bars',
            'source_records_sha256':checked['records_sha256'],'result':out}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('artifact_dir',type=Path);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    d=build(a.artifact_dir)
    with a.out.open('x') as f:json.dump(d,f,indent=2,allow_nan=False)
    print(json.dumps(d,indent=2))
