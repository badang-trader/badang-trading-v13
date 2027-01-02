"""Replay the new app diagnostic on the immutable 5.52 archived Bitget candles.
This is integration/causality QA, not new out-of-sample directional performance.
"""
import argparse,json
from collections import Counter
from pathlib import Path
from copy import deepcopy
import research_swing_pullback_552 as prior
from badang_decision_427 import structure_review,FRAME_MS
from badang_wave_validity_553 import wave_validity


def records(indices,symbol,a):
    rec={}
    for tf in prior.FRAMES:
        p=prior.prefix(indices[tf],tf,a)
        end=prior.boundary(tf,a);ref=p[-1][4]
        rec[tf]={'exchange':'bitget','symbol':symbol,'candles':p+[(end,ref,ref,ref,ref,0)]}
    item={'symbol':symbol,'mode':'swing','exchange':'bitget','analysis_as_of_ms':a,
          'structure_427':{tf:structure_review(r['candles'],tf,a) for tf,r in rec.items()}}
    return item,rec


def verify(root):
    status=Counter();states=Counter();samples=[];windows=0;compared=0
    archived=prior.read_gz(root/'swing_pullback_552_results.json.gz')
    prior_records={(r['period'],r['symbol'],r['asof_ms']):r for r in archived['records']}
    for label in prior.PERIODS:
        src=prior.read_gz(root/f'swing_pullback_552_sources_{label}.json.gz')
        for symbol in prior.SYMBOLS:
            indices={tf:prior.verified_index(src['sources'][symbol+'/'+tf],label,symbol,tf) for tf in prior.FRAMES}
            for base in prior.cutoffs(label):
                for shift in range(4):
                    a=base+shift*prior.HOUR
                    item,rec=records(indices,symbol,a)
                    result=wave_validity(item,rec,'swing',a)
                    assert result['used_in_score'] is result['entry_gate_changed'] is result['order_authorized'] is False
                    windows+=1
                    for tf,f in result['frames'].items():
                        status[tf+'/'+(f['reason'] or f['status'])]+=1
                        end=f['reference_close_ms'];assert end==prior.boundary(tf,a)
                        if f['status']!='AVAILABLE':
                            assert not f['candidates'] and f['checked_child_bars'] is None
                            continue
                        child=[indices['1H'][t] for t in range(end,a,prior.HOUR)]
                        assert len(child)==f['checked_child_bars']==f['expected_child_bars']
                        for c in f['candidates']:
                            up=c['direction']=='UP';trigger=c['trigger_level'];origin=c['structural_level'];ext=c['wave_end']
                            expected=[]
                            for level,hit,idx in (
                                (trigger,lambda p,l:p<=l if up else p>=l,3 if up else 2),
                                (origin,lambda p,l:p<=l if up else p>=l,3 if up else 2),
                                (ext,lambda p,l:p>l if up else p<l,2 if up else 3)):
                                matching=[b for b in child if level is not None and hit(b[idx],level)]
                                expected.append({'close_ms':matching[0][0]+prior.HOUR,'observed_price':matching[0][idx],'level':level} if matching else None)
                            assert expected==[c['first_trigger_touch'],c['first_structural_touch'],c['first_end_extension']]
                            assert c['known_at_ms']<=end<=a
                            assert c['state']==('BROKEN_ORIGIN' if expected[0] else 'EXTENDED_PAST_END' if expected[2] else 'ACTIVE_HYPOTHESIS' if child else 'NO_NEWER_CLOSED_1H')
                            states[tf+'/'+c['kind']+'/'+c['state']]+=1
                            if c['state'] in ('BROKEN_ORIGIN','EXTENDED_PAST_END') and len(samples)<8:
                                samples.append({'period':label,'symbol':symbol,'as_of_ms':a,'frame':tf,**c})
                        if shift==0:
                            archived_candidates=prior_records[label,symbol,base]['pullbacks'][tf]['candidates']
                            new=[c for c in f['candidates'] if c['kind']=='PULLBACK']
                            assert len(new)==len(archived_candidates)
                            for c,p in zip(new,archived_candidates):
                                assert (c['wave'],c['direction'],c['trigger_level'],c['wave_end'])==(p['wave'],p['direction'],p['origin'],p['wave_end'])
                                assert (c['state'] if c['state']!='NO_NEWER_CLOSED_1H' else 'ACTIVE_HYPOTHESIS')==p['state']
                                compared+=1
    assert windows==720 and sum(status.values())==1440
    return {'windows':windows,'parent_checks':sum(status.values()),'frame_status':dict(sorted(status.items())),
            'candidate_states':dict(sorted(states.items())),'prior_pullback_candidates_compared':compared,
            'examples':samples,'note':'Archived 5.52 sources; staggered hours overlap, not independent forecasts.'}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('artifact_dir',type=Path);a=p.parse_args()
    print(json.dumps(verify(a.artifact_dir),ensure_ascii=False,indent=2))
