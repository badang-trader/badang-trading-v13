"""Recompute 5.52 artifacts offline from the retained normalized source data."""
import argparse,json,math
from pathlib import Path
import research_swing_pullback_552 as m
def compare(a,b,path='root'):
    # Python 3.11 vs 3.12 float summation can change last ULPs only.
    # Require exact fields, strings, integer counts/timestamps, hashes, and
    # group labels. Tolerance applies solely to finite floating scalars.
    if isinstance(a,dict) and isinstance(b,dict):
        if a.keys()!=b.keys():raise ValueError('KEYS:'+path)
        for k in a:compare(a[k],b[k],path+'/'+str(k))
    elif isinstance(a,(tuple,list)) and isinstance(b,(tuple,list)):
        if len(a)!=len(b):raise ValueError('LENGTH:'+path)
        for i,(x,y) in enumerate(zip(a,b)):compare(x,y,path+'/'+str(i))
    elif isinstance(a,float) and isinstance(b,float):
        if not math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-12):raise ValueError('FLOAT:'+path)
    elif type(a)!=type(b) or a!=b:raise ValueError('EXACT:'+path)

def verify(root):
    d=m.read_gz(root/'swing_pullback_552_results.json.gz')
    summary=json.loads((root/'swing_pullback_552_summary.json').read_text())
    ph=m.digest(m.PROTOCOL)
    if d['protocol']!=m.PROTOCOL or d['protocol_sha256']!=ph or summary['protocol_sha256']!=ph:raise ValueError('PROTOCOL')
    expected={(l,s,a) for l in m.PERIODS for s in m.SYMBOLS for a in m.cutoffs(l)}
    records={(r['period'],r['symbol'],r['asof_ms']):r for r in d['records']}
    if len(records)!=len(d['records']) or set(records)!=expected or d['missing'] or d['source_errors'] or d['planned']!=len(expected) or d['observed']!=len(expected):raise ValueError('COVERAGE')
    raw_count=0;recomputed=[]
    for label in m.PERIODS:
        src=m.read_gz(root/f'swing_pullback_552_sources_{label}.json.gz')
        if src['protocol_sha256']!=ph or src['period']!=label or set(src['sources'])!={s+'/'+t for s in m.SYMBOLS for t in m.FRAMES}:raise ValueError('SOURCE_COVERAGE')
        for s in m.SYMBOLS:
            sources={t:src['sources'][s+'/'+t] for t in m.FRAMES}
            indices={t:m.verified_index(sources[t],label,s,t) for t in m.FRAMES}
            raw_count+=sum(len(v) for v in indices.values())
            for a in m.cutoffs(label):
                r=records[(label,s,a)]
                computed=m.observe(label,s,a,sources,indices,r['outcomes']['4']['observed_ms'])
                compare(computed,r,label+'/'+s+'/'+str(a));recomputed.append(computed)
    compare(m.summarize(d['records']),d['summary'],'stored summary');compare(m.summarize(recomputed),d['summary'],'recomputed summary')
    if d['summary']!=summary['summary'] or m.digest(d['records'])!=summary['records_sha256']:raise ValueError('STORED_SUMMARY_MISMATCH')
    return {'observed':len(records),'normalized_source_bars':raw_count,'protocol_sha256':ph,'records_sha256':summary['records_sha256']}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('artifact_dir',type=Path);print(json.dumps(verify(p.parse_args().artifact_dir),indent=2))
