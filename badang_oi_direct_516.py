"""Read-only Bitget V3 OI history; cross-check actual bucket timestamps."""
import math

PERIOD_MS = {'5m': 300000, '15m': 900000, '1h': 3600000,
             '4h': 14400000, '1d': 86400000}


def _number(raw):
    if isinstance(raw, bool):
        raise ValueError('Boolean OI field')
    value = float(raw)
    if not math.isfinite(value) or value < 0:
        raise ValueError('Invalid OI field')
    return value


def parse_history(payload, symbol, period, as_of_ms):
    rows = payload.get('list') if isinstance(payload, dict) else None
    if not isinstance(rows, list) or len(rows) > 10000:
        raise ValueError('Invalid OI history list')
    if period not in PERIOD_MS:
        raise ValueError('Invalid OI period')
    points = {}
    for row in rows:
        if not isinstance(row, dict) or row.get('symbol') != symbol:
            raise ValueError('Invalid OI history symbol')
        stamp = _number(row['timestamp'])
        if not stamp.is_integer() or stamp <= 0:
            raise ValueError('Invalid OI period-end timestamp')
        ts = int(stamp)
        if ts > as_of_ms:
            continue
        value = _number(row['openInterest'])
        if ts in points and points[ts] != value:
            raise ValueError('Conflicting OI observations')
        points[ts] = value
    return points


def normalize_history(raw_series, as_of_ms):
    """Live payloads label bucket OPEN despite docs calling it END.
    Confirm this independently for each coarser series using finer last samples.
    If the exchange changes semantics or data are insufficient, fail closed.
    """
    normalized, checks = {}, {}
    adjacent = [('5m','15m'), ('15m','1h'), ('1h','4h'), ('4h','1d')]
    proven = set()
    for fine, coarse in adjacent:
        fine_points, coarse_points = raw_series.get(fine,{}), raw_series.get(coarse,{})
        fstep, cstep = PERIOD_MS[fine], PERIOD_MS[coarse]
        matches = mismatches = same_timestamp_diff = 0
        for t, value in coarse_points.items():
            if t+cstep > as_of_ms:
                continue
            expected = fine_points.get(t+cstep-fstep)
            if expected is None:
                continue
            if math.isclose(value, expected, rel_tol=1e-9, abs_tol=1e-8):
                matches += 1
                same = fine_points.get(t)
                if same is not None and not math.isclose(value,same,rel_tol=1e-9,abs_tol=1e-8):
                    same_timestamp_diff += 1
            else:
                mismatches += 1
        verified = matches >= 2 and mismatches == 0 and same_timestamp_diff >= 1
        checks[coarse] = {'finer_period':fine,'shifted_matches':matches,
                          'shifted_mismatches':mismatches,
                          'same_timestamp_diff':same_timestamp_diff,
                          'verified':verified}
        if verified:
            proven.add(coarse)
            if fine == '5m':
                proven.add(fine)
    for period in proven:
        step = PERIOD_MS[period]
        normalized[period] = {t+step:v for t,v in raw_series.get(period,{}).items()
                              if t+step <= as_of_ms}
    return normalized, checks


def endpoint_change(points, start, end):
    if start >= end or start not in points or end not in points or points[start] <= 0:
        return None
    change = (points[end] / points[start] - 1) * 100
    if not math.isfinite(change):
        return None
    return {'start_ms': start, 'end_ms': end, 'start_oi': points[start],
            'end_oi': points[end], 'oi_change_pct': round(change, 5),
            'unit': 'base_coin', 'timestamp_kind': 'COMPLETED_BUCKET_END',
            'value_kind': 'LAST_OBSERVATION_WITHIN_BUCKET'}


def recent_change(points, period, as_of_ms):
    step = PERIOD_MS[period]
    end = max((t for t in points if t <= as_of_ms), default=0)
    if not end or as_of_ms - end > step + 300000:
        return None
    return endpoint_change(points, end - step, end)


def wave_interval_changes_direct(series, intervals, as_of_ms):
    """Same-series exact endpoints, no DB, interpolation or future observation."""
    result = {}
    for start, end in set(intervals):
        key = (start, end)
        result[key] = {'status': 'OI_HISTORY_ENDPOINT_MISSING',
                       'source_exchange': 'bitget', 'start_ms': start, 'end_ms': end,
                       'oi_change_pct': None, 'continuous_coverage_verified': False,
                       'used_in_score': False, 'missing_reason': 'NO_VERIFIED_SERIES'}
        if not 0 < start < end <= as_of_ms:
            result[key]['missing_reason']='INVALID_OR_FUTURE_INTERVAL'
            continue
        covering=[points for points in series.values() if points and min(points)<=start<end<=max(points)]
        if covering:
            result[key]['missing_reason']='EXACT_BOUNDARY_OR_OBSERVATION_MISSING'
        elif any(series.values()):
            result[key]['missing_reason']='OUTSIDE_SINGLE_SERIES_RANGE'
        # Prefer finer granularity. Both endpoints must be in one series.
        for period in PERIOD_MS:
            points = series.get(period, {})
            evidence = endpoint_change(points, start, end)
            if evidence is not None:
                result[key].update(evidence, status='ENDPOINTS_AVAILABLE',
                                   source_period=period, missing_reason=None)
                break
    return result
