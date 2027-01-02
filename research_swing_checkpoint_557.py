"""Offline comparison of externally archived 4h and 12h checkpoints.
Descriptive analysis of the SAME freeze, not another independent validation.
The source archives are pinned; no API calls, scores, orders or calibration.
"""
import argparse
import json
from pathlib import Path
from collections import Counter

import research_swing_follow_556 as follow
from research_swing_follow_554 import calc_metrics,RULES,DIRECTIONAL

TWELVE_FILE='d1a886ccc5f2059de73081ac50e86f43552aa33544983a31608354c0a9501806'
TWELVE_CANONICAL='35ff75d8009dcc8e12853084e11712330c54a8a46a3dabb7cb5530be23d0546c'

def common_rows(a,b):
    aa={r['symbol']:r for r in a};bb={r['symbol']:r for r in b}
    if len(aa)!=len(a) or len(bb)!=len(b):raise ValueError('DUPLICATE_SYMBOL')
    common=sorted(set(aa)&set(bb))
    for s in common:
        if aa[s]['directions']!=bb[s]['directions']:raise ValueError('PREDICTION_CHANGED')
        if aa[s]['wave_candidates']!=bb[s]['wave_candidates']:raise ValueError('WAVE_CANDIDATES_CHANGED')
        if aa[s]['wave_touches']>bb[s]['wave_touches']:raise ValueError('BOUNDARY_TOUCH_REGRESSED')
        for k in ('adverse_pct','favorable_pct'):
            x,y=aa[s][k],bb[s][k]
            if (x is None)!=(y is None) or (x is not None and x>y):raise ValueError('EXCURSION_REGRESSED')
    return [aa[s] for s in common],[bb[s] for s in common]

def wave_counts(first,later):
    if len(first)!=len(later):raise ValueError('WAVE_COUNT_CHANGED')
    out=[]
    for a,b in zip(first,later):
        if {k:v for k,v in a.items() if k!='touched'}!={k:v for k,v in b.items() if k!='touched'}:raise ValueError('WAVE_ID_CHANGED')
        if a['touched'] and not b['touched']:raise ValueError('WAVE_TOUCH_REGRESSED')
        out.append({'frame':a['frame'],'direction':a['direction'],'touched4':a['touched'],'touched12':b['touched']})
    return out

def audit(frozen,four,twelve):
    a=follow.prev.verify(frozen,four);b=follow.verify(frozen,four,twelve)
    if twelve['stage_hours']!=12:raise ValueError('STAGE_MISMATCH')
    x,y=common_rows(a['verified_rows'],b['verified_rows'])
    if not x:raise ValueError('NO_COMMON_VERIFIED_SYMBOLS')
    before={r['symbol']:r for r in frozen['records']}
    old={r['symbol']:r['outcomes']['4'] for r in four['original_follow']['rows'] if '4' in r['outcomes']}
    wave=[];rows=[]
    for r,q in zip(x,y):
        s=r['symbol']; f=before[s]; z=twelve['sources'][s]['1H']
        e=follow.evaluate(f,z['bars'],12,z['observed_ms'])
        w=wave_counts(old[s]['wave_boundary_touches'],e['wave_boundary_touches'])
        wave+=w
        rows.append({'symbol':s,'group':f['groups']['joint'],'movement4':r['movement'],
            'movement12':q['movement'],'base_direction':q['directions']['EMA'],
            'adverse4_pct':r['adverse_pct'],'adverse12_pct':q['adverse_pct'],
            'wave_touches4':r['wave_touches'],'wave_touches12':q['wave_touches'],
            'wave_candidates':q['wave_candidates']})
    def wave_group(v):
        return {'candidates':len(v),'touch4':sum(k['touched4'] for k in v),
                'touch12':sum(k['touched12'] for k in v),
                'new_touch_after4':sum(not k['touched4'] and k['touched12'] for k in v)}
    cmp={k:{'4h':calc_metrics(x,k),'12h':calc_metrics(y,k)} for k in RULES}
    groups={}
    for g in sorted(set(v['group'] for v in rows)):
        syms={v['symbol'] for v in rows if v['group']==g}
        groups[g]={str(h):calc_metrics([v for v in z if v['symbol'] in syms],'EMA') for h,z in [(4,x),(12,y)]}
    moves={str(h):dict(Counter(r['movement'] for r in z)) for h,z in [(4,x),(12,y)]}
    return {'version':'5.57','freeze':frozen['freeze_sha256'],'archive4':four['result_sha256'],
        'archive12':twelve['result_sha256'],'common_symbols':len(x),'independent_time_clusters':1,
        'planned_symbols':len(frozen['records']),'missing_from_common':sorted(set(before)-{r['symbol'] for r in x}),
        'movements':moves,'direction_flips':sum(r['movement']!=q['movement'] for r,q in zip(x,y)),
        'comparators':cmp,'ema_by_alignment':groups,
        'waves_all':wave_group(wave),'waves_by_frame_direction':{
            f'{tf}/{direction}':wave_group([v for v in wave if v['frame']==tf and v['direction']==direction])
            for tf in ('1H','4H','1D') for direction in DIRECTIONAL},
        'symbols':rows,'score_status':'NOT_CAPTURED','oi_cvd_status':'NOT_CAPTURED',
        'used_in_score':False,'order_authorized':False,'not_trade_return':True,
        'warning':'Post-outcome descriptive analysis of one shared market time cluster. No independent superiority, score calibration or trade win rate claim.'}

def main():
    p=argparse.ArgumentParser();p.add_argument('--frozen',type=Path,required=True);p.add_argument('--four',type=Path,required=True);p.add_argument('--twelve',type=Path,required=True)
    p.add_argument('--expected',type=Path);a=p.parse_args()
    d=follow.prev.read_frozen(a.frozen);f=follow.read_four(d,a.four);t=follow.pin(a.twelve,TWELVE_FILE)
    if t['result_sha256']!=TWELVE_CANONICAL:raise ValueError('12H_CANONICAL')
    report=audit(d,f,t)
    if a.expected and json.loads(a.expected.read_text())!=report:raise ValueError('REPORT_MISMATCH')
    print(json.dumps(report,indent=2,sort_keys=True,allow_nan=False))
if __name__=='__main__':main()
