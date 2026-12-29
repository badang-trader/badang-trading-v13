"""Fixed prospective check of shipped 5.44 direction descriptions.

Public Bitget / read-only scanner. No orders, prediction weights or tuning.
Capture the entire fixed cohort before future observations; never credit price
movement between the analysis timestamp and its receipt.
"""
import argparse,concurrent.futures as cf,hashlib,json,math,time,urllib.request,urllib.parse
from collections import Counter,defaultdict
from pathlib import Path
from badang_decision_427 import FRAME_MS
from badang_ema_context_539 import _parse_page
from badang_market_balance_544 import trusted
from badang_oi_archive_536 import SYMBOLS
from research_rebound_quality_537 import fetch

BASE='https://badang-514-ui-bridge-test.onrender.com'
MODES={'scalp':'15m','swing':'1H'}
HORIZON=4
MAX_RESPONSE_AGE_MS=120000
DIRECTION_KEYS=('PRICE_4_BARS','EMA_20_50','RSI_14','MACD_HISTOGRAM','PRICE_VS_EMA_200',
                'LATEST_PIVOT_DIVERGENCE_UP','LATEST_PIVOT_DIVERGENCE_DOWN')
PROTOCOL={'version':'5.45','source_version':'5.44','symbols':list(SYMBOLS),'base_frames':MODES,
          'horizon_bars':HORIZON,'max_response_age_ms':MAX_RESPONSE_AGE_MS,
          'start':'first candle open strictly after receipt of complete scanner response',
          'outcome':'sign of final complete candle close / first full candle open - 1',
          'cohorts':'UP_ONLY if UP and no DOWN; DOWN_ONLY if DOWN and no UP; MIXED if both; NEUTRAL if neither',
          'direction_keys':list(DIRECTION_KEYS),
          'baseline':'PRICE_4_BARS, evaluated on same completed observations',
          'oi_volume':'descriptive strata only, not directional predictions',
          'no_order':True,'no_score_change':True,'no_cost_or_fill_model':True}
def now():return int(time.time()*1000)
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def finite(x):return type(x) in (float,int) and math.isfinite(x)
def sign(x):return 'UP' if x>0 else 'DOWN' if x<0 else 'FLAT'
def cohort(d):
    values=set(d.values())
    return 'MIXED' if {'UP','DOWN'}<=values else 'UP_ONLY' if 'UP' in values else 'DOWN_ONLY' if 'DOWN' in values else 'NEUTRAL'
def make_record(x,symbol,mode,started,received,response_sha):
    tf=MODES[mode];step=FRAME_MS[tf];asof=x.get('analysis_as_of_ms')
    if (x.get('symbol')!=symbol or x.get('exchange')!='bitget' or x.get('mode')!=mode
        or type(asof) is not int or not started-2000<=asof<=received or not 0<=received-asof<=MAX_RESPONSE_AGE_MS):
        raise ValueError('SCAN_IDENTITY_OR_RESPONSE_AGE_UNVERIFIED')
    root=x.get('market_balance_544') or {};wave=x.get('wave_timeline_542') or {}
    if not trusted(root,'5.44',symbol,asof) or not trusted(wave,'5.42',symbol,asof):raise ValueError('UNVERIFIED_SOURCE_VERSION')
    b=root.get('frames',{}).get(tf) or {};w=wave.get('frames',{}).get(tf) or {}
    end=b.get('reference_close_ms');price=b.get('reference_price')
    if (b.get('status')!='AVAILABLE' or w.get('status')!='AVAILABLE' or b.get('timeframe')!=tf or w.get('timeframe')!=tf
        or type(end) is not int or end%step or not 0<=asof-end<step or end!=w.get('reference_close_ms')
        or not finite(price) or price<=0 or price!=w.get('reference_price')):raise ValueError('REFERENCE_FRAME_UNVERIFIED')
    d=b.get('directions');ws=b.get('windows')
    if (not isinstance(d,dict) or not set(DIRECTION_KEYS[:5])<=set(d)<=set(DIRECTION_KEYS)
        or any(v not in ('UP','DOWN','MIXED','UNKNOWN','FLAT') for v in d.values())
        or b.get('opposing_evidence')!=(cohort(d)=='MIXED')
        or not isinstance(ws,list) or len(ws)!=2):raise ValueError('DIRECTION_SOURCE_UNVERIFIED')
    for n,c in zip((1,4),ws):
        if (c.get('start_ms')!=end-n*step or c.get('end_ms')!=end or c.get('bar_count')!=n or c.get('price_frame')!=tf
            or c.get('end_close')!=price or not finite(c.get('start_close')) or c['start_close']<=0
            or c.get('price_change_pct')!=round((price/c['start_close']-1)*100,5)
            or c.get('price_direction')!=sign(c['price_change_pct']) or c.get('used_in_score') is not False):
            raise ValueError('PRICE_WINDOW_UNVERIFIED')
        oi=c.get('oi') or {};ev=oi.get('evidence')
        if oi.get('status')=='AVAILABLE':
            if (not isinstance(ev,dict) or ev.get('start_ms')!=c['start_ms'] or ev.get('end_ms')!=end
                or ev.get('timestamp_kind')!='COMPLETED_BUCKET_END' or ev.get('value_kind')!='LAST_OBSERVATION_WITHIN_BUCKET'
                or not finite(ev.get('start_oi')) or ev['start_oi']<=0 or not finite(ev.get('end_oi')) or ev['end_oi']<0
                or ev.get('oi_change_pct')!=round((ev['end_oi']/ev['start_oi']-1)*100,5)
                or c.get('oi_change_pct')!=ev['oi_change_pct'] or c.get('oi_direction')!=sign(ev['oi_change_pct'])):
                raise ValueError('OI_WINDOW_UNVERIFIED')
        elif oi.get('status')!='UNAVAILABLE' or ev is not None or c.get('oi_change_pct') is not None or c.get('oi_direction')!='UNKNOWN':
            raise ValueError('OI_MISSING_STATE_UNVERIFIED')
        if c.get('volume_context') not in ('ABOVE','BELOW','EQUAL','UNKNOWN'):raise ValueError('VOLUME_WINDOW_UNVERIFIED')
    m=b.get('momentum') or {};em=b.get('ema') or {}
    expected={'PRICE_4_BARS':ws[1]['price_direction'],'EMA_20_50':em.get('direction'),'RSI_14':m.get('rsi_direction'),
              'MACD_HISTOGRAM':m.get('macd_direction'),'PRICE_VS_EMA_200':em.get('values',{}).get('200',{}).get('position','UNKNOWN')}
    tech=x.get('technical_alignment_543') or {};ta=tech.get('frames',{}).get(tf) or {}
    if trusted(tech,'5.43',symbol,asof) and ta.get('status')=='AVAILABLE' and ta.get('reference_close_ms')==end and ta.get('reference_price')==price:
        for a in ta.get('divergences',[]):
            if a.get('is_latest_turn') is True and a.get('direction') in ('UP','DOWN') and any(k.get('status')=='UNBROKEN' for k in a.get('indicators',[])):
                expected['LATEST_PIVOT_DIVERGENCE_'+a['direction']]=a['direction']
    if expected!=d:raise ValueError('DIRECTION_MISMATCH')
    start=(received//step+1)*step
    row={'symbol':symbol,'mode':mode,'frame':tf,'request_started_ms':started,'scan_as_of_ms':asof,'received_ms':received,
         'reference_close_ms':end,'reference_price':price,'future_start_open_ms':start,'due_ms':start+HORIZON*step,
         'response_sha256':response_sha,'cohort':cohort(d),'directions':d,'oi_4bar_direction':ws[1]['oi_direction'],
         'volume_4bar_context':ws[1]['volume_context'],'base_frame_evidence':b,
         'outcome_status':'PENDING'}
    row['record_sha256']=digest(row)
    return row
def capture(symbol,mode):
    started=now()
    url=BASE+'/api/v13-scan?'+urllib.parse.urlencode({'symbol':symbol,'mode':mode,'limit':1,'offset':0})
    with urllib.request.urlopen(url,timeout=120) as r:raw=r.read()
    received=now();d=json.loads(raw);results=d.get('results')
    if not isinstance(results,list) or len(results)!=1:raise ValueError('SCAN_RESULT_UNAVAILABLE')
    return make_record(results[0],symbol,mode,started,received,hashlib.sha256(raw).hexdigest())
def freeze():
    started=now();records=[];failures={}
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        tasks={pool.submit(capture,s,m):(s,m) for s in SYMBOLS for m in MODES}
        for f in cf.as_completed(tasks):
            s,m=tasks[f]
            try:
                r=f.result();records.append(r);print(s,m,r['cohort'],r['due_ms'],flush=True)
            except Exception as e:
                failures[s+'/'+m]=str(e)[:180];print(s,m,'UNAVAILABLE',str(e)[:120],flush=True)
    data={'version':'5.45','study':'prospective frozen 5.44 direction evidence','protocol':PROTOCOL,'protocol_sha256':digest(PROTOCOL),
          'started_ms':started,'finished_ms':now(),'records':sorted(records,key=lambda r:(r['symbol'],r['mode'])),
          'failures':failures}
    data['freeze_sha256']=digest(data)
    return data
def validate_frozen(d):
    if (d.get('version')!='5.45' or d.get('protocol')!=PROTOCOL or d.get('protocol_sha256')!=digest(PROTOCOL)
        or d.get('freeze_sha256')!=digest({k:v for k,v in d.items() if k!='freeze_sha256'})):raise ValueError('FROZEN_PROTOCOL_OR_HASH_MISMATCH')
    planned={(s,m) for s in SYMBOLS for m in MODES};seen=set()
    for r in d['records']:
        key=(r['symbol'],r['mode']);step=FRAME_MS[MODES[key[1]]]
        if (key not in planned or key in seen or r['frame']!=MODES[key[1]] or r.get('outcome_status')!='PENDING'
            or r['record_sha256']!=digest({k:v for k,v in r.items() if k!='record_sha256'})
            or r['cohort']!=cohort(r['directions']) or not d['started_ms']<=r['request_started_ms']<=r['received_ms']<=d['finished_ms']
            or not 0<=r['received_ms']-r['scan_as_of_ms']<=MAX_RESPONSE_AGE_MS or not 0<=r['scan_as_of_ms']-r['reference_close_ms']<step
            or r['future_start_open_ms']!=(r['received_ms']//step+1)*step or r['due_ms']!=r['future_start_open_ms']+HORIZON*step
            or r['reference_close_ms']>=r['future_start_open_ms']):raise ValueError('INVALID_FROZEN_RECORD')
        seen.add(key)
    failed={tuple(k.split('/')) for k in d['failures']}
    if failed&seen or seen|failed!=planned:raise ValueError('COHORT_COVERAGE_MISMATCH')
    return d
def evaluate(r,page,observed,page_sha):
    if observed<r['due_ms']:raise ValueError('OUTCOME_NOT_DUE')
    step=FRAME_MS[r['frame']];start=r['future_start_open_ms'];end=r['due_ms']
    idx=_parse_page(page,r['frame'],end)
    bars=[idx.get(t) for t in range(start,end,step)]
    if len(bars)!=HORIZON or any(b is None for b in bars):raise ValueError('EXACT_FUTURE_CANDLES_MISSING')
    entry=bars[0][1];close=bars[-1][4];ret=(close/entry-1)*100
    return {'symbol':r['symbol'],'mode':r['mode'],'frame':r['frame'],'record_sha256':r['record_sha256'],
            'observed_ms':observed,'start_open_ms':start,'end_close_ms':end,'first_open':entry,'last_close':close,
            'change_pct':ret,'movement':sign(close-entry),'bars':bars,'candle_page_sha256':page_sha}
def follow_one(r):
    if now()<r['due_ms']:raise ValueError('OUTCOME_NOT_DUE')
    page,sha=fetch('/api/v2/mix/market/history-candles',dict(symbol=r['symbol'],productType='USDT-FUTURES',
        granularity=r['frame'],limit=200,endTime=r['due_ms']))
    return evaluate(r,page,now(),sha)
def summarize(records,results):
    by_id={r['record_sha256']:r for r in records};group=defaultdict(Counter);ind=defaultdict(Counter);flows=defaultdict(Counter);seen=set()
    for o in results:
        rid=o['record_sha256']
        if rid in seen or rid not in by_id:raise ValueError('DUPLICATE_OR_UNKNOWN_OUTCOME')
        seen.add(rid);r=by_id[rid]
        if o['symbol']!=r['symbol'] or o['mode']!=r['mode'] or o['start_open_ms']!=r['future_start_open_ms'] or o['end_close_ms']!=r['due_ms']:raise ValueError('OUTCOME_IDENTITY_MISMATCH')
        move=o['movement']
        for label in ('ALL',r['mode']):
            c=group[label+'/'+r['cohort']];c[move]+=1
            if r['cohort'] in ('UP_ONLY','DOWN_ONLY'):
                want='UP' if r['cohort']=='UP_ONLY' else 'DOWN'
                c['MATCH' if move==want else 'FLAT_OUTCOME' if move=='FLAT' else 'OPPOSED']+=1
            for k in DIRECTION_KEYS:
                v=r['directions'].get(k,'UNKNOWN');c=ind[label+'/'+k]
                c['OBSERVED']+=1
                if v in ('UP','DOWN'):c['MATCH' if v==move else 'FLAT_OUTCOME' if move=='FLAT' else 'OPPOSED']+=1
                else:c['ABSTAIN']+=1
            flows[label+'/OI_'+r['oi_4bar_direction']][move]+=1
            flows[label+'/VOLUME_'+r['volume_4bar_context']][move]+=1
    return {'cohort_outcomes':{k:dict(v) for k,v in sorted(group.items())},'individual_indicators':{k:dict(v) for k,v in sorted(ind.items())},
            'non_directional_context':{k:dict(v) for k,v in sorted(flows.items())},'completed_observations':len(seen)}
def follow(frozen):
    d=validate_frozen(frozen);cut=now();ready=[r for r in d['records'] if r['due_ms']<=cut];results=[];failures={}
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        tasks={pool.submit(follow_one,r):r for r in ready}
        for f in cf.as_completed(tasks):
            r=tasks[f]
            try:results.append(f.result())
            except Exception as e:failures[r['symbol']+'/'+r['mode']]=str(e)[:180]
    return {'version':'5.45','study':'forward observations of frozen 5.44 evidence','freeze_sha256':d['freeze_sha256'],
            'follow_cutoff_ms':cut,'ready':len(ready),'not_yet_due':len(d['records'])-len(ready),
            'failures':failures,'results':sorted(results,key=lambda r:(r['symbol'],r['mode'])),'summary':summarize(d['records'],results)}
def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);p.add_argument('--follow',type=Path)
    a=p.parse_args()
    if a.out.exists():raise ValueError('REFUSE_OVERWRITE')
    d=follow(json.loads(a.follow.read_text())) if a.follow else freeze()
    if not a.follow:validate_frozen(d)
    with a.out.open('x') as f:json.dump(d,f,separators=(',',':'),ensure_ascii=False,allow_nan=False)
    print('records',len(d.get('records',d.get('results',[]))),'failures',d['failures'],flush=True)
if __name__=='__main__':main()
