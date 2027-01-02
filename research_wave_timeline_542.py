"""Replay chart freshness on real Bitget data; not a forecast/backtest.
Uses already fetched 5.41 candle pages; fixed groups of four consecutive cutoffs.
Do not use prices after each cutoff when selecting confirmed pivots.
"""
import argparse,json
from pathlib import Path
from collections import Counter
from badang_decision_427 import FRAME_MS,structure_review
from badang_wave_timeline_542 import chart_frame
from research_ema_level_540 import prefix,SYMBOLS
from research_rebound_ema_541 import START,END,FRAMES,BASE,collect

def main():
 p=argparse.ArgumentParser();p.add_argument('--data-dir',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--fetch',action='store_true');a=p.parse_args()
 a.data_dir.mkdir(parents=True,exist_ok=True)
 counts=Counter();sources={};examples=[]
 for sym in SYMBOLS:
  for mode,tf in FRAMES:
   if a.fetch:collect(sym,tf,a.data_dir)
   d=json.loads((a.data_dir/f'{sym}_{tf}.json').read_text())
   assert (d['symbol'],d['tf'],d['start'],d['end'])==(sym,tf,START,END)
   idx={int(b[0]):b for b in d['rows']};step=FRAME_MS[tf]
   sources[sym+'/'+tf]={'count':len(idx),'hashes':d['hashes'],'errors':d['errors']}
   for t in range(START,END-3*step+1,16*step):
    previous=None
    for cutoff in range(t,t+4*step,step):
     counts['planned']+=1
     series=prefix(idx,tf,cutoff,BASE)
     if not series:counts['missing_history']+=1;previous=None;continue
     raw,bars=series;rec={'exchange':'bitget','symbol':sym,'candles':raw}
     st=structure_review(raw,tf,cutoff);f=chart_frame(rec,st,tf,sym,cutoff)
     if f['status']!='AVAILABLE':counts['unavailable']+=1;previous=None;continue
     counts['available']+=1
     assert f['reference_close_ms']==cutoff and f['reference_price']==bars[-1][4]
     assert f['bars'][-1]['close']==f['reference_price'] and f['bars'][-1]['open_ms']+step==cutoff
     assert all(b['open_ms']+step<=cutoff and b['close']==float(idx[b['open_ms']][4]) for b in f['bars'])
     for q in f['confirmed_points']:
      assert q['confirmed_close_ms']==q['close_ms']+3*step<=cutoff
      assert q['price']==float(idx[q['open_ms']][2 if q['kind']=='H' else 3])
     counts['candidate_rejections']+=f['candidate_rejections']
     counts['active_candidates']+=len(f['candidates'])
     if not f['candidates']:counts['no_active_candidate']+=1
     for c in f['candidates']:
      assert c['observed_extreme_close_ms']<=cutoff and c['extreme_is_confirmed_pivot'] is False
      assert c['observed_extreme']==float(idx[c['observed_extreme_close_ms']-step][2 if c['direction']=='UP' else 3])
     if previous:
      counts['consecutive_pairs']+=1
      same=previous['confirmed_points'] and f['confirmed_points'] and previous['confirmed_points'][-1]['open_ms']==f['confirmed_points'][-1]['open_ms'] and previous['confirmed_points'][-1]['price']==f['confirmed_points'][-1]['price']
      if same and previous['reference_price']!=f['reference_price']:
       counts['same_pivot_changed_close']+=1
       if previous['candidates'] and f['candidates']:counts['same_pivot_changed_close_with_active']+=1
       if len(examples)<24:examples.append({'symbol':sym,'tf':tf,'pivot_price':f['confirmed_points'][-1]['price'],'pivot_open_ms':f['confirmed_points'][-1]['open_ms'],'previous_close_ms':previous['reference_close_ms'],'previous_close':previous['reference_price'],'current_close_ms':f['reference_close_ms'],'current_close':f['reference_price']})
     previous=f
 out={'version':'5.42','study':'real closed-candle chart freshness replay; reused 5.41 source pages','start_ms':START,'end_ms':END,'sources':sources,'counts':dict(counts),'examples':examples,'not_accuracy_or_strategy_backtest':True,'no_score_change':True}
 a.out.write_text(json.dumps(out,separators=(',',':'),ensure_ascii=False));print(dict(counts))
if __name__=='__main__':main()
