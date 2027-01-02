"""Read-only historical comparison of the existing (unmodified) score.

349 closed primary candles reproduce the usual Bitget live window. A fixed
7-bar sampling grid is independent of score; 1/3/6 future closes are labels
only, never used to score. This is NOT a full strategy replay or win rate.
"""
import argparse,json,math
from badang_analysis_v13 import analyze,technical_direction
from badang_decision_427 import closed_bars,FRAME_MS

WINDOW=349
HORIZONS=(1,3,6)

def validate(record):
    if record.get('source_exchange')!='bitget' or record.get('timeframe') not in ('1H','15m'):
        raise ValueError('Bitget primary timeframe required')
    tf=record['timeframe']; step=FRAME_MS[tf]
    start,end=record['start_ms'],record['end_ms'];raw=record['raw_candles']
    if not 0<start<end or (end-start)%step or len(raw)!=(end-start)//step+WINDOW-1:
        raise ValueError('Archive boundaries or warmup mismatch')
    if int(raw[0][0])!=start-(WINDOW-1)*step or int(raw[-1][0])+step!=end:
        raise ValueError('Archive endpoints mismatch')
    x=raw[-1][4]
    bars,reason=closed_bars(raw+[[end,x,x,x,x,0]],tf,end)
    if bars is None:raise ValueError(reason)
    return bars,step

def replay(record,start,end,*,validated=None):
    bars,step=validated or validate(record)
    if not record['start_ms']<=start<end<=record['end_ms'] or start%step or end%step:
        raise ValueError('Partition boundaries mismatch')
    mode='swing' if record['timeframe']=='1H' else 'scalp'
    selected=[]
    for i in range(WINDOW-1,len(bars)):
        b=bars[i]; t=b[0]
        if not start<=t<end or (t-start)//step%7:continue
        item=analyze(bars[i-WINDOW+1:i+1],mode=mode,symbol=record['symbol'])
        if item.get('status')!='ok':raise ValueError('Score unavailable')
        d=technical_direction(item); side=d['technical_side'];score=d['technical_score']
        cohort='OVER_90' if score>90 else '80_TO_90' if score>=80 else 'BELOW_80'
        event={'open_ms':t,'close_ms':t+step,'score':score,'side':side,'cohort':cohort,
               'event_close':b[4],'score_evidence':item['score_evidence_521'],'outcomes':{}}
        for h in HORIZONS:
            due=t+(h+1)*step
            if i+h>=len(bars) or due>end or side not in ('LONG','SHORT'):
                event['outcomes'][str(h)]={'status':'NEUTRAL' if side=='NEUTRAL' else 'PENDING','direction_pct':None,'due_ms':due}
                continue
            final=bars[i+h]
            assert final[0]+step==due
            # Directional gross price change only. Not entry/exit execution,
            # not a risk-managed strategy, no fees/slippage or leverage.
            change=(final[4]/b[4]-1)*100*(1 if side=='LONG' else -1)
            event['outcomes'][str(h)]={'status':'AVAILABLE','direction_pct':round(change,7),
                'direction_agrees':change>0,'due_ms':due}
        selected.append(event)
    return {'symbol':record['symbol'],'mode':mode,'start_ms':start,'end_ms':end,'samples':selected}

def summarize(samples):
    out={}
    for key in ('OVER_90','80_TO_90','BELOW_80'):
        x=[e for e in samples if e['cohort']==key]
        out[key]={}
        for h in HORIZONS:
            z=[e['outcomes'][str(h)] for e in x];complete=[v for v in z if v['status']=='AVAILABLE']
            out[key][str(h)]={'samples':len(z),'complete':len(complete),
                'direction_agrees':sum(v['direction_agrees'] for v in complete),
                'pending':sum(v['status']=='PENDING' for v in z),
                'neutral':sum(v['status']=='NEUTRAL' for v in z)}
    return out

def main():
    p=argparse.ArgumentParser();p.add_argument('files',nargs='+');p.add_argument('--split-ms',required=True,type=int)
    args=p.parse_args();parts=[]
    for path in args.files:
        with open(path,encoding='utf-8') as f:r=json.load(f)
        v=validate(r)
        for label,start,end in [('EARLIER',r['start_ms'],args.split_ms),('LATER',args.split_ms,r['end_ms'])]:
            x=replay(r,start,end,validated=v);x['partition']=label;parts.append(x)
    summary={}
    for label in ('EARLIER','LATER'):
        for mode in ('ALL','swing','scalp'):
            records=[p for p in parts if p['partition']==label and (mode=='ALL' or mode==p['mode'])]
            rows=[s for p in records for s in p['samples']]
            summary[label+'_'+mode]={side:summarize([r for r in rows if side=='ALL' or r['side']==side]) for side in ('ALL','LONG','SHORT')}
    print(json.dumps({'partitions':parts,'summary':summary,'score_weights_changed':False,
                    'is_full_strategy_or_win_rate':False},ensure_ascii=False,indent=2))

if __name__=='__main__':main()
