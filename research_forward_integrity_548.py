"""Audit precommitted 5.45 outcomes; keep 5.41 support observations separate.

Only descriptive movement agreement, not confidence, win rate, return, or
score validation. No reweighting and no orders.
"""
from collections import Counter
import hashlib,json,re
from pathlib import Path
from research_market_balance_prospective_545 import (
    validate_frozen,evaluate,summarize,DIRECTION_KEYS,digest,MODES)
from badang_decision_427 import FRAME_MS
from research_rebound_alignment_535 import outcome
from badang_ema_context_539 import _parse_page
FROZEN_545='75dde4c604be533124f13c7303625d07931953c8e77f655a8f402cf699ec4ec4'
FROZEN_541='ed765cfb924d795b06a78ac806a1ddc8f881c940bd8574b19764fb28767435af'
SCALP_541='d6471846f8bb40ac60d307a3bc2f7d3eedc7084a97e79cae2c7d1a12e692232b'
def sha_ok(s):
    return isinstance(s,str) and bool(re.fullmatch('[a-f0-9]{64}',s))
def audit_direction(f,follow):
    validate_frozen(f)
    if (f['freeze_sha256']!=FROZEN_545 or follow['freeze_sha256']!=FROZEN_545
        or follow['version']!='5.45' or follow['follow_cutoff_ms']<max(r['due_ms'] for r in f['records'])):
        raise ValueError('wrong precommitted cohort or premature follow')
    records={r['record_sha256']:r for r in f['records']};joined={}
    for o in follow['results']:
        k=o['record_sha256']
        if k in joined or k not in records or not sha_ok(o['candle_page_sha256']):
            raise ValueError('duplicate, unknown, or missing evidence')
        r=records[k]
        expected=evaluate(r,o['bars'],o['observed_ms'],o['candle_page_sha256'])
        # Normalized tuples become lists in persisted JSON.
        if digest(expected)!=digest(o) or o['observed_ms']<follow['follow_cutoff_ms']:
            raise ValueError('outcome or candle mismatch')
        joined[k]=(r,o)
    failures=set(follow['failures'])
    expected_missing={r['symbol']+'/'+r['mode'] for k,r in records.items() if k not in joined}
    if (failures!=expected_missing or follow['ready']!=len(records) or follow['not_yet_due']!=0
        or summarize(f['records'],follow['results'])!=follow['summary']):
        raise ValueError('outcome coverage or summary mismatch')
    modes={}
    for mode in (*MODES,'ALL'):
        rows=[(r,o) for r,o in joined.values() if mode=='ALL' or r['mode']==mode]
        comparisons={}
        for key in DIRECTION_KEYS:
            both=[(r['directions'][key],r['directions']['PRICE_4_BARS'],o['movement']) for r,o in rows
                if r['directions'].get(key) in ('UP','DOWN') and r['directions']['PRICE_4_BARS'] in ('UP','DOWN')
                and o['movement'] in ('UP','DOWN')]
            comparisons[key]={'n':len(both),'indicator_match':sum(i==y for i,b,y in both),
                'baseline_match':sum(b==y for i,b,y in both),
                'indicator_only':sum(i==y and b!=y for i,b,y in both),
                'baseline_only':sum(b==y and i!=y for i,b,y in both)}
        directions=Counter(o['movement'] for r,o in rows)
        groups=Counter((r['mode'],o['start_open_ms'],o['end_close_ms']) for r,o in rows)
        modes[mode]={'observed':len(rows),'movement':dict(directions),'time_windows':len(groups),
           'hindsight_majority_count_not_forecast':max(directions.values(),default=0),
           'comparisons':comparisons}
    return {'modes':modes,'missing':sorted(failures),'summary':follow['summary'],
            'score_present':False,'only_descriptive':True,'time_windows_not_independent':True}
def source(path,expected):
    raw=Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected:raise ValueError('precommitted source changed')
    return json.loads(raw)
def audit_support(f,scalp,swing,exact):
    pending={(r['symbol'],r['mode']):r for r in f['records'] if r['outcome_status']=='PENDING'}
    seen=set();rows=[]
    for mode,data in [('scalp',scalp),('swing',swing)]:
        for o in data['results']:
            k=(o['symbol'],o['mode'])
            if k in seen or k not in pending or k[1]!=mode:raise ValueError('wrong support outcome')
            r=pending[k];step=FRAME_MS[r['frame']]
            if (o['ref_ms']!=r['ref_ms'] or o['observed_ms']<r['due_ms']
                or r['due_ms']!=r['ref_ms']+3*step or not r['ref_ms']<=r['captured_ms']<r['ref_ms']+step
                or not sha_ok(o['candle_page_sha256']) or o['outcome'] not in ('HELD','BREAK','INSIDE','RECOVERED','BELOW')):
                raise ValueError('support chronology or result invalid')
            seen.add(k)
            rows.append({'symbol':k[0],'mode':mode,'outcome':o['outcome'],
                'flow':r['quality']['flow'],'state':r['quality']['state'],
                'position':r['context']['episode']['position'],'ema20':r['context']['ema']['20']['transition'],
                'capture_delay_ms':r['captured_ms']-r['ref_ms']})
    if seen!=set(pending) or scalp['failures'] or swing['failures']:raise ValueError('support cohort incomplete')
    if exact['frozen_source_sha256']!=FROZEN_541 or exact['version']!='5.48':
        raise ValueError('wrong exact support source')
    prior={(r['symbol'],r['mode']):r['outcome'] for r in rows};verified=set()
    for e in exact['results']:
        k=(e['symbol'],e['mode'])
        if k in verified or k not in pending:raise ValueError('duplicate or unknown exact support row')
        r=pending[k];step=FRAME_MS[r['frame']]
        ix=_parse_page(e['bars'],r['frame'],r['due_ms'])
        expected=list(range(r['ref_ms'],r['due_ms'],step))
        if (list(sorted(ix))!=expected or len(e['bars'])!=3 or e['frame']!=r['frame']
            or e['due_ms']!=r['due_ms'] or e['ref_ms']!=r['ref_ms'] or e['observed_ms']<r['due_ms']
            or not sha_ok(e['candle_page_sha256']) or outcome(r['quality']['episode'],[ix[t] for t in expected])!=e['outcome']
            or e['outcome']!=prior[k]):raise ValueError('exact support candle or outcome mismatch')
        verified.add(k)
    missing={'/'.join(k) for k in pending if k not in verified}
    if missing!=set(exact['failures']):raise ValueError('exact support coverage mismatch')
    by={m:dict(Counter(r['outcome'] for r in rows if r['mode']==m)) for m in MODES}
    return {'rows':rows,'outcomes':by,'pending_at_freeze':len(pending),'no_episode':len(f['records'])-len(pending),
        'first_candle_open_precedes_capture':True,'exact_bar_recheck_count':len(verified),'exact_bar_recheck_missing':sorted(missing),
        'not_trade_return':True}
def main():
    p=Path('research_data')
    load=lambda n:json.loads((p/n).read_text())
    a=audit_direction(load('market_balance_prospective_545.json'),load('market_balance_prospective_545_follow_final.json'))
    b=audit_support(source(p/'rebound_ema_prospective_541.json',FROZEN_541),
        source(p/'rebound_ema_prospective_541_follow_scalp.json',SCALP_541),load('rebound_ema_prospective_541_follow_swing.json'),load('support_541_exact_bars_548.json'))
    d={'version':'5.48','direction':a,'support':b,'no_score_change':True,'no_order':True}
    with (p/'forward_integrity_548_summary.json').open('x') as f:json.dump(d,f,ensure_ascii=False,indent=2)
    print(json.dumps({'modes':a['modes'],'support':b['outcomes']},ensure_ascii=False))
if __name__=='__main__':main()
