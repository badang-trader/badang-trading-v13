"""Reproduce live diagnostic on preserved Bitget snapshots; not new outcomes."""
import argparse,json
from pathlib import Path
from collections import Counter
import research_swing_pullback_552 as prior
from verify_wave_validity_553 import records
from research_swing_pullback_robustness_552 import antecedent
from badang_swing_context_555 import swing_context
from research_swing_prospective_551 import read_gz

def verify(root):
    archived=read_gz(root/'swing_pullback_552_results.json.gz')
    old={(r['period'],r['symbol'],r['asof_ms']):r for r in archived['records']}
    counts=Counter();frames=Counter();n=0
    for label in prior.PERIODS:
        src=read_gz(root/f'swing_pullback_552_sources_{label}.json.gz')
        for symbol in prior.SYMBOLS:
            idx={tf:prior.verified_index(src['sources'][symbol+'/'+tf],label,symbol,tf) for tf in prior.FRAMES}
            for a in prior.cutoffs(label):
                x,raw=records(idx,symbol,a);r=old[label,symbol,a]
                x.update(analysis_reference_price=x['structure_427']['1H']['last_closed_price'],
                         technical_side={'UP':'LONG','DOWN':'SHORT'}.get(r['base_direction'],'WAIT'))
                v=swing_context(x,raw,'swing',a)
                assert v['status']=='AVAILABLE' and not v['used_in_score'] and not v['entry_gate_changed']
                for tf,f in v['frames'].items():
                    e=r['frames'][tf]
                    assert f['ema_direction']==e['ema_direction']
                    assert f['reference_close_ms']==e['reference_close_ms']
                    assert abs(f['ema20']-e['ema20'])<=1e-10*abs(e['ema20']) and abs(f['ema50']-e['ema50'])<=1e-10*abs(e['ema50'])
                    frames[tf]+=1
                assert v['prior4_price']['direction']==antecedent(idx['1H'],a)
                counts['EMA_'+v['ema_alignment']]+=1;counts['PRICE_'+v['price_vs_1h_ema']]+=1
                counts['CANDIDATE_CONFLICT' if v['candidate_conflicts'] else 'NO_CANDIDATE_CONFLICT']+=1
                n+=1
    assert n==180 and sum(frames.values())==540
    return {'observations':n,'frame_evidence_matches':dict(frames),'diagnostic_counts':dict(sorted(counts.items())),
            'source':'5.52 archived Bitget 10 symbols, 3 periods; not new prospective performance'}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);a=p.parse_args()
    print(json.dumps(verify(a.root),indent=2,sort_keys=True))
