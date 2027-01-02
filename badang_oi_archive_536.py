"""Read-only, versioned archive of verified Bitget V3 completed bucket observations.

Raw timestamp/quantity pairs are retained, evidence rechecked on read. Archive
data are only eligible after actual capture availability, never backdated.
The archive is independent of legacy spot observations and all scoring.
"""
from collections import Counter
from functools import lru_cache
from pathlib import Path
import hashlib,json,math,re
from badang_oi_direct_516 import PERIOD_MS,parse_history,normalize_history,endpoint_change

VERSION='5.36'
ARCHIVE=Path(__file__).resolve().parent/'research_data'/'oi_archive_536.json'
SYMBOLS=('BTCUSDT','ETHUSDT','SOLUSDT','STRKUSDT','XRPUSDT','SUIUSDT','DOGEUSDT','AVAXUSDT','ADAUSDT','LINKUSDT')
DAY=86400000
MAX_CAPTURES_PER_SYMBOL=120
MAX_ARCHIVE_BYTES=8_000_000
def empty_archive():
    return {'version':VERSION,'source_exchange':'bitget','unit':'base_coin',
            'timestamp_kind':'RAW_BUCKET_OPEN_CROSSCHECK_REQUIRED','captures':[]}
def _valid_symbol(s):
    return isinstance(s,str) and bool(re.fullmatch(r'[A-Z0-9]{1,30}USDT',s))
def _finite(v):
    return not isinstance(v,bool) and isinstance(v,(int,float)) and math.isfinite(v) and v>=0
def _same(a,b):
    return _finite(a) and _finite(b) and math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-8)
def _stamp(v):
    return type(v) is int and v>0
def _hash(x):
    return hashlib.sha256(json.dumps(x,separators=(',',':'),sort_keys=True).encode()).hexdigest()
def make_capture(symbol,cutoff_ms,available_ms,payloads,origin='LIVE_CAPTURE'):
    if not (_valid_symbol(symbol) and _stamp(cutoff_ms) and _stamp(available_ms)
            and cutoff_ms<=available_ms and origin in ('LIVE_CAPTURE','LEGACY_REVALIDATED')):
        raise ValueError('invalid capture identity')
    raw={};hashes={}
    for p,payload in payloads.items():
        if p not in PERIOD_MS:continue
        try:
            points=parse_history(payload,symbol,p,cutoff_ms)
            # Reject off-grid labels instead of silently accepting a changed API.
            if any(t%PERIOD_MS[p] for t in points):continue
            if not points or len(points)>1000:continue
            raw[p]=points;hashes[p]=_hash(payload)
        except (ValueError,TypeError,KeyError,OverflowError):continue
    verified,_=normalize_history(raw,cutoff_ms)
    if not verified:return None
    return {'symbol':symbol,'cutoff_ms':cutoff_ms,'available_ms':available_ms,
            'origin':origin,'raw':{p:[[t,v] for t,v in sorted(pts.items())] for p,pts in raw.items()},
            'payload_sha256':hashes}
def verified_capture(c):
    if not isinstance(c,dict):return {}
    sym=c.get('symbol');cut=c.get('cutoff_ms');available=c.get('available_ms');raw=c.get('raw')
    if not (_valid_symbol(sym) and _stamp(cut) and _stamp(available) and cut<=available
            and c.get('origin') in ('LIVE_CAPTURE','LEGACY_REVALIDATED') and isinstance(raw,dict)):return {}
    hashes=c.get('payload_sha256')
    if not isinstance(hashes,dict):return {}
    series={}
    for p,rows in raw.items():
        if (p not in PERIOD_MS or not isinstance(rows,list) or not 0<len(rows)<=1000
                or not re.fullmatch(r'[0-9a-f]{64}',str(hashes.get(p,'')))):continue
        points={};valid=True
        for r in rows:
            if (not isinstance(r,list) or len(r)!=2 or not _stamp(r[0]) or r[0]>cut
                    or r[0]%PERIOD_MS[p] or not _finite(r[1]) or r[0] in points):
                valid=False;break
            points[r[0]]=r[1]
        if valid:series[p]=points
    norm,_=normalize_history(series,cut)
    return norm
def validate_archive(a):
    if not isinstance(a,dict) or any(a.get(k)!=v for k,v in empty_archive().items() if k!='captures'):
        raise ValueError('unverified archive schema')
    if not isinstance(a.get('captures'),list) or len(a['captures'])>3000:raise ValueError('invalid archive captures')
    return a
@lru_cache(maxsize=2)
def _load(path,mtime_ns,size):
    if size>MAX_ARCHIVE_BYTES:raise ValueError('archive size limit')
    return validate_archive(json.loads(Path(path).read_text()))
def load_archive(path=ARCHIVE):
    path=Path(path);st=path.stat()
    return _load(str(path),st.st_mtime_ns,st.st_size)
def append_captures(a,captures,now_ms):
    validate_archive(a)
    # Idempotent capture identity; retain different captures with same timestamps
    # only if their differing payloads must be checked as possible revisions.
    all_caps={_hash(c):c for c in a['captures']+list(captures)
              if c and verified_capture(c) and now_ms-90*DAY<=c['available_ms']<=now_ms}
    bins={}
    for c in sorted(all_caps.values(),key=lambda v:(v['available_ms'],v['cutoff_ms'])):
        bins.setdefault(c['symbol'],[]).append(c)
    return dict(empty_archive(),captures=[c for sym in sorted(bins) for c in bins[sym][-MAX_CAPTURES_PER_SYMBOL:]])
def archive_points(a,symbol,asof):
    validate_archive(a);out={};conflicts={}
    for c in a['captures']:
        if not isinstance(c,dict) or c.get('symbol')!=symbol or not _stamp(c.get('available_ms')) or c['available_ms']>asof:continue
        for p,pts in verified_capture(c).items():
            dst=out.setdefault(p,{});bad=conflicts.setdefault(p,set())
            for t,v in pts.items():
                if t>asof or t<asof-90*DAY or t in bad:continue
                if t in dst and not _same(dst[t],v):
                    dst.pop(t,None);bad.add(t)
                else:dst[t]=v
    return out,conflicts
def augment(direct,archive,symbol,asof,*,archive_status='AVAILABLE'):
    """Direct series win; only merge archival series with >=2 matching overlaps
    and zero conflicting overlapping values. No nearest-neighbour approximation."""
    if not _valid_symbol(symbol) or not _stamp(asof):raise ValueError('invalid query')
    d={p:{t:v for t,v in direct.get(p,{}).items() if _stamp(t) and t<=asof and not t%step and _finite(v)}
       for p,step in PERIOD_MS.items()}
    points,conflicts=archive_points(archive,symbol,asof)
    result={p:dict(v) for p,v in d.items() if v};diagnostics={}
    for p in PERIOD_MS:
        cur=d[p];old=points.get(p,{});bad=conflicts.get(p,set())
        overlap=set(cur)&set(old)
        mismatched=sum(not _same(cur[t],old[t]) for t in overlap)
        # A conflicting archived timestamp overlapping fresh direct also blocks merging.
        overlap_conflict=len(set(cur)&bad)
        added=0
        if not cur:status='DIRECT_UNVERIFIED'
        elif mismatched or overlap_conflict:status='ARCHIVE_CONFLICT'
        elif not old:status='ARCHIVE_EMPTY'
        elif len(overlap)<2:status='ARCHIVE_OVERLAP_INSUFFICIENT'
        else:
            ext={t:v for t,v in old.items() if t not in cur}
            result[p].update(ext);added=len(ext);status='ARCHIVE_EXTENDED' if added else 'DIRECT_COVERS_ARCHIVE'
        diagnostics[p]={'status':status,'direct_count':len(cur),'archive_count':len(old),
            'matching_overlap':len(overlap)-mismatched,'conflicting_overlap':mismatched+overlap_conflict,
            'archive_conflicts':len(bad),'added_count':added,
            'direct_oldest_ms':min(cur,default=None),'direct_latest_ms':max(cur,default=None),
            'merged_oldest_ms':min(result.get(p,{}),default=None),'merged_latest_ms':max(result.get(p,{}),default=None)}
    return result,{'version':VERSION,'symbol':symbol,'source_exchange':'bitget','as_of_ms':asof,
        'archive_status':archive_status,'periods':diagnostics,'storage_kind':'VERSIONED_REPOSITORY_SNAPSHOT',
        'continuous_collection':False,'used_in_score':False,'entry_gate_changed':False,'order_authorized':False}
def rebound_oi_context(report,direct,merged,episode,mode):
    """Explain exact endpoint availability; only support already validated rebound."""
    p={'scalp':'15m','swing':'1h'}.get(mode)
    if not p or not isinstance(episode,dict) or episode.get('frame')!={'15m':'15m','1h':'1H'}[p]:return None
    start=episode.get('observed_low_close_ms');end=episode.get('reference_close_ms')
    if not _stamp(start) or not _stamp(end) or not start<=end<=report['as_of_ms']:return None
    cur=direct.get(p,{});allp=merged.get(p,{});diag=report['periods'][p]
    evidence=endpoint_change(allp,start,end)
    if start==end:reason='WAIT_NEXT_CLOSE'
    elif evidence:reason='DIRECT' if endpoint_change(cur,start,end) else 'ARCHIVE_SUPPLEMENTED'
    elif start%PERIOD_MS[p] or end%PERIOD_MS[p]:reason='BOUNDARY_MISMATCH'
    elif not cur:reason='DIRECT_UNVERIFIED'
    elif diag['status']=='ARCHIVE_CONFLICT':reason='ARCHIVE_CONFLICT'
    elif not allp:reason='NO_VERIFIED_SERIES'
    elif end>max(allp):reason='LATEST_BUCKET_MISSING'
    elif start<min(allp):reason='HISTORY_TOO_SHORT'
    else:reason='EXACT_ENDPOINT_MISSING'
    return {'period':p,'start_ms':start,'end_ms':end,'reason':reason,
            'start_available':start in allp,'end_available':end in allp,
            'oi_change_pct':evidence['oi_change_pct'] if evidence else None,
            'used_in_score':False,'continuous_coverage_verified':False}
def archive_status(a,asof):
    validate_archive(a);symbols=sorted({c['symbol'] for c in a['captures'] if isinstance(c,dict)
             and _valid_symbol(c.get('symbol')) and _stamp(c.get('available_ms')) and c['available_ms']<=asof and verified_capture(c)})
    counts={};conflicts=0
    for s in symbols:
        points,bad=archive_points(a,s,asof)
        counts[s]={p:len(v) for p,v in points.items()};conflicts+=sum(map(len,bad.values()))
    valid=[c for c in a['captures'] if isinstance(c,dict) and _stamp(c.get('available_ms')) and c['available_ms']<=asof and verified_capture(c)]
    return {'version':VERSION,'source_exchange':'bitget','status':'AVAILABLE' if valid else 'EMPTY',
            'storage_kind':'VERSIONED_REPOSITORY_SNAPSHOT','storage_durable':True,
            'continuous_collection':False,'used_in_score':False,'capture_count':len(valid),
            'symbol_count':len(symbols),'completed_buckets':sum(sum(v.values()) for v in counts.values()),
            'symbol_counts':counts,'conflicting_buckets_excluded':conflicts,
            'last_capture_ms':max((c['available_ms'] for c in valid),default=None)}
