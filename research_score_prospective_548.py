"""Read-only fixed score observation, separate from 5.45 direction research."""
import argparse,concurrent.futures as cf,hashlib,json,urllib.request,urllib.parse
from collections import defaultdict,Counter
from pathlib import Path
from research_market_balance_prospective_545 import (BASE,MODES,SYMBOLS,make_record,now,digest,follow_one)
from badang_decision_427 import FRAME_MS
from badang_combined_score_524 import combined_score
from badang_opportunity_525 import opportunity_score
PROTOCOL={'version':'5.48','symbols':list(SYMBOLS),'frames':MODES,
    'horizon_bars':4,'start':'first full candle strictly after complete response receipt',
    'outcome':'direction agreement against technical_side; raw signed four-bar movement, not trade return',
    'score_bins':['0-59','60-79','80-89','90-100'],'scores':['technical_score','combined_score_524','opportunity_525'],
    'no_cost_model':True,'no_score_change':True,'no_order':True,'no_threshold_tuning':True}
def score_bin(s):
    if s is None:return 'UNAVAILABLE'
    if type(s) is not int or not 0<=s<=100:raise ValueError('invalid score')
    return '0-59' if s<60 else '60-79' if s<80 else '80-89' if s<90 else '90-100'
def extract(x,symbol,mode,started,received,response_sha):
    r=make_record(x,symbol,mode,started,received,response_sha)
    c=x.get('combined_score_524') or {};o=x.get('opportunity_525') or {}
    for observed,recalc,version in [(c,combined_score(x),'5.24'),(o,opportunity_score(x),'5.25')]:
        for k in ('score','status','technical_score','technical_side','review_eligible','components','order_authorized','score_is_probability','performance_validated'):
            if observed.get(k)!=recalc.get(k):raise ValueError('score source mismatch '+version+'/'+k)
        if observed.get('version')!=version or observed.get('order_authorized') is not False or observed.get('score_is_probability') is not False:
            raise ValueError('unverified score provenance')
    if c['technical_score']!=o['technical_score'] or c['technical_side']!=o['technical_side'] or c['technical_score']!=x.get('technical_score'):
        raise ValueError('technical direction mismatch')
    scores={'technical_score':c['technical_score'],'combined_score_524':c['score'],'opportunity_525':o['score']}
    for k,s in scores.items():
        score_bin(s)
        if k!='technical_score' and s is not None and s>=90 and c['review_eligible'] is not True:raise ValueError('unverified high score')
    keys=('symbol','mode','frame','request_started_ms','scan_as_of_ms','received_ms','reference_close_ms','reference_price','future_start_open_ms','due_ms','response_sha256')
    a={k:r[k] for k in keys}
    a.update(scores=scores,technical_side=c['technical_side'],recommendation=x.get('recommendation'),
             review_eligible=c['review_eligible'],combined_status=c['status'],opportunity_status=o['status'],
             components={'combined':c['components'],'opportunity':o['components']},
             baseline=r['directions']['PRICE_4_BARS'],oi_direction=r['oi_4bar_direction'],outcome_status='PENDING')
    a['record_sha256']=digest(a)
    return a
def capture(s,m):
    start=now()
    url=BASE+'/api/v13-scan?'+urllib.parse.urlencode({'symbol':s,'mode':m,'limit':1,'offset':0})
    with urllib.request.urlopen(url,timeout=120) as f:raw=f.read()
    received=now();d=json.loads(raw)
    if len(d.get('results',[]))!=1:raise ValueError('scan response missing')
    return extract(d['results'][0],s,m,start,received,hashlib.sha256(raw).hexdigest())
def validate(d):
    if d['protocol']!=PROTOCOL or d['protocol_sha256']!=digest(PROTOCOL) or d['freeze_sha256']!=digest({k:v for k,v in d.items() if k!='freeze_sha256'}):
        raise ValueError('freeze changed')
    expected={(s,m) for s in SYMBOLS for m in MODES};seen=set()
    for r in d['records']:
        k=(r['symbol'],r['mode']);step=FRAME_MS[MODES[k[1]]]
        if (k not in expected or k in seen or r['frame']!=MODES[k[1]] or r['record_sha256']!=digest({k:v for k,v in r.items() if k!='record_sha256'})
            or r['outcome_status']!='PENDING' or r['future_start_open_ms']!=(r['received_ms']//step+1)*step
            or r['due_ms']!=r['future_start_open_ms']+4*step or not d['started_ms']<=r['request_started_ms']<=r['received_ms']<=d['finished_ms']
            or not 0<=r['received_ms']-r['scan_as_of_ms']<=120000 or not 0<=r['scan_as_of_ms']-r['reference_close_ms']<step):
            raise ValueError('invalid cohort record')
        if set(r['scores'])!=set(PROTOCOL['scores']):raise ValueError('wrong score fields')
        for name,s in r['scores'].items():
            score_bin(s)
            if name!='technical_score' and s is not None and s>=90 and r['review_eligible'] is not True:raise ValueError('high score without review gate')
        seen.add(k)
    failures={tuple(k.split('/')) for k in d['failures']}
    if seen&failures or seen|failures!=expected:raise ValueError('incomplete cohort')
    return d
def freeze():
    started=now();rows=[];fail={}
    with cf.ThreadPoolExecutor(max_workers=3) as p:
        fs={p.submit(capture,s,m):(s,m) for s in SYMBOLS for m in MODES}
        for f in cf.as_completed(fs):
            k='/'.join(fs[f])
            try:
                r=f.result();rows.append(r);print(k,r['scores'],flush=True)
            except Exception as e:fail[k]=str(e)[:180];print(k,fail[k],flush=True)
    d={'protocol':PROTOCOL,'protocol_sha256':digest(PROTOCOL),'started_ms':started,'finished_ms':now(),
       'records':sorted(rows,key=lambda r:(r['symbol'],r['mode'])),'failures':fail}
    d['freeze_sha256']=digest(d)
    return validate(d)
def follow(d):
    validate(d);cut=now();results=[];fail={};ready=[r for r in d['records'] if r['due_ms']<=cut]
    with cf.ThreadPoolExecutor(max_workers=3) as p:
        fs={p.submit(follow_one,r):r for r in ready}
        for f in cf.as_completed(fs):
            r=fs[f]
            try:results.append(f.result())
            except Exception as e:fail[r['symbol']+'/'+r['mode']]=str(e)[:180]
    groups=defaultdict(Counter);by_id={r['record_sha256']:r for r in ready}
    for o in results:
        r=by_id[o['record_sha256']];side=r['technical_side'];move=o['movement']
        for name,s in r['scores'].items():
            g=groups['/'.join((r['mode'],name,score_bin(s)))];g['observed']+=1
            g['abstain' if s is None or side not in ('LONG','SHORT') else 'flat' if move=='FLAT' else 'match' if (side,move) in [('LONG','UP'),('SHORT','DOWN')] else 'opposed']+=1
    return {'freeze_sha256':d['freeze_sha256'],'cutoff_ms':cut,'ready':len(ready),'pending':len(d['records'])-len(ready),
            'results':sorted(results,key=lambda x:(x['symbol'],x['mode'])),'failures':fail,
            'score_bin_direction_agreement':{k:dict(v) for k,v in sorted(groups.items())},'not_trade_return':True}
def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);p.add_argument('--follow',type=Path);a=p.parse_args()
    if a.out.exists():raise ValueError('refuse overwrite of precommitted file')
    d=follow(json.loads(a.follow.read_text())) if a.follow else freeze()
    with a.out.open('x') as f:json.dump(d,f,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    print('freeze',d['freeze_sha256'],'failures',d['failures'],flush=True)
if __name__=='__main__':main()
