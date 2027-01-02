"""5.55: expose exact pre-existing swing research definitions on live scans.
No score change, order, forecast probability, additional market requests, or
selection/filter change. Keep recent price direction distinct from EMA trend.
"""
from badang_wave_validity_553 import verified_frame,boundary,HOUR
from badang_decision_427 import FRAME_MS
from badang_ema_context_539 import metrics
from math import isfinite

FRAMES=('1H','4H','1D')
LOOKBACK=260
DIRECTIONS=('UP','DOWN')
def side(a,b):return 'UP' if a>b else 'DOWN' if a<b else 'FLAT'
def relation(a,b):
    if a not in DIRECTIONS or b not in DIRECTIONS:return 'UNAVAILABLE' if 'UNAVAILABLE' in (a,b) else 'NEUTRAL'
    return 'ALIGNED' if a==b else 'OPPOSED'

def verified_parent(bars,hourly,tf,end):
    if not hourly:return False
    overlap=[b for b in hourly if end-FRAME_MS[tf]<=b[0]<end]
    if [b[0] for b in overlap]!=list(range(end-FRAME_MS[tf],end,HOUR)):return False
    return (overlap[0][1],max(b[2] for b in overlap),min(b[3] for b in overlap),overlap[-1][4])==tuple(bars[-1][1:5])

def frame_context(bars,hourly,tf,asof):
    end=boundary(tf,asof)
    out={'timeframe':tf,'status':'UNAVAILABLE','reason':'CANDLE_UNVERIFIED','reference_close_ms':end,
         'closed_count':len(bars) if bars else 0,'ema_direction':'UNAVAILABLE','reference_price':None,
         'ema20':None,'ema50':None,'first_open_ms':None}
    if not bars:return out
    if tf!='1H' and not verified_parent(bars,hourly,tf,end):return dict(out,reason='PARENT_CHILD_UNVERIFIED')
    if len(bars)<LOOKBACK:return dict(out,reason='INSUFFICIENT_260_CLOSED_BARS')
    series=bars[-LOOKBACK:];values=metrics(series)['values'];a=values['20']['price'];b=values['50']['price']
    return dict(out,status='AVAILABLE',reason=None,reference_price=series[-1][4],
                first_open_ms=series[0][0],ema20=a,ema50=b,ema_direction=side(a,b))

def price_context(bars,asof):
    if not bars:return {'status':'UNAVAILABLE','direction':'UNAVAILABLE'}
    tail=bars[-4:];end=boundary('1H',asof);o=tail[0][1];c=tail[-1][4]
    if len(tail)!=4 or tail[0][0]!=end-4*HOUR:return {'status':'UNAVAILABLE','direction':'UNAVAILABLE'}
    return {'status':'AVAILABLE','direction':side(c,o),'first_open_ms':tail[0][0],
            'end_close_ms':end,'first_open_price':o,'last_close_price':c,
            'change_pct':(c/o-1)*100,'bar_count':4}

def swing_context(item,frame_data,mode,asof):
    root={'version':'5.55','status':'UNAVAILABLE','symbol':item.get('symbol'),'mode':mode,
          'source_exchange':'bitget','as_of_ms':asof,'lookback':LOOKBACK,
          'used_in_score':False,'entry_gate_changed':False,'order_authorized':False,
          'performance_validated':False,'is_probability':False,'frames':{},
          'prior4_price':{'status':'UNAVAILABLE','direction':'UNAVAILABLE'},
          'ema_alignment':'UNAVAILABLE','price_vs_1h_ema':'UNAVAILABLE',
          'candidate_direction':'UNAVAILABLE','candidate_conflicts':[]}
    if mode!='swing':return dict(root,status='NOT_APPLICABLE')
    if (type(asof) is not int or asof<=0 or item.get('analysis_as_of_ms')!=asof
        or item.get('exchange')!='bitget' or item.get('mode')!=mode or not isinstance(item.get('symbol'),str)):
        return root
    data={tf:verified_frame(frame_data.get(tf),tf,item['symbol'],asof) for tf in FRAMES}
    hourly=data['1H'];ref=item.get('analysis_reference_price')
    # Never mix an analysis from a different closing bar with this evidence.
    if not hourly or type(ref) not in (float,int) or not isfinite(ref) or hourly[-1][4]!=ref:
        return root
    frames={tf:frame_context(data[tf],hourly,tf,asof) for tf in FRAMES}
    p=price_context(hourly,asof);base=frames['1H']['ema_direction']
    ds=[frames[tf]['ema_direction'] for tf in FRAMES]
    alignment=('UNAVAILABLE' if 'UNAVAILABLE' in ds else 'ALIGNED' if len(set(ds))==1 and ds[0] in DIRECTIONS
               else 'OPPOSED' if set(DIRECTIONS).issubset(ds) else 'NEUTRAL')
    cand={'LONG':'UP','SHORT':'DOWN'}.get(item.get('technical_side'),'UNAVAILABLE')
    conflicts=[tf for tf in FRAMES if relation(cand,frames[tf]['ema_direction'])=='OPPOSED']
    if relation(cand,p['direction'])=='OPPOSED':conflicts.append('PRIOR4_PRICE')
    return dict(root,status='AVAILABLE' if all(f['status']=='AVAILABLE' for f in frames.values()) else 'PARTIAL',
                frames=frames,prior4_price=p,ema_alignment=alignment,price_vs_1h_ema=relation(base,p['direction']),
                candidate_direction=cand,candidate_conflicts=conflicts)
