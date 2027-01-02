"""Read-only context for 5.33 price bands, not an entry/stop/order instruction."""
from badang_decision_427 import FRAME_MS
from badang_price_story_528 import obj,positive

def level_context(item):
    """Distance to existing band in same-frame average true range units.
    Use only the already verified 5.33 reference and matching 5.14 ATR. The
    invalidation boundary is the opposite edge of the band, not a stop price.
    """
    r=obj(item.get('level_strength_533'));p=obj(item.get('reversal_path_514'))
    out={'version':'5.34','status':'UNAVAILABLE','used_in_score':False,
         'entry_gate_changed':False,'order_authorized':False,'is_probability':False,
         'source_exchange':'bitget','sides':{},'reason':'REFERENCE_UNVERIFIED'}
    frame=r.get('reference_frame');ref=r.get('reference_price');end=r.get('reference_close_ms')
    atr=p.get('atr14_wilder');asof=item.get('analysis_as_of_ms')
    if (item.get('exchange')!='bitget' or r.get('version')!='5.33'
        or r.get('status')!='AVAILABLE' or r.get('source_exchange')!='bitget'
        or r.get('used_in_score') is not False or r.get('is_probability') is not False
        or r.get('entry_gate_changed') is not False or r.get('order_authorized') is not False
        or p.get('status')!='AVAILABLE' or p.get('score_is_probability') is not False
        or frame not in ('5m','1H') or type(end) is not int or type(asof) is not int
        or not 0<=asof-end<=FRAME_MS[frame]+300000
        or p.get('history_timeframe')!=frame or p.get('reference_close_ms')!=end
        or p.get('reference_price')!=ref or not positive(ref) or not positive(atr)
        or frame not in (r.get('verified_frames') or [])):
        return out
    sides={}
    for side in ('SUPPORT','RESISTANCE'):
        group=obj(obj(r.get('sides')).get(side))
        zones=group.get('zones')
        if not isinstance(zones,list):continue
        result={}
        for key in ('nearest','best'):
            z=obj(group.get(key));low=z.get('low');high=z.get('high')
            if (z.get('side')!=side or z.get('position')!='EXPECTED_SIDE'
                or not positive(low) or not positive(high) or low>=high
                or z not in zones or not (ref>high if side=='SUPPORT' else ref<low)):
                continue
            gap=(ref-high) if side=='SUPPORT' else (low-ref)
            last=z.get('last_reaction_ms');count=z.get('separate_reactions')
            if type(last) is not int or not 0<last<=end or type(count) is not int or count<1:
                last=None
            result[key]={'side':side,'low':low,'high':high,
                         'gap_to_near_edge_atr':round(gap/atr,6),
                         'gap_to_near_edge_pct':round(gap/ref*100,6),
                         'recheck_boundary':low if side=='SUPPORT' else high,
                         'recheck_on_close':'BELOW' if side=='SUPPORT' else 'ABOVE',
                         'last_reaction_close_ms':last}
        if result:sides[side]=result
    if not sides:return dict(out,reason='NO_ELIGIBLE_BANDS')
    return dict(out,status='AVAILABLE',reason=None,reference_frame=frame,
                reference_close_ms=end,reference_price=ref,atr14=atr,
                distance_basis='WILDER_ATR14_SAME_FRAME',sides=sides)
