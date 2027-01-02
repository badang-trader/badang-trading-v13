"""5.49: endpoint direction and adverse/favorable price excursion.
The original 5.48 protocol stays untouched. This secondary protocol is fixed
after that window opened but before we request its complete outcome records.
No strategy/fill/stop simulation, funding, liquidation, leverage or P&L claim.
"""
import argparse,json,time
from collections import defaultdict,Counter
from decimal import Decimal
from pathlib import Path
from statistics import median
from research_market_balance_prospective_545 import digest,evaluate,DIRECTION_KEYS,MODES
from research_forward_integrity_548 import audit_direction,sha_ok
from research_score_prospective_548 import validate,score_bin,PROTOCOL as SCORE_PROTOCOL
D=Decimal
FROZEN_SCORE='7bf817701694e35fdf4c595840640a71440b2d966a600a7a8e162bc4956a71fa'
PROTOCOL={'version':'5.49','parent_freeze_sha256':FROZEN_SCORE,
    'reference':'first complete candle open after scan receipt; last of four closed candles',
    'gross':'100 * side * (last close / first open - 1), unleveraged price movement',
    'adverse':'max(0, - signed movement at most adverse observed low/high), not drawdown or stop loss',
    'favorable':'max(0, signed movement at most favorable observed high/low)',
    'roundtrip_cost_pct':[0.0,0.22,0.44],
    'cost_convention':'flat illustrative percentage of reference entry notional; no actual fees, spread, funding, fills or liquidation',
    'adverse_thresholds_pct':[0.5,1.0],
    'threshold_convention':'descriptive touch counts only, high-low order/actual fills unobserved',
    'score_bins':SCORE_PROTOCOL['score_bins'],'scores':SCORE_PROTOCOL['scores'],
    'include_nonreview_as_observations_only':True,'side':'technical_side; abstain if unavailable or neutral',
    'comparison':'recent 4-bar direction on identical nonneutral observations; reporting mode and time windows separately',
    'no_score_change':True,'no_orders':True,'not_trade_return':True,
    'secondary_protocol_after_window_open_possible_no_complete_outcome_read':True}
def now():return int(time.time()*1000)
def make_protocol(f,at):
    validate(f)
    if f['freeze_sha256']!=FROZEN_SCORE or not f['finished_ms']<=at<min(r['due_ms'] for r in f['records']):
        raise ValueError('secondary protocol must be fixed prior to first full outcome')
    p={'protocol':PROTOCOL,'registered_ms':at,'earliest_due_ms':min(r['due_ms'] for r in f['records']),
        'window_already_started':any(r['future_start_open_ms']<=at for r in f['records'])}
    p['protocol_sha256']=digest(p);return p
def check_protocol(p,f):
    if p!=make_protocol(f,p['registered_ms']):raise ValueError('secondary protocol mismatch')
def path_metrics(bars,side):
    # Evaluate only exact verified OHLCV provided by the caller.
    if side not in ('UP','DOWN','LONG','SHORT') or len(bars)!=4:raise ValueError('direction or path missing')
    o=D(str(bars[0][1]));cl=D(str(bars[-1][4]))
    hi=max(D(str(b[2])) for b in bars);lo=min(D(str(b[3])) for b in bars)
    if min(o,cl,hi,lo)<=0 or not lo<=o<=hi or not lo<=cl<=hi:raise ValueError('invalid path')
    pct=lambda v:100*(v-o)/o
    gross=pct(cl) if side in ('UP','LONG') else -pct(cl)
    adverse=max(D(0),-pct(lo) if side in ('UP','LONG') else pct(hi))
    favorable=max(D(0),pct(hi) if side in ('UP','LONG') else -pct(lo))
    cost={str(v):gross-D(str(v)) for v in PROTOCOL['roundtrip_cost_pct']}
    return {'gross_signed_pct':float(gross),'adverse_excursion_pct':float(adverse),
            'favorable_excursion_pct':float(favorable),'gross_direction_match':gross>0,'gross_flat':gross==0,
            'cost_adjusted_signed_pct':{k:float(v) for k,v in cost.items()},
            'cost_adjusted_positive':{k:v>0 for k,v in cost.items()},
            'adverse_touched':{str(v):adverse>=D(str(v)) for v in PROTOCOL['adverse_thresholds_pct']}}
def stats(rows):
    if not rows:return {'n':0}
    return {'n':len(rows),'direction_match':sum(r['gross_direction_match'] for r in rows),
        'flat':sum(r['gross_flat'] for r in rows),'median_signed_pct':median(r['gross_signed_pct'] for r in rows),
        'median_adverse_pct':median(r['adverse_excursion_pct'] for r in rows),
        'median_favorable_pct':median(r['favorable_excursion_pct'] for r in rows),
        'positive_after_assumed_cost':{k:sum(r['cost_adjusted_positive'][k] for r in rows) for k in rows[0]['cost_adjusted_positive']},
        'adverse_touched':{k:sum(r['adverse_touched'][k] for r in rows) for k in rows[0]['adverse_touched']},
        'correct_but_adverse_touched':{k:sum(r['gross_direction_match'] and r['adverse_touched'][k] for r in rows) for k in rows[0]['adverse_touched']}}
def audited_pairs(rows):
    # Separate per-mode. No pooled independent-sample or probability claim.
    groups=defaultdict(list);abstain=Counter();coverage=defaultdict(set);details=[]
    for r,o,directions in rows:
        for key,side in directions.items():
            group=r['mode']+'/'+key
            if side not in ('UP','DOWN','LONG','SHORT'):
                abstain[group]+=1;continue
            v=path_metrics(o['bars'],side);groups[group].append(v)
            coverage[group].add((o['start_open_ms'],o['end_close_ms']))
            details.append({'symbol':r['symbol'],'mode':r['mode'],'key':key,'side':side,
                            'record_sha256':r['record_sha256'],**v})
    return {'groups':{k:dict(stats(groups[k]),abstain=abstain[k],distinct_time_windows=len(coverage[k]))
                      for k in sorted(set(groups)|set(abstain))},'details':details}
def demo(f,o):
    audit_direction(f,o)
    records={r['record_sha256']:r for r in f['records']}
    rows=[(records[x['record_sha256']],x,{k:records[x['record_sha256']]['directions'].get(k) for k in DIRECTION_KEYS}) for x in o['results']]
    return {'version':'5.49','scope':'posthoc descriptive path review of already completed 5.45 directions; no scores or trading performance',
            'freeze_sha256':f['freeze_sha256'],'analysis':audited_pairs(rows),'no_score_change':True}
def score_study(f,o,p):
    check_protocol(p,f)
    if o['freeze_sha256']!=FROZEN_SCORE or o.get('not_trade_return') is not True:raise ValueError('wrong score follow source')
    cutoff=o['cutoff_ms']
    if cutoff<p['registered_ms']:raise ValueError('follow before protocol')
    ready={r['record_sha256']:r for r in f['records'] if r['due_ms']<=cutoff}
    if o['ready']!=len(ready) or o['pending']!=len(f['records'])-len(ready):raise ValueError('incorrect deadline coverage')
    joined={};rows=[];compare=defaultdict(list);groups=defaultdict(list);abstain=Counter();wins=defaultdict(set)
    original=defaultdict(Counter)
    for x in o['results']:
        k=x['record_sha256']
        if k in joined or k not in ready or not sha_ok(x['candle_page_sha256']):raise ValueError('unknown, premature or duplicate outcome')
        r=ready[k];joined[k]=x
        if digest(evaluate(r,x['bars'],x['observed_ms'],x['candle_page_sha256']))!=digest(x) or x['observed_ms']<cutoff:
            raise ValueError('outcome or candle mismatch')
        side=r['technical_side'];v=path_metrics(x['bars'],side) if side in ('LONG','SHORT') else None
        b=path_metrics(x['bars'],r['baseline']) if r['baseline'] in ('UP','DOWN') else None
        if v is not None and b is not None:
            compare[r['mode']].append((v,b))
        for name,s in r['scores'].items():
            g='/'.join((r['mode'],name,score_bin(s)));original[g]['observed']+=1
            if s is None or v is None:
                abstain[g]+=1;original[g]['abstain']+=1;continue
            original[g]['flat' if v['gross_flat'] else 'match' if v['gross_direction_match'] else 'opposed']+=1
            groups[g].append(v);wins[g].add((x['start_open_ms'],x['end_close_ms']))
        rows.append({'symbol':r['symbol'],'mode':r['mode'],'scores':r['scores'],'technical_side':side,
            'review_eligible':r['review_eligible'],'metrics':v,'baseline_metrics':b,'record_sha256':k})
    missing={r['symbol']+'/'+r['mode'] for k,r in ready.items() if k not in joined}
    if missing!=set(o['failures']) or {k:dict(v) for k,v in sorted(original.items())}!=o['score_bin_direction_agreement']:
        raise ValueError('unverified follow coverage or original summary')
    return {'version':'5.49','freeze_sha256':FROZEN_SCORE,'registered_protocol_sha256':p['protocol_sha256'],
        'ready':len(ready),'completed':len(joined),'pending':o['pending'],'missing':sorted(missing),
        'groups':{k:dict(stats(groups[k]),abstain=abstain[k],distinct_time_windows=len(wins[k])) for k in sorted(set(groups)|set(abstain))},
        'paired_by_mode':{m:{'technical':stats([a for a,b in vs]),'baseline':stats([b for a,b in vs])} for m,vs in compare.items()},
        'rows':rows,'no_score_change':True,'not_trade_return':True}
def main():
    a=argparse.ArgumentParser();a.add_argument('--out',type=Path,required=True);a.add_argument('--register',action='store_true')
    a.add_argument('--demo',action='store_true');a.add_argument('--score-follow',type=Path);a=a.parse_args()
    if sum((a.register,a.demo,bool(a.score_follow)))!=1:raise ValueError('choose one mode')
    p=Path('research_data');load=lambda n:json.loads((p/n).read_text())
    if a.register:d=make_protocol(load('score_prospective_548.json'),now())
    elif a.demo:d=demo(load('market_balance_prospective_545.json'),load('market_balance_prospective_545_follow_final.json'))
    else:d=score_study(load('score_prospective_548.json'),json.loads(a.score_follow.read_text()),load('score_risk_protocol_549.json'))
    with a.out.open('x') as f:json.dump(d,f,ensure_ascii=False,indent=2,allow_nan=False)
    print(a.out,d.get('protocol_sha256',d.get('freeze_sha256')),flush=True)
if __name__=='__main__':main()
