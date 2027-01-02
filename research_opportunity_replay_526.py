"""Read-only deterministic research of 5.25 candidate labels and OI context.

No realized PnL: close-to-close mark variation, excursion and illustrative cost.
Fixed six-bar grid is independent of the candidate decision and non-overlapping
within market/mode. Cross-market dependence persists. Do not tune weights on
these observations or treat proportions as calibrated probabilities.

Archive: meta.json {start,cutoff,markets}; SYMBOL_FRAME.json raw Bitget candles
with 349+ preceding bars; optional SYMBOL_oi_PERIOD.json direct V3 data payloads.
"""
import argparse,ast,json,math
from bisect import bisect_right
from collections import Counter,defaultdict
from pathlib import Path
from badang_analysis_v13 import analyze,ema,technical_direction
from badang_decision_427 import FRAME_MS,closed_bars,structure_review,decision_review
from badang_summary_audit_521 import FRAMES,summary_audit
from badang_pullback_523 import pullback_watch
from badang_combined_score_524 import combined_score
from badang_opportunity_525 import opportunity_score
from badang_oi_direct_516 import parse_history,normalize_history,endpoint_change

HORIZONS=(1,3,6)
ROUNDTRIP_COST_PCT=.22
FUNCTIONS={'price_action_45','validate_signal_precision_418','apply_v13_entry_checks','build_decision_plan_425','v13_trend','v13_current_structure','frame_freshness_416','finite_number','structure_levels'}

def load_analysis_functions():
    # Extract exact pure scan helpers from the checked-out app, without
    # starting a web server or importing its database/network dependencies.
    from badang_signal_audit_439 import reconcile
    tree=ast.parse(Path(__file__).with_name('app.py').read_text())
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in FUNCTIONS]
    if {n.name for n in nodes}!=FUNCTIONS:raise ValueError('App scan helper contract changed')
    ns=dict(FRAME_MS_410=FRAME_MS,V13_MODE_FRAMES=FRAMES,ROUNDTRIP_FEE_PCT=.12,
            ROUNDTRIP_SLIPPAGE_PCT=.10,MIN_NET_RR=1.5,math=math,reconcile=reconcile)
    exec(compile(ast.Module(body=nodes,type_ignores=[]),'checked_out_app_functions','exec'),ns)
    return ns

def outcome(event_bar,future,side,h):
    """No missing future observations filled; directional mark change only."""
    if side not in ('LONG','SHORT'):return {'status':'NEUTRAL'}
    if len(future)<h:return {'status':'PENDING'}
    sign=1 if side=='LONG' else -1;p=event_bar[4];bars=future[:h]
    change=lambda v:(v/p-1)*100*sign
    directional=change(bars[-1][4])
    mfe=max(0,max(change(r[2] if sign==1 else r[3]) for r in bars))
    mae=max(0,max(-change(r[3] if sign==1 else r[2]) for r in bars))
    return {'status':'AVAILABLE','direction_pct':round(directional,8),
            'net_mark_pct':round(directional-ROUNDTRIP_COST_PCT,8),
            'mfe_pct':round(mfe,8),'mae_pct':round(mae,8)}

def oi_class(event_bar,prev_bar,points,t,step,side):
    """Same primary close/candle OI endpoint, no carry-forward/interpolation."""
    if prev_bar[0]+2*step!=t or event_bar[0]+step!=t:return None
    evidence=endpoint_change(points,t-step,t)
    if evidence is None or side not in ('LONG','SHORT'):return None
    p=(event_bar[4]/prev_bar[4]-1)*100
    o=evidence['oi_change_pct'];d=p*(1 if side=='LONG' else -1)
    # Zero change is separate; observed OI not a side attribution.
    cls=('ALIGNED' if d>0 else 'OPPOSED' if d<0 else 'FLAT')+'_'+('OI_UP' if o>0 else 'OI_DOWN' if o<0 else 'OI_FLAT')
    return {'class':cls,'price_change_pct':p,'oi_change_pct':o,'start_ms':t-step,'end_ms':t}

def replay(root,sym,mode,start,cutoff,ns):
    frames=FRAMES[mode];primary=frames[0];step=FRAME_MS[primary];data={};ends={};cache={}
    for tf in frames:
        raw=json.loads((root/f'{sym}_{tf}.json').read_text());end=int(raw[-1][0])+FRAME_MS[tf];c=raw[-1][4]
        if end>cutoff:raise ValueError('Future candle in archive')
        bars,reason=closed_bars(raw+[[end,c,c,c,c,0]],tf,end)
        if bars is None:raise ValueError((sym,tf,reason))
        data[tf]=bars;ends[tf]=[r[0]+FRAME_MS[tf] for r in bars]
    periods=('5m','15m') if mode=='scalp' else ('15m','1h')
    rawoi={p:json.loads((root/f'{sym}_oi_{p}.json').read_text()) for p in periods if (root/f'{sym}_oi_{p}.json').exists()}
    rows=[];counts=Counter()
    for i,b in enumerate(data[primary]):
        t=b[0]+step
        if not start<t<=cutoff:continue
        # Independent fixed sampling grid. Six bars following these events
        # do not overlap in this market/mode.
        grid=(t-start)//step%6==0
        fr={};tr={};st={};audits={};structures={}
        for tf in frames:
            j=bisect_right(ends[tf],t);bars=data[tf][j-349:j]
            if len(bars)!=349:raise ValueError('Insufficient warmup')
            c=bars[-1][4];cl=[r[4] for r in bars]
            a,z=ema(cl,20)[-1],ema(cl,50)[-1]
            tr[tf]=ns['v13_trend'](a,z);st[tf]=ns['v13_current_structure'](c,a,z)
            fr[tf]={'exchange':'bitget','candles':bars+[(ends[tf][j-1],c,c,c,c,0)]}
            audits[tf]={'status':'OK','last_closed_age_minutes':(t-ends[tf][j-1])/60000}
            key=(tf,j)
            if key not in cache:cache[key]=structure_review(fr[tf]['candles'],tf,t)
            structures[tf]=cache[key]
        x=analyze(fr[primary]['candles'][:-1],mode=mode,symbol=sym);x.update(technical_direction(x))
        x.update(exchange='bitget',analysis_reference_price=x['entry_reference'],data_quality={'candles':'VERIFIED'},
                 candle_freshness_416={tf:{'ok':True} for tf in frames},timeframe_trends=tr,
                 current_wave_context_420={tf:{'current_structure':st[tf]} for tf in frames},analysis_as_of_ms=t,structure_427=structures)
        x['structure_levels']=ns['structure_levels'](fr[primary]['candles'],x['entry_reference'],x['candidate_side'])
        a=ns['price_action_45'](fr[primary]['candles'],tr,mode);x['price_action_45']=a
        ns['apply_v13_entry_checks'](x,a,tr,audits,st,mode)
        x['decision_427']=decision_review(x,structures,mode);x['integrated_audit_439']=ns['reconcile'](x)
        x['summary_audit_521']=summary_audit(x);x['pullback_watch_523']=pullback_watch(x,fr,t)
        c=combined_score(x);o=opportunity_score(x)
        assert o['review_eligible']==c['review_eligible'] and not o['order_authorized']
        counts['all']+=1;counts[o['status']]+=1
        # Strict OI proof uses only completed observations as of this event.
        # No future observations even to infer timestamp-label semantics.
        raw={p:parse_history(payload,sym,p,t) for p,payload in rawoi.items()}
        normalized,_=normalize_history(raw,t)
        oi=oi_class(b,data[primary][i-1],normalized.get(periods[1],{}),t,step,o['technical_side'])
        if oi:counts['oi_observed']+=1
        if not grid and not oi:continue
        cohort=('REVIEW' if o['review_eligible'] else 'PRIORITY_REBOUND' if o['status']=='PRIORITY_REBOUND' else
                'PRIORITY' if o['watch_candidate'] else 'OTHER_TECH80' if (o['technical_score'] or 0)>=80 else 'OTHER')
        event={'symbol':sym,'mode':mode,'as_of_ms':t,'grid':grid,'side':o['technical_side'],'cohort':cohort,
               'technical_score':o['technical_score'],'candidate_score':o['score'],'oi':oi,
               'room':o.get('structure_room',{}),'aligned_frames':o.get('aligned_frames',[]),
               'outcomes':{str(h):outcome(b,data[primary][i+1:i+h+1],o['technical_side'],h) for h in HORIZONS}}
        rows.append(event)
    return rows,dict(counts)

def metrics(rows,h):
    results=[r['outcomes'][str(h)] for r in rows];done=[r for r in results if r['status']=='AVAILABLE'];n=len(done)
    return {'events':len(rows),'complete':n,'pending':sum(r['status']=='PENDING' for r in results),
            'positive_direction':sum(r['direction_pct']>0 for r in done),
            'positive_after_cost_assumption':sum(r['net_mark_pct']>0 for r in done),
            **{f'mean_{k}':round(sum(r[k] for r in done)/n,6) if n else None for k in ('direction_pct','net_mark_pct','mfe_pct','mae_pct')}}

def room_class(room):
    if room.get('status')!='AVAILABLE':return 'UNKNOWN'
    if room['room_pct']<=room['cost_assumption_pct']:return 'COST_EXCEEDS_ROOM'
    if room['net_rr_reference']<1:return 'LOW_ROOM'
    return 'ROOM_AT_LEAST_1R'

def summarize(rows):
    grid=[r for r in rows if r['grid']];groups=defaultdict(list)
    for r in grid:
        groups[(r['mode'],r['cohort'])].append(r)
        if r['cohort'] in ('PRIORITY_REBOUND','PRIORITY'):groups[(r['mode'],'PRIORITY_ALL')].append(r)
    room_groups=defaultdict(list)
    for r in grid:
        if r['cohort'] in ('PRIORITY_REBOUND','PRIORITY'):room_groups[(r['mode'],room_class(r['room']))].append(r)
    return {'priority_room':{'|'.join(k):{str(h):metrics(v,h) for h in HORIZONS} for k,v in sorted(room_groups.items())},'price':{'|'.join(k):{str(h):metrics(v,h) for h in HORIZONS} for k,v in sorted(groups.items())},
            'oi_exploratory':{mode:{c:metrics([r for r in grid if r['mode']==mode and r['oi'] and r['oi']['class']==c],6)
                      for c in sorted({r['oi']['class'] for r in grid if r['mode']==mode and r['oi']})}
                      for mode in ('scalp','swing')},
            'oi_all_overlapping_events':sum(r['oi'] is not None for r in rows),
            'oi_nonoverlapping_grid_events':sum(r['oi'] is not None for r in grid)}

def main():
    p=argparse.ArgumentParser();p.add_argument('archive');p.add_argument('--out',required=True);args=p.parse_args()
    root=Path(args.archive);meta=json.loads((root/'meta.json').read_text());ns=load_analysis_functions();rows=[];counts={}
    for sym,mode in meta['markets']:
        r,c=replay(root,sym,mode,meta['start'],meta['cutoff'],ns);rows.extend(r);counts[sym+'|'+mode]=c;print(sym,c,flush=True)
    # Chronological halves, not a model training/tuning split.
    split=meta['start']+3*86400000
    summaries={k:summarize(r) for k,r in [('ALL',rows),('EARLY',[x for x in rows if x['as_of_ms']<=split-6*FRAME_MS[FRAMES[x['mode']][0]]]),('LATE',[x for x in rows if x['as_of_ms']>split])]}
    Path(args.out).write_text(json.dumps({'meta':meta,'counts':counts,'summaries':summaries,'rows':rows,
         'not_a_strategy_return':True,'weights_changed':False},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
