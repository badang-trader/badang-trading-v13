"""Prospective actual API-score capture; no trading, no deployment or score change.

The new cohort starts only after the earlier 24h evaluation interval closes.
Preflight is explicitly not an observation and retains no predictions.
"""
import argparse
import copy
import json
import hashlib
import math
from pathlib import Path
from unittest.mock import patch

from badang_analysis_v13 import analyze,ema,technical_direction
from badang_combined_score_524 import combined_score
from badang_summary_audit_521 import summary_audit
from research_swing_alignment_550 import SYMBOLS, FRAMES, HOUR, HORIZONS, boundary, digest
from research_swing_prospective_551 import now, write_gz, read_gz
from badang_decision_427 import FRAME_MS

PREVIOUS_END=1798887600000 # 2027-01-02 20:00 KST
SOURCE_BLOBS={
    'app.py':'bec8b6474aeab72e2f5d939a72c4e868562d354e',
    'badang_analysis_v13.py':'ad8a7535e512a68889cd13cb48004ef76d63ad56',
    'badang_summary_audit_521.py':'4fc3a0065826f4734c6a834030b0188940a20580',
    'badang_combined_score_524.py':'95ea67053d2e46e734f44e35566c732a8e70c1e9',
    'bitget_market_data.py':'7fa2800568c0122a720c09761c89b627980f896b'}
def assert_source_version(root=Path(__file__).resolve().parent):
    for p,expected in SOURCE_BLOBS.items():
        data=(root/p).read_bytes()
        actual=hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()
        if actual!=expected:raise ValueError('SCANNER_SOURCE_CHANGED:'+p)

PROTOCOL={
    'version':'5.58','symbols':list(SYMBOLS),'frames':list(FRAMES),
    'previous_window_end_ms':PREVIOUS_END,'source_blobs':SOURCE_BLOBS,
    'capture':'after previous 24h end; same closed 1H boundary for whole cohort; actual local Flask scan response and exact primary confirmed inputs',
    'future_start':'next full 1H boundary strictly after capture; archive and external commit before future open',
    'horizons_hours':list(HORIZONS),
    'predictors':'actual published technical side, technical score, combined readiness score, component evidence and authoritative gates; no recalibration',
    'score_bands':['0-59','60-79','80-89','90-100','UNAVAILABLE'],
    'comparators':['1H_EMA','4H_EMA','1D_EMA','PRIOR4_PRICE','OPPOSITE_PRIOR4','ALWAYS_UP','ALWAYS_DOWN'],
    'outcome':'future start open to endpoint close, 4/12/24h; same exact 1H/30m cross-validated source; directional accuracy and excursions not trade returns',
    'denominator':'fixed universe incl missing/neutral/wait; common eligible symbols for paired comparison; nested checkpoints never counted as independent market time clusters',
    'flow':'retain actual API OI/CVD availability and context; no backfill or inferred CVD',
    'no_orders':True,'no_score_change':True,'not_trade_return':True
}
SCORE_KEYS=('long_score','short_score','score_evidence_521','entry_reference','rsi','macd_histogram','ema20','ema50','ema200','volume_ratio','atr14','divergences','divergence_details')
def score_band(v):
    if v is None:return 'UNAVAILABLE'
    if type(v) is not int or not 0<=v<=100:raise ValueError('SCORE_RANGE')
    return '0-59' if v<60 else '60-79' if v<80 else '80-89' if v<90 else '90-100'

def direction(a,b):
    return 'UP' if a>b else 'DOWN' if a<b else 'FLAT'

def frame_rows(record,tf,asof):
    if record.get('exchange')!='bitget' or record.get('aggregation_note'):raise ValueError('FRAME_VENUE_OR_AGGREGATION')
    rows=record['candles'][:-1] # exactly the API's scoring inputs
    return normalize_rows(rows,tf,asof)

def normalize_rows(rows,tf,asof):
    step=FRAME_MS[tf];end=boundary(tf,asof)
    if not 205<=len(rows)<=3000:raise ValueError('FRAME_HISTORY_LENGTH')
    clean=[]
    for i,raw in enumerate(rows):
        if len(raw)<6 or any(isinstance(z,bool) for z in raw[:6]):raise ValueError('FRAME_OHLCV')
        t,o,h,l,c,v=map(float,raw[:6])
        if not all(math.isfinite(x) for x in (t,o,h,l,c,v)) or min(o,h,l,c)<=0 or v<0 or h<max(o,c,l) or l>min(o,c):raise ValueError('FRAME_OHLCV')
        expected=end-(len(rows)-i)*step
        if t!=expected:raise ValueError('FRAME_TIME_GRID')
        clean.append([int(t),o,h,l,c,v])
    return clean

def derive(item,frames,asof,symbol):
    if (item.get('symbol'),item.get('mode'),item.get('exchange'),item.get('status'))!=(symbol,'swing','bitget','ok'):raise ValueError('ITEM_IDENTITY')
    if boundary('1H',item['analysis_as_of_ms'])!=asof:raise ValueError('ITEM_BOUNDARY')
    if set(frames)!=set(FRAMES):raise ValueError('FRAME_COVERAGE')
    rows={tf:normalize_rows(frames[tf],tf,asof) for tf in FRAMES}
    for tf in FRAMES:
        closes=[b[4] for b in rows[tf]];e=direction(ema(closes,20)[-1],ema(closes,50)[-1])
        if item['timeframe_trends'][tf]!=('NEUTRAL' if e=='FLAT' else e):raise ValueError('EMA_REPLAY')
        q=item['timeframe_data_audit_49'][tf]
        if q['status']!='OK' or q['closed_bars_assumed']!=len(rows[tf]) or item['candle_freshness_416'][tf]['ok'] is not True:raise ValueError('FRAME_AUDIT')
    if item['analysis_reference_price']!=rows['1H'][-1][4]:raise ValueError('REFERENCE_PRICE')
    base=analyze(rows['1H'],mode='swing',symbol=symbol)
    if base['status']!='ok' or any(digest(base[k])!=digest(item[k]) for k in SCORE_KEYS):raise ValueError('TECHNICAL_SCORE_REPLAY')
    if any(item[k]!=v for k,v in technical_direction(base).items()):raise ValueError('TECHNICAL_DIRECTION')
    summary=summary_audit(item);c=combined_score(item)
    if digest(summary)!=digest(item['summary_audit_521']) or digest(c)!=digest(item['combined_score_524']):raise ValueError('COMBINED_SCORE_REPLAY')
    if c['order_authorized'] is not False or c['score_is_probability'] is not False or c['performance_validated'] is not False:raise ValueError('UNSAFE_SCORE_SCOPE')
    band=score_band(c['score']);side={'LONG':'UP','SHORT':'DOWN','NEUTRAL':'FLAT'}[item['technical_side']]
    if c['review_eligible']!=(band=='90-100'):raise ValueError('REVIEW_SCORE_CONFLICT')
    prior=direction(rows['1H'][-1][4],rows['1H'][-4][1])
    cmp={tf+'_EMA':('FLAT' if item['timeframe_trends'][tf]=='NEUTRAL' else item['timeframe_trends'][tf]) for tf in FRAMES}
    cmp.update(PRIOR4_PRICE=prior,OPPOSITE_PRIOR4={'UP':'DOWN','DOWN':'UP','FLAT':'FLAT'}[prior],ALWAYS_UP='UP',ALWAYS_DOWN='DOWN')
    return {'symbol':symbol,'direction':side,'technical_score':item['technical_score'],
        'combined_score':c['score'],'score_band':band,'score_state':c['status'],
        'review_eligible':c['review_eligible'],'components':c['components'],'reasons':c['reasons'],
        'comparators':cmp,'reference_price':item['analysis_reference_price'],
        'frame_count':{tf:len(rows[tf]) for tf in FRAMES},
        'flow_status':{'oi_available':item.get('futures_data_available',{}).get('oi'),
            'oi_history_available':item.get('futures_data_available',{}).get('oi_history'),
            'cvd_quality':item.get('cvd_quality'),'oi_used_in_technical_score':summary.get('oi_in_score')}}

def capture_one(scan, symbol, asof, clock):
    started=clock()
    if boundary('1H',started)!=asof:raise ValueError('CAPTURE_BOUNDARY_CROSSED')
    item,raw=scan(symbol)
    finished=clock()
    if not started<=item['analysis_as_of_ms']<=finished<asof+HOUR:raise ValueError('CAPTURE_TIMING')
    frames={tf:frame_rows(raw[tf],tf,asof) for tf in FRAMES}
    result=derive(item,frames,asof,symbol)
    return {'started_ms':started,'finished_ms':finished,'item':item,'frames':frames,
        'frame_hashes':{tf:digest(frames[tf]) for tf in FRAMES},'derived':result}

def freeze(scan,clock=now):
    started=clock();asof=boundary('1H',started)
    if asof<PREVIOUS_END:raise ValueError('PRIOR_WINDOW_NOT_FINISHED')
    entries={};errors={}
    for s in SYMBOLS:
        try:entries[s]=capture_one(scan,s,asof,clock)
        except Exception as exc:errors[s]=str(exc)[:200] or type(exc).__name__
    finished=clock()
    d={'protocol':PROTOCOL,'protocol_sha256':digest(PROTOCOL),'asof_ms':asof,'started_ms':started,
       'finished_ms':finished,'future_start_ms':asof+HOUR,
       'due_ms':{str(h):asof+(h+1)*HOUR for h in HORIZONS},'entries':entries,'errors':errors,
       'not_trade_return':True,'order_authorized':False,'score_changed':False}
    d['freeze_sha256']=digest(d);validate(d)
    return d

def validate(d):
    if d['protocol']!=PROTOCOL or d['protocol_sha256']!=digest(PROTOCOL) or d['freeze_sha256']!=digest({k:v for k,v in d.items() if k!='freeze_sha256'}):raise ValueError('FREEZE_HASH')
    a=d['asof_ms'];start=d['started_ms'];end=d['finished_ms']
    if a<PREVIOUS_END or boundary('1H',start)!=a or not a<=start<=end<a+HOUR or d['future_start_ms']!=a+HOUR:raise ValueError('FREEZE_WINDOW')
    if d['due_ms']!={str(h):a+(h+1)*HOUR for h in HORIZONS}:raise ValueError('DUE_GRID')
    if d['order_authorized'] is not False or d['score_changed'] is not False or d['not_trade_return'] is not True:raise ValueError('SCOPE')
    entries=d['entries'];errors=d['errors']
    if set(entries)&set(errors) or set(entries)|set(errors)!=set(SYMBOLS):raise ValueError('UNIVERSE_COVERAGE')
    for s,r in entries.items():
        if not start<=r['started_ms']<=r['item']['analysis_as_of_ms']<=r['finished_ms']<=end:raise ValueError('ENTRY_TIME')
        if r['frame_hashes']!={tf:digest(r['frames'][tf]) for tf in FRAMES}:raise ValueError('FRAME_HASH')
        if digest(r['derived'])!=digest(derive(r['item'],r['frames'],a,s)):raise ValueError('DERIVED_REPLAY')
    return d

def actual_scan(symbol):
    # Isolated in-process API, no production requests or changes, DB disabled.
    import app as server
    if server.database_url():raise ValueError('DATABASE_MUST_BE_DISABLED')
    source={}
    original=server.coherent_frames_416
    def wrapped(symbol_arg,frames,fetcher,**kwargs):
        result=original(symbol_arg,frames,fetcher,**kwargs)
        if source or symbol_arg!=symbol or tuple(frames)!=FRAMES:raise ValueError('UNEXPECTED_PRIMARY_SCAN')
        source.update(copy.deepcopy(result[0]))
        return result
    with patch.object(server,'coherent_frames_416',wrapped),server.app.test_client() as client:
        response=client.get('/api/v13-scan?mode=swing&symbol='+symbol)
        body=response.get_json()
    if response.status_code!=200 or not body or body.get('errors') or len(body.get('results',[]))!=1:raise ValueError('SCAN_FAILED:'+str((body or {}).get('errors'))[:160])
    if body.get('signal_storage',{}).get('storage')!='disabled_stateless_v171':raise ValueError('UNEXPECTED_STORAGE')
    return body['results'][0],source

def main():
    p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--preflight',action='store_true');g.add_argument('--out',type=Path);g.add_argument('--verify',type=Path)
    a=p.parse_args();assert_source_version()
    if a.preflight:
        r=capture_one(actual_scan,'BTCUSDT',boundary('1H',now()),now)
        print(json.dumps({'status':'PASS','preflight_only':True,'no_frozen_prediction':True,
                          'frame_counts':r['derived']['frame_count'],'score_replay':True,'order_authorized':False}))
        return
    if a.verify:d=validate(read_gz(a.verify))
    else:
        if a.out.exists():raise FileExistsError(a.out)
        d=freeze(actual_scan);write_gz(a.out,d);validate(read_gz(a.out))
    print(json.dumps({'freeze_sha256':d['freeze_sha256'],'entries':len(d['entries']),
        'errors':d['errors'],'future_start_ms':d['future_start_ms'],'due_ms':d['due_ms']},ensure_ascii=False))
    if d['errors']:raise SystemExit('INCOMPLETE_COHORT')
if __name__=='__main__':main()
