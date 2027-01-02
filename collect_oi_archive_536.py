"""Explicit read-only Bitget collection, atomic local archive write.
Run manually or with a separately configured external scheduler. No orders.
"""
import argparse,concurrent.futures,json,time,urllib.request,urllib.parse
from pathlib import Path
from badang_oi_archive_536 import (ARCHIVE,PERIOD_MS,SYMBOLS,empty_archive,load_archive,
    make_capture,append_captures,archive_status,MAX_ARCHIVE_BYTES)

def collect(symbol):
    cut=int(time.time()*1000);payloads={};failures={}
    for p in PERIOD_MS:
        try:
            u='https://api.bitget.com/api/v3/market/open-interest-history?'+urllib.parse.urlencode({'symbol':symbol,'period':p})
            with urllib.request.urlopen(u,timeout=15) as r:j=json.load(r)
            if j.get('code')!='00000':raise ValueError('Bitget failure')
            payloads[p]=j['data']
        except Exception as e:failures[p]=type(e).__name__
        time.sleep(.14)
    return make_capture(symbol,cut,int(time.time()*1000),payloads),failures

def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,default=ARCHIVE)
    p.add_argument('--legacy',type=Path);args=p.parse_args()
    a=load_archive(args.out) if args.out.exists() else empty_archive()
    captures=[];failures={};available=int(time.time()*1000)
    if args.legacy:
        old=json.loads(args.legacy.read_text());groups={}
        if old.get('source')!='Bitget V3 open-interest-history public payload':raise ValueError('legacy source mismatch')
        for name,data in old['payloads'].items():
            sym,period=name.removesuffix('.json').split('_oi_')
            groups.setdefault(sym,{})[period]=data
        for sym,payloads in groups.items():
            c=make_capture(sym,old['cutoff_ms'],available,payloads,'LEGACY_REVALIDATED')
            if c:captures.append(c)
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        for sym,(capture,err) in zip(SYMBOLS,pool.map(collect,SYMBOLS)):
            if capture:captures.append(capture)
            if err or not capture:failures[sym]=err or {'all':'NO_VERIFIED_SERIES'}
    now=int(time.time()*1000);out=append_captures(a,captures,now)
    data=json.dumps(out,separators=(',',':'),sort_keys=True)
    if len(data.encode())>MAX_ARCHIVE_BYTES:raise ValueError('archive size limit')
    if not captures:raise RuntimeError('no verified capture; preserve prior archive')
    args.out.parent.mkdir(parents=True,exist_ok=True);tmp=args.out.with_suffix('.tmp')
    tmp.write_text(data);tmp.replace(args.out)
    print(json.dumps({'new_captures':len(captures),'failures':failures,'status':archive_status(out,now)},indent=2))
if __name__=='__main__':main()
