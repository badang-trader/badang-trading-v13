import os
import re
import time
import math
import json
import logging
import requests
import threading
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from flask import Flask, jsonify, render_template, render_template_string, request
from badang_decision_427 import structure_review, decision_review

app = Flask(__name__)

# BADANG 1.7.2: standalone read-only dashboard route
from badang_dashboard import badang_dashboard
app.register_blueprint(badang_dashboard)
BASE = 'https://api.bitget.com'
S = requests.Session()
API_LOCK = threading.Lock()
LAST_API_CALL = [0.0]

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger('badang')

# ============================================================
# BADANG Trading 1.4
# PostgreSQL recommendation signal history
# Existing 1.3 endpoints and analysis preserved
# ============================================================

DB_INIT_LOCK = threading.Lock()
DB_INITIALIZED = False

CREATE_SIGNALS_TABLE = """
CREATE TABLE IF NOT EXISTS badang_signals (
    id BIGSERIAL PRIMARY KEY,
    symbol VARCHAR(40) NOT NULL,
    mode VARCHAR(12) NOT NULL,
    direction VARCHAR(8) NOT NULL,
    score INTEGER NOT NULL,
    exchange VARCHAR(30),
    reference_time BIGINT NOT NULL,
    detected_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    entry_price DOUBLE PRECISION NOT NULL,
    stop_price DOUBLE PRECISION NOT NULL,
    tp1_price DOUBLE PRECISION NOT NULL,
    tp2_price DOUBLE PRECISION,
    risk_reward DOUBLE PRECISION,
    status VARCHAR(24) NOT NULL DEFAULT 'PENDING',
    analysis_json JSONB,
    CONSTRAINT badang_signals_unique
        UNIQUE (symbol, mode, direction, reference_time)
)
"""


def database_url():
    url = os.environ.get('DATABASE_URL', '').strip()
    if url.startswith('postgres://'):
        url = 'postgresql://' + url[len('postgres://'):]
    return url


def db_connect():
    url = database_url()
    if not url:
        raise RuntimeError('DATABASE_URL 환경변수가 설정되지 않았습니다.')

    import psycopg2
    return psycopg2.connect(
        url,
        connect_timeout=5,
        application_name='badang-trading-v14'
    )


def ensure_database():
    global DB_INITIALIZED

    if DB_INITIALIZED:
        return

    with DB_INIT_LOCK:
        if DB_INITIALIZED:
            return

        conn = db_connect()
        try:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(CREATE_SIGNALS_TABLE)
            DB_INITIALIZED = True
        finally:
            conn.close()


def finite_number(value):
    try:
        if value is None or isinstance(value, bool):
            return None
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


def first_number(data, keys):
    if not isinstance(data, dict):
        return None

    for key in keys:
        number = finite_number(data.get(key))
        if number is not None:
            return number

    return None


def first_dict(data, keys):
    if not isinstance(data, dict):
        return {}

    for key in keys:
        value = data.get(key)
        if isinstance(value, dict):
            return value

    return {}


def get_reference_time(item, candles_data=None):
    """
    Prefer last confirmed candle timestamp.
    No fabricated reference timestamp is allowed.
    """
    if candles_data is not None:
        # A supplied candle history is authoritative: never fall back to an
        # unrelated timestamp if its final confirmed candle is malformed.
        try:
            stamp = finite_number(candles_data[-1][0])
            return int(stamp) if stamp is not None and stamp > 0 else None
        except (IndexError, KeyError, TypeError):
            return None

    for source in (
        item,
        item.get('setup', {}) if isinstance(item, dict) else {}
    ):
        if not isinstance(source, dict):
            continue

        for key in (
            'last_closed',
            'last_closed_time',
            'candle_time',
            'timestamp'
        ):
            value = finite_number(source.get(key))
            if value is not None and value > 0:
                return int(value)

    return None


def extract_v13_signal(item, mode, candles_data=None):
    """
    Return a validated signal or None.

    Records only the final recommendation, never candidate_side
    alone. Missing price fields are not guessed.
    """
    if not isinstance(item, dict):
        return None

    direction = item.get('recommendation')
    if direction not in ('LONG', 'SHORT'):
        return None

    if item.get('trend_aligned') is False:
        return None

    symbol = str(item.get('symbol', '')).upper().strip()
    if not symbol or len(symbol) > 40:
        return None

    score_key = (
        'long_score' if direction == 'LONG'
        else 'short_score'
    )
    score = finite_number(item.get(score_key))
    if score is None or not 0 <= score <= 100:
        return None

    plan = first_dict(
        item,
        ('plan', 'trade_plan', 'scenario', 'trade_setup')
    )

    entry_keys = (
        'entry_reference', 'entry_price',
        'entry', 'suggested_entry'
    )
    stop_keys = (
        'stop_loss', 'stop_price',
        'stop', 'sl'
    )
    tp1_keys = (
        'take_profit_1', 'take_profit1',
        'tp1', 'target_1', 'target1'
    )
    tp2_keys = (
        'take_profit_2', 'take_profit2',
        'tp2', 'target_2', 'target2'
    )

    entry = first_number(item, entry_keys)
    stop = first_number(item, stop_keys)
    tp1 = first_number(item, tp1_keys)
    tp2 = first_number(item, tp2_keys)

    if entry is None:
        entry = first_number(plan, entry_keys)
    if stop is None:
        stop = first_number(plan, stop_keys)
    if tp1 is None:
        tp1 = first_number(plan, tp1_keys)
    if tp2 is None:
        tp2 = first_number(plan, tp2_keys)

    if None in (entry, stop, tp1):
        return None

    if min(entry, stop, tp1) <= 0:
        return None

    if direction == 'LONG':
        valid_prices = stop < entry < tp1
        if tp2 is not None and tp2 <= entry:
            tp2 = None
    else:
        valid_prices = tp1 < entry < stop
        if tp2 is not None and tp2 >= entry:
            tp2 = None

    if not valid_prices:
        return None

    # Prevent impossible second targets and arithmetic overflow from reaching
    # persistent signals. TP2 remains optional, but cannot be contradictory.
    if tp2 is not None:
        if direction == 'LONG' and tp2 <= tp1:
            tp2 = None
        elif direction == 'SHORT' and tp2 >= tp1:
            tp2 = None

    risk = abs(entry - stop)
    if not math.isfinite(risk) or risk <= 0:
        return None

    rr = abs(tp1 - entry) / risk
    if not math.isfinite(rr) or rr <= 0:
        return None
    reference_time = get_reference_time(item, candles_data)
    if reference_time is None:
        return None

    # Normalize seconds to milliseconds when necessary.
    if reference_time < 100000000000:
        reference_time *= 1000

    if reference_time <= 0:
        return None

    return {
        'symbol': symbol,
        'mode': mode,
        'direction': direction,
        'score': int(round(score)),
        'exchange': str(item.get('exchange') or ''),
        'reference_time': reference_time,
        'entry_price': entry,
        'stop_price': stop,
        'tp1_price': tp1,
        'tp2_price': tp2,
        'risk_reward': round(rr, 4),
        'analysis_json': json.dumps(
            item, ensure_ascii=False, default=str
        )
    }


def save_signals(signals):
    """
    Best-effort persistence.
    Database errors must never break the market scanner.
    """
    if not signals:
        return {
            'saved': 0,
            'duplicates': 0,
            'skipped': 0,
            'storage': 'no_eligible_signals'
        }

    if not database_url():
        return {
            'saved': 0,
            'duplicates': 0,
            'skipped': len(signals),
            'storage': 'not_configured'
        }

    try:
        ensure_database()

        conn = db_connect()
        saved = 0

        try:
            with conn:
                with conn.cursor() as cur:
                    for signal in signals:
                        cur.execute(
                            """
                            INSERT INTO badang_signals (
                                symbol, mode, direction, score,
                                exchange, reference_time,
                                entry_price, stop_price,
                                tp1_price, tp2_price,
                                risk_reward, analysis_json
                            )
                            VALUES (
                                %s, %s, %s, %s,
                                %s, %s,
                                %s, %s,
                                %s, %s,
                                %s, %s::jsonb
                            )
                            ON CONFLICT (
                                symbol, mode, direction,
                                reference_time
                            )
                            DO NOTHING
                            RETURNING id
                            """,
                            (
                                signal['symbol'],
                                signal['mode'],
                                signal['direction'],
                                signal['score'],
                                signal['exchange'],
                                signal['reference_time'],
                                signal['entry_price'],
                                signal['stop_price'],
                                signal['tp1_price'],
                                signal['tp2_price'],
                                signal['risk_reward'],
                                signal['analysis_json']
                            )
                        )
                        if cur.fetchone() is not None:
                            saved += 1

            return {
                'saved': saved,
                'duplicates': len(signals) - saved,
                'skipped': 0,
                'storage': 'connected'
            }
        finally:
            conn.close()

    except Exception as exc:
        logger.exception('Signal storage failed: %s', exc)
        return {
            'saved': 0,
            'duplicates': 0,
            'skipped': len(signals),
            'storage': 'error'
        }


def record_v13_results(results, mode, candle_map):
    signals = []

    for item in results:
        try:
            symbol = item.get('symbol', '')
            rows = candle_map.get(symbol)
            signal = extract_v13_signal(item, mode, rows)
            if signal is not None:
                signals.append(signal)
        except Exception:
            logger.exception('Signal extraction failed')

    return save_signals(signals)


# ============================================================
# Original Bitget API functions
# ============================================================

def api(path, params=None):
    for attempt in range(5):
        with API_LOCK:
            elapsed = time.monotonic() - LAST_API_CALL[0]
            if elapsed < 0.4:
                time.sleep(0.4 - elapsed)

            LAST_API_CALL[0] = time.monotonic()

            try:
                r = S.get(
                    BASE + path,
                    params=params,
                    timeout=15
                )

                if r.status_code == 429:
                    retry = True
                else:
                    r.raise_for_status()
                    j = r.json()

                    if j.get('code') == '00000':
                        return j.get('data', [])

                    if str(j.get('code')) in (
                        '429', '40015', '40017'
                    ):
                        retry = True
                    else:
                        raise ValueError(
                            str(j.get('msg', 'API error'))
                        )

            except requests.exceptions.RequestException:
                if attempt == 4:
                    raise
                retry = True

        if retry and attempt < 4:
            time.sleep(min(2 * (attempt + 1), 8))

    raise ValueError(
        'Bitget API 요청 제한 또는 일시적 통신 오류'
    )


def ema(a, n):
    if n <= 0 or not a:
        raise ValueError('EMA requires nonempty prices and positive period')
    v = a[0]
    out = []
    k = 2 / (n + 1)

    for x in a:
        v = x * k + v * (1 - k)
        out.append(v)

    return out


def rsi(a, n=14):
    if n <= 0 or len(a) < n + 1:
        raise ValueError('RSI requires at least period + 1 prices')
    gains = []
    losses = []

    for i in range(1, len(a)):
        d = a[i] - a[i - 1]
        gains.append(max(0, d))
        losses.append(max(0, -d))

    g = sum(gains[:n]) / n
    l = sum(losses[:n]) / n

    for i in range(n, len(gains)):
        g = (g * (n - 1) + gains[i]) / n
        l = (l * (n - 1) + losses[i]) / n

    # Flat prices have neither buying nor selling momentum: RSI is neutral.
    if l == 0:
        return 50.0 if g == 0 else 100.0
    return 100 - 100 / (1 + g / l)


def pivots(a, low=True, w=3):
    """Require a unique local extreme; flat plateaus are not swing pivots."""
    result = []
    for i in range(w, len(a) - w):
        window = a[i-w:i+w+1]
        extreme = min(window) if low else max(window)
        if a[i] == extreme and window.count(extreme) == 1:
            result.append(i)
    return result


def divergence(close, rsis):
    """Return the most recently *confirmed* regular divergence.

    A pivot needs three candles to its right; ties and same-bar
    opposite directions are ambiguous, not a bullish default.
    """
    if len(close) != len(rsis) or len(close) < 8:
        return 'none'
    candidates = []
    for low, label in ((True, 'bullish'), (False, 'bearish')):
        ps = pivots(close, low)
        if len(ps) < 2:
            continue
        i, j = ps[-2:]
        if j - i > 40:
            continue
        if (low and close[j] < close[i] and rsis[j] > rsis[i] + 2 or
                not low and close[j] > close[i] and rsis[j] < rsis[i] - 2):
            candidates.append((j, label))
    if not candidates:
        return 'none'
    newest = max(j for j, _ in candidates)
    directions = {label for j, label in candidates if j == newest}
    return next(iter(directions)) if len(directions) == 1 else 'none'


def candles(symbol, gran):
    from bitget_market_data import fastest_candles

    result = fastest_candles(
        symbol,
        gran,
        exchanges=['bitget']
    )
    # Adapter contract: the last candle is always disposable (forming
    # candle or placeholder). Only confirmed bars may drive signals.
    closed = result['candles'][:-1]
    # Never calculate indicators from duplicated, unsorted or invalid OHLCV.
    # Reject instead of silently sorting/deduplicating (which hides feed gaps).
    previous_ts = None
    for row in closed:
        if len(row) < 6:
            raise ValueError('캔들 필드 부족')
        try:
            ts = int(row[0])
            op, hi, lo, cl, vol = [float(v) for v in row[1:6]]
        except (TypeError, ValueError, OverflowError):
            raise ValueError('캔들 숫자 데이터 오류')
        if previous_ts is not None and ts <= previous_ts:
            raise ValueError('캔들 시간 역순 또는 중복')
        if not all(math.isfinite(v) for v in (op, hi, lo, cl, vol)):
            raise ValueError('캔들 비정상 숫자')
        if lo <= 0 or lo > min(op, cl) or hi < max(op, cl) or vol < 0:
            raise ValueError('캔들 OHLCV 범위 오류')
        previous_ts = ts
    if len(closed) < 205:
        raise ValueError('확정봉 부족: ' + str(len(closed)) + '개 / 최소 205개')
    return closed


def analyze(symbol, gran):
    rows = candles(symbol, gran)

    c = [float(x[4]) for x in rows]
    h = [float(x[2]) for x in rows]
    l = [float(x[3]) for x in rows]
    v = [float(x[5]) for x in rows]

    e20 = ema(c, 20)
    e50 = ema(c, 50)
    e200 = ema(c, 200)

    rs = [50.0] * 15

    for k in range(16, len(c) + 1):
        rs.append(rsi(c[:k]))

    rs = rs[:len(c)]

    mac = [
        a - b
        for a, b in zip(ema(c, 12), ema(c, 26))
    ]
    sig = ema(mac, 9)

    vol = sum(v[-21:-1]) / 20
    ratio = v[-1] / vol if vol else 0

    prev_hi = max(h[-21:-1])
    prev_lo = min(l[-21:-1])
    price = c[-1]

    bull = (
        e20[-1] > e50[-1] > e200[-1]
        and mac[-1] > sig[-1]
        and 48 <= rs[-1] <= 72
    )

    bear = (
        e20[-1] < e50[-1] < e200[-1]
        and mac[-1] < sig[-1]
        and 28 <= rs[-1] <= 52
    )

    div = divergence(c, rs)

    br_up = price > prev_hi and ratio >= 1.2
    br_down = price < prev_lo and ratio >= 1.2

    rng = max(h[-1] - l[-1], 1e-12)
    pos = (price - l[-1]) / rng

    fake_up = br_up and pos < 0.65
    fake_down = br_down and pos > 0.35

    direction = (
        'LONG' if bull
        else 'SHORT' if bear
        else 'WAIT'
    )

    if (
        (direction == 'LONG' and fake_up)
        or (direction == 'SHORT' and fake_down)
    ):
        direction = 'WAIT'

    if (
        (direction == 'LONG' and div == 'bearish')
        or (direction == 'SHORT' and div == 'bullish')
    ):
        direction = 'WAIT'

    trs = [
        max(
            h[i] - l[i],
            abs(h[i] - c[i-1]),
            abs(l[i] - c[i-1])
        )
        for i in range(1, len(c))
    ]

    atr = sum(trs[-14:]) / 14

    stop = (
        min(l[-11:-1]) - 0.2 * atr
        if direction == 'LONG'
        else max(h[-11:-1]) + 0.2 * atr
        if direction == 'SHORT'
        else None
    )

    # A stop on the profit side of entry is not a valid protective stop.
    # Absolute distance would silently turn that invalid setup into a 2R target.
    stop_valid = (
        stop is not None and
        ((direction == 'LONG' and stop < price) or
         (direction == 'SHORT' and stop > price))
    )
    risk = abs(price - stop) if stop_valid else 0

    target = (
        price + 2 * risk
        if direction == 'LONG'
        else price - 2 * risk
        if direction == 'SHORT'
        else None
    )

    if risk <= 0 or (
        target is not None and target <= 0
    ):
        direction = 'WAIT'
        stop = None
        target = None

    return {
        'rows': rows,
        'symbol': symbol,
        'timeframe': gran,
        'price': price,
        'rsi': round(rs[-1], 1),
        'volume_ratio': round(ratio, 2),
        'divergence': div,
        'trend': (
            'UP'
            if e20[-1] > e50[-1] > e200[-1]
            else 'DOWN'
            if e20[-1] < e50[-1] < e200[-1]
            else 'MIXED'
        ),
        'breakout': (
            'UP' if br_up
            else 'DOWN' if br_down
            else 'NONE'
        ),
        'fake_breakout': fake_up or fake_down,
        'direction': direction,
        'stop': stop,
        'target': target,
        'support': prev_lo,
        'resistance': prev_hi,
        'last_closed': int(rows[-1][0]),
        'atr': atr,
        'swing_low': min(l[-11:-1]),
        'swing_high': max(h[-11:-1]),
        'reason': (
            '확정봉 EMA20/50/200, MACD, RSI, '
            '거래량 및 돌파 검증'
        )
    }


def symbols(min_turnover):
    data = api(
        '/api/v2/mix/market/tickers',
        {'productType': 'USDT-FUTURES'}
    )

    out = []

    for x in data:
        try:
            sym = x['symbol']
            turn = float(x.get('usdtVolume', 0))

            if (
                sym.endswith('USDT')
                and turn >= min_turnover
            ):
                out.append((sym, turn))

        except (ValueError, KeyError, TypeError):
            pass

    return sorted(
        out,
        key=lambda z: z[1],
        reverse=True
    )


def flow_analysis(symbol, frame, setup):
    """
    Candle-based proxy, not true trade-side CVD
    or net capital flow.
    """
    rows = setup['rows']

    cl = [float(r[4]) for r in rows]
    op = [float(r[1]) for r in rows]

    turnover = [
        float(r[6])
        if len(r) > 6
        else float(r[5]) * cl[i]
        for i, r in enumerate(rows)
    ]

    signed = [
        (
            1 if cl[i] > op[i]
            else -1 if cl[i] < op[i]
            else 0
        ) * turnover[i]
        for i in range(len(rows))
    ]

    recent = sum(signed[-5:])
    prior = sum(signed[-10:-5])
    volume = sum(turnover[-5:])
    baseline = sum(turnover[-25:-5]) / 4

    strength = volume / baseline if baseline > 0 else 0
    pressure = recent / max(volume, 1e-12)

    if strength >= 1.1 and pressure >= 0.16:
        state = 'BUY'
    elif strength >= 1.1 and pressure <= -0.16:
        state = 'SELL'
    else:
        state = 'NEUTRAL'

    return {
        'state': state,
        'pressure': round(pressure * 100, 1),
        'turnover_ratio': round(strength, 2),
        'delta_proxy': round(recent, 2),
        'delta_change': round(recent - prior, 2),
        'method': (
            '양봉/음봉 거래대금 기반 추정치 '
            '(실제 CVD·순자금 유입 아님)'
        ),
        'oi': 'UNAVAILABLE',
        'funding': 'UNAVAILABLE'
    }


def score_direction(
    setup, higher, flow, direction, lower
):
    up = direction == 'LONG'
    trend = 'UP' if up else 'DOWN'
    opposite = 'bearish' if up else 'bullish'

    score = 0

    score += (
        25 if setup['trend'] == trend else 0
    )
    score += (
        20 if higher == trend else 0
    )
    score += (
        15 if (
            setup['rsi'] >= 52
            if up else setup['rsi'] <= 48
        ) else 0
    )
    score += (
        15 if (
            flow['state'] == 'BUY'
            if up else flow['state'] == 'SELL'
        ) else 0
    )
    score += (
        10 if setup['volume_ratio'] >= 1.1 else 0
    )
    score += (
        10 if lower['divergence'] == (
            'bullish' if up else 'bearish'
        ) else 0
    )
    score += (
        5 if (
            not setup['fake_breakout']
            and setup['divergence'] != opposite
        ) else 0
    )

    return score


def scenario(setup, direction, mode):
    # Never publish a trading scenario from NaN/Inf or malformed levels.
    if direction not in ('LONG', 'SHORT') or mode not in ('scalp', 'swing'):
        return None
    values = {key: finite_number(setup.get(key))
              for key in ('price', 'atr', 'swing_low', 'swing_high')}
    if any(value is None for value in values.values()):
        return None
    price, atr = values['price'], values['atr']
    if price <= 0 or atr <= 0 or values['swing_low'] <= 0 or values['swing_high'] <= 0:
        return None
    if values['swing_low'] > values['swing_high']:
        return None
    up = direction == 'LONG'

    entry = price

    stop = (
        min(
            values['swing_low'],
            entry - 1.2 * atr
        )
        if up
        else max(
            values['swing_high'],
            entry + 1.2 * atr
        )
    )

    risk = (
        entry - stop
        if up else stop - entry
    )

    if not math.isfinite(risk) or risk <= 0 or risk / entry > 0.2:
        return None

    minimum = 1.5 if mode == 'scalp' else 2.0

    tp1 = (
        entry + (risk if up else -risk) * minimum
    )
    tp2 = (
        entry + (risk if up else -risk) * (minimum + 1)
    )

    if not all(math.isfinite(v) and v > 0 for v in (entry, stop, tp1, tp2)):
        return None
    if not ((stop < entry < tp1 < tp2) if up else (tp2 < tp1 < entry < stop)):
        return None

    return {
        'entry': entry,
        'stop': stop,
        'tp1': tp1,
        'tp2': tp2,
        'rr1': minimum,
        'rr2': minimum + 1,
        'invalidation': (
            f"확정봉 종가가 "
            f"{'손절선 아래' if up else '손절선 위'}"
            f"에서 마감"
        ),
        'basis': (
            '확정봉 종가 기준 가상 진입, '
            '최근 구조/ATR 손절, R배수 목표'
        )
    }




ROUNDTRIP_FEE_PCT = 0.12
ROUNDTRIP_SLIPPAGE_PCT = 0.10
MIN_NET_RR = 1.5


def build_decision_plan_425(item, action, precision, mode):
    """Read-only decision support; no additional-entry or automatic orders."""
    side = action.get('side')
    has_direction = side in ('LONG', 'SHORT')
    score = finite_number(item.get('long_score' if side == 'LONG' else 'short_score')) if has_direction else None
    result = {'state':'WAIT','label':'관망','side':side if has_direction else None,
              'score':score,'score_is_probability':False,'entry':None,'stop':None,
              'tp1':None,'tp2':None,'rr1_gross':None,'rr2_gross':None,
              'rr1_net_estimate':None,'rr2_net_estimate':None,
              'max_account_risk_pct':0.5,'fee_assumption_roundtrip_pct':ROUNDTRIP_FEE_PCT,
              'slippage_assumption_roundtrip_pct':ROUNDTRIP_SLIPPAGE_PCT,
              'reasons':[],'note':'분석용 조건부 시나리오. 자동 주문·수익 보장 아님'}
    if not has_direction:
        result['reasons'].append('최근 확정봉에서 가격 행동 트리거 없음')
        return result
    opposite = finite_number(item.get('short_score' if side == 'LONG' else 'long_score'))
    entry,stop,tp1,tp2 = [finite_number(action.get(k)) for k in ('entry','stop','tp1','tp2')]
    if any(x is None or x <= 0 for x in (entry,stop,tp1,tp2)):
        result['reasons'].append('진입·손절·목표 가격 불완전')
        return result
    valid_prices = stop < entry < tp1 < tp2 if side == 'LONG' else tp2 < tp1 < entry < stop
    if not valid_prices:
        result['reasons'].append('가격 순서가 올바르지 않음')
        return result
    risk=abs(entry-stop)
    if risk/entry < 0.001 or risk/entry > 0.08:
        result['reasons'].append('손절 폭이 지나치게 좁거나 넓음')
        return result
    result.update(entry=entry,stop=stop,tp1=tp1,tp2=tp2,
                  rr1_gross=round(abs(tp1-entry)/risk,2),rr2_gross=round(abs(tp2-entry)/risk,2))
    # Illustrative 0.12% round-trip fee plus 0.10% round-trip slippage.
    # Both are explicit assumptions, not live execution-cost estimates.
    execution_cost = entry * (ROUNDTRIP_FEE_PCT + ROUNDTRIP_SLIPPAGE_PCT) / 100
    net_risk=risk+execution_cost
    result['rr1_net_estimate']=round(max(0,abs(tp1-entry)-execution_cost)/net_risk,2)
    result['rr2_net_estimate']=round(max(0,abs(tp2-entry)-execution_cost)/net_risk,2)
    if score is None or score < 80: result['reasons'].append('해당 방향 점수 80점 미만')
    if opposite is not None and score is not None and opposite >= score:
        result['reasons'].append('반대 방향 점수가 같거나 더 높음')
    if item.get('data_quality_warning_411'): result['reasons'].append('확정봉 데이터 검증 경고')
    if item.get('direction_conflict_415') or item.get('direction_conflict_416'):
        result['reasons'].append('시간봉 또는 기술적 방향 충돌')
    if precision.get('status') != 'CANDIDATE':
        result['reasons'].append('가격 행동·위험 검증 미충족')
    if result['rr1_net_estimate'] < MIN_NET_RR:
        result['reasons'].append('수수료·슬리피지 가정 반영 1차 목표 손익비 1.5 미만')
    if result['reasons']:
        result['state']='WAIT' if score is None or score < 80 or item.get('data_quality_warning_411') else 'CONDITIONAL'
        result['label']='관망' if result['state']=='WAIT' else '조건부 진입 대기'
    else:
        result['state']='READY_REVIEW'
        result['label']='진입 조건 충족 · 주문 전 재확인'
    return result

def scan_one(sym, mode):
    frames = (
        ['15m', '30m', '1H']
        if mode == 'scalp'
        else ['1H', '4H', '1D']
    )

    analyses = []
    for frame in frames:
        try:
            analyses.append(analyze(sym, frame))
        except Exception as exc:
            # Preserve the original failure, but identify the exact
            # symbol/timeframe for incomplete historical data diagnosis.
            raise ValueError(f'{sym} {frame}: {exc}') from exc
    lower, setup, higher = analyses

    lower.pop('rows', None)
    higher.pop('rows', None)

    flow = flow_analysis(
        sym, frames[1], setup
    )

    setup.pop('rows', None)

    ls = score_direction(
        setup,
        higher['trend'],
        flow,
        'LONG',
        lower
    )
    ss = score_direction(
        setup,
        higher['trend'],
        flow,
        'SHORT',
        lower
    )

    direction = (
        'LONG' if ls >= ss else 'SHORT'
    )
    chosen = max(ls, ss)

    aligned = (
        setup['trend'] == (
            'UP' if direction == 'LONG'
            else 'DOWN'
        )
        and higher['trend'] == setup['trend']
    )

    opposite = (
        'bearish'
        if direction == 'LONG'
        else 'bullish'
    )

    flow_ok = flow['state'] == (
        'BUY' if direction == 'LONG'
        else 'SELL'
    )

    safe = (
        not setup['fake_breakout']
        and setup['divergence'] != opposite
        and lower['divergence'] != opposite
    )

    plan = scenario(
        setup, direction, mode
    )

    valid = (
        chosen >= 65
        and aligned
        and flow_ok
        and safe
        and plan is not None
    )

    reasons = []

    if not aligned:
        reasons.append('상위봉 추세 불일치')

    if not flow_ok:
        reasons.append('수급 추정치 미확인/반대')

    if not safe:
        reasons.append('다이버전스/돌파 경고')

    if plan is None:
        reasons.append('가격 시나리오 불가')

    if chosen < 65:
        reasons.append('점수 부족')

    return {
        'symbol': sym,
        'mode': mode,
        'signal': (
            direction if valid else 'WAIT'
        ),
        'lean': direction,
        'long_score': ls,
        'short_score': ss,
        'setup': setup,
        'higher': higher['trend'],
        'trigger': lower['divergence'],
        'flow': flow,
        'plan': plan if valid else None,
        'status': (
            '조건부 후보 · 실제 진입 전 확인'
            if valid else '관망'
        ),
        'reason': (
            ', '.join(reasons)
            if reasons
            else '조건 충족 (수익 보장 아님)'
        )
    }


MAJORS = [
    'BTCUSDT',
    'ETHUSDT',
    'SOLUSDT',
    'XRPUSDT',
    'BNBUSDT',
    'DOGEUSDT',
    'ADAUSDT',
    'LINKUSDT',
    'AVAXUSDT',
    'SUIUSDT'
]


@app.route('/api/majors')
def majors():
    mode = request.args.get('mode', 'scalp')

    if mode not in ('scalp', 'swing'):
        return jsonify(
            error='잘못된 분석 모드'
        ), 400

    try:
        available = {
            s for s, _ in symbols(0)
        }
    except Exception as e:
        return jsonify(
            error=(
                'Bitget 종목 목록 조회 실패: '
                + str(e)
            )
        ), 502

    results, errors = [], []
    selected = [
        s for s in MAJORS
        if s in available
    ]

    for s in MAJORS:
        if s not in available:
            errors.append({
                'symbol': s,
                'error': (
                    '현재 USDT 선물 종목 목록에 없음'
                )
            })

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {
            pool.submit(scan_one, s, mode): s
            for s in selected
        }

        for fut in as_completed(futures):
            try:
                results.append(fut.result())
            except Exception as e:
                errors.append({
                    'symbol': futures[fut],
                    'error': str(e)[:120]
                })

    results.sort(
        key=lambda x: MAJORS.index(x['symbol'])
    )

    return jsonify(
        results=results,
        errors=errors,
        server_time=int(time.time())
    )


@app.route('/')
def home():
    return render_template_string(BADANG_ORIGINAL_HTML)


@app.route('/api/scan')
def scan():
    mode = request.args.get(
        'mode', 'scalp'
    )
    mode = (
        mode if mode in ('scalp', 'swing')
        else 'scalp'
    )

    minimum = finite_number(request.args.get('min_turnover', 1000000))
    if minimum is None or minimum < 0:
        return jsonify(error='거래대금 설정 오류'), 400

    offset_raw = request.args.get('offset', '0')
    try:
        offset = int(offset_raw)
        if offset < 0:
            raise ValueError('negative offset')
    except (ValueError, TypeError):
        return jsonify(error='스캔 시작 위치 설정 오류'), 400

    # Validate all request parameters before making a public exchange call.
    try:
        syms = symbols(minimum)
    except Exception as e:
        return jsonify(
            error=(
                'Bitget 종목 조회 실패: '
                + str(e)
            )
        ), 502

    batch = syms[offset:offset+5]
    results, errors = [], []

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {
            pool.submit(scan_one, s, mode): s
            for s, _ in batch
        }

        for fut in as_completed(futures):
            try:
                results.append(fut.result())
            except Exception as e:
                errors.append({
                    'symbol': futures[fut],
                    'error': str(e)[:120]
                })

    return jsonify(
        total=len(syms),
        offset=offset,
        next_offset=min(len(syms), offset+len(batch)),
        results=results,
        errors=errors,
        server_time=int(time.time()),
        recommendations=recommend_candidates(results)
    )


def recommend_candidates(
    results, min_score=80, min_rr=1.5
):
    candidates = []
    threshold = finite_number(min_score)
    minimum_rr = finite_number(min_rr)
    if threshold is None or minimum_rr is None or threshold < 0 or minimum_rr <= 0:
        return []

    for item in results:
        if not isinstance(item, dict):
            continue
        direction = item.get('signal')

        if direction not in ('LONG', 'SHORT'):
            continue

        score = finite_number(item.get(
            'long_score' if direction == 'LONG' else 'short_score'
        ))
        if score is None or not 0 <= score <= 100 or score < threshold:
            continue

        plan = item.get('plan')

        if not isinstance(plan, dict):
            continue

        entry, stop, tp1 = (finite_number(plan.get(k)) for k in ('entry', 'stop', 'tp1'))
        if any(v is None or v <= 0 for v in (entry, stop, tp1)):
            continue

        risk = abs(entry - stop)
        reward = abs(tp1 - entry)

        if (
            not math.isfinite(risk)
            or not math.isfinite(reward)
            or risk <= 0
            or not math.isfinite(reward / risk)
            or reward / risk < minimum_rr
        ):
            continue

        if (
            direction == 'LONG'
            and not (stop < entry < tp1)
        ):
            continue

        if (
            direction == 'SHORT'
            and not (tp1 < entry < stop)
        ):
            continue

        candidate = dict(item)
        candidate['recommend_score'] = score
        candidate['recommend_direction'] = direction
        candidate['risk_reward'] = round(
            reward / risk, 2
        )

        candidates.append(candidate)

    return sorted(
        candidates,
        key=lambda x: x['recommend_score'],
        reverse=True
    )


@app.route('/api/test-exchanges')
def test_exchanges():
    from bitget_market_data import fastest_candles

    symbol = request.args.get(
        'symbol', 'BTCUSDT'
    )
    timeframe = request.args.get(
        'timeframe', '5m'
    )

    if timeframe not in (
        '5m', '15m', '30m',
        '1H', '4H', '1D'
    ):
        return jsonify(
            error='Invalid timeframe'
        ), 400

    exchange = request.args.get(
        'exchange', 'auto'
    ).lower()

    exchanges = (
        ('bitget',)
    )

    if exchange not in (
        'auto', 'bitget'
    ):
        return jsonify(
            error='Invalid exchange'
        ), 400

    try:
        result = fastest_candles(
            symbol,
            timeframe,
            exchanges=exchanges
        )

        return jsonify(
            status='ok',
            exchange=result['exchange'],
            symbol=result['symbol'],
            timeframe=result['timeframe'],
            candle_count=len(result['candles']),
            latency_ms=result['latency_ms']
        )

    except Exception as e:
        return jsonify(
            status='error',
            error=str(e)
        ), 502


@app.route('/api/v13-test')
def v13_test():
    from bitget_market_data import fastest_candles
    from badang_analysis_v13 import analyze

    try:
        symbol = request.args.get(
            'symbol', 'BTCUSDT'
        )

        result = fastest_candles(
            symbol,
            '15m',
            exchanges=['bitget']
        )

        analysis = analyze(
            result['candles'],
            mode='scalp',
            symbol=symbol
        )

        analysis['exchange'] = result['exchange']

        return jsonify(analysis)

    except Exception as e:
        return jsonify(
            error=str(e)
        ), 502


def swing_reference_plan(item):
    """Nearby confirmed structure only; no synthetic reward-multiple targets."""
    entry=finite_number(item.get('analysis_reference_price'))
    side=item.get('technical_side')
    structures=item.get('structure_427') or {}
    base=structures.get('1H') or {}
    atr=finite_number(base.get('atr14'))
    if not entry or entry<=0 or not atr or atr<=0 or side not in ('LONG','SHORT') or base.get('status')!='OK':
        return None
    sign=1 if side=='LONG' else -1
    target_key='resistance_levels' if sign>0 else 'support_levels'
    stop_key='support_levels' if sign>0 else 'resistance_levels'
    # Explicit provisional distance limits, not calibrated probabilities.
    limit=min(6*atr,entry*.08)
    targets=[]
    for tf in ('1H','4H'):
        st=structures.get(tf) or {}
        if st.get('status')!='OK':continue
        for raw in st.get(target_key,[]):
            p=finite_number(raw)
            if p is not None and 0<(p-entry)*sign<=limit:
                targets.append((p,tf))
    targets.sort(key=lambda v:abs(v[0]-entry))
    chosen=[]
    for p,tf in targets:
        if not chosen or abs(p-chosen[-1][0])>=.5*atr:chosen.append((p,tf))
    stops=[]
    for raw in base.get(stop_key,[]):
        p=finite_number(raw)
        if p is not None and (entry-p)*sign>0:
            stop=p-sign*.15*atr
            if stop>0 and 0<(entry-stop)*sign<=min(3*atr,entry*.035):stops.append(stop)
    stop=min(stops,key=lambda p:abs(p-entry)) if stops else None
    tp1=chosen[0][0] if chosen else None
    tp2=chosen[1][0] if len(chosen)>1 else None
    evidence=[]
    for p,tf in chosen[:2]:
        overlaps=[]
        for frame in ('1H','4H'):
            st=structures.get(frame) or {}
            if st.get('status')!='OK':continue
            for wave in (st.get('wave') or {}).get('alternatives',[]):
                if wave.get('direction')!=('UP' if sign>0 else 'DOWN'):continue
                for t in wave.get('future_targets',[]):
                    q=finite_number(t.get('price'))
                    if q is not None and abs(q-p)<=.25*atr:
                        overlaps.append({'timeframe':frame,'wave':wave.get('wave'),'ratio':t.get('ratio'),'price':q})
        evidence.append({'price':p,'structure_frame':tf,'wave_projection_overlap':overlaps,'used_in_score':False})
    return {'side':side,'entry':entry,'stop':stop,'tp1':tp1,'tp2':tp2,
            'target_evidence':evidence,
            'rr1_gross':abs(tp1-entry)/abs(stop-entry) if tp1 is not None and stop is not None else None,
            'target_sources':[tf for p,tf in chosen[:2]],'method':'NEARBY_CONFIRMED_STRUCTURE',
            'distance_limit':limit,'score_is_probability':False}


def stabilize_trade_plan(item):
    """Reject impossible prices; never turn a malformed plan into a signal."""
    if item.get('status') != 'ok':
        return item
    entry = finite_number(item.get('entry_reference'))
    stop = finite_number(item.get('stop_loss'))
    tp1 = finite_number(item.get('take_profit_1'))
    tp2 = finite_number(item.get('take_profit_2'))
    side = item.get('candidate_side')
    valid = (all(v is not None and v > 0 for v in (entry, stop, tp1, tp2))
             and ((side == 'LONG' and stop < entry < tp1 < tp2)
                  or (side == 'SHORT' and tp2 < tp1 < entry < stop)))
    if not valid:
        item['recommendation'] = 'WAIT'
        item['take_profit_1'] = None
        item['take_profit_2'] = None
        item['risk_reward_1'] = None
        item.setdefault('stability_warnings', []).append('INVALID_TRADE_PLAN')
    return item


def check_flow_conflict(item):
    """Strong opposing *sample* flow vetoes a directional suggestion."""
    research = item.get('v17_research') or {}
    imbalance = finite_number(research.get('sample_imbalance'))
    count = research.get('trade_sample_count') or 0
    side = item.get('recommendation')
    if (imbalance is None
            or count < 40 or side not in ('LONG', 'SHORT')):
        return item
    conflict = (side == 'LONG' and imbalance <= -0.12) or (side == 'SHORT' and imbalance >= 0.12)
    if conflict:
        item['recommendation'] = 'WAIT'
        item.setdefault('stability_warnings', []).append('OPPOSING_RECENT_TRADE_SAMPLE')
        research.setdefault('checks', {})['recent_trade_sample_conflicts'] = True
    else:
        research.setdefault('checks', {})['recent_trade_sample_conflicts'] = False
    return item


def structure_levels(candles, entry, side, lookback=40):
    """Descriptive closed-candle range, not an entry signal or prediction.

    Excludes newest candle (possibly still forming). Requires at least 20
    valid earlier OHLC candles. Does not change recommendation or trade plan.
    """
    try:
        entry = finite_number(entry)
        if entry is None or entry <= 0 or side not in ('LONG', 'SHORT'):
            return {'status': 'UNAVAILABLE', 'reason': '기준 가격 또는 방향 확인 불가'}
        rows = list(candles or [])
        prior = rows[:-1][-lookback:]
        valid = []
        for row in prior:
            if len(row) < 5:
                continue
            high, low = finite_number(row[2]), finite_number(row[3])
            if high is not None and low is not None and 0 < low <= high:
                valid.append((high, low))
        if len(valid) < 20:
            return {'status': 'UNAVAILABLE', 'reason': '확인 가능한 이전 캔들 20개 미만'}
        support = min(low for _, low in valid)
        resistance = max(high for high, _ in valid)
        if support >= resistance:
            return {'status': 'UNAVAILABLE', 'reason': '가격 범위 산정 불가'}
        width_pct = (resistance - support) / entry * 100
        if entry > resistance:
            location = 'ABOVE_RANGE'
        elif entry < support:
            location = 'BELOW_RANGE'
        else:
            location = 'INSIDE_RANGE'
        near_pct = 0.3  # Fixed illustrative proximity, not volatility adjusted.
        near_support = abs(entry - support) / entry * 100 <= near_pct
        near_resistance = abs(entry - resistance) / entry * 100 <= near_pct
        return {
            'status': 'AVAILABLE', 'method': 'PREVIOUS_CANDLES_RANGE',
            'lookback_used': len(valid), 'excludes_latest_candle': True,
            'support_reference': support, 'resistance_reference': resistance,
            'position': location, 'range_width_pct': round(width_pct, 3),
            'near_support': near_support, 'near_resistance': near_resistance,
            'proximity_threshold_pct': near_pct,
            'breakout_confirmed': False, 'retest_confirmed': False,
            'note': '최근 이전 캔들의 최고·최저 범위. 실제 지지·저항이나 돌파·재시험을 확정하지 않음'
        }
    except (TypeError, ValueError, IndexError):
        return {'status': 'UNAVAILABLE', 'reason': '캔들 자료 형식 오류'}




def wave_confluence_review(candidate, candle_rows, research=None, candle_exchange=None):
    """Read-only Elliott/Fibonacci/volume confluence; never a trading signal."""
    points = candidate.get('pivot_points') or []
    result = {'status': 'UNAVAILABLE', 'fib': {}, 'volume': {},
              'flow': {'status': 'NOT_LINKED'},
              'warnings': [], 'interpretation': '검증할 전환점이 부족합니다.'}
    if len(points) not in (4, 6):
        return result
    try:
        prices = [float(p['price']) for p in points]
        indices = [int(p['bar_index']) for p in points]
        if any(not math.isfinite(p) or p <= 0 for p in prices):
            return result
        if indices != sorted(indices) or len(set(indices)) != len(indices):
            return result
        # Pivot points require three completed bars on their right.
        # A freshly printed high/low is not yet a confirmed Elliott pivot.
        if indices[0] < 0 or indices[-1] + 3 >= len(candle_rows):
            result['warnings'].append('3개 후속 확정봉이 없어 파동 전환점 미확정')
            return result
        result['status'] = 'AVAILABLE'
        result['fib'] = {'status': 'NOT_APPLICABLE'}
        if len(prices) == 6:
            p0, p1, p2, p3, p4, p5 = prices
            length1, length3, length5 = abs(p1-p0), abs(p3-p2), abs(p5-p4)
            # Fundamental impulse constraints: independent of Fibonacci preferences.
            # These are candidate checks, not evidence that the wave has completed.
            down = p1 < p0
            directional = (p3 < p1 and p5 < p3) if down else (p3 > p1 and p5 > p3)
            wave2_invalid = (p2 >= p0) if down else (p2 <= p0)
            # Standard non-diagonal impulse: wave 4 must not overlap wave 1 territory.
            wave4_overlap = (p4 >= p1) if down else (p4 <= p1)
            wave3_shortest = length3 < min(length1, length5)
            failures = []
            if not directional: failures.append('1·3·5파의 진행 방향 또는 새 고점·저점 조건 불일치')
            if wave2_invalid: failures.append('2파가 파동 시작점을 침범함')
            if wave4_overlap: failures.append('4파가 1파 가격 영역과 겹침 (일반 추진파 기준)')
            if wave3_shortest: failures.append('3파가 1·3·5파 중 가장 짧음')
            result['impulse_rules_38'] = {
                'status': 'CONFLICT' if failures else 'BASIC_RULES_PASS',
                'failures': failures,
                'note': '일반 추진파 기준이며 대각삼각형 등 예외 패턴을 자동 확정하지 않음'
            }
            if min(length1, length3) > 0:
                result['fib'] = {
                    'status': 'AVAILABLE',
                    'wave2_retracement': round(abs(p2-p1)/length1, 4),
                    'wave3_to_wave1': round(length3/length1, 4),
                    'wave4_retracement': round(abs(p4-p3)/length3, 4),
                    'wave5_to_wave1': round(length5/length1, 4),
                    'wave5_vs_wave1_0618': round(p4 + (1 if p5 > p4 else -1)*length1*.618, 8),
                    'wave5_vs_wave1_1000': round(p4 + (1 if p5 > p4 else -1)*length1, 8),
                }
        def segment_volume(a, b):
            vals = []
            for row in candle_rows[a+1:b+1]:
                if len(row) < 6:
                    continue
                v = finite_number(row[5])
                if v is not None and v >= 0:
                    vals.append(v)
            return sum(vals)/len(vals) if vals else None
        if len(prices) == 6:
            v3 = segment_volume(indices[2], indices[3])
            v5 = segment_volume(indices[4], indices[5])
            result['volume'] = {
                'wave3_avg_candle_volume': v3,
                'wave5_avg_candle_volume': v5,
                'wave5_vs_wave3_ratio': round(v5/v3, 3) if v3 and v5 is not None else None,
                'note': '파동 구간별 캔들 평균 거래량 비교. 체결 방향이나 순매수 금액 아님'
            }
        research = research or {}
        source = research.get('source_exchange')
        if source and candle_exchange and source != candle_exchange:
            result['warnings'].append('파생상품 지표와 파동 캔들의 거래소가 달라 직접적인 파동별 수급 비교 불가')
        result['flow'] = {'status': 'NOT_WAVE_ALIGNED',
                          'note': 'OI·펀딩·표본 CVD는 파동 시작~끝과 같은 시간 구간의 완전한 자료가 아니므로 파동별 확증에 사용하지 않음'}
        result['interpretation'] = '파동 구조에 피보나치 비율과 구간 거래량을 대조한 참고 결과. 파동 종료 또는 반전 확정 아님.'
        return result
    except (ValueError, TypeError, IndexError, KeyError, ZeroDivisionError):
        return result



def verify_wave_evidence_44(candidate, timeframe, trend, source_exchange):
    """Conservative, explainable wave evidence. Never changes trading scores."""
    conf = candidate.get('confluence_36') or {}
    rules = conf.get('impulse_rules_38') or {}
    fib = conf.get('fib') or {}
    volume = conf.get('volume') or {}
    pattern = candidate.get('pattern')
    direction = candidate.get('direction')
    conflicts, supports, unknown = [], [], []
    if candidate.get('structure_status') != 'TIME_ORDER_VALID':
        conflicts.append('전환점 시간 순서 검증 실패')
    if pattern == '5-wave impulse candidate':
        if rules.get('status') == 'CONFLICT' or candidate.get('impulse_rule_status') == 'INVALID':
            conflicts.append('기본 추진파 규칙과 충돌')
        elif rules.get('status') == 'BASIC_RULES_PASS':
            supports.append('기본 추진파 규칙에서 명백한 위반 없음')
        else:
            unknown.append('파동 기본 규칙 검증 부족')
        if fib.get('status') == 'AVAILABLE':
            r2 = finite_number(fib.get('wave2_retracement'))
            r4 = finite_number(fib.get('wave4_retracement'))
            if r2 is not None and r4 is not None:
                if r2 >= 1 or r4 >= 1:
                    conflicts.append('되돌림이 이전 파동 전체를 침범')
                elif r2 > .85 or r4 > .85:
                    unknown.append('되돌림이 깊어 파동 시작점 재확인 필요')
                else:
                    supports.append('되돌림 비율에 큰 구조 충돌 없음')
            else:
                unknown.append('피보나치 계산 자료 부족')
        else:
            unknown.append('피보나치 검증 자료 부족')
        vr = finite_number(volume.get('wave5_vs_wave3_ratio'))
        if vr is None:
            unknown.append('파동 구간 거래량 비교 불가')
        elif vr < .85:
            supports.append('5파 구간 거래량 감소 관찰(종료 확정 아님)')
        else:
            unknown.append('거래량만으로 파동 종료 확인 불가')
    else:
        unknown.append('ABC 조정은 현재 비율·거래량 독립 검증 부족')
    relation = candidate.get('temporal_relation_39') or {}
    if relation.get('status') in ('TIME_CONTAINED_UNVERIFIED','PARTIAL_OVERLAP_UNVERIFIED'):
        unknown.append('상위 시간봉과 중복 가능성: 독립 확인 아님')
    elif relation.get('status') == 'NO_COMPARABLE_PARENT':
        unknown.append('상위 시간봉 파동 비교 불가')
    expected = 'UP' if direction in ('UP','LONG','bullish','up') else ('DOWN' if direction in ('DOWN','SHORT','bearish','down') else None)
    if expected and trend in ('UP','DOWN'):
        if expected == trend: supports.append('해당 시간봉의 이동평균 추세와 방향 일치')
        else: unknown.append('해당 시간봉의 추세와 반대: 역추세 후보')
    else:
        unknown.append('추세와 파동 방향 비교 불가')
    if conf.get('flow',{}).get('status') != 'WAVE_ALIGNED_CONFIRMED':
        unknown.append('OI·펀딩·CVD는 동일 파동 구간 수급으로 검증되지 않음')
    if conf.get('warnings'):
        unknown.extend(conf['warnings'])
    status = 'STRUCTURE_CONFLICT' if conflicts else 'PARTIAL_EVIDENCE' if supports else 'INSUFFICIENT_EVIDENCE'
    return {'status':status, 'supports':supports, 'conflicts':conflicts,
            'unverified':unknown, 'independent_confirmation':False,
            'reversal_confirmed':False, 'completion_confirmed':False,
            'source_exchange':source_exchange, 'timeframe':timeframe,
            'note':'파동 근거 점검 결과이며 승률·진입 신호·반등 확정이 아님'}


def breakout_retest_review(candles, lookback=20):
    """Conservative descriptive study of *closed* OHLCV bars only.

    The newest bar is omitted because the exchange adapter does not certify
    whether it has closed. This is not an execution signal.
    """
    unavailable = lambda reason: {'status': 'UNAVAILABLE', 'stage': 'DATA_UNAVAILABLE', 'reason': reason}
    try:
        bars = []
        for row in list(candles or [])[:-1]:
            if len(row) < 6:
                return unavailable('거래량 포함 OHLCV 자료가 부족함')
            op,hi,lo,cl,vol = [finite_number(row[i]) for i in (1,2,3,4,5)]
            if any(v is None for v in (op,hi,lo,cl,vol)) or min(op,lo,cl) <= 0 or hi < max(op,cl,lo) or vol < 0:
                return unavailable('유효하지 않은 캔들 자료')
            bars.append((op,hi,lo,cl,vol, row[0] if row else None))
        if len(bars) < lookback+6:
            return unavailable('완료된 캔들 수 부족')
        # Evaluate most recent 6 closed candles for a breakout against the 20
        # immediately preceding bars. A retest requires at least one later bar.
        for i in range(len(bars)-1, len(bars)-7, -1):
            if i < lookback: break
            prior = bars[i-lookback:i]
            top=max(v[1] for v in prior); bottom=min(v[2] for v in prior)
            op,hi,lo,cl,vol,_timestamp=bars[i]
            direction = 'UP' if cl>top and bars[i-1][3]<=top else 'DOWN' if cl<bottom and bars[i-1][3]>=bottom else None
            if direction is None: continue
            level=top if direction=='UP' else bottom
            baseline=sum(v[4] for v in prior)/lookback
            ratio=vol/baseline if baseline>0 else None
            later=bars[i+1:]
            tolerance=0.0025 # 0.25% illustrative band, not volatility-adjusted
            retest=False
            retest_index=None
            retest_price=None
            retest_time=None
            for j,b in enumerate(later):
                if direction=='UP' and b[2]<=level*(1+tolerance) and b[3]>level:
                    retest=True
                    retest_index=j
                    retest_price=b[3]
                    retest_time=b[5]
                if direction=='DOWN' and b[1]>=level*(1-tolerance) and b[3]<level:
                    retest=True
                    retest_index=j
                    retest_price=b[3]
                    retest_time=b[5]
            invalidated=any((b[3]<level*(1-tolerance) if direction=='UP' else b[3]>level*(1+tolerance)) for b in later)
            stage='INVALIDATED' if invalidated else 'RETEST_CANDIDATE' if retest else 'AWAIT_RETEST' if later else 'BREAKOUT_OBSERVED'
            return {'status':'AVAILABLE','stage':stage,'direction':direction,'level':round(level,10),
                    'bars_since_breakout':len(later),'retest_price':round(retest_price,10) if retest_price is not None else None,'retest_time':retest_time,'bars_since_retest':len(later)-1-retest_index if retest_index is not None else None,'breakout_time':bars[i][5],'latest_closed_price':round(bars[-1][3],10),'currently_beyond_level':(bars[-1][3]>level if direction=='UP' else bars[-1][3]<level),'reference_lookback':lookback,'breakout_volume_ratio':round(ratio,3) if ratio is not None else None,
                    'volume_increased':ratio is not None and ratio>=1.2,
                    'closed_candles_only':True,'retest_tolerance_pct':0.25,
                    'note':'종가와 가격 범위에 근거한 후보 분류. 돌파·재시험의 신뢰도나 진입 적합성은 검증되지 않음'}
        return {'status':'AVAILABLE','stage':'NO_BREAKOUT','closed_candles_only':True,
                'reference_lookback':lookback,'note':'최근 완료된 캔들 6개에서 이전 20개 캔들 범위의 신규 종가 돌파를 발견하지 못함'}
    except (ValueError,TypeError,IndexError):
        return unavailable('캔들 분석 오류')

def price_action_45(candles, trends, mode):
    """Closed-candle, non-lookahead breakout/retest/reversal candidates.

    Prices are indicative candle closes, not live execution quotes.
    """
    try:
        rows = [[float(v) for v in row[1:6]] for row in candles[:-1]]
        if len(rows) < 45 or any(not all(math.isfinite(v) and v > 0 for v in r[:4]) for r in rows[-35:]):
            return {'side': 'WAIT', 'reason': '확정 캔들 자료 부족'}
        # source OHLCV = timestamp, open, high, low, close, volume
        cur, prev = rows[-1], rows[-2]
        op, hi, lo, cl, vol = cur
        history = rows[-17:-1]
        resistance = max(r[1] for r in history)
        support = min(r[2] for r in history)
        recent = rows[-5:-1]
        avg_vol = sum(r[4] for r in rows[-21:-1]) / 20
        vol_ok = avg_vol > 0 and vol >= avg_vol * 1.10
        # Breakout or break-down on a closed candle, not intrabar wick.
        bull_break = cl > resistance and cl > op and vol_ok
        bear_break = cl < support and cl < op and vol_ok
        # Retest: prior close beyond a level; latest candle tests and closes back beyond it.
        prior_res = max(r[1] for r in rows[-18:-2])
        prior_sup = min(r[2] for r in rows[-18:-2])
        bull_retest = prev[3] > prior_res and lo <= prior_res * 1.003 and cl > prior_res and cl > op
        bear_retest = prev[3] < prior_sup and hi >= prior_sup * .997 and cl < prior_sup and cl < op
        # Reversal requires an actual reclaim/rejection and directional candle.
        low_lookback = min(r[2] for r in rows[-13:-1])
        high_lookback = max(r[1] for r in rows[-13:-1])
        bull_turn = (lo <= low_lookback * 1.003 and cl > prev[1] and cl > op
                     and cl > (hi+lo)/2 and vol_ok)
        bear_turn = (hi >= high_lookback * .997 and cl < prev[2] and cl < op
                     and cl < (hi+lo)/2 and vol_ok)
        options = []
        for side, kind, condition, level in (
            ('LONG', '돌파', bull_break, resistance),
            ('SHORT', '하향 이탈', bear_break, support),
            ('LONG', '돌파 후 지지 확인', bull_retest, prior_res),
            ('SHORT', '이탈 후 저항 확인', bear_retest, prior_sup),
            ('LONG', '저점 반등', bull_turn, low_lookback),
            ('SHORT', '고점 반락', bear_turn, high_lookback),
        ):
            if condition:
                options.append((side, kind, level))
        if not options:
            return {'side':'WAIT', 'reason':'최근 확정봉에서 돌파·재시험·반전 조건 미확인',
                    'support':support,'resistance':resistance}
        # Prefer breakout/retest over reversals, and trend-following when tied.
        options.sort(key=lambda z: (z[1] in ('저점 반등','고점 반락'),
                                    trends.get('30m' if mode=='scalp' else '4H') != ('UP' if z[0]=='LONG' else 'DOWN')))
        side, kind, level = options[0]
        direction = 1 if side == 'LONG' else -1
        true_ranges = [max(r[1]-r[2],abs(r[1]-rows[i-1][3]),abs(r[2]-rows[i-1][3]))
                       for i,r in enumerate(rows[-16:],start=len(rows)-16) if i>0]
        atr = sum(true_ranges[-14:])/max(1,len(true_ranges[-14:]))
        if not math.isfinite(atr) or atr<=0:
            return {'side':'WAIT','reason':'변동성 계산 불가'}
        # Stop beyond nearby structure, with a small volatility buffer.
        structure = min(r[2] for r in rows[-7:]) if direction==1 else max(r[1] for r in rows[-7:])
        stop = min(structure - .15*atr, cl - .8*atr) if direction==1 else max(structure+.15*atr,cl+.8*atr)
        risk = abs(cl-stop)
        if risk/cl > .035 or risk/cl < .0004:
            return {'side':'WAIT','reason':'손절 폭이 과도하거나 비정상적임'}
        # A candle closing too far beyond trigger is chase risk.
        if abs(cl-level) > 1.8*atr:
            return {'side':'WAIT','reason':'신호 발생 뒤 가격이 이미 많이 이동함'}
        # Project the price needed for the decision plan's net R multiples.
        cost = cl * (ROUNDTRIP_FEE_PCT + ROUNDTRIP_SLIPPAGE_PCT) / 100
        target1 = cl + direction * (MIN_NET_RR * (risk + cost) + cost)
        target2 = cl + direction * (2.0 * (risk + cost) + cost)
        if min(stop,target1,target2)<=0:
            return {'side':'WAIT','reason':'목표가 계산 불가'}
        higher = trends.get('1H' if mode=='scalp' else '1D')
        counter = higher not in (None,'NEUTRAL', 'UP' if side=='LONG' else 'DOWN')
        return {'side':side,'kind':kind,'countertrend':counter,
                'entry':cl,'stop':stop,'tp1':target1,'tp2':target2,
                'rr1':round(abs(target1-cl)/risk, 2),
                'rr2':round(abs(target2-cl)/risk, 2),'trigger_level':level,
                'support':support,'resistance':resistance,
                'volume_ratio':round(vol/avg_vol,2) if avg_vol else None,
                'reason':('역추세 단기 ' if counter else '추세 방향 ')+kind+' 후보 · 확정봉 기준'}
    except (ValueError, TypeError, IndexError, ZeroDivisionError, KeyError) as exc:
        return {'side':'WAIT','reason':'가격 행동 검증 실패: '+type(exc).__name__}




def explain_rsi_divergences_46(candles, timeframe):
    """Confirmed OHLC pivot / Wilder RSI divergences, with recency and invalidation.

    This research is descriptive and does not grant a trade entry.
    """
    try:
        raw = list(candles or [])
        rows = raw[:-1]  # final exchange candle may still be forming
        if len(rows) < 50:
            return []
        closes = [float(r[4]) for r in rows]
        highs = [float(r[2]) for r in rows]
        lows = [float(r[3]) for r in rows]
        if any(not math.isfinite(v) or v <= 0 for v in closes + highs + lows):
            return []
        changes = [closes[i] - closes[i-1] for i in range(1, len(closes))]
        gain = sum(max(d, 0) for d in changes[:14]) / 14
        loss = sum(max(-d, 0) for d in changes[:14]) / 14
        rsis = [None] * 14
        def rsi(g, l):
            return 100.0 if l == 0 else 100 - 100 / (1 + g/l)
        rsis.append(rsi(gain, loss))
        for d in changes[14:]:
            gain = (gain * 13 + max(d, 0)) / 14
            loss = (loss * 13 + max(-d, 0)) / 14
            rsis.append(rsi(gain, loss))
        width = 3
        result = []
        for kind, prices in (('LOW', lows), ('HIGH', highs)):
            piv = []
            for i in range(17, len(rows)-width):
                window = prices[i-width:i+width+1]
                # strict uniqueness avoids repeated flat-bottom false pivots
                if ((kind == 'LOW' and prices[i] == min(window)) or
                    (kind == 'HIGH' and prices[i] == max(window))) and window.count(prices[i]) == 1:
                    piv.append(i)
            # Search recent pivot pairs, not just the final two. Only price pivots
            # and RSI sampled at the SAME candle indices can be compared.
            for k in range(max(1, len(piv)-7), len(piv)):
                j = piv[k]
                for i in reversed(piv[max(0, k-5):k]):
                    if not 4 <= j-i <= 60:
                        continue
                    p1,p2,r1,r2=prices[i],prices[j],rsis[i],rsis[j]
                    if r1 is None or r2 is None:
                        continue
                    price_delta=(p2/p1-1)*100
                    rsi_delta=r2-r1
                    if abs(price_delta)<0.12 or abs(rsi_delta)<3:
                        continue
                    label=None
                    if kind=='LOW':
                        if price_delta < 0 and rsi_delta > 0: label='regular_bullish'
                        elif price_delta > 0 and rsi_delta < 0: label='hidden_bullish'
                    else:
                        if price_delta > 0 and rsi_delta < 0: label='regular_bearish'
                        elif price_delta < 0 and rsi_delta > 0: label='hidden_bearish'
                    if label is None:
                        continue
                    age=len(rows)-1-j
                    # A later extreme past pivot2 invalidates the historical comparison.
                    subsequent=prices[j+1:]
                    invalidated=(any(v < p2 for v in subsequent) if kind=='LOW'
                                 else any(v > p2 for v in subsequent))
                    status=('INVALIDATED' if invalidated else
                            'RECENT_UNCONFIRMED_REVERSAL' if age<=12 else 'HISTORICAL')
                    result.append({'type':label,'timeframe':timeframe,
                        'first_price':round(p1,8),'second_price':round(p2,8),
                        'first_rsi':round(r1,2),'second_rsi':round(r2,2),
                        'first_time':int(float(rows[i][0])),
                        'second_time':int(float(rows[j][0])),
                        'bars_since_second_pivot':age,'recent':age<=12,
                        'pivot_confirmation_bars':width,'pivot_confirmed':True,
                        'first_observable_time':int(float(rows[j+width][0])),
                        'first_observable_bar_index':j+width,
                        'confirmed':False,'status':status,
                        'price_delta_pct':round(price_delta,3),
                        'rsi_delta':round(rsi_delta,2),
                        'explanation':'확정된 가격 전환점 간 RSI 비교. 반전·진입 확정 아님'})
                    break
        freshness = {'5m':12,'15m':12,'30m':8,'1H':6,'2H':6,'4H':3,'6H':3,'8H':3,'1D':3}.get(timeframe,6)
        recent = [d for d in result if d['bars_since_second_pivot'] <= freshness
                  and d['status'] != 'INVALIDATED']
        latest_by_type = {}
        for d in sorted(recent, key=lambda z:z['second_time'], reverse=True):
            latest_by_type.setdefault(d['type'], d)
        ordered=sorted(latest_by_type.values(),key=lambda z:z['second_time'],reverse=True)
        latest_time=max((d['second_time'] for d in ordered),default=None)
        conflict=len({d['type'].endswith('bullish') for d in ordered})>1
        for d in ordered:
            d['is_latest_pivot']=d['second_time']==latest_time
            d['direction_conflict']=conflict
            d['bars_since_confirmation']=d['bars_since_second_pivot']-width
        return ordered
    except (ValueError,TypeError,IndexError,ZeroDivisionError):
        return []

# 4.7: optional multi-timeframe research. Never substitutes for execution timeframe.
# 5m is a read-only timing context (trend, divergence, wave and audit).
# Existing 15m primary score and price-action signals remain unchanged.
V13_MODE_FRAMES = {'scalp': ('15m', '30m', '1H'), 'swing': ('1H', '4H', '1D')}
SCALP_RESEARCH_FRAMES = ['5m', *V13_MODE_FRAMES['scalp']]
SWING_RESEARCH_FRAMES = list(V13_MODE_FRAMES['swing'])


def aggregate_closed_hourly_47(hourly_rows, hours):
    """UTC-aligned complete H-hour OHLCV; never emit partial groups.

    Input adapter may include a forming final 1H candle, which is excluded.
    An exact 1H timestamp sequence is required inside each group.
    """
    step = 3600000
    groups = {}
    for row in list(hourly_rows or [])[:-1]:
        if len(row) < 6:
            continue
        try:
            ts = int(float(row[0]))
            if ts < 100000000000: ts *= 1000
            values = [float(v) for v in row[1:6]]
            if (ts % step != 0 or not all(math.isfinite(v) for v in values)
                    or min(values[:4]) <= 0 or values[1] < max(values[0], values[3], values[2])
                    or values[3] < values[2] or values[4] < 0):
                continue
            key = (ts // (hours * step)) * (hours * step)
            groups.setdefault(key, []).append((ts, values))
        except (TypeError, ValueError, OverflowError):
            continue
    out = []
    for start, rows in sorted(groups.items()):
        rows.sort(key=lambda x: x[0])
        if len(rows) != hours or [t for t, _ in rows] != [start+i*step for i in range(hours)]:
            continue
        a = [r for _, r in rows]
        out.append([str(start), str(a[0][0]), str(max(r[1] for r in a)),
                    str(min(r[2] for r in a)), str(a[-1][3]),
                    str(sum(r[4] for r in a))])
    return out


def load_optional_frame_47(symbol, timeframe, hourly_cache=None):
    """Prefer native timeframe; fallback to aligned hourly aggregation.

    The fallback is research-only, and missing coverage is reported explicitly.
    """
    from bitget_market_data import fastest_candles
    errors = []
    try:
        result = fastest_candles(symbol, timeframe, exchanges=['bitget'])
        if len(result.get('candles') or []) >= 45:
            return result
        errors.append('직접 제공 캔들 부족')
    except Exception as exc:
        errors.append('직접 조회 불가: ' + type(exc).__name__)
    if timeframe not in ('2H', '6H', '8H'):
        raise ValueError('; '.join(errors))
    if hourly_cache is None:
        hourly_cache = fastest_candles(symbol, '1H', exchanges=['bitget'])
    rows = aggregate_closed_hourly_47(hourly_cache['candles'], int(timeframe[:-1]))
    if len(rows) < 45:
        raise ValueError('집계 완료봉 부족 ('+str(len(rows))+'개); '+ '; '.join(errors))
    # The last aggregated candle is already closed. Add a placeholder for
    # existing readers that conservatively drop the final input candle.
    last = list(rows[-1]); last[0] = str(int(last[0]) + int(timeframe[:-1])*3600000)
    result = dict(hourly_cache)
    result['candles'] = rows + [last]
    result['timeframe'] = timeframe
    result['aggregation_note'] = '1시간봉을 UTC 경계로 묶은 확정봉; 마지막은 분석에서 제외하는 자리표시자'
    return result



# 4.12: strict, non-mutating candle integrity check. Do not fabricate missing bars.
FRAME_MS_410 = {'5m':300000, '15m':900000, '30m':1800000, '1H':3600000,
                '2H':7200000, '4H':14400000, '6H':21600000,
                '8H':28800000, '1D':86400000}


def inspect_frame_410(record, timeframe, now_ms=None):
    """Check chronology, OHLCV and completeness of the latest closed window.

    Native adapters may include an unfinished last candle; ignore it consistently.
    For synthetic aggregates, the final placeholder is ignored as before.
    Historical gaps are reported, but only recent gaps block live analysis.
    """
    step = FRAME_MS_410[timeframe]
    raw = (record or {}).get('candles') or []
    result = {'status':'CHECK', 'source': 'UTC_HOURLY_AGGREGATION' if
              (record or {}).get('aggregation_note') else 'NATIVE',
              'exchange': (record or {}).get('exchange'),
              'closed_bars_assumed':max(0,len(raw)-1), 'last_candle_excluded':True,
              'timestamp_gaps':0, 'recent_timestamp_gaps':0,
              'invalid_ohlcv':0, 'duplicate_or_reverse':0,
              'unclosed_or_future':0, 'missing_intervals':0,
              'daily_boundary_utc_hour':None, 'daily_boundary_consistent':None,
              'gap_examples':[], 'last_closed_time_utc':None,
              'last_closed_age_minutes':None, 'analysis_window_bars':50,
              'note':'최신 봉은 제외하며, 과거 데이터 결손은 임의로 채우지 않음'}
    if len(raw) < 51:
        result['reason'] = '확정봉 50개 미만'
        return result
    ts = []
    try:
        daily_boundaries = set()
        for row in raw[:-1]:
            if len(row) < 6: raise ValueError('OHLCV 열 부족')
            t = int(float(row[0])); t = t*1000 if t < 100000000000 else t
            o,h,l,c,v = [float(x) for x in row[1:6]]
            if (not all(math.isfinite(x) for x in (o,h,l,c,v)) or
                min(o,h,l,c) <= 0 or v < 0 or h < max(o,c,l) or l > min(o,c)):
                result['invalid_ohlcv'] += 1
            if timeframe == '1D':
                # UTC-midnight and UTC+8-midnight daily bars are both native
                # exchange conventions. Require one *consistent* boundary,
                # exact-hour alignment and a recognised anchor; never shift
                # timestamps or fabricate missing candles.
                boundary = t % step
                daily_boundaries.add(boundary)
                if boundary not in (0, 16 * 3600000):
                    result['invalid_ohlcv'] += 1
            elif t % step:
                result['invalid_ohlcv'] += 1
            ts.append(t)
        if timeframe == '1D':
            result['daily_boundary_consistent'] = len(daily_boundaries) == 1
            if len(daily_boundaries) == 1:
                result['daily_boundary_utc_hour'] = next(iter(daily_boundaries)) // 3600000
            else:
                result['invalid_ohlcv'] += 1
        if ts:
            from datetime import datetime, timezone
            result['last_closed_time_utc'] = datetime.fromtimestamp(ts[-1]/1000, timezone.utc).isoformat(timespec='minutes')
            if now_ms is None: now_ms = int(time.time()*1000)
            result['last_closed_age_minutes'] = round((now_ms - (ts[-1]+step))/60000,1)
        for idx, (a,b) in enumerate(zip(ts[:-1],ts[1:])):
            delta=b-a
            if delta <= 0: result['duplicate_or_reverse'] += 1
            if delta != step:
                if len(result['gap_examples']) < 5:
                    from datetime import datetime, timezone
                    fmt = lambda x: datetime.fromtimestamp(x/1000, timezone.utc).strftime('%m-%d %H:%M')
                    result['gap_examples'].append({'before_utc':fmt(a), 'after_utc':fmt(b),
                        'actual_minutes':round(delta/60000,1), 'expected_minutes':step//60000,
                        'kind':'duplicate_or_reverse' if delta<=0 else ('missing_or_irregular' if delta>step else 'short_interval')})
                result['timestamp_gaps'] += 1
                if idx >= len(ts)-51: result['recent_timestamp_gaps'] += 1
                if delta > step and delta % step == 0:
                    result['missing_intervals'] += delta//step-1
        # The source does not certify closure. Use UTC clock as an additional
        # guard, but do not reject the last completed candle merely for delay.
        if now_ms is None: now_ms = int(time.time()*1000)
        result['unclosed_or_future'] = sum(t+step > now_ms for t in ts)
        issues = (result['invalid_ohlcv'] or result['duplicate_or_reverse'] or
                  result['timestamp_gaps'] or result['unclosed_or_future'])
        result['status'] = 'CHECK' if issues else 'OK'
        if issues: result['reason'] = '최근 확정봉 또는 캔들 무결성 점검 필요'
        elif result['timestamp_gaps']:
            result['note'] += ' · 과거 구간 결손 존재(최근 50봉은 연속)'
        if timeframe == '1D' and result['daily_boundary_utc_hour'] is not None:
            result['note'] += (' · 일봉 UTC 시작 ' + str(result['daily_boundary_utc_hour']) +
                               '시 (원본 시간 유지; UTC+8 일봉은 UTC 16시 시작)')
    except (ValueError,TypeError,IndexError,OverflowError):
        result['status']='CHECK'; result['reason']='시간/가격 자료 검사 실패'
    return result

# 4.16: data provenance and actionable-signal freshness guard.
# An old candle is never made current by attaching the server's scan time.
def frame_freshness_416(audit, timeframe):
    step_minutes = FRAME_MS_410[timeframe] / 60000
    age = finite_number(audit.get('last_closed_age_minutes'))
    if audit.get('status') != 'OK':
        return False, '캔들 연속성/형식 검증 실패'
    if age is None or age < -0.5:
        return False, '마지막 확정봉 시간 확인 불가'
    # At most one expected interval of delay after a completed candle.
    # This is not a live quote and is intentionally a strict signal gate.
    if age > step_minutes + 2:
        return False, f'마지막 확정봉 지연 {age:.1f}분 (허용 {step_minutes+2:.0f}분)'
    return True, '정상'


def scan_frame_as_of(record, timeframe, as_of_ms):
    """Keep a shared scan cutoff and the adapter's excluded trailing row."""
    rows = record['candles']
    step = FRAME_MS_410[timeframe]
    end = len(rows) - 1
    while end > 0 and int(rows[end - 1][0]) + step > as_of_ms:
        end -= 1
    return dict(record, candles=rows[:end + 1])


def coherent_frames_416(symbol, frames, fetcher, *, as_of_ms=None):
    """Only analyze candles from ONE derivatives venue for a given symbol."""
    attempts = []
    fallback = None
    for venue in ('bitget',):
        records = {}
        for tf in frames:
            try:
                r = fetcher(symbol, tf, exchanges=[venue])
                if str(r.get('exchange','')).lower() != venue:
                    raise ValueError('응답 거래소가 요청 거래소와 다름')
                records[tf] = scan_frame_as_of(r, tf, as_of_ms) if as_of_ms is not None else r
            except Exception as exc:
                attempts.append(f'{venue}/{tf}: {type(exc).__name__}: {str(exc)[:100]}')
                break
        if len(records) == len(frames):
            audits = {
                tf: inspect_frame_410(records[tf], tf, **({'now_ms': as_of_ms} if as_of_ms is not None else {}))
                for tf in frames
            }
            if all(frame_freshness_416(audits[tf],tf)[0] for tf in frames):
                return records, audits, venue, attempts
            if fallback is None:
                fallback = (records, audits, venue, attempts)
            attempts.append(f'{venue}: '+ '; '.join(
                f'{tf}={frame_freshness_416(audits[tf],tf)[1]}' for tf in frames
                if not frame_freshness_416(audits[tf],tf)[0]))
    # Still show descriptive analysis, but disable ALL entry signals.
    if fallback is not None:
        return fallback
    # Never mix venues to manufacture apparent trend agreement.
    raise ValueError('동일 거래소의 최신·연속 확정봉 검증 실패: ' + ' | '.join(attempts)[:700])

def validate_signal_precision_418(action, item, trends, frames, audits, mode):
    """Deterministic, explainable pre-trade gate. Does not estimate win probability.

    Scores and indicators are descriptive; only a confirmed candle pattern can
    become a candidate. No live-quote or fill-quality claim is made.
    """
    side = action.get('side', 'WAIT')
    has_direction = side in ('LONG', 'SHORT')
    checks = {}
    blockers = []
    def check(key, ok, reason, *, applicable=True):
        if not applicable:
            checks[key] = {'passed': False, 'reason': '진입 방향 미확정으로 검증 보류',
                           'applicable': False}
            return
        checks[key] = {'passed': bool(ok), 'reason': reason}
        if not ok: blockers.append(reason)
    check('closed_candle_pattern', has_direction and
          all(finite_number(action.get(k)) is not None for k in ('entry','stop','tp1','tp2')),
          '확정봉 가격 행동 진입 조건 미충족')
    check('data_integrity', all(frame_freshness_416(audits.get(tf, {}), tf)[0] for tf in frames),
          '기준 시간봉 연속성·최신성 검증 실패')
    expected = 'UP' if side == 'LONG' else 'DOWN'
    off_trend = {tf: trends.get(tf) for tf in frames if trends.get(tf) != expected}
    check('timeframe_alignment', not off_trend,
          '단타/스윙 기준 시간봉 추세가 동일 방향으로 정렬되지 않음', applicable=has_direction)
    if has_direction:
        checks['timeframe_alignment']['evidence'] = {
            'expected': expected, 'off_trend': off_trend,
        }
    directional = finite_number(item.get('long_score' if side=='LONG' else 'short_score')) if has_direction else None
    opposing = finite_number(item.get('short_score' if side=='LONG' else 'long_score')) if has_direction else None
    check('score_direction', directional is not None and opposing is not None and
          directional >= opposing and directional >= 60,
          '해당 방향 기술적 점수 60 미만 또는 반대 방향 점수 우세', applicable=has_direction)
    entry = finite_number(action.get('entry'))
    stop = finite_number(action.get('stop'))
    tp1 = finite_number(action.get('tp1'))
    tp2 = finite_number(action.get('tp2'))
    geometry = (entry is not None and stop is not None and tp1 is not None and tp2 is not None and
                entry > 0 and stop > 0 and tp1 > 0 and tp2 > 0 and
                ((stop < entry < tp1 < tp2) if side == 'LONG' else
                 (tp2 < tp1 < entry < stop) if side == 'SHORT' else False))
    check('stop_target_geometry', geometry, '진입·손절·목표가 방향 또는 순서 오류', applicable=has_direction)
    risk_pct = abs(entry-stop)/entry*100 if geometry else None
    minimum = 0.04
    limit = 2.0 if mode == 'scalp' else 3.5
    check('risk_distance', geometry and minimum <= risk_pct <= limit,
          '손절 거리 비정상 또는 '+str(limit)+'% 초과', applicable=has_direction)
    if geometry:
        checks['risk_distance']['evidence'] = {
            'observed_pct': risk_pct, 'minimum_pct': minimum, 'maximum_pct': limit,
        }
    # RR1/RR2 are price-distance ratios, not probabilities or expected profits.
    rr1 = abs(tp1-entry)/abs(entry-stop) if geometry else None
    rr2 = abs(tp2-entry)/abs(entry-stop) if geometry else None
    check('reward_risk', geometry and rr1 >= 1.2-1e-8 and rr2 >= 1.5-1e-8,
          '가격 기준 손익비 1차 1.2R 또는 2차 1.5R 미만', applicable=has_direction)
    return {'status':'CANDIDATE' if not blockers else 'WAIT',
            'checks':checks, 'blockers':blockers,
            'directional_score':directional, 'opposing_score':opposing,
            'score_is_probability':False, 'risk_pct':round(risk_pct,3) if risk_pct is not None else None,
            'gross_rr1':round(rr1,2) if rr1 is not None else None,
            'gross_rr2':round(rr2,2) if rr2 is not None else None,
            'execution_verified':False,
            'warning':'확정봉 후보이며 실시간 호가·체결·수수료·슬리피지 미검증'}


def v13_trend(e20, e50):
    return 'UP' if e20 > e50 else 'DOWN' if e20 < e50 else 'NEUTRAL'


def v13_current_structure(close, e20, e50):
    return 'UP' if close > e20 > e50 else 'DOWN' if close < e20 < e50 else 'MIXED'


def apply_v13_entry_checks(item, action, trends, audits, current_structure, mode):
    """Populate the scan's entry evidence without network or storage access."""
    frames = V13_MODE_FRAMES[mode]
    unsafe_primary = [tf for tf in frames if not frame_freshness_416(audits.get(tf, {}), tf)[0]]
    side = action.get('side','WAIT')
    valid = (item.get('status') == 'ok' and side in ('LONG','SHORT')
             and action.get('entry') and action.get('stop'))
    if unsafe_primary:
        valid = False
        item['data_quality_warning_411'] = ('데이터 검증 미통과: ' +
            ', '.join(unsafe_primary) + ' · 기술적 점수는 참고용, 신규 진입 신호 비활성')
    # 4.15: Price-action reversals must not inherit the *opposite*
    # technical score. An opposing stronger score is a conflict,
    # not a directional confirmation. Keep the pattern as a
    # reference but suppress an actionable recommendation.
    direction_score = (item.get('long_score') or 0) if side == 'LONG' else (item.get('short_score') or 0)
    opposite_score = (item.get('short_score') or 0) if side == 'LONG' else (item.get('long_score') or 0)
    item['price_action_direction_score_415'] = direction_score if side in ('LONG', 'SHORT') else None
    item['price_action_opposite_score_415'] = opposite_score if side in ('LONG', 'SHORT') else None
    # 4.16: A five-minute reversal is NOT an entry authorization
    # against the 15m/30m/1H context (or 1H/4H/1D for swing).
    expected_trend = 'UP' if side == 'LONG' else 'DOWN'
    opposing_frames = [tf for tf in frames if trends.get(tf) != expected_trend]
    if valid and opposing_frames:
        valid = False
        item['direction_conflict_416'] = (
            '상위/기준 시간봉 추세 충돌: ' + ', '.join(opposing_frames) +
            ' · 가격 행동 후보만 관찰, 신규 진입 신호 아님')
    if valid and opposite_score > direction_score:
        valid = False
        item['direction_conflict_415'] = ('가격 행동은 ' + ('롱' if side == 'LONG' else '숏') +
            ' 후보이나 반대 방향 기술적 점수(' + str(opposite_score) +
            ')가 해당 방향 점수(' + str(direction_score) +
            ')보다 높아 진입 후보를 보류합니다.')
    # 4.18: independent validation, never replace missing evidence
    # with a high technical score or an Elliott-wave label.
    precision = validate_signal_precision_418(
        action, item, trends, frames, audits, mode)
    # 4.20: the active structure and proposed direction must agree.
    active_tf = '15m' if mode == 'scalp' else '4H'
    active_structure = current_structure.get(active_tf)
    expected_structure = 'UP' if side=='LONG' else 'DOWN'
    if side in ('LONG','SHORT') and active_structure in ('UP','DOWN') and active_structure != expected_structure:
        precision['checks']['current_structure_420'] = {
            'passed':False,'reason':'현재 확정봉 가격·EMA 구조와 진입 방향 불일치'
        }
        precision['blockers'].append('현재 확정봉 구조 '+active_structure+' · '+side+' 방향 충돌')
        precision['status'] = 'WAIT'
        valid = False
    else:
        precision['checks']['current_structure_420'] = {
            'passed':True,'reason':'현재 구조가 반대 방향으로 확정되지 않음'
        }
    item['signal_precision_418'] = precision
    if precision['status'] != 'CANDIDATE':
        valid = False
    item['recommendation'] = side if valid else 'WAIT'
    item['signal_grade'] = ('EARLY_COUNTERTREND' if action.get('countertrend') else 'PRICE_ACTION_CANDIDATE') if valid else 'WAIT'
    item['entry_blockers'] = ([] if valid else
        (['데이터 검증 미통과 (' + ', '.join(unsafe_primary) + ') · 진입 신호 보류']
         if unsafe_primary else ([item['direction_conflict_416']] if item.get('direction_conflict_416')
                                else [item['direction_conflict_415']] if item.get('direction_conflict_415')
                                else [action.get('reason','PRICE_ACTION_NOT_CONFIRMED')])))
    if not valid:
        item['entry_blockers'] = list(dict.fromkeys(
            (item.get('entry_blockers') or []) + precision['blockers']))
    if valid:
        item['trend_aligned'] = not opposing_frames
        item['candidate_side'] = side
        item['entry_reference'] = item['analysis_reference_price']
        item['action_entry_reference'] = action['entry']
        item['stop_loss'] = action['stop']
        item['take_profit_1'] = action['tp1']
        item['take_profit_2'] = action['tp2']
        item['risk_reward_1'] = action['rr1']
        item['risk_reward_2'] = action['rr2']
    item['decision_plan_425'] = build_decision_plan_425(item, action, precision, mode)


@app.route('/api/v13-scan')
def v13_scan():
    from bitget_market_data import fastest_candles
    from badang_analysis_v13 import (
        analyze,
        top_five,
        ema,
        normalize,
        pivots,
        wave_candidates, technical_direction
    )

    mode = request.args.get(
        'mode', 'scalp'
    )

    if mode not in ('scalp', 'swing'):
        return jsonify(
            error='Invalid mode'
        ), 400

    try:
        offset_raw = request.args.get('offset', '0')
        if not re.fullmatch(r'[0-9]{1,8}', offset_raw):
            return jsonify(error='offset은 0 이상의 정수여야 합니다'), 400
        offset = int(offset_raw)

        requested_symbol = request.args.get('symbol', '').strip().upper()
        if requested_symbol:
            # Individual USDT perpetual search; candle providers verify listing.
            if not re.fullmatch(r'[A-Z0-9]{2,25}USDT', requested_symbol):
                return jsonify(error='USDT 선물 종목을 입력하세요. 예: XRPUSDT'), 400
            universe = [requested_symbol]
        else:
            universe = ['BTCUSDT', 'ETHUSDT'] + [
                s for s, _ in symbols(1000000)
                if s not in ('BTCUSDT', 'ETHUSDT')
            ]

        batch = universe[offset:offset+1]
        results, errors = [], []
        candle_map = {}

        frames = V13_MODE_FRAMES[mode]
        research_frames = SCALP_RESEARCH_FRAMES if mode == 'scalp' else SWING_RESEARCH_FRAMES

        for symbol in batch:
            try:
                scan_as_of_ms = int(time.time() * 1000)
                # Require the SAME venue and recent, continuous closed bars
                # across every scoring timeframe. Do not silently use stale data.
                frame_data, primary_audits, primary_venue, venue_attempts = coherent_frames_416(
                    symbol, frames, fastest_candles, as_of_ms=scan_as_of_ms
                )

                # Reject corrupted primary analysis frames before scoring.
                unsafe_primary = [tf for tf,audit in primary_audits.items()
                                  if not frame_freshness_416(audit,tf)[0]]
                # Preserve read-only technical analysis when the strict timestamp
                # audit cannot certify a frame. Never promote it to a trade signal.
                # Exact root cause remains visible in timeframe_data_audit_49.
                if unsafe_primary:
                    logger.warning('Unverified primary candles %s %s: %s',
                                   symbol, mode, ','.join(unsafe_primary))

                # Supplemental timeframes are read-only; failure must not
                # disable the existing 4.6 entry signals or baseline analysis.
                optional_errors = {}
                for tf in research_frames:
                    if tf in frame_data:
                        continue
                    try:
                        record = load_optional_frame_47(symbol, tf, frame_data.get('1H'))
                        frame_data[tf] = scan_frame_as_of(record, tf, scan_as_of_ms)
                    except Exception as exc:
                        optional_errors[tf] = str(exc)[:150]

                data = frame_data[frames[0]]

                item = analyze(
                    data['candles'][:-1],
                    mode=mode,
                    symbol=symbol
                )
                # Never show a partially initialized analysis as a neutral market.
                if item.get('status') != 'ok':
                    raise ValueError('기술적 분석 실패: ' + str(item.get('status')) +
                                     ' / 확정봉 ' + str(item.get('count','미확인')) + '개')
                required = ('entry_reference','rsi','long_score','short_score')
                missing = [key for key in required if finite_number(item.get(key)) is None]
                if missing:
                    raise ValueError('필수 기술적 분석값 누락: ' + ', '.join(missing))
                item['analysis_reference_price'] = item['entry_reference']
                item['analysis_as_of_ms'] = scan_as_of_ms

                trends = {}

                for tf in research_frames:
                    if tf not in frame_data:
                        trends[tf] = 'UNAVAILABLE'
                        continue
                    rows = frame_data[tf]['candles']
                    # Only closed candles enter trend EMA. Aggregated 2H/6H/8H
                    # data contain a synthetic last row for legacy readers;
                    # including it would double-weight the latest close.
                    closes = [float(row[4]) for row in rows[:-1]]
                    if len(closes) < 50:
                        trends[tf] = 'UNAVAILABLE'
                        optional_errors[tf] = '추세 EMA 계산용 확정봉 50개 미만'
                        continue
                    e20 = ema(closes, 20)[-1]
                    e50 = ema(closes, 50)[-1]

                    trends[tf] = v13_trend(e20, e50)

                # 4.10: retain the 4.9 response key/UI; add recent-gap and
                # duplicate diagnostics. Never silently repair missing candles.
                item['timeframe_data_audit_49'] = {}
                for audit_tf in research_frames:
                    record = frame_data.get(audit_tf)
                    if not record:
                        item['timeframe_data_audit_49'][audit_tf] = {
                            'status':'UNAVAILABLE',
                            'reason':optional_errors.get(audit_tf,'자료 없음')}
                        continue
                    item['timeframe_data_audit_49'][audit_tf] = inspect_frame_410(record, audit_tf, now_ms=scan_as_of_ms)
                    if item['timeframe_data_audit_49'][audit_tf]['status'] != 'OK':
                        # Supplemental frame cannot be trusted for wave/divergence.
                        # Preserve audit, but remove the frame from interpretation.
                        if audit_tf not in frames:
                            frame_data.pop(audit_tf,None)
                            trends[audit_tf]='UNAVAILABLE'

                item['divergence_explained_46'] = {
                    tf: explain_rsi_divergences_46(frame_data[tf]['candles'], tf)
                    if tf in frame_data
                    else []
                    for tf in research_frames
                }

                # 3.2: Compare confirmed higher-timeframe structures first.
                # Separate read-only wave interpretation from trade scoring.
                wave_by_tf = {}
                hierarchy = list(reversed(research_frames))
                for tf in hierarchy:
                    try:
                        if tf not in frame_data:
                            wave_by_tf[tf] = {'status': 'UNAVAILABLE', 'candidates': [],
                                              'reason': optional_errors.get(tf, '자료 없음')}
                            continue
                        candles = frame_data[tf]['candles']
                        # All timestamps are in the exchange's original candle data.
                        closed = candles[:-1]
                        rows = normalize(closed)
                        if len(rows) < 35:
                            wave_by_tf[tf] = {'status': 'INSUFFICIENT_DATA',
                                               'candidates': []}
                            continue
                        # Try both tighter and broader pivots. Avoid treating a
                        # short sequence of tiny swings as the entire wave.
                        views = []
                        for radius in (3, 6):
                            turns = pivots(rows, radius=radius)
                            candidates = wave_candidates(turns, total_bars=len(rows), pivot_radius=radius)
                            candidates = [dict(c) for c in candidates]
                            for c in candidates:
                                c['pivot_points'] = [
                                    dict(pt, candle_time=closed[pt['bar_index']][0])
                                    for pt in c.get('pivot_points', [])
                                    if isinstance(pt.get('bar_index'), int)
                                    and 0 <= pt['bar_index'] < len(closed)
                                ]
                                c['radius'] = radius
                                c['start_bar'] = c['pivot_points'][0]['bar_index'] if c['pivot_points'] else None
                                c['end_bar'] = c['pivot_points'][-1]['bar_index'] if c['pivot_points'] else None
                                # A pivot is actionable only after its confirmation
                                # radius of subsequent CLOSED candles. Age from that
                                # first observable bar, not from the pivot itself.
                                observable = c.get('first_observable_bar_index')
                                c['bars_since_last_pivot'] = (
                                    len(closed) - 1 - observable
                                    if isinstance(observable, int)
                                    and c.get('observable_in_snapshot') is True
                                    and 0 <= observable < len(closed)
                                    else None
                                )
                                # 4.19: Distinguish the confirmed historical pivot from
                                # the latest closed candle. Do not label a rebound as a
                                # completed Elliott reversal or a trade signal.
                                if c['end_bar'] is not None and c['pivot_points']:
                                    last = c['pivot_points'][-1]
                                    last_close = closed[-1]
                                    last_price = float(last['price'])
                                    latest_price = float(last_close[4])
                                    delta_pct = ((latest_price / last_price - 1) * 100
                                                 if last_price > 0 else None)
                                    direction = str(c.get('direction', '')).lower()
                                    is_rebound = (direction == 'down' and delta_pct is not None and delta_pct > 0)
                                    is_pullback = (direction == 'up' and delta_pct is not None and delta_pct < 0)
                                    c['post_pivot_419'] = {
                                        'last_pivot_time': last['candle_time'],
                                        'last_pivot_price': last_price,
                                        'latest_closed_time': last_close[0],
                                        'latest_closed_price': latest_price,
                                        'latest_closed_bar_index': len(closed) - 1,
                                        'bars_after_pivot': c['bars_since_last_pivot'],
                                        'change_since_pivot_pct': round(delta_pct, 4) if delta_pct is not None else None,
                                        'movement': ('REBOUND_AFTER_DOWN_WAVE' if is_rebound else
                                                     'PULLBACK_AFTER_UP_WAVE' if is_pullback else
                                                     'CONTINUATION_OR_UNCLEAR'),
                                        'wave_completion_confirmed': False,
                                    }
                            views.append({'radius': radius, 'candidates': candidates})
                        max_age = {'5m': 12, '15m': 12, '30m': 8, '1H': 6, '2H': 6, '4H': 3, '6H': 3, '8H': 3, '1D': 3}.get(tf, 6)
                        for view in views:
                            for c in view['candidates']:
                                age = c.get('bars_since_last_pivot')
                                c['age_class'] = 'RECENT' if age is not None and 0 <= age <= max_age else 'HISTORICAL'
                                c['completion'] = 'UNCONFIRMED'
                        broad = [c for c in views[1]['candidates'] if c['age_class'] == 'RECENT']
                        narrow = [c for c in views[0]['candidates'] if c['age_class'] == 'RECENT']
                        for view in views:
                            fresh = [c for c in view['candidates'] if c['age_class'] == 'RECENT']
                            view['candidates'] = sorted(fresh, key=lambda c:c.get('end_bar') or -1, reverse=True)[:1]
                        broad = views[1]['candidates']
                        narrow = views[0]['candidates']
                        historical = []
                        wave_by_tf[tf] = {'status': 'AVAILABLE', 'views': views,
                            'candidates': (broad or narrow)[:1], 'historical_candidates': [],
                            'max_age_bars': max_age, 'closed_candles': len(closed)}
                    except (ValueError, TypeError, IndexError, KeyError) as exc:
                        logger.warning('Wave structure unavailable for %s %s: %s',
                                       symbol, tf, exc)
                        wave_by_tf[tf] = {'status': 'UNAVAILABLE',
                                          'candidates': []}
                # 3.4: explicit time/price relationship; no forced nesting.
                for tf, record in wave_by_tf.items():
                    for candidate in record.get('candidates', []):
                        pts = candidate.get('pivot_points', [])
                        try:
                            times = [int(p['candle_time']) for p in pts]
                            prices = [float(p['price']) for p in pts]
                            if (len(times) < 4 or times != sorted(times)
                                    or len(set(times)) != len(times)
                                    or any(p <= 0 for p in prices)):
                                candidate['structure_status'] = 'INVALID_PIVOTS'
                            else:
                                candidate['structure_status'] = 'TIME_ORDER_VALID'
                                candidate['start_time'] = times[0]
                                candidate['end_time'] = times[-1]
                                candidate['start_price'] = prices[0]
                                candidate['end_price'] = prices[-1]
                        except (ValueError, TypeError, KeyError):
                            candidate['structure_status'] = 'INVALID_PIVOTS'
                    record['candidates'] = [c for c in record.get('candidates', [])
                                            if c.get('structure_status') == 'TIME_ORDER_VALID']
                # Relationship is only a descriptive overlap check, NOT
                # Elliott degree confirmation. Compare with first available
                # larger-timeframe candidate and refuse to imply nesting.
                for upper, lower in zip(hierarchy, hierarchy[1:]):
                    up = wave_by_tf.get(upper, {}).get('candidates', [])
                    lo = wave_by_tf.get(lower, {}).get('candidates', [])
                    for c in lo:
                        c['higher_timeframe'] = upper
                        c['higher_relation'] = 'NO_CURRENT_PARENT'
                        if not up:
                            continue
                        parent = up[0]
                        c['higher_relation'] = ('TIME_WINDOW_CONTAINED'
                            if (parent['start_time'] <= c['start_time']
                                and c['end_time'] <= parent['end_time'])
                            else 'DIFFERENT_TIME_WINDOW')
                        c['higher_direction_agrees'] = (
                            parent.get('direction') == c.get('direction'))
                # 3.5: Compare candidates by their actual timestamps and price
                # ranges, not by labels or the timeframe alone.
                def candidate_similarity(a, b):
                    a0, a1 = a['start_time'], a['end_time']
                    b0, b1 = b['start_time'], b['end_time']
                    overlap = max(0, min(a1, b1) - max(a0, b0))
                    union = max(a1, b1) - min(a0, b0)
                    time_ratio = overlap / union if union > 0 else 0.0
                    ap = [float(p['price']) for p in a['pivot_points']]
                    bp = [float(p['price']) for p in b['pivot_points']]
                    ar = (min(ap), max(ap))
                    br = (min(bp), max(bp))
                    price_overlap = max(0.0, min(ar[1], br[1]) - max(ar[0], br[0]))
                    price_union = max(ar[1], br[1]) - min(ar[0], br[0])
                    price_ratio = price_overlap / price_union if price_union > 0 else 0.0
                    # Close endpoints help distinguish two overlapping but
                    # different swings. Relative to their full price range.
                    endpoint_tol = max(price_union * 0.12, 1e-8)
                    close_end = abs(ap[-1] - bp[-1]) <= endpoint_tol
                    same_direction = a.get('direction') == b.get('direction')
                    return {
                        'time_overlap': round(time_ratio, 3),
                        'price_overlap': round(price_ratio, 3),
                        'same_direction': same_direction,
                        'close_endpoints': close_end,
                        'likely_same_move': bool(
                            same_direction and close_end and
                            time_ratio >= 0.35 and price_ratio >= 0.65
                        ),
                    }

                # Explicitly classify 15m/30m overlaps. A common move is not
                # independent confirmation of a higher-degree Elliott count.
                for upper, lower in zip(hierarchy, hierarchy[1:]):
                    upper_candidates = wave_by_tf.get(upper, {}).get('candidates', [])
                    lower_candidates = wave_by_tf.get(lower, {}).get('candidates', [])
                    for candidate in lower_candidates:
                        candidate['cross_tf_comparison'] = 'NO_COMPARABLE_CANDIDATE'
                        candidate['cross_tf_metrics'] = None
                        if not upper_candidates:
                            continue
                        comparisons = [
                            (candidate_similarity(candidate, parent), parent)
                            for parent in upper_candidates
                        ]
                        metrics, parent = max(
                            comparisons,
                            key=lambda pair: (
                                pair[0]['time_overlap'] + pair[0]['price_overlap']
                            )
                        )
                        candidate['cross_tf_metrics'] = metrics
                        if metrics['likely_same_move']:
                            candidate['cross_tf_comparison'] = 'LIKELY_SAME_MOVE'
                        elif metrics['time_overlap'] > 0:
                            candidate['cross_tf_comparison'] = 'OVERLAPPING_UNCONFIRMED'
                        else:
                            candidate['cross_tf_comparison'] = 'SEPARATE_TIME_WINDOWS'
                        candidate['cross_tf_parent_timeframe'] = upper

                # Validate classical non-diagonal impulse constraints again
                # using the exact points displayed to the user.
                for tf, record in wave_by_tf.items():
                    for candidate in record.get('candidates', []):
                        if candidate.get('pattern') != '5-wave impulse candidate':
                            candidate['impulse_rule_status'] = 'NOT_APPLICABLE'
                            continue
                        prices = [float(p['price']) for p in candidate['pivot_points']]
                        if len(prices) != 6:
                            candidate['impulse_rule_status'] = 'INVALID'
                            continue
                        direction = 1 if prices[1] > prices[0] else -1
                        lengths = [abs(prices[i+1] - prices[i]) for i in range(5)]
                        valid = (
                            all((prices[i+1]-prices[i])*direction > 0
                                for i in (0, 2, 4))
                            and all((prices[i+1]-prices[i])*direction < 0
                                    for i in (1, 3))
                            and (prices[2]-prices[0])*direction > 0
                            and lengths[2] >= min(lengths[0], lengths[4])
                            and (prices[4]-prices[1])*direction > 0
                        )
                        candidate['impulse_rule_status'] = (
                            'BASIC_RULES_PASS' if valid else 'INVALID'
                        )
                    record['candidates'] = [
                        c for c in record.get('candidates', [])
                        if c.get('impulse_rule_status') != 'INVALID'
                    ]
                # 4.20: current market context is computed independently from historical wave labels.
                # A 5-wave candidate is not a prediction of the next candle or a live direction.
                wave_context = {}
                for tf in research_frames:
                    rec = frame_data.get(tf)
                    if not rec:
                        wave_context[tf] = {'status':'UNAVAILABLE'}
                        continue
                    closed_rows = rec['candles'][:-1]
                    if len(closed_rows) < 22:
                        wave_context[tf] = {'status':'INSUFFICIENT_DATA'}
                        continue
                    closes_ = [float(r[4]) for r in closed_rows]
                    highs_ = [float(r[2]) for r in closed_rows]
                    lows_ = [float(r[3]) for r in closed_rows]
                    last_ = closes_[-1]
                    e20_ = ema(closes_,20)[-1]
                    e50_ = ema(closes_,50)[-1]
                    move5_ = (last_/closes_[-6]-1)*100
                    move20_ = (last_/closes_[-21]-1)*100
                    wave_context[tf] = {
                        'status':'AVAILABLE','latest_closed_price':last_,
                        'latest_closed_time':closed_rows[-1][0],
                        'ema20':round(e20_,6),'ema50':round(e50_,6),
                        'last_5_bar_change_pct':round(move5_,3),
                        'last_20_bar_change_pct':round(move20_,3),
                        'current_structure':v13_current_structure(last_, e20_, e50_),
                        'last_20_high':max(highs_[-20:]),
                        'last_20_low':min(lows_[-20:]),
                        'historical_wave_is_current_signal':False,
                        'signal_permission':'NONE_FROM_HISTORICAL_WAVE',
                        'note':'과거 엘리엇 후보와 분리한 최신 확정봉 구조. 파동 완료·반전 확정 아님'
                    }
                    for candidate in wave_by_tf.get(tf,{}).get('candidates',[]):
                        age = candidate.get('bars_since_last_pivot')
                        candidate['latest_closed_context_420'] = wave_context[tf]
                        candidate['is_current_wave_420'] = False
                        candidate['wave_lifecycle_422'] = 'HISTORICAL_PIVOT_CANDIDATE_NOT_LIVE'
                        candidate['wave_age_closed_bars_422'] = age
                        candidate['label_420'] = ('과거 확정 전환점 기반 파동 후보' if age is not None
                                                  else '시점 확인 불가 파동 후보')
                item['current_wave_context_420'] = wave_context
                item['wave_by_timeframe_32'] = wave_by_tf
                item['timeframe_trends'] = trends
                item['coherent_candle_venue_416'] = primary_venue
                item['candle_freshness_416'] = {
                    tf: {'ok': frame_freshness_416(item['timeframe_data_audit_49'][tf],tf)[0],
                         'reason': frame_freshness_416(item['timeframe_data_audit_49'][tf],tf)[1],
                         'age_minutes': item['timeframe_data_audit_49'][tf].get('last_closed_age_minutes')}
                    for tf in research_frames
                }

                # 3.9: Compare actual candidate time windows, without claiming
                # that an Elliott degree relationship or reversal is confirmed.
                def interval_39(c):
                    try:
                        a, b = int(c['start_time']), int(c['end_time'])
                        return (a, b) if a > 0 and b > a else None
                    except (KeyError, TypeError, ValueError):
                        return None

                for upper_tf, lower_tf in zip(hierarchy, hierarchy[1:]):
                    parents = wave_by_tf.get(upper_tf, {}).get('candidates', [])
                    children = wave_by_tf.get(lower_tf, {}).get('candidates', [])
                    for child in children:
                        relation = {'status': 'NO_COMPARABLE_PARENT',
                                    'higher_timeframe': upper_tf,
                                    'note': '상위 시간봉에 비교 가능한 최근 파동 후보 없음'}
                        ci = interval_39(child)
                        valid = [(p, interval_39(p)) for p in parents]
                        valid = [(p, pi) for p, pi in valid if pi]
                        if ci and valid:
                            # Compare closest/most overlapping recent candidate.
                            parent, pi = max(valid, key=lambda z: (
                                max(0, min(ci[1], z[1][1]) - max(ci[0], z[1][0])),
                                -abs(ci[0] - z[1][1])))
                            same = parent.get('direction') == child.get('direction')
                            if pi[0] <= ci[0] and ci[1] <= pi[1]:
                                status = 'TIME_CONTAINED_UNVERIFIED'
                                note = '하위 후보가 상위 후보의 시간 범위 안에 있음. 실제 파동 포함관계는 미확인'
                            elif ci[0] >= pi[1]:
                                status = ('AFTER_PARENT_SAME_DIRECTION' if same
                                          else 'AFTER_PARENT_OPPOSITE_DIRECTION')
                                note = ('상위 후보 종료 뒤 같은 방향 움직임. 추세 연장 여부는 미확인'
                                        if same else
                                        '상위 후보 종료 뒤 반대 방향 움직임. 반등·조정 가능성은 있지만 반전 확정 아님')
                            elif ci[1] <= pi[0]:
                                status = 'BEFORE_PARENT'
                                note = '하위 후보가 상위 후보보다 앞선 시기의 움직임'
                            else:
                                status = 'PARTIAL_OVERLAP_UNVERIFIED'
                                note = '두 후보의 시간이 일부 겹침. 동일 파동인지 별개 파동인지 미확인'
                            relation = {'status': status, 'higher_timeframe': upper_tf,
                                        'higher_direction': parent.get('direction'),
                                        'same_direction': same,
                                        'parent_end_time': pi[1],
                                        'child_start_time': ci[0], 'note': note}
                        child['temporal_relation_39'] = relation

                side = item.get('candidate_side')

                # Never let all([]) promote a missing timeframe trend to alignment.
                expected_trend = ('UP' if side == 'LONG' else
                                  'DOWN' if side == 'SHORT' else None)
                aligned = (
                    expected_trend is not None
                    and all(tf in trends and trends[tf] == expected_trend
                            for tf in frames)
                )

                item['trend_aligned'] = aligned

                if (
                    item.get('recommendation')
                    in ('LONG', 'SHORT')
                    and not aligned
                ):
                    item['recommendation'] = 'WAIT'

                stabilize_trade_plan(item)
                item['structure_levels'] = structure_levels(
                    data['candles'], item.get('entry_reference'), item.get('candidate_side')
                )
                item['breakout_retest_27'] = breakout_retest_review(data['candles'])
                item['exchange'] = data['exchange']
                item['analysis_timestamp_utc'] = datetime.now(timezone.utc).isoformat()
                item['price_source_exchange'] = data['exchange']
                item['price_timestamp_note'] = '분석 시각(서버 UTC). 거래소 최종 체결 시각이 아님'
                # v1.7.1: avoid duplicate OKX network calls from legacy v1.5.
                # Keep the v1.5 module as a local utility dependency of v1.7.

                # Optional legacy research is not bundled with 5.14.
                # Do not fabricate funding/OI or spam NameError warnings.
                from badang_optional_research_515 import evaluate_optional_research
                item['v17_research'] = evaluate_optional_research(
                    globals().get('research_v18'), item, data['candles'], logger, symbol
                )

                # 4.40: never promote another venue's OI/funding to Bitget fields.
                from badang_source_gate_440 import same_venue_derivatives
                research = item.get('v17_research') or {}
                oi_history_points = {}
                # Read Bitget directly when optional legacy research lacks venue evidence.
                if item.get('exchange') == 'bitget':
                    from bitget_market_data import bitget_derivatives_snapshot
                    direct_flow = bitget_derivatives_snapshot(
                        symbol, data['candles'], as_of_ms=scan_as_of_ms,
                        include_5m=(mode == 'scalp'))
                    oi_history_points = direct_flow.pop('_oi_history_points', {})
                    research = direct_flow
                    item['bitget_derivatives_snapshot'] = direct_flow
                venue_flow = same_venue_derivatives(item.get('exchange'), research)
                item['oi_contracts'] = venue_flow['oi_contracts']
                item['funding_rate'] = venue_flow['funding_rate']
                item['oi_change_pct'] = venue_flow['oi_change_1h_pct']
                item['futures_data_available'] = {
                    'funding': venue_flow['funding_rate'] is not None,
                    'oi': venue_flow['oi_contracts'] is not None,
                    'oi_history': venue_flow['oi_change_1h_pct'] is not None,
                }
                item['derivatives_source_exchange'] = venue_flow['source_exchange']
                item['derivatives_same_exchange'] = venue_flow['same_exchange']
                item['derivatives_evidence_status_440'] = venue_flow['status']
                from badang_market_context_517 import candle_index, recent_context, interval_context
                flow_candles = candle_index(frame_data, scan_as_of_ms)
                # Completed, time-aligned market observations; never enter the scoring engine.
                item['market_context_517'] = recent_context(
                    flow_candles, research if venue_flow['same_exchange'] and item.get('exchange') == 'bitget' else {},
                    scan_as_of_ms)
                from badang_market_rolling_518 import rolling_context, describe_context
                item['market_rolling_518'] = rolling_context(
                    flow_candles, oi_history_points if venue_flow['same_exchange'] and item.get('exchange') == 'bitget' else {},
                    mode, scan_as_of_ms)
                from badang_level_reaction_519 import level_reactions
                item['level_reaction_519'] = level_reactions(
                    frame_data, flow_candles,
                    oi_history_points if venue_flow['same_exchange'] and item.get('exchange') == 'bitget' else {},
                    mode, scan_as_of_ms)
                item['cvd_quality'] = 'UNAVAILABLE_BITGET_UNVERIFIED'
                # Candle-volume weighted *typical price*, not execution-level VWAP.
                valid_vwap_rows = []
                for row in (data.get('candles') or [])[-41:-1]:
                    try:
                        hi,lo,cl,vol = map(float,(row[2],row[3],row[4],row[5]))
                        if all(math.isfinite(v) for v in (hi,lo,cl,vol)) and vol>=0:
                            valid_vwap_rows.append(((hi+lo+cl)/3,vol))
                    except (TypeError,ValueError,IndexError): pass
                vol_sum = sum(v for _,v in valid_vwap_rows)
                item['vwap'] = sum(p*v for p,v in valid_vwap_rows)/vol_sum if vol_sum>0 else None
                item['vwap_quality'] = '40_CANDLE_TYPICAL_PRICE_VOLUME_WEIGHTED_NOT_TRADE_VWAP' if item['vwap'] is not None else 'UNAVAILABLE'
                # Personal decision-support mode: partial flow is context, not a blanket veto.
                # Scores are indicator agreement, NOT estimated win probability.
                item.update(technical_direction(item))
                item['technical_candidate'] = (item['technical_side'] in ('LONG', 'SHORT')
                                               and item['technical_score'] >= 80)
                # Preserve the scoring engine's indicative levels separately from any
                # later price-action plan, which can be in a different direction.
                item['technical_plan'] = {
                    'side': item['technical_side'],
                    'entry': item['analysis_reference_price'],
                    'stop': item['stop_loss'], 'tp1': item['take_profit_1'],
                    'tp2': item['take_profit_2'], 'rr1_gross': item['risk_reward_1'],
                }
                if (item['technical_side'] != item['candidate_side']
                        or min(item['stop_loss'], item['take_profit_1'], item['take_profit_2']) <= 0
                        or item['risk_reward_1'] <= 0):
                    item['technical_plan'] = None
                trend_values = list((item.get('timeframe_trends') or {}).values())
                if trend_values and all(v == 'DOWN' for v in trend_values) and item['technical_side'] == 'LONG':
                    item['trend_score_context_38'] = 'COUNTER_TREND_REBOUND'
                elif trend_values and all(v == 'UP' for v in trend_values) and item['technical_side'] == 'SHORT':
                    item['trend_score_context_38'] = 'COUNTER_TREND_PULLBACK'
                elif item['technical_side'] in ('LONG','SHORT') and trend_values and all(v == ('UP' if item['technical_side'] == 'LONG' else 'DOWN') for v in trend_values):
                    item['trend_score_context_38'] = 'WITH_TREND'
                else:
                    item['trend_score_context_38'] = 'MIXED_OR_UNKNOWN'
                item['data_quality'] = {
                    'candles': 'CHECK' if any(
                        not frame_freshness_416(item['timeframe_data_audit_49'][tf], tf)[0]
                        for tf in frames
                    ) else 'VERIFIED',
                    'trade_coverage': 'CONFIRMED' if (research.get('trade_window') or {}).get('coverage_confirmed') else 'UNVERIFIED',
                    'derivatives_exchange': research.get('source_exchange'),
                    'candle_exchange': item.get('exchange'),
                    'cross_exchange': (item.get('exchange') != research.get('source_exchange')
                                       if research.get('source_exchange') else None),
                }
                caveats = []
                if item['data_quality']['trade_coverage'] != 'CONFIRMED':
                    caveats.append('비트겟 전체 체결 CVD 미검증 · 현재 제공하지 않음')
                if item['data_quality']['cross_exchange']:
                    caveats.append('캔들과 파생상품 지표의 거래소가 다름')
                if research.get('status') == 'UNAVAILABLE':
                    caveats.append('파생상품 보조 분석을 조회하지 못함')
                item['data_caveats'] = caveats
                # 3.6: evaluate confluence on the exact same candle source and
                # timeframe as each displayed wave, without altering scores.
                for wave_tf, wave_record in wave_by_tf.items():
                    if wave_tf not in frame_data:
                        continue
                    source_rows = frame_data[wave_tf]['candles']
                    source_exchange = frame_data[wave_tf]['exchange']
                    for view in wave_record.get('views', []):
                        for candidate in view.get('candidates', []):
                            candidate['confluence_36'] = wave_confluence_review(
                                candidate, source_rows, research, source_exchange
                            )
                    for candidate in wave_record.get('candidates', []):
                        if 'confluence_36' not in candidate:
                            candidate['confluence_36'] = wave_confluence_review(
                                candidate, source_rows, research, source_exchange
                            )
                    # 4.4: explicit evidence verdict for every displayed candidate.
                    for view in wave_record.get('views', []):
                        for candidate in view.get('candidates', []):
                            candidate['evidence_44'] = verify_wave_evidence_44(
                                candidate, wave_tf, trends.get(wave_tf), source_exchange)
                    for candidate in wave_record.get('candidates', []):
                        if 'evidence_44' not in candidate:
                            candidate['evidence_44'] = verify_wave_evidence_44(
                                candidate, wave_tf, trends.get(wave_tf), source_exchange)

                # 4.5: actual closed-candle trigger takes precedence over indicator scores.
                action = price_action_45(data['candles'], trends, mode)
                item['price_action_45'] = action
                item['research_timeframes_47'] = research_frames
                item['research_unavailable_47'] = optional_errors
                item['research_data_sources_47'] = {
                    tf: {'exchange': frame_data[tf].get('exchange'),
                         'aggregated': bool(frame_data[tf].get('aggregation_note'))}
                    for tf in research_frames if tf in frame_data
                }
                apply_v13_entry_checks(
                    item, action, trends, primary_audits,
                    {tf: context.get('current_structure') for tf, context in wave_context.items()},
                    mode,
                )
                # 4.27: closed-candle swing levels and CURRENT wave hypotheses.
                item['structure_427'] = {}
                for tf in research_frames:
                    rec = frame_data.get(tf)
                    if rec:
                        item['structure_427'][tf] = structure_review(rec['candles'], tf, scan_as_of_ms)
                    else:
                        item['structure_427'][tf] = {'status':'UNAVAILABLE','reason':'해당 시간봉 데이터 없음'}
                # 5.42: real confirmed candle timeline; independent of legacy wave and scoring.
                from badang_wave_timeline_542 import wave_timeline
                try:
                    item['wave_timeline_542'] = wave_timeline(item, frame_data, mode, scan_as_of_ms)
                except Exception:
                    logger.exception('Current wave timeline unavailable')
                    item['wave_timeline_542'] = {'status':'UNAVAILABLE','used_in_score':False}
                from badang_technical_alignment_543 import technical_alignment
                try:
                    item['technical_alignment_543'] = technical_alignment(item, frame_data, mode, scan_as_of_ms)
                except Exception:
                    logger.exception('Synchronized technical evidence unavailable')
                    item['technical_alignment_543'] = {'status':'UNAVAILABLE','used_in_score':False}
                # OI endpoints are optional context, never a candidate gate.
                from badang_decision_427 import FRAME_MS, annotate_lower_wave_geometry
                if mode == 'swing':
                    item['technical_plan'] = swing_reference_plan(item)
                annotate_lower_wave_geometry(item['structure_427'], frame_data, scan_as_of_ms)
                from badang_oi_direct_516 import wave_interval_changes_direct
                waves = []
                for tf, structure in item['structure_427'].items():
                    for wave in (structure.get('wave') or {}).get('alternatives', []):
                        step = FRAME_MS[tf]
                        times = wave.get('pivot_times') or []
                        waves.append((tf, wave, [(start + step, end + step)
                                             for start, end in zip(times, times[1:])]))
                intervals = [key for _, _, keys in waves for key in keys]
                oi_by_interval = wave_interval_changes_direct(
                    oi_history_points, intervals, as_of_ms=scan_as_of_ms)
                for tf, wave, keys in waves:
                    legs = []
                    prices = wave['pivot_prices']
                    volumes = wave['leg_volume_context']['legs']
                    for index, key in enumerate(keys):
                        leg = dict(oi_by_interval.get(key, {
                            'status': 'OI_HISTORY_ENDPOINT_MISSING', 'source_exchange': 'bitget',
                            'start_ms': key[0], 'end_ms': key[1], 'oi_change_pct': None,
                            'continuous_coverage_verified': False, 'used_in_score': False,
                        }))
                        change = (prices[index + 1] / prices[index] - 1) * 100
                        leg['price_change_pct'] = round(change, 5)
                        leg['candle_volume'] = volumes[index]
                        leg['market_context_517'] = interval_context(
                            flow_candles, key[0], key[1], scan_as_of_ms,
                            preferred_tf=tf, oi_evidence=leg)
                        oi = leg['oi_change_pct']
                        ctx = leg['market_context_517']
                        ctx['description_ko'] = describe_context(ctx)
                        leg['price_oi_context'] = ('PRICE_'+ctx['price_direction']+'_OI_'+ctx['oi_direction']
                            if ctx['status']=='ALIGNED_CONTEXT_AVAILABLE' else 'UNAVAILABLE')
                        legs.append(leg)
                    wave['flow_validation'] = {
                        'status': 'ENDPOINTS_AVAILABLE' if legs and all(
                            leg['status'] == 'ENDPOINTS_AVAILABLE' for leg in legs)
                            else 'PARTIAL_OR_UNAVAILABLE',
                        'oi_legs': legs, 'cvd': None,
                        'cvd_status': 'CONTINUOUS_BITGET_TRADES_UNVERIFIED',
                        'used_in_score': False,
                    }
                item['decision_427'] = decision_review(item, item['structure_427'], mode)

                # 4.39: conservative reconciliation; never overrides the existing signal.
                from badang_signal_audit_439 import reconcile
                item['integrated_audit_439'] = reconcile(item)

                item['signal_type'] = 'CLOSED_CANDLE_PRICE_ACTION_CANDIDATE_NOT_ORDER'
                item['score_is_win_probability'] = False
                from badang_summary_audit_521 import summary_audit
                item['summary_audit_521'] = summary_audit(item)
                from badang_pullback_523 import pullback_watch
                item['pullback_watch_523'] = pullback_watch(item, frame_data, scan_as_of_ms)
                from badang_combined_score_524 import combined_score
                item['combined_score_524'] = combined_score(item)
                from badang_opportunity_525 import opportunity_score
                item['opportunity_525'] = opportunity_score(item)
                from badang_candidate_context_526 import candidate_context
                item['candidate_context_526'] = candidate_context(item)
                from badang_price_story_528 import price_story
                item['price_story_528'] = price_story(item)
                from badang_price_reaction_529 import price_reaction
                item['price_reaction_529'] = price_reaction(item)
                # 5.36: use archived verified buckets for rebound explanation only,
                # after candidate scores/gates have been computed. Never alter direct flow fields.
                from badang_oi_archive_536 import (augment, load_archive, empty_archive,
                                                  rebound_oi_context)
                rebound_oi_points = oi_history_points if venue_flow['same_exchange'] and item.get('exchange') == 'bitget' else {}
                item['oi_archive_536'] = {'version':'5.36','status':'UNAVAILABLE','used_in_score':False}
                if venue_flow['same_exchange'] and item.get('exchange') == 'bitget':
                    try:
                        try:
                            saved_oi = load_archive()
                            archive_state = 'AVAILABLE'
                        except FileNotFoundError:
                            saved_oi, archive_state = empty_archive(), 'NOT_DEPLOYED'
                        except Exception:
                            saved_oi, archive_state = empty_archive(), 'INVALID_ARCHIVE'
                        rebound_oi_points, report_536 = augment(
                            oi_history_points, saved_oi, symbol, scan_as_of_ms,
                            archive_status=archive_state)
                        report_536['status'] = 'AVAILABLE'
                        report_536['database_configured'] = bool(database_url())
                        item['oi_archive_536'] = report_536
                    except Exception:
                        logger.exception('OI archive comparison unavailable')
                        rebound_oi_points = oi_history_points
                # 5.32: a frozen support recovery path, never a trade or score input.
                from badang_rebound_532 import rebound_context
                try:
                    item['rebound_532'] = rebound_context(
                        frame_data, flow_candles,
                        rebound_oi_points,
                        mode, scan_as_of_ms, item['level_reaction_519'])
                except Exception:
                    logger.exception('Rebound context unavailable')
                    item['rebound_532'] = {'status':'UNAVAILABLE','used_in_score':False}
                from badang_rebound_alignment_535 import rebound_alignment
                try:
                    item['rebound_alignment_535'] = rebound_alignment(
                        item, frame_data, flow_candles,
                        rebound_oi_points,
                        mode, scan_as_of_ms)
                except Exception:
                    logger.exception('Rebound alignment unavailable')
                    item['rebound_alignment_535'] = {'status':'UNAVAILABLE','used_in_score':False}



                if item['oi_archive_536'].get('status') == 'AVAILABLE' and item['rebound_532'].get('status') == 'AVAILABLE':
                    try:
                        item['oi_archive_536']['rebound'] = rebound_oi_context(
                            item['oi_archive_536'], oi_history_points, rebound_oi_points,
                            item['rebound_532'].get('episode'), mode)
                    except Exception:
                        logger.exception('OI exact endpoint diagnosis unavailable')
                from badang_rebound_quality_537 import rebound_quality
                try:
                    item['rebound_quality_537'] = rebound_quality(item, frame_data, mode, scan_as_of_ms)
                except Exception:
                    logger.exception('Rebound quality evidence unavailable')
                    item['rebound_quality_537'] = {'status':'UNAVAILABLE','used_in_score':False}
                # Keep the exact confirmed candle reference
                # for 1.4 signal history.
                candle_map[symbol] = data['candles'][:-1]

                from badang_reversal_path import reversal_path
                try:
                    item['reversal_path_514'] = reversal_path(item, frame_data, mode, scan_as_of_ms)
                except Exception:
                    logger.exception('Reversal path unavailable')
                    item['reversal_path_514'] = {'status':'UNAVAILABLE','paths':[]}
                # 5.33: rank evidence for the existing zones, separate from all scoring.
                from badang_level_strength_533 import level_strength
                try:
                    item['level_strength_533'] = level_strength(item, frame_data, mode, scan_as_of_ms)
                except Exception:
                    logger.exception('Level strength context unavailable')
                    item['level_strength_533'] = {'status':'UNAVAILABLE','used_in_score':False}
                from badang_level_context_534 import level_context
                try:
                    item['level_context_534'] = level_context(item)
                except Exception:
                    logger.exception('Level distance context unavailable')
                    item['level_context_534'] = {'status':'UNAVAILABLE','used_in_score':False}
                from badang_level_rank_538 import level_rank
                try:
                    item['level_rank_538'] = level_rank(item, frame_data, mode, scan_as_of_ms)
                except Exception:
                    logger.exception('Independent level comparison unavailable')
                    item['level_rank_538'] = {'status':'UNAVAILABLE','used_in_score':False}
                from badang_ema_context_539 import ema_context
                try:
                    item['ema_context_539'] = ema_context(item, frame_data, mode, scan_as_of_ms)
                except Exception:
                    logger.exception('Optional EMA history unavailable')
                    item['ema_context_539'] = {'status':'UNAVAILABLE','used_in_score':False}
                # Same confirmed rebound window as 5.35/5.37; no score or order changes.
                from badang_rebound_ema_541 import rebound_ema
                try:
                    item['rebound_ema_541'] = rebound_ema(item, frame_data, mode, scan_as_of_ms)
                except Exception:
                    logger.exception('Same-window EMA rebound evidence unavailable')
                    item['rebound_ema_541'] = {'status':'UNAVAILABLE','used_in_score':False}
                from badang_market_balance_544 import market_balance
                try:
                    item['market_balance_544'] = market_balance(
                        item, frame_data, mode, scan_as_of_ms,
                        oi_history_points if venue_flow['same_exchange'] else {}, rebound_oi_points)
                except Exception:
                    logger.exception('Time-aligned market balance unavailable')
                    item['market_balance_544'] = {'status':'UNAVAILABLE','used_in_score':False}
                # 5.53: score-neutral parent wave validity on exact subsequent closed 1H bars.
                from badang_wave_validity_553 import wave_validity
                try:
                    item['wave_validity_553'] = wave_validity(item, frame_data, mode, scan_as_of_ms)
                except Exception:
                    logger.exception('Cross-timeframe wave validity unavailable')
                    item['wave_validity_553'] = {'status':'UNAVAILABLE','used_in_score':False}
                # 5.55: compare current 260-bar EMA directions with observed 4h price.
                # Runs after score/entry calculation; no additional data requests.
                from badang_swing_context_555 import swing_context
                try:
                    item['swing_context_555'] = swing_context(item, frame_data, mode, scan_as_of_ms)
                except Exception:
                    logger.exception('Swing direction comparison unavailable')
                    item['swing_context_555'] = {'status':'UNAVAILABLE','used_in_score':False}
                # Reversal history is separate from legacy signal persistence.
                try:
                    from badang_reversal_path import track_reversals
                    if not database_url():
                        item['reversal_tracking_514'] = {'status':'DATABASE_NOT_CONFIGURED'}
                    else:
                        conn = db_connect()
                        try:
                            item['reversal_tracking_514'] = track_reversals(
                                conn, symbol, mode, item['reversal_path_514'],
                                frame_data, scan_as_of_ms)
                        finally:
                            conn.close()
                except Exception:
                    logger.exception('Reversal history unavailable')
                    item['reversal_tracking_514'] = {'status':'STORAGE_ERROR'}
                results.append(item)

            except Exception as exc:
                errors.append({
                    'symbol': symbol,
                    'error': str(exc)
                })

        # BADANG 1.7: persistence intentionally disabled (free stateless mode).
        storage = {'saved': 0, 'duplicates': 0, 'skipped': 0,
                   'storage': 'disabled_stateless_v171'}

        return jsonify(
            total=len(universe),
            offset=offset,
            next_offset=offset+len(batch),
            results=results,
            recommendations=sorted([item for item in results
                if item.get('decision_427',{}).get('state')=='READY_REVIEW'
                and item.get('integrated_audit_439',{}).get('status')=='REVIEW_ONLY'
                and item.get('summary_audit_521',{}).get('status')=='REVIEW_ONLY'
                and item.get('combined_score_524',{}).get('review_eligible') is True],
                key=lambda item: item['combined_score_524']['score'], reverse=True)[:5],
            opportunity_candidates_525=sorted([
                {'symbol': item.get('symbol'), 'mode': item.get('mode'), **item['opportunity_525'],
                 'candidate_context_526': item.get('candidate_context_526'),
                 'price_story_528': item.get('price_story_528'),
                 'price_reaction_529': item.get('price_reaction_529'),
                 'rebound_532': item.get('rebound_532'),
                 'level_strength_533': item.get('level_strength_533'),
                 'level_context_534': item.get('level_context_534'),
                 'level_rank_538': item.get('level_rank_538'),
                 'ema_context_539': item.get('ema_context_539'),
                 'rebound_alignment_535': item.get('rebound_alignment_535'),
                 'oi_archive_536': item.get('oi_archive_536'),
                 'rebound_quality_537': item.get('rebound_quality_537'),
                 'rebound_ema_541': item.get('rebound_ema_541'),
                 'wave_timeline_542': item.get('wave_timeline_542'),
                 'technical_alignment_543': item.get('technical_alignment_543'),
                 'market_balance_544': item.get('market_balance_544'),
                 'wave_validity_553': item.get('wave_validity_553'),
                 'swing_context_555': item.get('swing_context_555')}
                for item in results if item.get('opportunity_525',{}).get('watch_candidate') is True
                or item.get('opportunity_525',{}).get('review_eligible') is True
            ], key=lambda item: (item['review_eligible'],item['score']), reverse=True),
            pullback_candidates_523=[{'symbol': item.get('symbol'), 'technical_score': item.get('technical_score'), **item['pullback_watch_523']} for item in results if item.get('pullback_watch_523',{}).get('status') in ('PULLBACK_WATCH','PULLBACK_REBOUND')],
            technical_candidates=sorted([
                {'symbol': item.get('symbol'), 'technical_side': item.get('technical_side'),
                 'technical_score': item.get('technical_score'),
                 'combined_score': item.get('combined_score_524',{}).get('score'),
                 'combined_state': item.get('combined_score_524',{}).get('status'),
                 'opportunity_score': item.get('opportunity_525',{}).get('score'),
                 'opportunity_state': item.get('opportunity_525',{}).get('status'),
                 'watch_candidate': item.get('opportunity_525',{}).get('watch_candidate',False),
                 'review_eligible': item.get('combined_score_524',{}).get('review_eligible',False),
                 'long_score': item.get('long_score'), 'short_score': item.get('short_score'),
                 'final_state': (item.get('decision_427') or {}).get('state'),
                 'summary_state': (item.get('summary_audit_521') or {}).get('status'),
                 'summary_reasons': (item.get('summary_audit_521') or {}).get('reasons',[]),
                 'probability_estimate': None, 'probability_status': 'NOT_BACKTEST_VALIDATED',
                 'score_meaning': 'indicator_agreement_not_win_rate',
                 'data_quality_warning': item.get('data_quality_warning_411'),
                 'data_quality': item.get('data_quality'), 'mode': item.get('mode'),
                 'timeframe_data_audit': item.get('timeframe_data_audit_49')}
                for item in results
                if item.get('technical_side') in ('LONG','SHORT')
                and isinstance(item.get('technical_score'), (int,float))
                and not isinstance(item.get('technical_score'),bool)
                and math.isfinite(item['technical_score'])
                and item['technical_score']>=80
            ], key=lambda item: item['opportunity_score'] if item['opportunity_score'] is not None else -1, reverse=True),
            errors=errors,
            signal_storage=storage
        )

    except Exception as exc:
        return jsonify(
            error=str(exc)
        ), 502


# ============================================================
# BADANG 1.4: Signal history API
# ============================================================

@app.route('/api/v14-signals')
def v14_signals():
    return jsonify(status='DISABLED', reason='BADANG 1.7 stateless mode; signal history is not stored', signals=[])


@app.route('/api/v14-db-status')
def v14_db_status():
    return jsonify(status='DISABLED', database='none', connected=False,
                   reason='BADANG 1.7 does not use PostgreSQL')



# 4.28 on-demand market snapshot: no order permissions, no fake CVD.
@app.route('/api/live-428')
def live_428():
    from badang_live_428 import snapshot
    sym=request.args.get('symbol','BTCUSDT').upper().strip()
    try:
        return jsonify(snapshot(sym))
    except ValueError as exc:
        return jsonify(error=str(exc)),400
    except Exception as exc:
        logger.warning('Live 428 snapshot error: %s',exc)
        return jsonify(error='Bitget 실시간 조회 실패'),502

# 4.42: OI observation API; explicit collection only, never an automatic signal.
_OI_SAMPLE_LOCK = threading.Lock()
_OI_LAST_SAMPLE = {}


def _oi_db_path():
    # Local filesystem is not durable on Render without an attached persistent disk.
    return os.environ.get('BADANG_OI_DB_PATH', '/tmp/badang_oi_history.sqlite3')


def _oi_backend():
    if os.environ.get('DATABASE_URL', '').strip():
        from badang_oi_postgres_443 import changes, observe
        return (lambda symbol: changes(symbol)), (lambda symbol: observe(symbol)), True
    from badang_oi_history_441 import oi_changes, observe_bitget_oi
    return (lambda symbol: oi_changes(_oi_db_path(), symbol)), (lambda symbol: observe_bitget_oi(_oi_db_path(), symbol)), False


@app.route('/api/oi-history-442', methods=['GET', 'POST'])
def oi_history_442():
    from badang_oi_history_441 import _valid_symbol
    symbol = (request.args.get('symbol') or 'BTCUSDT').upper().strip()
    try:
        symbol = _valid_symbol(symbol)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    read, observe, durable = _oi_backend()
    if request.method == 'POST':
        # Prevent unauthenticated public API requests from writing to storage.
        import hmac
        token = os.environ.get('BADANG_OI_COLLECTOR_TOKEN', '')
        supplied = request.headers.get('X-Badang-Collector-Token', '')
        if not token or not hmac.compare_digest(supplied, token):
            return jsonify(error='OI collection authorization required'), 403
        with _OI_SAMPLE_LOCK:
            now = time.monotonic()
            if now - _OI_LAST_SAMPLE.get(symbol, -1e10) < 60:
                return jsonify(error='동일 종목 OI 관측은 60초 간격으로만 허용'), 429
            # Reserve the slot while collecting; release it on failure so a retry is possible.
            _OI_LAST_SAMPLE[symbol] = now
        try:
            result = observe(symbol)
        except Exception as exc:
            with _OI_SAMPLE_LOCK:
                if _OI_LAST_SAMPLE.get(symbol) == now:
                    _OI_LAST_SAMPLE.pop(symbol, None)
            logger.warning('OI 443 collection failure for %s: %s', symbol, type(exc).__name__)
            return jsonify(error='Bitget OI 조회 또는 저장 실패'), 502
    else:
        try:
            result = read(symbol)
        except Exception as exc:
            logger.warning('OI 443 read failure for %s: %s', symbol, exc)
            return jsonify(error='OI 기록 조회 실패'), 503
    result['storage_durable'] = durable
    result['continuous_collection'] = False  # Requires an independently configured recurring job
    result['used_in_trading_score'] = False
    result['warning'] = '외부 스케줄러가 없으면 연속 수집되지 않음. CVD·승률 검증과 별개'
    return jsonify(result)


# 5.36: repository-backed public-market archive diagnostics. No writes or orders.
@app.route('/api/oi-archive-536')
def oi_archive_536():
    from badang_oi_archive_536 import archive_status, load_archive, empty_archive
    try:
        try:
            archive = load_archive()
            state = 'AVAILABLE'
        except FileNotFoundError:
            archive, state = empty_archive(), 'NOT_DEPLOYED'
        result = archive_status(archive, int(time.time()*1000))
        if state != 'AVAILABLE':
            result.update(status=state, storage_durable=False)
        result['database_configured'] = bool(database_url())
        return jsonify(result)
    except Exception:
        return jsonify(version='5.36', status='INVALID_OR_UNAVAILABLE_ARCHIVE',
                       continuous_collection=False, used_in_score=False,
                       database_configured=bool(database_url())), 503


# 4.50: read-only recent execution SAMPLE, not CVD or trade scoring.
@app.route('/api/trade-sample-450')
def trade_sample_450():
    from badang_trade_sample_450 import snapshot
    symbol = (request.args.get('symbol') or 'BTCUSDT').upper().strip()
    try:
        return jsonify(snapshot(symbol))
    except ValueError:
        return jsonify(error='잘못된 종목 또는 체결 응답'), 400
    except Exception as exc:
        logger.warning('Trade sample 450 failure: %s', type(exc).__name__)
        return jsonify(error='Bitget 최근 체결 표본 조회 실패'), 502


# 4.58: read-only persisted REST sample collection diagnostics; not CVD.
@app.route('/api/trade-collection-458')
def trade_collection_458():
    from badang_trade_status_458 import collection_status
    symbol = (request.args.get('symbol') or 'BTCUSDT').upper().strip()
    try:
        return jsonify(collection_status(symbol))
    except ValueError:
        return jsonify(error='잘못된 선물 종목'), 400
    except Exception as exc:
        logger.warning('Trade collection status 458 unavailable: %s', type(exc).__name__)
        return jsonify(error='체결 저장 기록을 조회할 수 없습니다. PostgreSQL 연결을 확인하세요.'), 503


# 4.62: read-only worker lifecycle audit; no claim of full execution coverage.
@app.route('/api/trade-worker-462')
def trade_worker_462():
    try:
        from badang_trade_runs_461 import latest_status
        result = latest_status()
        result['source'] = 'postgres_worker_audit'
        result['used_in_trading_score'] = False
        result['coverage_confirmed'] = False
        result['is_cvd'] = False
        return jsonify(result)
    except Exception as exc:
        logger.warning('Worker audit unavailable: %s', type(exc).__name__)
        return jsonify(error='수집기 실행 기록을 조회할 수 없습니다. PostgreSQL 연결을 확인하세요.'), 503


# 4.63: audit-only restart evidence, never a completeness or CVD claim.
@app.route('/api/trade-recovery-463')
def trade_recovery_463():
    try:
        from badang_trade_recovery_463 import latest_recovery
        result = latest_recovery()
        result['source'] = 'postgres_worker_run_history'
        return jsonify(result)
    except Exception as exc:
        logger.warning('Worker recovery audit unavailable: %s', type(exc).__name__)
        return jsonify(error='수집기 재시작 기록 조회 불가. PostgreSQL 연결을 확인하세요.'), 503


# 4.29: independent multi-timeframe candle depth and swing cluster diagnostic.
@app.route('/api/depth-429')
def depth_429():
    from badang_depth_429 import analyze_depth
    sym=request.args.get('symbol','BTCUSDT').upper().strip()
    try:
        result=analyze_depth(sym)
        from badang_integrated_432 import build_report
        result['integrated_432']=build_report(result)
        return jsonify(result)
    except ValueError as exc:
        return jsonify(error=str(exc)),400
    except Exception as exc:
        logger.warning('Depth 429 failure: %s',exc)
        return jsonify(error='Bitget 심층 캔들 분석 실패'),502

BADANG_ORIGINAL_HTML = '<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#0c1424"><title>BADANG Trading 4.31 | 통합 진입 판단·현재 파동 가설</title>\n<style>\n:root{font-family:system-ui,-apple-system,\'Noto Sans KR\',sans-serif;color:#edf3fb;background:#0c1424}*{box-sizing:border-box}body{margin:0}main{max-width:820px;margin:auto;padding:18px 14px 46px}header{padding:8px 0 22px}.brand{font-size:23px;font-weight:800}.brand span{font-weight:400;color:#9ab1d3}.muted,small{color:#9baec9}small{font-size:12px}h1{font-size:26px;margin:0 0 10px}h2{font-size:20px;margin:0}.panel,.item{background:#15263c;border:1px solid #30465f;border-radius:18px;padding:18px;margin-bottom:15px}.panel p,.item p{line-height:1.75}.controls{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:16px 0}label{display:block;color:#a6b8d0;font-size:13px}select,input{display:block;width:100%;margin-top:7px;background:#0c192c;color:#f2f6fc;border:1px solid #425772;border-radius:10px;padding:12px;font-size:15px}button{border:0;border-radius:12px;padding:13px 15px;background:#13b7aa;color:#071a23;font-size:15px;font-weight:800;cursor:pointer}button:disabled{opacity:.5;cursor:wait}.actions{display:flex;gap:8px}.actions button:first-child{flex:1}.secondary{background:#31435b;color:#edf3fb}.searchrow{display:flex;gap:8px;align-items:end}.searchrow label{flex:1}.searchrow button{height:45px}.status{font-size:13px;color:#c4d5e8;min-height:20px}.progress{height:7px;background:#293a52;border-radius:8px;overflow:hidden}.progress>div{height:100%;width:0;background:#13b7aa;transition:width .2s}.summary{display:grid;grid-template-columns:repeat(3,1fr);gap:9px;margin:15px 0 24px}.summary>div{background:#18263d;padding:15px 11px;border-radius:12px}.summary span{font-size:12px;color:#a6b8d0;display:block}.summary strong{display:block;font-size:22px;margin-top:7px}.heading{display:flex;align-items:center;justify-content:space-between;margin:20px 0 14px}.heading select{width:125px;margin:0}.top{display:flex;justify-content:space-between;gap:10px;align-items:start}.top strong{font-size:20px}.top small{display:block;margin-top:5px}.signal{border-radius:9px;padding:8px;font-size:12px;font-weight:800;white-space:nowrap}.long{background:#125047;color:#6ce3c6}.short{background:#57313d;color:#ffb3b3}.wait{background:#344156;color:#e0e7f0}.metrics{display:grid;grid-template-columns:repeat(2,1fr);gap:12px;margin:18px 0}.metrics div{font-size:12px;color:#9eafc8}.metrics strong{display:block;font-size:16px;color:#edf3fb;margin-top:5px}.section{border-top:1px solid #354960;padding-top:12px;margin-top:14px}.section h3{font-size:16px;margin:0 0 7px}.section p{margin:7px 0}.tag{display:inline-block;background:#293e58;color:#e5edf7;border-radius:7px;padding:5px 8px;margin:3px 5px 3px 0;font-size:12px}.position-alert{background:#4b3528;border:1px solid #a97b46;border-radius:10px;padding:10px 12px;margin:12px 0;color:#ffe0a7;font-weight:700}.position-ok{color:#b9d0e5;font-size:13px}.warning{color:#ffd99d}.good{color:#7ce2c5}.bad{color:#ffb2b2}.empty{padding:30px;text-align:center;border:1px dashed #42536b;border-radius:14px;color:#b4c3d8}details{margin-top:12px;border-top:1px solid #354960;padding-top:12px}summary{cursor:pointer;font-weight:700}.prices{width:100%;border-collapse:collapse;font-size:13px}.prices td{padding:8px 5px;border-bottom:1px solid #2c4058}.prices td:last-child{text-align:right;font-variant-numeric:tabular-nums}footer{font-size:12px;color:#a2b3c9;line-height:1.8;margin-top:24px}@media(max-width:440px){.controls{grid-template-columns:1fr}.panel,.item{padding:15px}.top strong{font-size:17px}.signal{font-size:11px}}\n .position-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.position-grid label{font-size:12px}.calc-output{margin-top:14px;padding:14px;border:1px solid #415773;border-radius:12px;line-height:1.75}.calc-output p{margin:7px 0}.calc-note{color:#ffd99d;font-size:13px}@media(max-width:440px){.position-grid{grid-template-columns:1fr}}\n</style></head><body><main><header><div class="brand">🌊 BADANG <span>Trading</span></div><small>롱·숏 분석 · 한글 해설 · 개별 코인 검색</small><div style="margin-top:12px"><a href="/dashboard" style="display:inline-block;padding:11px 14px;border-radius:10px;background:#13b7aa;color:#071a23;font-weight:800;text-decoration:none">쉬운 분석 대시보드 보기 →</a><div style="margin-top:7px;font-size:12px;color:#a6b8d0">분석 결과를 쉽게 풀어보는 읽기 전용 화면입니다. 주문 기능이 아닙니다.</div></div></header>\n<section id="legacy-depth-panel" hidden aria-hidden="true" style="display:none!important"><h2>통합 심층 분석 · 확정봉 기준</h2><p class="muted">각 시간봉 최대 320개 캔들을 과거 페이지까지 조회해 최신성·누락 구간·EMA·ATR·스윙 지지/저항을 확인합니다. 현재 진행봉은 잠정 데이터입니다. 심층 분석을 개별 코인 카드의 방향 검증과 연결하지만, 검증되지 않은 점수를 임의로 높이지 않습니다.</p><div class="searchrow"><label>선물 종목<input id="depth429symbol" value="BTCUSDT" placeholder="BTCUSDT"></label><button id="depth429btn" type="button">심층 조회</button></div><button id="depth430copy" class="secondary" type="button" style="margin-top:10px">분석 진단 복사</button><p id="oi449status" class="muted" role="status">OI 변화: 심층 조회 후 저장된 관측 기록을 확인합니다. 매매 점수에는 반영하지 않습니다.</p><p id="trades458status" class="muted" role="status">저장된 체결 표본: 상태 미조회 · 전체 CVD 아님</p><p id="worker462status" class="muted" role="status">자동 수집기 실행 기록: 아직 확인하지 않음 · 전체 CVD 아님</p><p id="recovery464status" class="muted" role="status">수집 중단·재시작 이력: 아직 확인하지 않음 · 누락 복구 미검증</p><p id="trades450status" class="muted" role="status">최근 체결 표본: 심층 조회 후 확인 · CVD 아님 · 매매 점수 미반영</p><div id="depth429out" style="font-size:13px;line-height:1.8;margin-top:12px">조회 버튼을 눌러주세요.</div></section><section class="panel"><h1>롱·숏 신호 스캐너</h1><p class="muted">자동 종목 스캔 또는 원하는 USDT 선물 코인을 직접 검색할 수 있어요.</p><div class="controls"><label>분석 모드<select id="mode"><option value="scalp">단타 · 15분 / 30분 / 1시간</option><option value="swing">스윙 · 1시간 / 4시간 / 일봉</option></select></label><label>자동 분석 범위<select id="limit"><option value="5">상위 5종목</option><option value="20" selected>상위 20종목</option><option value="50">상위 50종목</option><option value="0">전체 종목 (오래 걸림)</option></select></label></div><div class="actions"><button id="scan">자동 종목 스캔 시작</button><button id="stop" class="secondary" disabled>중지</button></div><div class="section"><h3>개별 코인 검색</h3><div class="searchrow"><label>코인 이름 또는 거래쌍<input id="symbol" placeholder="예: XRP, SUI, BTCUSDT" maxlength="30" autocomplete="off" spellcheck="false"></label><button id="single">분석하기</button></div><small>Bitget USDT 무기한 선물 데이터만 조회합니다. 상장되지 않은 종목은 오류로 안내합니다.</small></div><p id="status" class="status" role="status">분석을 시작할 수 있습니다.</p><details><summary>OI 수집·데이터 상태 확인</summary><p id="collectorStatus" class="muted">상태 확인 버튼을 누르면 실제 저장 표본 수와 수집 방식을 표시합니다.</p><button id="collectorRefresh" type="button" class="secondary">수집 상태 새로고침</button><p class="warning">분석 시 Bitget OI는 직접 조회합니다. 검증된 보관 자료는 배포된 기록을 사용하며 자동 연속 수집은 연결되지 않았습니다. 전체 체결 CVD 미제공.</p></details><div class="progress"><div id="bar"></div></div></section>\n\n<section class="summary"><div><span>분석 성공</span><strong id="count">—</strong></div><div><span>롱 관찰</span><strong id="longCount">—</strong></div><div><span>숏 관찰</span><strong id="shortCount">—</strong></div></section><section><div class="heading"><h2>분석 결과</h2><select id="filter"><option value="ALL">전체</option><option value="LONG">롱 후보</option><option value="SHORT">숏 후보</option><option value="PRIORITY">우선 관찰 후보</option><option value="READY">진입 검토 가능</option><option value="WAIT">관찰·대기</option><option value="CHASE">추격 주의</option><option value="PULLBACK">눌림목 관찰</option></select></div><div id="results"><div class="empty">스캔 또는 코인 검색을 시작하세요.</div></div></section><footer>⚠ 기술적 점수는 승률이 아닙니다. 참고 가격은 확정봉 기준입니다. 순손익비에는 가정한 수수료와 슬리피지가 반영됩니다. CVD 수집 표본은 전체 시장 체결이 아닐 수 있습니다. 자동 주문 기능은 없습니다.</footer></main>\n<script>\n\'use strict\';\nconst $=id=>document.getElementById(id), n=(v,d=5)=>v===null||v===undefined||v===\'\'||!Number.isFinite(Number(v))?\'자료 없음\':Number(v).toLocaleString(\'ko-KR\',{maximumFractionDigits:d});\nconst e=v=>String(v??\'\').replace(/[&<>"\']/g,c=>({\'&\':\'&amp;\',\'<\':\'&lt;\',\'>\':\'&gt;\',\'"\':\'&quot;\',"\'":\'&#39;\'}[c]));\nlet items=[],running=false,cancel=false,controller=null;\nlet lastDepth430=null;\nconst why={\'TIMEFRAMES_NOT_ALIGNED\':\'15분·30분·1시간(또는 스윙 시간봉)의 추세가 한 방향으로 일치하지 않습니다.\',\'TECHNICAL_SCORE_BELOW_80\':\'기술적 평가 점수가 후보 선정 기준인 80점에 미달합니다.\',\'INVALID_PLAN_OR_RISK_REWARD_BELOW_1_5\':\'손절·목표가 시나리오가 유효하지 않거나 손익비 조건을 충족하지 못했습니다.\',\'OPPOSING_RECENT_TRADE_SAMPLE\':\'최근 수집된 체결 흐름이 기술적 방향과 충돌합니다.\',\'INVALID_TRADE_PLAN\':\'진입·손절·목표가 계산을 재검토해야 합니다.\'};\nconst reason={\'EMA bearish alignment\':\'이동평균선이 하락 방향으로 정렬됨\',\'EMA bullish alignment\':\'이동평균선이 상승 방향으로 정렬됨\',\'EMA20 below EMA50\':\'단기 이동평균선이 중기선보다 낮아 약세 신호\',\'EMA20 above EMA50\':\'단기 이동평균선이 중기선보다 높아 강세 신호\',\'MACD histogram falling negative\':\'MACD가 하락 압력을 시사함\',\'MACD histogram rising positive\':\'MACD가 상승 탄력을 시사함\',\'RSI bearish range\':\'RSI에서 약세가 상대적으로 우세함\',\'RSI bullish range\':\'RSI에서 강세가 상대적으로 우세함\',\'hidden bearish RSI divergence candidate\':\'숨은 하락 다이버전스 후보: 하락 추세 지속 가능성\',\'hidden bullish RSI divergence candidate\':\'숨은 상승 다이버전스 후보: 상승 추세 지속 가능성\',\'bullish RSI divergence candidate\':\'일반 상승 다이버전스 후보: 하락 압력 약화 가능성\',\'bearish RSI divergence candidate\':\'일반 하락 다이버전스 후보: 상승 탄력 약화 가능성\',\'rising volume with red candle\':\'음봉 거래량 증가: 매도 압력 주의\',\'rising volume with green candle\':\'양봉 거래량 증가: 매수세 유입 가능성\'};\nconst tr=t=>t===\'UP\'?\'상승\':t===\'DOWN\'?\'하락\':\'중립\';\nconst dir=x=>x.technical_candidate===true?x.technical_side:\'WAIT\';\nconst side=x=>x.technical_side===\'SHORT\'||x.candidate_side===\'SHORT\'?\'SHORT\':\'LONG\';\nconst sideKo=s=>s===\'LONG\'?\'롱(상승)\':s===\'SHORT\'?\'숏(하락)\':\'관망\';\n\nfunction locationFlag(x){\n const v=x.summary_audit_521?.price_location_522||{}, status=v.status;\n const kind=status===\'CHASE_LONG\'||status===\'CHASE_SHORT\'?\'CHASE\':status===\'RANGE_OUTSIDE\'?\'BREAK\':status===\'NO_EDGE_WARNING\'?\'NORMAL\':\'UNKNOWN\';\n return {kind,label:v.label_ko||\'가격 위치 판단 보류\',pct:v.position_pct??null};\n}\n\nfunction divergencePair514(d){\n const vals=[d.first_price,d.second_price,d.first_rsi,d.second_rsi];\n if(!vals.every(Number.isFinite)||vals[0]<=0||vals[1]<=0||vals.slice(2).some(v=>v<0||v>100))return \'\';\n const panel=(a,b,top,label,color,dec)=>{const span=Math.abs(b-a),mid=(a+b)/2,y=v=>top+35-(span?(v-mid)/span*30:0);return \'<text x="8" y="\'+(top+10)+\'" fill="currentColor" font-size="11">\'+label+\'</text><path d="M85 \'+y(a)+\'L245 \'+y(b)+\'" stroke="\'+color+\'" stroke-width="2.5" fill="none"/>\'+[[85,a],[245,b]].map(([x,v])=>\'<circle cx="\'+x+\'" cy="\'+y(v)+\'" r="3" fill="\'+color+\'"/><text x="\'+x+\'" y="\'+(y(v)+15)+\'" text-anchor="middle" fill="currentColor" font-size="10">\'+n(v,dec)+\'</text>\').join(\'\');};\n return \'<svg viewBox="0 0 330 150" width="100%" role="img" aria-label="두 확정 전환점의 가격과 RSI 비교">\'+panel(vals[0],vals[1],5,\'가격\',\'#60a5fa\',5)+panel(vals[2],vals[3],75,\'RSI\',\'#c084fc\',1)+\'</svg><small>두 전환점 비교 · 중간 가격 흐름을 그린 차트는 아닙니다.</small>\';\n}\nfunction divergence(x){\n const grouped=x.divergence_explained_46||{};\n const order=x.mode===\'swing\'?[\'1D\',\'8H\',\'6H\',\'4H\',\'2H\',\'1H\']:[\'2H\',\'1H\',\'30m\',\'15m\'];\n const labels={regular_bullish:\'일반 상승\',hidden_bullish:\'숨은 상승\',regular_bearish:\'일반 하락\',hidden_bearish:\'숨은 하락\'};\n const found=order.flatMap(tf=>(grouped[tf]||[]).filter(d=>d.status!==\'INVALIDATED\' && Number(d.bars_since_second_pivot)<=({\'5m\':12,\'15m\':12,\'30m\':8,\'1H\':6,\'2H\':6,\'4H\':3,\'6H\':3,\'8H\':3,\'1D\':3}[tf]??6)).map(d=>({...d,timeframe:tf})));\n const missing=x.research_unavailable_47||{};\n const notice=Object.keys(missing).length?\'<p class="warning">일부 시간봉 자료 부족: \'+Object.entries(missing).map(([tf,why])=>e(tf)+\' (\'+e(why)+\')\').join(\' · \')+\'</p>\':\'\';\n if(!found.length)return notice+\'선택한 모든 시간봉에서 확인된 전환점 두 개를 비교했지만, 뚜렷한 RSI 다이버전스 후보를 찾지 못했습니다.\';\n return notice+order.map(tf=>{\n  const signals=found.filter(d=>d.timeframe===tf).sort((a,b)=>Number(b.second_time)-Number(a.second_time));\n  if(!signals.length)return \'\';\n  const latest=signals[0];\n  const conflict=new Set(signals.map(d=>d.type.includes(\'bullish\'))).size>1;\n  const tied=signals.filter(d=>Number(d.second_time)===Number(latest.second_time));\n  const header=`<p><b>${e(tf)}봉 · ${conflict?\'상승·하락 근거 충돌 · 방향 미확정\':\'최근 유효 후보\'}</b></p>`;\n  const render=d=>{\n  const bull=d.type.includes(\'bullish\'),hidden=d.type.includes(\'hidden\');\n  const compare=hidden?(bull?\'가격 저점은 높아졌지만 RSI 저점은 낮아졌습니다.\':\'가격 고점은 낮아졌지만 RSI 고점은 높아졌습니다.\'):(bull?\'가격 저점은 낮아졌지만 RSI 저점은 높아졌습니다.\':\'가격 고점은 높아졌지만 RSI 고점은 낮아졌습니다.\');\n  const meaning=hidden?(bull?\'상승 추세가 이어질 가능성을 살피는 신호입니다.\':\'하락 추세가 이어질 가능성을 살피는 신호입니다.\'):(bull?\'하락 힘이 약해질 가능성을 살피는 신호입니다.\':\'상승 힘이 약해질 가능성을 살피는 신호입니다.\');\n  const age=Number(d.second_time)===Number(latest.second_time)?\'가장 최근 전환점\':\'이전 유효 후보\';\n  return `<p><b>${e(d.timeframe)}봉 · ${e(labels[d.type]||d.type)} 다이버전스 (${age})</b></p><p>가격 ${n(d.first_price,5)} → ${n(d.second_price,5)} USDT / RSI ${n(d.first_rsi,1)} → ${n(d.second_rsi,1)}</p><p>${compare} ${meaning}</p>${divergencePair514(d)}<p class="muted">두 번째 전환점: ${e(candleTime(d.second_time))} · 확정 이후 완료봉 ${n(d.bars_since_confirmation??Math.max(0,Number(d.bars_since_second_pivot)-3),0)}개. 양쪽 3개 봉을 확인한 과거 패턴이며, 반전·추세 지속 또는 매수·매도 시점을 확정하지 않습니다.</p>`;\n  };\n  const older=signals.slice(1);\n  return header+render(latest)+(older.length?`<details><summary>이전 또는 상충 근거 ${older.length}건 보기</summary>${older.map(render).join(\'\')}</details>`:\'\');\n }).join(\'\');\n}\nfunction wave(x){\n const multi=x.wave_by_timeframe_32||{};\n const current=x.current_wave_context_420||{};\n const nowContext=Object.entries(current).map(([tf,v])=>v.status===\'AVAILABLE\'?`<span class="tag">${e(tf)} 현재 구조 ${e(v.current_structure===\'UP\'?\'상승\':v.current_structure===\'DOWN\'?\'하락\':\'혼조\')} · 최근 5봉 ${n(v.last_5_bar_change_pct,2)}%</span>`:\'\').join(\'\');\n const order=x.mode===\'swing\'?[\'1D\',\'8H\',\'6H\',\'4H\',\'2H\',\'1H\']:[\'2H\',\'1H\',\'30m\',\'15m\'];\n const names={\'5-wave impulse candidate\':\'5파동 추진파 후보\',\'ABC correction candidate\':\'ABC 조정 후보\'};\n const fmtTime=v=>{\n   const n=Number(v);\n   if(!Number.isFinite(n)||n<=0)return \'시각 확인 불가\';\n   const ms=n>1e12?n:n>1e9?n*1000:NaN;\n   return Number.isFinite(ms)?new Date(ms).toLocaleString(\'ko-KR\',{timeZone:\'Asia/Seoul\',month:\'numeric\',day:\'numeric\',hour:\'2-digit\',minute:\'2-digit\'}):\'시각 확인 불가\';\n };\n function renderCandidate(w,tf){\n   const pts=Array.isArray(w.pivot_points)?w.pivot_points:[];\n   if(pts.length<4)return \'<p class="muted">전환점 정보 부족</p>\';\n   const values=pts.map(p=>Number(p.price));\n   if(!values.every(Number.isFinite))return \'<p class="muted">전환점 가격 확인 불가</p>\';\n   const low=Math.min(...values),high=Math.max(...values),span=Math.max(high-low,1e-9);\n   const indices=pts.map(p=>Number(p.bar_index));\n   const xmin=Math.min(...indices),xmax=Math.max(...indices),dx=Math.max(1,xmax-xmin);\n   const coords=pts.map((p,i)=>({x:20+(indices[i]-xmin)/dx*300,y:150-(values[i]-low)/span*105,v:values[i]}));\n   const labels=w.pattern===\'5-wave impulse candidate\'?[\'시작\',\'1파\',\'2파\',\'3파\',\'4파\',\'5파\']:[\'시작\',\'A\',\'B\',\'C\'];\n   const path=coords.map(p=>`${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(\' \');\n   const graphic=`<svg viewBox="0 0 340 182" role="img" aria-label="${e(tf)}의 과거 파동 후보 전환점" style="width:100%;max-width:520px;background:#101f32;border-radius:10px"><polyline points="${path}" fill="none" stroke="#8bbcf0" stroke-width="3"/>${coords.map((p,i)=>`<circle cx="${p.x}" cy="${p.y}" r="4" fill="#f6c47b"/><text x="${p.x}" y="${Math.max(13,p.y-12)}" text-anchor="middle" font-size="10" fill="#fff">${labels[i]||\'\'}</text><text x="${p.x}" y="${Math.min(174,p.y+20)}" text-anchor="middle" font-size="9" fill="#b9cde4">${levelPrice533(p.v)}</text>`).join(\'\')}</svg>`;\n   const rows=pts.map((p,i)=>`<tr><td>${labels[i]||i}</td><td>${levelPrice533(p.price)} USDT</td><td>${e(fmtTime(p.candle_time))}</td></tr>`).join(\'\');\n   const elapsed=w.bars_since_last_pivot;\n   const waveAge=Number.isFinite(Number(elapsed))?`마지막 파동 전환점 확정 이후 ${n(elapsed,0)}개 봉 경과 · 과거 파동 후보 (현재 진행 중인 파동으로 확정하지 않음)`:\'마지막 전환점 경과 시간 확인 불가 · 과거 파동 후보\';\n   const rel=w.higher_relation;\n   const cm=w.cross_tf_metrics||{};\n   const cmp=w.cross_tf_comparison;\n   const comparison=cmp===\'LIKELY_SAME_MOVE\'?\'상위 시간봉과 같은 가격 움직임일 가능성 — 독립적인 파동 확인이 아님\':cmp===\'OVERLAPPING_UNCONFIRMED\'?\'시간이 일부 겹치지만 같은 파동인지 불확실\':cmp===\'SEPARATE_TIME_WINDOWS\'?\'관찰 시기가 다른 별개 움직임\': \'비교 가능한 상위 후보 없음\';\n   const detail=cm.time_overlap==null?\'\':` · 시간 겹침 ${n(cm.time_overlap*100,1)}% · 가격대 겹침 ${n(cm.price_overlap*100,1)}%`;\n   const relation=rel===\'TIME_WINDOW_CONTAINED\'?\'상위 후보의 시간 범위 안에 있음 (파동 포함 검증 아님)\':rel===\'DIFFERENT_TIME_WINDOW\'?\'상위 후보와 시간 범위가 완전히 일치하지 않음 — 동일 파동 여부 미확정\':rel===\'NO_CURRENT_PARENT\'?\'상위 시간봉에 최근 후보 없음 — 하위 파동 단독 후보\':\'상위 시간봉 관계 확인 전\';\n   const conf=w.confluence_36||{}, fb=conf.fib||{}, vol=conf.volume||{}, rules=conf.impulse_rules_38||{};\n   const proof=w.evidence_44||{};\n   const ageNotice=`<p class=\\"warning\\"><b>${e(waveAge)}</b></p>`;\n   const proofTitle=proof.status===\'STRUCTURE_CONFLICT\'?\'기본 파동 규칙과 충돌 · 현재 5파로 확정할 수 없음\':proof.status===\'PARTIAL_EVIDENCE\'?\'일부 근거 있음 · 미확정\':\'근거 부족 · 미확정\';\n   const proofLine=`<div class="section"><p><b>파동 구조 검증: ${e(proofTitle)}</b></p><p>${(proof.supports||[]).map(z=>\'✓ \'+e(z)).join(\' · \')||\'확인된 보조 근거 없음\'}</p>${(proof.conflicts||[]).length?`<p class="warning">구조 충돌: ${(proof.conflicts||[]).map(e).join(\' · \')}</p>`:\'\'}<p class="muted">아직 확인 안 된 것: ${(proof.unverified||[]).map(e).join(\' · \')||\'추가 검증 필요\'}</p><p class="muted">마지막 전환점은 종료 후보입니다. 추세 반전은 별도 확인이 필요합니다.</p></div>`;\n   const temporal=w.temporal_relation_39||{};\n   const temporalLine=`<p><b>상·하위 파동 시간 관계:</b> ${e(temporal.note||\'시간 관계 자료 없음\')}${temporal.parent_end_time?`<small> · 상위 후보 마지막 전환점 ${e(fmtTime(temporal.parent_end_time))} · 하위 후보 시작 ${e(fmtTime(temporal.child_start_time))}</small>`:\'\'}</p>`;\n\n   // 3.7: evidence summary, not a numerical success probability. Never treat unverified flow as confirmation.\n   const evidence=[];\n   let supporting=0, conflicts=0, missing=0;\n   if(w.pattern===\'5-wave impulse candidate\'){\n     if(rules.status===\'CONFLICT\'){\n       evidence.push(\'파동 기본 규칙 충돌: \'+(rules.failures||[]).join(\' · \')+\' — 일반적인 5파 추진파로 인정하기 어려움\');\n       conflicts++;\n     }else if(rules.status===\'BASIC_RULES_PASS\'){\n       evidence.push(\'파동 기본 규칙: 명백한 구조 위반은 발견되지 않음 (시작점의 타당성·완료 여부는 미확인)\');\n     }else{evidence.push(\'파동 기본 규칙: 확인 자료 부족\');missing++;}\n   }\n   if(fb.status===\'AVAILABLE\' && w.pattern===\'5-wave impulse candidate\'){\n     const r2=Number(fb.wave2_retracement),r4=Number(fb.wave4_retracement),r3=Number(fb.wave3_to_wave1);\n     if([r2,r4,r3].every(Number.isFinite)){\n       if(r2>=1 || r4>=1 || r3<=0){evidence.push(\'피보나치: 기본 파동 구조와 충돌하는 비율이 있어 재검토 필요\');conflicts++;}\n       else if(r2>0.85){evidence.push(\'피보나치: 2파 되돌림이 깊어 파동 시작점과 구분을 재확인해야 함\');conflicts++;}\n       else {evidence.push(\'피보나치: 주요 되돌림·길이 비율이 기본 구조와 크게 충돌하지 않음\');supporting++;}\n     }else{evidence.push(\'피보나치: 일부 검증 수치 부족\');missing++;}\n   }else{evidence.push(\'피보나치: 검증 가능한 파동 비율 부족\');missing++;}\n   const vr=vol.wave5_vs_wave3_ratio==null?null:Number(vol.wave5_vs_wave3_ratio);\n   if(vr!==null && Number.isFinite(vr) && vr>=0){\n     if(vr<0.85){evidence.push(\'거래량: 5파 구간의 거래량 감소 — 힘이 약해졌을 가능성, 종료 확정은 아님\');supporting++;}\n     else{evidence.push(\'거래량: 5파 구간 거래량이 유지·증가 — 파동 종료 근거로 보기 어려움\');}\n   }else{evidence.push(\'거래량: 파동 구간 비교 자료 부족\');missing++;}\n   if(cmp===\'LIKELY_SAME_MOVE\'){evidence.push(\'상위 시간봉: 같은 가격 움직임과 중복 가능 — 독립 확인으로 계산하지 않음\');missing++;}\n   else if(cmp===\'OVERLAPPING_UNCONFIRMED\'){evidence.push(\'상위 시간봉: 시간대가 겹치지만 구조 확인 부족\');missing++;}\n   else if(cmp===\'SEPARATE_TIME_WINDOWS\'){evidence.push(\'상위 시간봉: 서로 다른 시기의 움직임 — 교차 확인 불가\');missing++;}\n   else{evidence.push(\'상위 시간봉: 비교 가능한 최근 후보 없음\');missing++;}\n   evidence.push(\'OI·펀딩비·CVD: 파동 구간과 거래소·시각 일치 미검증 — 확증 근거에서 제외\');missing++;\n   const level=conflicts?\'구조 충돌 · 재검토 필요\':missing>=2?\'근거 부족 · 추가 확인 필요\':\'부분적 근거\';\n   const confluenceDetail=`<p><b>보조 지표 확인: ${e(level)}</b></p><p class="muted">${e(w.direction===\'down\'?\'하락\':\'상승\')} 파동 후보는 발견됐지만, 이 결과만으로 5파 완료나 추세 전환을 확인할 수 없습니다.</p><p>${evidence.map(v=>\'• \'+v).join(\'<br>\')}</p><p class="muted">피보나치 계산과 거래량은 내부 검증에 사용합니다. 위 항목은 독립된 증거가 아니므로 단순 합산하거나 승률로 환산하지 않습니다.</p>${(conf.warnings||[]).map(z=>`<p class="warning">${e(z)}</p>`).join(\'\')}`;\n   return `<p><b>${e(w.direction===\'down\'?\'하락\':\'상승\')} ${e(names[w.pattern]||\'파동 후보\')}</b> · 전환점 반경 ${n(w.radius,0)}캔들 · 형태 적합도 ${e(w.confidence===\'medium\'?\'보통\':\'낮음\')}</p><p class="muted">상위 시간봉 관계: ${e(comparison)}${detail}<br><small>${e(relation)}${w.higher_direction_agrees===false?" · 방향도 다름":""}</small></p>${ageNotice}${(()=>{const fresh=waveFrame542(x,tf);return fresh?`<p><b>최신 확정봉 종가: ${levelPrice533(fresh.reference_price)} USDT</b> · ${e(waveTime542(fresh.reference_close_ms,tf))} 마감. 아래는 과거 전환점 가격이에요.</p>`:\'<p>아래는 과거 전환점이며 최신 종가 미확인.</p>\'})()}${graphic}${proofLine}${temporalLine}${confluenceDetail}<table class="prices"><tr><td>전환점</td><td>가격</td><td>시각 (한국)</td></tr>${rows}</table><p class="muted">마지막 확인 전환점 이후 ${elapsed==null?\'자료 없음\':n(elapsed,0)+\'개\'} 완료 캔들이 경과했습니다. 마지막 점은 현재 가격이 아니며, 파동 완료 여부는 확인되지 않았습니다.</p>`;\n }\n let sections=order.map((tf,i)=>{\n   const v=multi[tf];\n   if(!v)return `<p>${e(tf)}: 분석 자료 없음</p>`;\n   if(v.status!==\'AVAILABLE\')return `<p>${e(tf)}: ${v.status===\'INSUFFICIENT_DATA\'?\'완료 캔들 부족\':\'분석 불가\'}</p>`;\n   const broad=((v.views||[]).find(z=>z.radius===6)?.candidates||[]).filter(w=>w.age_class===\'RECENT\');\n   const narrow=((v.views||[]).find(z=>z.radius===3)?.candidates||[]).filter(w=>w.age_class===\'RECENT\');\n   const primary=(broad.length?broad:narrow).slice(0,1);\n   const alternative=[...broad,...narrow].find(w=>primary.length&&w.pattern!==primary[0].pattern&&w.direction===primary[0].direction);\n   const chosen=alternative?[...primary,alternative]:primary;\n   const label=broad.length?\'넓은 전환점 기준\':\'짧은 전환점 기준\';\n   const active=(x.structure_427?.[tf]?.wave?.alternatives||[]).filter(a=>[3,5].includes(a.wave)&&[\'UP\',\'DOWN\'].includes(a.direction));\n   const linkNote=chosen.map(w=>{\n     const pts=w.pivot_points||[],last=pts.at(-1),step=({\'15m\':900000,\'30m\':1800000,\'1H\':3600000,\'2H\':7200000,\'4H\':14400000,\'6H\':21600000,\'8H\':28800000,\'1D\':86400000})[tf];\n     const ms=v=>Number(v)>1e12?Number(v):Number(v)*1000;\n     const match=active.find(a=>last&&step&&a.direction!==(w.direction===\'down\'?\'DOWN\':\'UP\')&&Number(a.pivot_prices?.[0])===Number(last.price)&&Math.abs(ms(a.pivot_times?.[0])-ms(last.candle_time))<step);\n     if(!match)return \'\';\n     const past=pts.map(p=>Number(p.price)),next=match.pivot_prices||[],ref=Number(match.reference_price),target=Number(match.future_targets?.[0]?.price),sign=match.direction===\'UP\'?1:-1;\n     if(next.length!==match.wave||!past.concat(next).every(v=>Number.isFinite(v)&&v>0))return \'\';\n     const usable=Number.isFinite(ref)&&ref>0&&target>0&&(target-ref)*sign>0;\n     const values=[...past,...next.slice(1),...(usable?[ref,target]:[])],lo=Math.min(...values),hi=Math.max(...values),y=v=>32+120*(hi-v)/(hi-lo||1),dx=300/(values.length-1),x=i=>30+i*dx;\n     const shared=past.length-1,labels=w.pattern===\'ABC correction candidate\'?[\'시작\',\'A\',\'B\',\'C\']:[\'시작\',\'1\',\'2\',\'3\',\'4\',\'5\'];\n     const line=(arr,offset)=>arr.map((v,i)=>x(i+offset)+\',\'+y(v)).join(\' \');\n     const oldColor=w.direction===\'down\'?\'#ef7777\':\'#38c991\',newColor=sign>0?\'#38c991\':\'#ef7777\';\n     const graph=`<svg viewBox="0 0 360 215" width="100%" role="img" aria-label="이전 파동과 새 시작 후보 연결"><polyline points="${line(past,0)}" stroke="${oldColor}" stroke-width="2.5" fill="none"/><polyline points="${line(next,shared)}" stroke="${newColor}" stroke-width="2.5" fill="none"/>${past.map((v,i)=>`<circle cx="${x(i)}" cy="${y(v)}" r="3" fill="${oldColor}"/><text x="${x(i)}" y="${y(v)-9}" fill="currentColor" font-size="10" text-anchor="middle">${labels[i]||\'\'}</text>`).join(\'\')}${next.slice(1).map((v,i)=>`<circle cx="${x(shared+i+1)}" cy="${y(v)}" r="3" fill="${newColor}"/><text x="${x(shared+i+1)}" y="${y(v)-9}" fill="currentColor" font-size="10" text-anchor="middle">${i+1}</text>`).join(\'\')}<circle cx="${x(shared)}" cy="${y(last.price)}" r="6" fill="#f6c47b"/><text x="${x(shared)}" y="${y(last.price)+15}" font-size="10" fill="currentColor" text-anchor="middle">새 시작 후보</text>${usable?`<path d="M${x(values.length-2)} ${y(ref)} L${x(values.length-1)} ${y(target)}" stroke="${newColor}" stroke-width="2" stroke-dasharray="5 4" fill="none"/><text x="330" y="${y(target)-10}" font-size="10" fill="currentColor" text-anchor="end">${match.wave}파 목표 후보</text>`:\'\'}<text x="180" y="200" fill="currentColor" font-size="10" text-anchor="middle">전환점 순서 기준 · 시간 간격 아님</text></svg>`;\n     const zones=(x.reversal_path_514?.paths||[]).find(p=>p.direction===match.direction)?.zones||[];\n     const nearby=zones.filter(z=>Number.isFinite(Number(z.low))&&Number.isFinite(Number(z.high))&&Number(z.low)>0&&Number(z.high)>=Number(z.low)&&(sign>0?Number(z.low)>ref:Number(z.high)<ref)).sort((a,b)=>sign>0?Number(a.low)-Number(b.low):Number(b.high)-Number(a.high)).slice(0,3);\n     const frameTrend=x.timeframe_trends||{};\n     const order=[\'5m\',\'15m\',\'30m\',\'1H\',\'2H\',\'4H\',\'1D\'];\n     const higher=order.slice(order.indexOf(tf)+1).filter(f=>[\'UP\',\'DOWN\'].includes(frameTrend[f]));\n     const trendText=higher.map(f=>e(f)+\' \'+(frameTrend[f]===match.direction?\'방향 일치\':\'방향 충돌\')).join(\' · \')||\'상위 추세 자료 부족\';\n     const retrace=match.wave2_retrace_ratio;\n     const retraceText=Number.isFinite(retrace)?n(retrace*100,1)+\'%\'+(retrace>.85?\' · 깊은 되돌림, 대안 해석 확인\':\'\'):\'미확인\';\n     const rv=x.reversal_path_514||{};\n     const divs=[...(rv.divergences||[]),...(rv.obv_divergence_reference||[])].filter(d=>d.timeframe===tf&&[\'RSI\',\'MACD\',\'OBV\'].includes(d.indicator));\n     const atPivot=(d,i)=>Number(d.price)===Number(next[i])&&ms(d.pivot_time)===ms(match.pivot_times?.[i]);\n     const dir=d=>d.reversal_direction||(d.side===\'DOWN\'?\'UP\':d.side===\'UP\'?\'DOWN\':null);\n     const describe=ds=>ds.length?ds.map(d=>e(d.indicator)+\' \'+(d.type===\'REGULAR\'?\'일반\':d.type===\'HIDDEN\'?\'히든\':\'유형 미확인\')+\' \'+(dir(d)===match.direction?\'방향 일치\':\'방향 충돌\')).join(\' / \'):\'현재 유효한 일치 전환점 근거 없음\';\n     const originDiv=describe(divs.filter(d=>atPivot(d,0)));\n     const pullbackDiv=describe(divs.filter(d=>atPivot(d,next.length-1)));\n     const divergenceText=`<p>시작점 다이버전스: ${originDiv}</p><p>최근 전환점 다이버전스: ${pullbackDiv}</p><small>같은 시간봉·가격·시각의 현재 유효한 근거만 연결합니다. 과거 신호가 없었다는 뜻은 아닙니다.</small>`;\n     const volumeLegs=match.leg_volume_context?.legs||[];\n     const validLeg=(v,i)=>v&&Number.isFinite(v.volume_mean)&&v.volume_mean>=0&&v.bar_count>0&&ms(v.start_open_ms)===ms(match.pivot_times?.[i])&&ms(v.end_open_ms)===ms(match.pivot_times?.[i+1])&&v.bar_count===(ms(v.end_open_ms)-ms(v.start_open_ms))/step;\n     const v1=volumeLegs[0],v2=volumeLegs[1];\n     const ratio=validLeg(v1,0)&&validLeg(v2,1)&&v1.volume_mean>0?v2.volume_mean/v1.volume_mean:null;\n     const volumeText=ratio===null?\'<p>1·2파 평균 거래량: 비교 자료 부족</p>\':`<p>1파 평균 거래량: ${n(v1.volume_mean,2)} (${v1.bar_count}봉) · 2파: ${n(v2.volume_mean,2)} (${v2.bar_count}봉)</p><p>2파 거래량은 1파 대비 ${n(ratio*100,1)}% · ${ratio<.8?\'감소\':ratio>1.2?\'증가\':\'비슷한 수준\'}</p><small>확정봉 평균 거래량 비교이며 순매수·순매도나 반전 확률이 아닙니다.</small>`;\n     const evidenceText=`<p><b>새 파동 보조 근거 (점수 미반영)</b></p><p>2파 되돌림: ${retraceText}</p><p>상위 시간봉: ${trendText}</p>${divergenceText}${volumeText}<small>추세 일치나 되돌림 깊이만으로 반전을 확정하지 않습니다.</small>`;\n     const nearbyText=nearby.length?nearby.map((z,i)=>`<p>${i+1}차 ${sign>0?\'저항\':\'지지\'}: ${n(z.low,6)} ~ ${n(z.high,6)} USDT</p>`).join(\'\'):\'<p>해당 방향의 가까운 대응 구간 미확인</p>\';\n     return `<div class="section"><h3>이전 파동 → 새로운 시작 후보</h3>${graph}<p><b>새 시작 후보: ${n(last.price,6)} USDT</b></p><p>현재 ${sign>0?\'상승\':\'하락\'} ${match.wave}파 진행 후보</p><p><b>가까운 대응 구간 (종합 분석 기준)</b></p>${nearbyText}${evidenceText}<p><b>파동 이론적 목표:</b> ${usable?n(target,6):\'미확인\'}</p><small>대응 구간과 파동 계산 목표는 별개이며 도달 확률이 아닙니다.</small><p>현재 해석 재검토: ${match.invalidation==null?\'미확인\':n(match.invalidation,6)} · 전체 구조 무효화: ${match.structural_invalidation==null?\'미확인\':n(match.structural_invalidation,6)}</p><small>동일 가격·동일 시간봉 전환점 연결. 파동 종료 및 새 추세는 미확정. 점선은 조건부 목표입니다.</small></div>`;\n   }).join(\'\');\n   const activeNote=active.length?`<p><b>현재 진행 후보 (위쪽 분석과 동일):</b> ${active.map(a=>(a.direction===\'UP\'?\'상승\':\'하락\')+\' \'+a.wave+\'파\').join(\' / \')}</p>`:\'<p>현재 진행 파동 번호 미확정</p>\';\n   const headline=chosen.length?chosen.map(w=>`${w.direction===\'down\'?\'하락\':\'상승\'} ${names[w.pattern]||\'후보\'}`).join(\' / \'):\'최근 파동 후보 없음\';\n   return `<div class="section"><p><b>${e(tf)} ${i===0?\'· 상위 기준봉\':\'\'}</b> — 이전 전환점 기준: ${e(headline)} ${chosen.length?\'(\'+label+\')\':\'\'}</p>${activeNote}${linkNote}${chosen.length?chosen.map((w,j)=>(j?\'<p><b>대안 파동 해석 · 다른 전환점 기준</b></p>\':\'<p><b>기본 파동 해석</b></p>\')+renderCandidate(w,tf)).join(\'\'):\'<p class="muted">현재 자동 규칙으로는 파동을 특정하지 않습니다. 실제 파동이 없다는 뜻은 아닙니다.</p>\'}${!broad.length&&narrow.length?\'<p class="warning">⚠ 넓은 전환점 기준에서는 후보가 확인되지 않았습니다. 짧은 파동을 전체 5파로 단정하면 안 됩니다.</p>\':\'\'}</div>`;\n }).join(\'\');\n return `<p><b>과거 엘리엇 파동 후보 · 참고</b></p><p class="muted">이 그래프는 과거 전환점만 연결해요. 최신 종가·진행 중인 파동은 위의 최신 확정봉 기준 그래프에서 확인하세요. 과거 후보의 실제 전환점 시각으로 선후관계와 시간 겹침을 비교합니다. 시각 관계만으로 파동 포함관계나 반전을 확정하지 않습니다. 5파 후보는 기본 추진파 규칙을 다시 확인하지만 파동 시작점·상하위 포함 관계·5파 완료·ABC·WXY는 확정하지 않습니다.</p>${nowContext?`<p><b>현재 확정봉 구조 (과거 파동과 별개)</b></p><p>${nowContext}</p>`:\'\'}${sections}`;\n}\nfunction fib(x){const f=x.fibonacci||{};const labels=[[\'retracement_382\',\'38.2% 되돌림\'],[\'retracement_500\',\'50% 되돌림\'],[\'retracement_618\',\'61.8% 되돌림\'],[\'extension_1272_up\',\'상승 확장 참고가\'],[\'extension_1272_down\',\'하락 확장 참고가\']];const rows=labels.filter(([k])=>Number.isFinite(Number(f[k]))&&f[k]!=null).map(([k,l])=>`<tr><td>${l}</td><td>${n(f[k],8)} USDT</td></tr>`).join(\'\');return rows?`<p>이 가격들은 과거 변동폭으로 계산한 <b>잠재적 지지·저항 참고 구간</b>입니다. 가격이 반드시 여기에서 반등하거나 멈추는 것은 아닙니다.</p><table class="prices">${rows}</table>`:\'<p>계산 가능한 피보나치 구간이 없습니다.</p>\'}\nfunction interpretation(x){const t=Object.entries(x.timeframe_trends||{});const ups=t.filter(([,v])=>v===\'UP\').length,downs=t.filter(([,v])=>v===\'DOWN\').length;const direction=ups===t.length&&t.length?\'모든 분석 시간봉이 상승 방향입니다.\':downs===t.length&&t.length?\'모든 분석 시간봉이 하락 방향입니다.\':\'시간봉별 방향이 서로 다릅니다. 짧은 반등과 큰 추세가 충돌할 수 있습니다.\';const lean=side(x),trendOpposes=(lean===\'LONG\'&&downs===t.length&&t.length)||(lean===\'SHORT\'&&ups===t.length&&t.length);const conflict=trendOpposes?\'현재 시간봉의 공통 추세와 기술적 우세 방향이 반대입니다. 이는 추세 전환이 확정됐다는 뜻이 아니라 반등·되돌림 가능성을 나타내는 지표가 일부 우세하다는 의미입니다. 추세 전환 확인 전에는 역추세 진입에 특히 주의해야 합니다. \':\'\';const score=Math.max(x.long_score||0,x.short_score||0);const r=x.rsi;const rsi=r==null?\'RSI 자료가 없습니다.\':r>=70?\'RSI \'+n(r,2)+\'로 매수세가 과열됐을 가능성을 살펴봐야 합니다.\':r<=30?\'RSI \'+n(r,2)+\'로 매도세가 과도했을 가능성을 살펴봐야 합니다.\':\'RSI \'+n(r,2)+\'로 극단적 과매수·과매도 구간은 아닙니다.\';return `${direction} ${conflict}${rsi} 기술적 평가에서는 ${sideKo(side(x))} 방향이 상대적으로 우세하며 점수는 ${n(score,0)}점입니다. 점수는 성공 확률이 아닙니다.`}\nfunction entryChecklist(x){const t=Object.entries(x.timeframe_trends||{}),s=side(x),desired=s===\'LONG\'?\'UP\':\'DOWN\',missing=t.filter(([,v])=>v!==desired).map(([k])=>k);const score=x.technical_score??Math.max(x.long_score||0,x.short_score||0);const parts=[];if(missing.length)parts.push(missing.map(e).join(\'·\')+\' 시간봉에서 \'+(s===\'LONG\'?\'상승\':\'하락\')+\' 추세 확인 필요\');if(score<80)parts.push(\'기술적 평가가 80점 이상으로 개선되는지 확인\');if((x.entry_blockers||[]).includes(\'INVALID_PLAN_OR_RISK_REWARD_BELOW_1_5\'))parts.push(\'손절·목표가 및 손익비 시나리오 재검증\');parts.push(\'실제 거래소 호가·유동성·가격 최신성 확인\');return \'<p>\'+parts.map(e).join(\' · \')+\'</p><p class="muted">이 항목들은 재검토 조건이며 충족되더라도 자동 진입 허가가 아닙니다.</p>\'} \n\nfunction candleTime(value){\n const v=Number(value);\n if(!Number.isFinite(v)||v<=0)return \'시각 자료 없음\';\n const ms=v>1e12?v:v>1e9?v*1000:NaN;\n if(!Number.isFinite(ms))return \'시각 형식 확인 필요\';\n return new Date(ms).toLocaleString(\'ko-KR\',{timeZone:\'Asia/Seoul\',month:\'numeric\',day:\'numeric\',hour:\'2-digit\',minute:\'2-digit\'});\n}\nfunction breakoutReview(x){\n const v=x.breakout_retest_27||{};\n if(v.status!==\'AVAILABLE\')return `<p class="warning">분석 불가: ${e(v.reason||\'자료 부족\')}</p>`;\n if(v.stage===\'NO_BREAKOUT\')return \'<p>최근 완료된 캔들 6개에서 신규 종가 돌파가 관찰되지 않았습니다.</p>\';\n const labels={BREAKOUT_OBSERVED:\'① 돌파 관찰\',AWAIT_RETEST:\'② 재시험 대기\',RETEST_CANDIDATE:\'③ 재시험 반응 후보\',INVALIDATED:\'돌파 무효화 가능성\'};\n const idx=v.stage===\'RETEST_CANDIDATE\'?2:v.stage===\'AWAIT_RETEST\'?1:0;\n const steps=[\'① 돌파 관찰\',\'② 재시험 대기\',\'③ 재시험 반응 후보\'];\n const timeline=`<div style="display:flex;gap:6px;flex-wrap:wrap;margin:10px 0">${steps.map((t,i)=>`<span style="border-radius:7px;padding:6px 9px;background:${i<=idx?\'#28516b\':\'#29384b\'};color:${i<=idx?\'#e3f7ff\':\'#9aadc1\'};font-size:12px">${t}</span>`).join(\'\')}</div>`;\n const hold=v.currently_beyond_level===true?\'기준선 바깥 유지\':v.currently_beyond_level===false?\'기준선 안쪽 복귀\':\'확인 불가\';\n const age=v.bars_since_retest;\n const ageWarning=age!=null&&age>=3?\'⚠ 재시험 이후 완료된 캔들이 3개 이상 경과했습니다. 오래된 신호일 수 있습니다.\':\'\';\n const ratio=v.breakout_volume_ratio==null?\'비교 불가\':n(v.breakout_volume_ratio,2)+\'배\';\n return `<p><b>현재 관찰 단계:</b> ${e(labels[v.stage]||\'확인 불가\')}</p>${timeline}<p><b>돌파 방향:</b> ${v.direction===\'UP\'?\'상단 돌파\':\'하단 이탈\'} · <b>기준선:</b> ${n(v.level,8)} USDT (이전 ${n(v.reference_lookback||20,0)}개 캔들)</p><p><b>돌파 관찰 시각:</b> ${e(candleTime(v.breakout_time))} · <b>돌파 후:</b> ${n(v.bars_since_breakout||0,0)}개 완료 캔들</p><p><b>재시험 후보:</b> ${v.retest_price==null?\'아직 관찰되지 않음\':`${n(v.retest_price,8)} USDT · ${e(candleTime(v.retest_time))} · 이후 ${n(age,0)}개 완료 캔들 경과`}</p><p><b>최신 완료 캔들:</b> ${v.latest_closed_price==null?\'자료 없음\':n(v.latest_closed_price,8)+\' USDT\'} · ${e(hold)}</p><p><b>돌파 거래량:</b> 이전 20개 평균의 ${ratio}</p>${ageWarning?`<p class="warning">${ageWarning}</p>`:\'\'}${v.stage===\'INVALIDATED\'?\'<p class="warning">돌파 후 반대 방향 종가가 관찰되어 과거 재시험 후보를 현재 유효한 신호로 해석하면 안 됩니다.</p>\':\'\'}<p class="muted">재시험 허용 폭 0.25%는 설명용 기준입니다. 완료된 캔들만 사용하며 40개 캔들 가격 위치 분석과 기준선이 다를 수 있습니다. 이 분석은 주문 신호가 아닙니다.</p>`;\n}\nfunction structureReview(x){\n const v=x.structure_levels||{};\n if(v.status!==\'AVAILABLE\')return `<p class="warning">가격 구조 분석 자료 부족: ${e(v.reason||\'이전 캔들 확인 불가\')}</p>`;\n const lo=Number(v.support_reference),hi=Number(v.resistance_reference),price=Number(x.entry_reference);\n if(!Number.isFinite(lo)||!Number.isFinite(hi)||!Number.isFinite(price)||hi<=lo)return \'<p class="warning">가격 구조 계산에 필요한 값이 올바르지 않습니다.</p>\';\n const pct=(price-lo)/(hi-lo)*100;\n const loc=pct<0?\'범위 하단 아래\':pct>100?\'범위 상단 위\':pct<=20?\'하단 근접\':pct>=80?\'상단 근접\':\'범위 중간\';\n const s=side(x),caution=[];\n if(s===\'SHORT\'&&pct<=20&&pct>=0)caution.push(\'숏 후보이지만 이전 범위 하단에 가까워 추격 숏과 단기 반등에 주의\');\n if(s===\'LONG\'&&pct>=80&&pct<=100)caution.push(\'롱 후보이지만 이전 범위 상단에 가까워 추격 롱과 되돌림에 주의\');\n if(pct<0)caution.push(\'이전 하단 아래: 이탈이 관찰되지만 종가 확정·재시험은 검증되지 않음\');\n if(pct>100)caution.push(\'이전 상단 위: 돌파가 관찰되지만 종가 확정·재시험은 검증되지 않음\');\n const stop=Number(x.stop_loss),tp1=Number(x.take_profit_1);\n if(Number.isFinite(stop)&&Number.isFinite(tp1)){\n  if(s===\'SHORT\'&&tp1<lo)caution.push(\'1차 목표가가 이전 범위 하단 아래: 하단 이탈 후 추가 하락이 필요할 수 있음\');\n  if(s===\'LONG\'&&tp1>hi)caution.push(\'1차 목표가가 이전 범위 상단 위: 상단 돌파 후 추가 상승이 필요할 수 있음\');\n }\n const position=Math.max(0,Math.min(100,pct));\n return `<p><b>현재 위치:</b> ${e(loc)} · 범위 내 상대 위치 ${n(pct,1)}% (하단 0%, 상단 100%)</p><div style="height:10px;background:#30435a;border-radius:8px;position:relative;margin:16px 3px 10px"><div style="position:absolute;left:${position}%;top:-4px;width:8px;height:18px;background:#6ce3c6;border-radius:4px;transform:translateX(-50%)"></div></div><table class="prices"><tr><td>이전 캔들 최저가 (하단 참고)</td><td>${n(lo,8)} USDT</td></tr><tr><td>이전 캔들 최고가 (상단 참고)</td><td>${n(hi,8)} USDT</td></tr><tr><td>관찰 범위 폭 / 기준가</td><td>${n(v.range_width_pct,2)}%</td></tr><tr><td>분석에 사용한 이전 캔들</td><td>${n(v.lookback_used,0)}개</td></tr></table>${caution.length?`<p class="warning"><b>진입 위치 점검:</b> ${caution.map(e).join(\' · \')}</p>`:\'<p>관찰 범위 기준으로 특별한 추격 경고는 없지만 진입을 승인하는 의미는 아닙니다.</p>\'}<p class="muted">상대 위치 20%·80%는 설명용 경계이며 검증된 지지·저항이나 매매 신호가 아닙니다. 범위 밖의 위치는 0% 미만 또는 100% 초과로 표시됩니다. 종가 돌파·재시험 성공은 별도 검증되지 않았습니다. 기존 점수·진입가·손절가·목표가는 변경하지 않았습니다.</p>`;\n}\nfunction entryRiskReview(x){\n const sideName=side(x), entry=Number(x.entry_reference), stop=Number(x.stop_loss), tp1=Number(x.take_profit_1), tp2=Number(x.take_profit_2);\n const valid=[entry,stop,tp1,tp2].every(v=>Number.isFinite(v)&&v>0) && (sideName===\'LONG\'?stop<entry&&entry<tp1&&tp1<tp2:tp2<tp1&&tp1<entry&&entry<stop);\n if(!valid)return \'<p class="warning">진입·손절·목표가 순서가 유효하지 않아 위험을 계산할 수 없습니다. 가격을 임의로 추정하지 않습니다.</p>\';\n const risk=Math.abs(entry-stop), riskPct=100*risk/entry, reward1=Math.abs(tp1-entry), reward2=Math.abs(tp2-entry), rr1=reward1/risk, rr2=reward2/risk;\n const t=Object.values(x.timeframe_trends||{}), expected=sideName===\'LONG\'?\'UP\':\'DOWN\', aligned=t.length>0&&t.every(v=>v===expected);\n const score=Number(x.technical_score??Math.max(x.long_score||0,x.short_score||0));\n const quality=x.data_quality||{}, caveats=x.data_caveats||[];\n const flags=[];\n if(!aligned)flags.push(\'분석 시간봉이 기술적 우세 방향과 모두 일치하지 않음\');\n if(!Number.isFinite(score)||score<80)flags.push(\'기술적 점수가 후보 기준 80점 미만\');\n if(rr1<1.5)flags.push(\'1차 목표 손익비가 1.5:1 미만\');\n if(riskPct>=5)flags.push(\'손절까지의 기준가 대비 거리가 5% 이상 — 포지션 크기와 레버리지 점검\');\n if(quality.cross_exchange)flags.push(\'캔들과 파생상품 데이터의 거래소가 다름\');\n if(quality.trade_coverage!==\'CONFIRMED\')flags.push(\'체결 데이터 전체 수집이 확인되지 않음\');\n if(caveats.length)flags.push(...caveats.filter(v=>!flags.some(f=>f.includes(v))));\n const status=flags.length?\'추가 검증 필요\':\'기본 기술 조건 충족 — 실행 판단은 별도\';\n return `<p><b>진입 검토:</b> ${e(status)}</p><table class="prices"><tr><td>진입 기준가 (실시간 호가 아님)</td><td>${n(entry,8)} USDT</td></tr><tr><td>손절 기준가</td><td>${n(stop,8)} USDT</td></tr><tr><td>손절 거리 (기준가 대비)</td><td>${n(riskPct,2)}%</td></tr><tr><td>1차 목표 / 예상 손익비</td><td>${n(tp1,8)} / ${n(rr1,2)}:1</td></tr><tr><td>2차 목표 / 예상 손익비</td><td>${n(tp2,8)} / ${n(rr2,2)}:1</td></tr></table>${flags.length?`<p class="warning"><b>확인할 위험:</b> ${flags.map(e).join(\' · \')}</p>`:\'<p class="good">표시된 기술 조건에 큰 충돌은 없지만, 체결 가능성과 시장 상황은 별도로 확인해야 합니다.</p>\'}<p class="muted">손익비는 가격 차이만 계산한 값입니다. 수수료·펀딩비·슬리피지·레버리지·포지션 규모는 반영하지 않습니다. 지지·저항 돌파나 재시험이 확인됐다는 뜻도 아닙니다.</p>`;\n}\nfunction dateKo(x){if(!x.analysis_timestamp_utc)return \'분석 시각 자료 없음\';const d=new Date(x.analysis_timestamp_utc);return Number.isNaN(d.getTime())?\'분석 시각 자료 없음\':d.toLocaleString(\'ko-KR\',{timeZone:\'Asia/Seoul\',hour12:false})+\' (한국시간 · 서버 분석 시각)\'}\nfunction marketFlowText517(c){\n const pct=v=>Number.isFinite(v)?(v>0?\'+\':\'\')+n(v,3)+\'%\':\'미확인\';\n const dir=v=>Number.isFinite(v)?(v>0?\'상승 \':v<0?\'하락 \':\'보합 \'):\'\';\n const oiDir=v=>Number.isFinite(v)?(v>0?\'증가 \':v<0?\'감소 \':\'변화 없음 \'):\'\';\n const result=\'종가 \'+dir(c?.price_change_pct)+pct(c?.price_change_pct)+\' · OI \'+oiDir(c?.oi_change_pct)+pct(c?.oi_change_pct)+\' · 봉당 거래량 \'+(Number.isFinite(c?.volume_ratio)?n(c.volume_ratio,3)+\'배\':\'비교 불가\');\n const source=c?.price_frame?\' (\'+c.price_frame+\'봉, 구간 전 20봉 평균 대비)\':\'\';\n return result+source;\n}\nfunction flowMissing517(reason){\n return ({NO_VERIFIED_SERIES:\'검증된 OI 이력 없음\',EXACT_BOUNDARY_OR_OBSERVATION_MISSING:\'양 끝 관측 시각 불일치 또는 누락\',OUTSIDE_SINGLE_SERIES_RANGE:\'Bitget 제공 이력 범위 밖\',INVALID_OR_FUTURE_INTERVAL:\'확정 구간 아님\'})[reason]||\'OI 비교 자료 부족\';\n}\nfunction rollingPanel518(x){\n const r=x.market_rolling_518||{}, c=r.windows||{};\n const date=ms=>Number.isFinite(ms)?new Date(ms).toLocaleString(\'ko-KR\',{timeZone:\'Asia/Seoul\',hour12:false}):\'미확인\';\n if(!Number.isFinite(r.anchor_ms)){\n   const reasons={COMMON_ENDPOINT_STALE:\'공통 종료 시각이 오래됐습니다.\',OI_OR_CONFIRMED_CANDLE_SERIES_MISSING:\'검증된 OI 또는 확정봉 자료가 부족합니다.\',NO_COMMON_VERIFIED_ENDPOINT:\'동일한 종료 시각을 찾지 못했습니다.\'};\n   return \'<p class="muted">최근 공통 구간 비교 보류 · \'+e(reasons[r.reason]||\'확정 자료 부족\')+\'</p>\';\n }\n const labels=x.mode===\'swing\'?[\'1h\',\'4h\',\'24h\']:[\'15m\',\'1h\',\'4h\'];\n const names={\'15m\':\'최근 15분\',\'1h\':\'최근 1시간\',\'4h\':\'최근 4시간\',\'24h\':\'최근 24시간\'};\n const rows=labels.map(k=>{\n   const v=c[k]||{}, status={ROLLING_OI_ENDPOINT_MISSING:\'시작·종료 OI 관측값 부족\',ROLLING_PRICE_INTERVAL_MISSING:\'동일 구간 확정봉 부족\',VOLUME_BASELINE_UNAVAILABLE:\'직전 20봉 거래량 기준값 부족\'};\n   return \'<div class="section"><b>\'+names[k]+\'</b><p>\'+e(marketFlowText517(v))+\'</p><p>\'+e(v.description_ko||\'동일 구간 자료 부족\')+\'</p>\'+(v.reason?\'<small>\'+e(status[v.reason]||\'비교 보류\')+\'</small>\':\'\')+\'</div>\';\n }).join(\'\');\n return \'<p><b>공통 종료 시각: \'+e(date(r.anchor_ms))+\'</b> · \'+e(r.price_frame||\'\')+\'봉 기준 · 분석 시점 \'+n(r.anchor_age_minutes,1)+\'분 전</p>\'+rows+\'<p class="muted">모든 구간의 종료 시각이 같습니다. OI는 완료 구간 내 마지막 관측값이며 롱·숏 신규 진입이나 청산 방향을 구분할 수 없습니다. 점수 미반영.</p>\';\n}\nfunction breakoutHorizons520(ev){\n const r=ev?.breakout_horizons_520;\n if(!r||r.status===\'NOT_BREAKOUT\')return \'\';\n if(r.status!==\'OBSERVED_BREAKOUT_CLOSE\')return \'<p class="muted">돌파 추적 보류 · 한 봉 양쪽 접촉 또는 기준 불일치</p>\';\n const pos={BEYOND_BREAKOUT_BOUNDARY:\'돌파 방향 바깥\',INSIDE:\'가격대 내부\',OPPOSITE_SIDE:\'반대편 이탈\'};\n const pct=v=>Number.isFinite(v)?(v>0?\'+\':\'\')+v.toFixed(3)+\'%\':\'미확인\';\n const rows=[1,3,6].map(k=>{\n   const v=r.horizons?.[String(k)];\n   if(!v||v.status!==\'AVAILABLE\')return \'<p><b>+\'+k+\'봉:</b> 확정 대기 (\'+Number(v?.available_bars||0)+\'/\'+k+\'봉)</p>\';\n   const track=v.first_opposite_close_bar!=null?\' · \'+Number(v.first_opposite_close_bar)+\'번째 봉에서 반대편 마감 관측\':v.all_closes_beyond_breakout?\' · 모든 후속 종가 유지\':\' · 중간에 가격대 내부 마감 포함\';\n   return \'<p><b>+\'+k+\'봉:</b> \'+e(pos[v.close_position]||\'미확인\')+e(track)+\' · 방향 기준 종가 변화 \'+e(pct(v.directional_close_pct))+\'</p>\'\n    +\'<small>최대 유리 \'+e(pct(v.max_favorable_pct))+\' / 최대 불리 \'+e(pct(-v.max_adverse_pct))+\'</small>\';\n }).join(\'\');\n return \'<div class="section"><b>돌파 이후 1·3·6 확정봉 추적</b>\'+rows+\'<p class="muted">당시 고정 가격대 기준. 최대 유리·불리 움직임은 고저 범위 관측이며 체결·수익률 또는 발생 순서가 아닙니다.</p></div>\';\n}\nfunction reactionPanel519(x){\n const r=x.level_reaction_519||{}, labels={SUPPORT:\'지지\',RESISTANCE:\'저항\'};\n const dt=ms=>Number.isFinite(ms)?new Date(ms).toLocaleString(\'ko-KR\',{timeZone:\'Asia/Seoul\',hour12:false}):\'미확인\';\n const price=v=>Number.isFinite(v)?v.toLocaleString(\'en-US\',{maximumSignificantDigits:9}):\'미확인\';\n const pos={ABOVE:\'상단 위\',BELOW:\'하단 아래\',INSIDE:\'가격대 내부\'};\n const states={NO_CONTACT:\'접촉 없음\',INSIDE_CLOSE:\'가격대 내부 마감\',SUPPORT_REACTION_CLOSE:\'상단 위 마감\',SUPPORT_BREAK_CLOSE:\'하단 이탈 마감\',RESISTANCE_REACTION_CLOSE:\'하단 아래 마감\',RESISTANCE_BREAK_CLOSE:\'상단 돌파 마감\',GAP_ACROSS_WITHOUT_TOUCH:\'접촉 없는 가격 건너뜀\'};\n if(r.status!==\'AVAILABLE\'&&r.status!==\'PARTIAL\')return \'<div class="section"><h3>확정봉 지지·저항 반응</h3><p>검증된 Bitget 확정봉 부족으로 관측 보류</p></div>\';\n const band=l=>price(l.lower)+\' ~ \'+price(l.upper);\n const rows=[\'SUPPORT\',\'RESISTANCE\'].map(side=>{\n   const ev=r.latest_events?.[side], l=r.latest_levels?.[side], f=ev?.follow_up, earlier=r.latest_breakouts?.[side];\n   const previousBreak=earlier&&earlier.close_ms!==ev?.close_ms?\'<div class="section"><b>별도 최근 \'+labels[side]+\' 돌파 · \'+e(dt(earlier.close_ms))+\'</b><p>당시 가격대 \'+e(band(earlier.level))+\' · 종가 \'+e(price(earlier.ohlcv?.close))+\'</p><p>\'+e(marketFlowText517(earlier.market_context||{}))+\'</p>\'+breakoutHorizons520(earlier)+\'</div>\':\'\';\n   const latest=l?\'<p>마지막 \'+labels[side]+\' 관측대 \'+e(band(l))+\' · \'+e(states[r.latest_states?.[side]]||\'판단 보류\')+\'</p>\':\'<p>마지막 봉 기준 \'+labels[side]+\' 관측대 없음</p>\';\n   if(!ev)return latest+\'<p>최근 \'+Number(r.evaluated_bars||0)+\'봉 중 관측대 산출 \'+Number(r.eligible_bars_by_side?.[side]||0)+\'봉 · \'+(r.eligible_bars_by_side?.[side]?\'접촉·이탈 관측 없음\':\'판정 가능한 피벗 부족\')+\'</p>\';\n   let later=\'이후 별도 확정봉 없음\';\n   if(f?.status===\'LATER_CLOSED_BARS_AVAILABLE\'){\n     later=\'이후 \'+Number(f.closed_bars)+\'봉 · 최근 종가 \'+price(f.latest_close)+\' (\'+(pos[f.latest_close_position]||\'미확인\')+\')\';\n     if(f.first_later_touch)later+=\' · 첫 후속 접촉 \'+dt(f.first_later_touch.close_ms)+\' (\'+(pos[f.first_later_touch.close_position]||\'미확인\')+\' 마감)\';\n     else later+=\' · 별도 접촉 없음\';\n   }\n   return latest+\'<div class="section"><b>최근 \'+labels[side]+\' 사건 · \'+e(dt(ev.close_ms))+\'</b><p>\'+e(ev.label_ko||\'판단 보류\')+\' · 당시 관측대 \'+e(band(ev.level))+\' · 종가 \'+e(price(ev.ohlcv?.close))+\'</p>\'\n      +(ev.both_zones_touched?\'<p>한 봉에서 양쪽 접촉 · 선후 순서 판별 불가</p>\':\'\')\n      +\'<p>\'+e(marketFlowText517(ev.market_context||{}))+\'</p><p>\'+e(ev.market_context?.description_ko||\'동일 구간 자료 부족\')+\'</p><p>\'+e(later)+\'</p>\'+breakoutHorizons520(ev)+\'</div>\'+previousBreak;\n }).join(\'\');\n return \'<div class="section"><h3>확정봉 지지·저항 반응</h3><p>\'+e(r.timeframe||\'\')+\'봉 · 마지막 마감 \'+e(dt(r.last_closed_ms))+\'</p>\'+rows+\'<p class="muted">사건 전 64봉의 확인된 피벗과 14봉 평균 실제 변동폭(TR) ±15% 관측대. 현재 전략의 지지·저항과 별도이며 단일 봉의 움직임 순서, 미래 반등/돌파 지속 여부를 보장하지 않습니다. 점수 미반영.</p></div>\';\n}\nfunction marketContextPanel517(x){\n const c=x.market_context_517||{}, labels=x.mode===\'swing\'?[\'1h\',\'4h\',\'24h\']:[\'15m\',\'1h\',\'4h\'];\n const date=ms=>Number.isFinite(ms)?new Date(ms).toLocaleString(\'ko-KR\',{timeZone:\'Asia/Seoul\',hour12:false}):\'\';\n const lines=labels.map(k=>{\n   const v=c[k]; if(!v||v.status===\'OI_INTERVAL_UNAVAILABLE\')return \'<p><b>\'+k+\'</b> · 검증된 OI 구간 자료 부족</p>\';\n   return \'<p><b>\'+k+\'</b> · \'+e(marketFlowText517(v))+\'</p><small>\'+e(date(v.start_ms))+\' → \'+e(date(v.end_ms))+\'</small>\';\n }).join(\'\');\n return \'<section class="section"><h3>가격·거래량·미결제약정</h3>\'+rollingPanel518(x)+\'<details><summary>거래소 고정 완료 구간 비교</summary>\'+lines+\'</details></section>\';\n}\nfunction derivative(x){\n const v=x.derivatives_same_exchange&&x.bitget_derivatives_snapshot?.source_exchange===\'bitget\'?x.bitget_derivatives_snapshot:{};\n const t=ms=>Number.isFinite(ms)?new Date(ms).toLocaleString(\'ko-KR\',{timeZone:\'Asia/Seoul\',hour12:false}):\'시각 미확인\';\n const qty=Number.isFinite(v.oi_quantity_base)?n(v.oi_quantity_base,3)+\' \'+e(String(x.symbol||\'\').replace(/USDT$/,\'\'))+\' (현재 수량 · \'+t(v.oi_observed_at_ms)+\' 조회)\':\'현재 OI 조회 실패\';\n const details=(x.mode===\'scalp\'?[\'5m\',\'15m\',\'1h\',\'4h\',\'24h\']:[\'15m\',\'1h\',\'4h\',\'24h\']).map(k=>{const h=v.oi_history?.[k];return \'<li>\'+k+\' · \'+(Number.isFinite(h?.oi_change_pct)?(h.oi_change_pct>0?\'+\':\'\')+n(h.oi_change_pct,3)+\'% · \'+t(h.end_ms)+\' 종료\':\'자료 부족 또는 조회 실패\')+\'</li>\'}).join(\'\');\n const funding=Number.isFinite(v.funding_rate)?n(v.funding_rate*100,4)+\'%\':\'자료 없음\';\n return \'<p><b>미결제약정(OI) · Bitget 직접 조회:</b> \'+qty+\'</p><ul>\'+details+\'</ul><p class="muted">완료 구간의 마지막 OI 관측값 비교입니다. 롱·숏 방향을 단독으로 판단할 수 없으며 점수에는 미반영.</p><p><b>펀딩비:</b> \'+funding+\'</p><p><b>체결 흐름(CVD):</b> 연속 체결 검증 전까지 미표시</p><p><b>봉 기반 VWAP 근사:</b> \'+(Number.isFinite(x.vwap)?n(x.vwap,8)+\' USDT\':\'자료 없음\')+\'</p>\';\n}\nfunction reboundReview(x){\n const price=Number(x.entry_reference), data=x.wave_by_timeframe_32||{};\n const order=x.mode===\'swing\'?[\'4H\',\'1H\']:[\'30m\',\'15m\'];\n let low=null, first=null, second=null, tf=\'\', source=\'\';\n for(const k of order){\n  const w=data[k];\n  if(!w||w.pattern!==\'5-wave impulse candidate\'||!Array.isArray(w.pivot_points)||w.pivot_points.length<6)continue;\n  const p=w.pivot_points.map(z=>Number(z.price));\n  if(!p.every(z=>Number.isFinite(z)&&z>0))continue;\n  if(!(p[0]>p[1]&&p[2]>p[1]&&p[3]<p[2]&&p[4]>p[3]&&p[5]<p[4]))continue;\n  low=p[5];first=p[4];second=p[2];tf=k;source=\'최근 하락 파동 후보\';break;\n }\n if(low===null){\n  const st=x.structure_levels||{};\n  const s=Number(st.support_reference),r=Number(st.resistance_reference);\n  if(st.status===\'AVAILABLE\'&&Number.isFinite(s)&&Number.isFinite(r)&&s>0&&r>s){low=s;source=\'이전 캔들 가격 범위\';}\n }\n if(!Number.isFinite(price)||price<=0)return \'<p>현재 분석 가격을 확인할 수 없어 반등 지점을 표시하지 않습니다.</p>\';\n if(low===null)return \'<p><b>반등 가격 산정 보류</b></p><p>최근 하락 파동과 이전 캔들에서 신뢰할 만한 참고 저점을 찾지 못했습니다. 가격을 임의로 만들지 않습니다.</p>\';\n const broken=price<low;\n const recovered=first!==null&&price>first;\n const levelLabel=source===\'최근 하락 파동 후보\'?\'직전 하락 저점\':\'최근 관찰 범위의 최저가\';\n const step=first!==null?`<tr><td>② 첫 반등 확인 참고가</td><td><b>${n(first,5)} USDT</b></td></tr>`:\'\';\n const stronger=second!==null?`<tr><td>③ 추가 회복 참고가</td><td>${n(second,5)} USDT</td></tr>`:\'\';\n const state=broken?\'현재 가격이 저점 아래입니다. 이전 저점을 지지선으로 가정해 추매하면 위험합니다.\':recovered?\'첫 반등 참고 고점 위에 있지만 상승 추세가 확정된 것은 아닙니다.\':\'저점 부근에서 반등할 수 있는지 관찰하는 단계입니다. 아직 반등이 확인된 것은 아닙니다.\';\n const how=first!==null?`가격이 ${n(low,5)} 부근에서 더 내려가지 않고, 완료된 캔들에서 반등을 보인 뒤 ${n(first,5)} 위로 회복하는지 살펴보세요.`:`${n(low,5)} 부근에서 하락이 멈추는지 확인하세요. 첫 반등 확인 고점은 아직 계산할 근거가 부족합니다.`;\n return `<p><b>한눈에 보는 반등 가격</b></p><table class="prices"><tr><td>① 우선 살펴볼 가격 (${e(levelLabel)})</td><td><b>${n(low,5)} USDT</b></td></tr>${step}${stronger}<tr><td>분석 당시 가격</td><td>${n(price,5)} USDT</td></tr></table><p class="${broken?\'bad\':\'warning\'}"><b>현재 판단:</b> ${e(state)}</p><p><b>쉽게 설명하면:</b> ${e(how)}</p><p><b>추매할 때 주의할 점:</b> ${n(low,5)} 아래로 내려가면 추가 하락을 경계해야 합니다. 이 가격 자체가 매수 신호는 아닙니다. 추매하면 보유 수량과 손실 위험이 함께 커지므로 청산가와 증거금을 먼저 확인하세요.</p><p class="muted">계산 근거: ${e(source)}${tf?\' · \'+e(tf)+\'봉\':\'\'}. 모두 과거 캔들에 기반한 참고 가격이며 실시간 주문가·확정 지지선이 아닙니다. ${first===null?\'파동 고점 확인 자료가 없어 반등 확인 가격을 표시하지 않았습니다.\':\'\'}</p>`;\n}\n\n\n\n\nfunction decisionPanel425(x){\n const p=x.decision_plan_425||{}; if(!p.state)return \'\';\n const finalReady=ready524(x);\n const displayLabel=finalReady?p.label:\'최종 보류 · 진입 검토 불가\';\n const fmt=v=>v===null||v===undefined?\'미제공\':n(v,5);\n const details=p.entry!==null?`<p>진입 참고 ${fmt(p.entry)} · 손절 ${fmt(p.stop)} · 목표1 ${fmt(p.tp1)} · 목표2 ${fmt(p.tp2)} USDT</p><p>손익비 ${fmt(p.rr1_gross)}R / ${fmt(p.rr2_gross)}R · 수수료·슬리피지 가정 반영 ${fmt(p.rr1_net_estimate)}R / ${fmt(p.rr2_net_estimate)}R</p>`:\'<p>검증된 가격 계획 없음</p>\';\n return `<div class="section"><h3>매매 판단: ${e(displayLabel)}</h3><p>${e(sideKo(p.side))} · ${fmt(p.score)}점 (승률 아님)</p>${details}<p>계좌 위험 예시 상한 ${fmt(p.max_account_risk_pct)}% · 왕복 수수료 가정 ${fmt(p.fee_assumption_roundtrip_pct)}% · 왕복 슬리피지 가정 ${fmt(p.slippage_assumption_roundtrip_pct)}%</p>${p.reasons?.length?`<p class="warning">대기 이유: ${p.reasons.map(e).join(\' · \')}</p>`:\'\'}<small>현재가 아닌 확정봉 기준 시나리오. 주문 전 실시간 호가·손실 한도 확인.</small></div>`;\n}\nfunction unifiedPanel427(x){\n const d=x.decision_427||{},st=x.structure_427||{};\n const ready=ready524(x);\n const fmt=v=>v!==null&&v!==undefined&&Number.isFinite(Number(v))&&Number(v)>0?n(v,6)+\' USDT\':\'검증 불가\';\n const blocks=(d.reasons||[]).map(z=>`<li>${e(z)}</li>`).join(\'\');\n const planNote=ready?\'위 가격은 순손익비 조건까지 통과했습니다.\':\'위 가격은 기술적 참고 값입니다. 진입 조건은 아래 보류 사유에서 확인하세요.\';\n const rawReasons=Array.isArray(d.reasons)?d.reasons:[];\n const groupedReasons=[];\n const hasTriggerProblem=rawReasons.some(z=>/트리거|진입 방향 미확정|추천 방향 불일치|기존 진입 검증 미충족/.test(z));\n const hasPlanProblem=rawReasons.some(z=>/손익비|진입·손절|목표 가격|비용 반영/.test(z));\n const hasOtherProblem=rawReasons.some(z=>/차단 사유|확정봉·구조 검증 불가|80점/.test(z));\n if(hasTriggerProblem)groupedReasons.push(\'진입 신호 또는 방향이 아직 확인되지 않았어요.\');\n if(hasPlanProblem)groupedReasons.push(\'최종 진입·손절·목표 가격과 비용 반영 손익비가 검증되지 않았어요.\');\n if(hasOtherProblem)groupedReasons.push(\'기존 스캔 조건이나 데이터 품질 확인이 더 필요해요.\');\n if(!groupedReasons.length&&rawReasons.length)groupedReasons.push(\'추가 조건을 확인해야 해요.\');\n const reasonPreview=groupedReasons.slice(0,3).map(z=>e(z)).join(\' / \');\n const scenarios=(Array.isArray(d.wave_scenarios)?d.wave_scenarios:[]).filter(a=>a&&[3,5].includes(a.wave)&&[\'UP\',\'DOWN\'].includes(a.direction)&&Number.isFinite(Number(a.invalidation))&&Number(a.invalidation)>0).slice(0,5);\n const scenarioText=scenarios.map(a=>`<span class="tag">${e(a.direction===\'UP\'?\'상승\':\'하락\')} ${e(a.wave)}파 후보 · 무효화 ${fmt(a.invalidation)}</span>`).join(\' \');\n\n const order=x.mode===\'scalp\'?[\'15m\',\'30m\',\'1H\']:[\'1H\',\'4H\',\'1D\'];\n const levels=order.map(tf=>{const s=st[tf]||{},w=s.wave||{};\n  return `<tr><td>${e(tf)}</td><td>${s.status===\'OK\'?e(w.label||\'판별 불가\'):\'데이터 검증 실패\'}</td><td>${fmt((s.support_levels||[])[0])}</td><td>${fmt((s.resistance_levels||[])[0])}</td></tr>`}).join(\'\');\n const waveDetails=order.map(tf=>{const w=(st[tf]||{}).wave||{};return `<p><b>${e(tf)}:</b> ${e(w.label||\'분석 불가\')} · ${e(w.note||\'\')} ${(w.alternatives||[]).map(a=>`<span class="tag">${a.wave}파 ${e(a.direction)} · 무효화 ${fmt(a.invalidation)}</span>`).join(\'\')}</p>`}).join(\'\');\n return `<div class="section" style="border:1px solid #4e6987;border-radius:12px;padding:14px;margin-top:12px">\n <h3>매매 판단 · ${e(d.label||\'분석 대기\')}</h3>\n <p><b>${e(d.side===\'LONG\'?\'롱\':d.side===\'SHORT\'?\'숏\':\'방향 미확정\')}</b> · 기술적 조건 점수 ${n(d.score,0)}점 (승률 아님)</p>\n <p class="muted">기술적 점수는 조건 충족도이며 승률이나 진입 허가가 아닙니다.</p>\n <p><b>${ready?\'현재 판단: 진입 전 최종 확인\':\'현재 판단: 진입 대기\'}</b></p>\n \n <p class="warning"><b>참고용 계산과 최종 판단의 차이:</b> ${planNote}</p>\n ${reasonPreview?`<p class="muted"><b>우선 확인할 보류 이유:</b> ${reasonPreview}</p>`:\'\'}\n \n \n ${blocks?`<details><summary>상세 보류 사유 ${rawReasons.length}건 (원문 보기)</summary><ul>${blocks}</ul></details>`:\'\'}\n <h3 style="margin-top:14px">현재 파동 후보 · 주요 스윙 가격</h3><table class="prices"><thead><tr><td>봉</td><td>진행 파동 가설</td><td>가까운 지지</td><td>가까운 저항</td></tr></thead><tbody>${levels}</tbody></table>\n <details><summary>파동 시나리오와 무효화 기준</summary>${scenarioText?`<p><b>주요 판단 시간봉 후보:</b> ${scenarioText}</p>`:\'\'}${waveDetails}<p>파동 번호는 일반 추진파 규칙에 맞는 후보만 표시합니다. 복수 차수와 조정파 가능성은 남아 있습니다.</p></details>\n <p class="muted">확정봉 기준 참고 분석이며 주문 지시가 아닙니다.</p></div>`;\n}\n\nfunction nearbySummary514(x){\n if(x.mode!==\'swing\')return \'\';\n const paths=x.reversal_path_514?.nearby_paths||[];\n if(!paths.some(p=>(p.zones||[]).length))return \'\';\n return `<section class="section"><h3>가까운 1시간봉 지지·저항</h3><small>확정봉의 과거 가격 움직임 기준 · 기술적 근거, 확률 아님</small>${paths.map(p=>{const zs=p.zones||[],label=p.direction===\'DOWN\'?\'지지\':\'저항\';const labels={structure:\'지지·저항 구조\',wave:\'엘리엇 파동\',fibonacci:\'피보나치\',ema:\'EMA\',volume:\'거래량 반응\',divergence:\'다이버전스\',candle:\'캔들 반응\'};const price=v=>n(v,Math.abs(v)>=100?2:Math.abs(v)>=1?4:6);const line=(z,i)=>`<p>${i+1}차 ${label} ${price(z.low)} ~ ${price(z.high)} · ${z.strength_score_100==null?\'미평가\':n(z.strength_score_100,0)+\'/100점\'}</p>${levelTag533(x,p.direction,z,\'nearby_paths\')}${z.strength_components?`<details><summary>점수 근거 보기</summary><small>원점수 ${Object.values(z.strength_components).reduce((a,b)=>a+Number(b||0),0)}/60 · 100점 환산</small>${Object.entries(labels).map(([k,l])=>`<p>${l}: ${Number(z.strength_components[k]||0)>0?\'+\'+n(z.strength_components[k],0)+\'점\':\'가산 없음\'}</p>`).join(\'\')}</details>`:\'\'}`;return zs.length?line(zs[0],0)+(zs.length>1?`<details><summary>추가 ${label} ${zs.length-1}개</summary>${zs.slice(1).map((z,i)=>line(z,i+1)).join(\'\')}</details>`:\'\'):`<p>가까운 ${label} 근거 없음</p>`}).join(\'\')}</section>`;\n}\n\nfunction topTargets514(x){\n const bias=Number(x.long_score)>Number(x.short_score)?\'UP\':Number(x.short_score)>Number(x.long_score)?\'DOWN\':null;\n const paths=[...(x.reversal_path_514?.paths||[])].sort((a,b)=>Number(b.direction===bias)-Number(a.direction===bias));\n const obv=(x.reversal_path_514?.obv_divergence_reference||[]).map(d=>e(d.timeframe)+\' · \'+(d.side===\'DOWN\'?\'상승\':\'하락\')+\' \'+(d.type===\'HIDDEN\'?\'추세 지속 단서\':\'반전 단서\')+\' · \'+n(d.price,6)).join(\' / \');\n return `<section class="section"><h3>추세별 대응 구간 · 반전 목표</h3><p>${bias===\'UP\'?\'롱 우세: 상승 중 저항 우선\':bias===\'DOWN\'?\'숏 우세: 하락 중 지지 우선\':\'우세 불명확: 양방향 대응 구간\'}</p><p>가격과 거래량 흐름이 엇갈리는 단서(OBV, 점수 미반영): ${obv||\'확정 근거 없음\'}</p>${paths.map(p=>`<h4>${p.direction===bias?\'우선 관찰 구간\':\'보조 대응 구간\'} · ${p.direction===\'DOWN\'?\'눌림 후 상승 후보\':\'반등 후 하락 후보\'}</h4>`+(p.zones||[]).map((z,i)=>`<div class="section"><b>${i+1}차 ${p.direction===\'DOWN\'?\'지지\':\'저항\'} ${n(z.low,6)} ~ ${n(z.high,6)} · 반전 근거 ${Math.round(z.expected_score*100/60)}/100점</b>${levelTag533(x,p.direction,z)}${(z.target_ladder||[]).length?`<details><summary>반전 목표 ${(z.target_ladder||[]).length}개</summary>${(z.target_ladder||[]).map(t=>`<p>${t.rank}차 ${p.direction===\'DOWN\'?\'반등\':\'하락\'} 목표 ${n(t.price,6)} USDT · <strong>${t.strength_score}/100점</strong></p>`).join(\'\')}</details>`:\'목표 근거 부족\'}</div>`).join(\'\')).join(\'\')||\'반전 구간 자료 없음\'}<small>기술적 참고 강도이며 실제 확률 아님</small></section>`;\n}\n\nfunction reversalPanel514(x){\n const r=x.reversal_path_514||{};\n if(r.status!==\'AVAILABLE\')return \'<div class="section">예상 가격 경로: 검증 가능한 확정봉 부족</div>\';\n const fmt=v=>v==null?\'미확인\':n(v,6);\n const ds=r.divergences||[]; const divergence=[...new Set(ds.map(a=>a.timeframe))].map(tf=>{const v=ds.filter(a=>a.timeframe===tf);const conflict=new Set(v.map(a=>a.reversal_direction)).size>1;return e(tf)+\' · \'+(conflict?\'상승·하락 근거 충돌 (방향 미확정) · \':\'\')+v.map(a=>e(a.indicator)+\' \'+(a.reversal_direction===\'UP\'?\'상승\':\'하락\')+\' \'+(a.type===\'HIDDEN\'?\'히든\':\'일반\')+\' @ \'+n(a.price,6)).join(\' / \');}).join(\' | \');\n return (divergence?\'<p>최근 다이버전스 · \'+divergence+\'</p>\':\'\')+[...(r.paths||[])].sort((a,b)=>{const bias=Number(x.long_score)>Number(x.short_score)?\'UP\':Number(x.short_score)>Number(x.long_score)?\'DOWN\':null;return Number(b.direction===bias)-Number(a.direction===bias);}).map(p=>{\n const down=p.direction===\'DOWN\',color=down?\'#22c55e\':\'#ef4444\',pathColor=down?\'#ef4444\':\'#22c55e\';\n const zs=p.zones||[],hist=(r.history||[]).map(h=>Number(h.price));\n if(!zs.length)return \'<div class="section">해당 방향의 검증된 가격 구간 없음</div>\';\n const values=[...hist,...zs.flatMap(z=>[z.low,z.high,z.reversal_target].filter(v=>v!=null))];\n const min=Math.min(...values),max=Math.max(...values),span=max-min||1;\n const y=v=>15+(max-v)/span*170;\n const line=hist.map((v,i)=>(i?\'L\':\'M\')+(8+i*108/Math.max(1,hist.length-1))+\' \'+y(v)).join(\' \');\n const future=zs.map((z,i)=>\'L\'+(155+i*49)+\' \'+y(z.center)).join(\' \');\n const bands=zs.map((z,i)=>`<rect x="120" y="${y(z.high)}" width="145" height="${Math.max(2,y(z.low)-y(z.high))}" fill="${color}" opacity=".15"/><line x1="120" x2="265" y1="${y(z.center)}" y2="${y(z.center)}" stroke="${color}" stroke-dasharray="4 3"/><text x="269" y="${y(z.center)+4}" font-size="9" fill="currentColor">${i+1}차 ${e(fmt(z.center))}</text><circle cx="${155+i*49}" cy="${y(z.center)}" r="3" fill="${color}"/>${z.reversal_target==null?\'\':`<path d="M${155+i*49} ${y(z.center)} L${174+i*49} ${y(z.reversal_target)}" stroke="${color}" stroke-dasharray="3 4" fill="none"/>`}`).join(\'\');\n const best=Math.max(...zs.map(z=>z.expected_score));\n return `<section class="section"><h3>${down?\'예상 하락 경로 · 반등 후보\':\'예상 상승 경로 · 조정 후보\'}</h3><p>확정봉 기준 ${fmt(r.reference_price)} USDT · ${e(r.history_timeframe)} · ${r.valid_frames.length}/${r.required_frames.length} 시간봉 확인</p><svg viewBox="0 0 370 200" width="100%" role="img" aria-label="조건부 가격 경로"><path d="${line}" stroke="currentColor" stroke-width="2" fill="none"/>${bands}<path d="M116 ${y(hist[hist.length-1])} ${future}" stroke="${pathColor}" stroke-width="2" stroke-dasharray="5 4" fill="none"/></svg><small>실선: 실제 확정봉 · 점선: 조건부 가격 경로, 시간 예측 아님</small>${zs.map((z,i)=>`<div style="border:1px solid ${z.expected_score===best?color:\'#415b77\'};border-radius:10px;padding:12px;margin-top:10px"><div style="display:flex;justify-content:space-between;gap:8px"><b>${i+1}차 ${down?\'지지\':\'저항\'}구간</b><strong style="color:${color};font-size:24px">${Math.round(z.expected_score*100/60)}/100점</strong></div><p>${fmt(z.low)} ~ ${fmt(z.high)} USDT (${n(z.change_pct,2)}%)</p><div style="height:8px;background:#415b77;border-radius:8px"><div style="height:8px;width:${Math.round(z.expected_score*100/60)}%;background:${color};border-radius:8px"></div></div><p>${e(z.reasons.join(\' · \'))}</p>${levelTag533(x,p.direction,z)}<div>${(z.target_ladder||[]).map(t=>`<p><b>${t.rank}차 목표: ${fmt(t.price)} USDT</b> · 도달 참고 강도 ${t.strength_score}/100점</p>`).join(\'\')||\'목표 근거 부족\'}</div><small>목표 점수는 반등 근거와 평소 가격 변동폭과 목표까지의 거리를 이용한 참고값이며 실제 도달 확률은 미검증입니다.</small><p>이탈 기준: ${fmt(z.invalidation)}</p><p>이탈 시 다음 구간: ${fmt(z.next_target)}</p><small>확인 점수는 저장된 반전 구간 추적에서 확인 · 확률 미검증</small></div>`).join(\'\')}<p><b>바당의 분석:</b> 먼저 ${fmt(zs[0].center)} 부근을 확인합니다. 기존 반전 점수가 가장 높은 구간은 ${fmt(zs.find(z=>z.expected_score===best).center)} 부근입니다. 별도 강한 지지·저항 근거는 위 표시를 확인하세요. 구간 이탈 시 다음 가격을 확인합니다.</p><small>예상 점수는 기술적 근거를 100점 기준으로 환산한 강도이며 확률이 아닙니다. 구간 도달 후 반전 신호는 아직 미확인입니다.</small></section>`;\n }).join(\'\');\n}\n\nfunction reversalTracking514(x){\n const t=x.reversal_tracking_514||{}, fmt=v=>v==null?\'미평가\':n(v,6);\n const states={BEFORE_TOUCH:\'구간 도달 전\',TOUCHED:\'구간 도달\',STRENGTHENING:\'근거 강화\',WEAKENING:\'근거 약화\',INVALIDATED:\'무효화\',EXPIRED:\'평가 종료\',DATA_GAP:\'추적 공백\',MAJOR_TARGET:\'주요 목표 도달\'};\n if(t.status!==\'SAVED\')return \'<p>반전 이력 저장: \'+e(t.status===\'DATABASE_NOT_CONFIGURED\'?\'DB 미설정\':t.status===\'STORAGE_ERROR\'?\'저장 오류\':\'미확인\')+\'</p>\';\n const bar=(v,m,color)=>v==null?\'미평가\':`<b>${Math.round(v*100/m)}/100점</b><div style="height:8px;background:#415b77;border-radius:8px"><div style="height:8px;width:${Math.max(0,Math.min(100,v*100/m))}%;background:${color};border-radius:8px"></div></div>`;\n return \'<section class="section"><h3>저장된 반전 구간 추적</h3><small>스캔 시 갱신 · 기술적 점수, 확률 아님</small>\'+ (t.tracked||[]).map(a=>{\n const z=a.forecast||{},v=a.latest||{},color=a.direction===\'DOWN\'?\'#22c55e\':\'#ef4444\';\n return `<div style="border:1px solid #415b77;border-radius:10px;padding:12px;margin-top:10px"><b>${a.direction===\'DOWN\'?\'지지\':\'저항\'} ${fmt(z.low)} ~ ${fmt(z.high)}</b><p>${e(states[v.state]||\'미확인\')}</p><p>최초 예상 점수</p>${bar(z.expected_score,60,color)}<p>현재 확인 점수</p>${bar(v.confirmation_score,75,color)}<p>이전 점수: ${v.previous_confirmation_score==null?fmt(null):Math.round(v.previous_confirmation_score*100/75)} · 변화: ${v.score_change==null?fmt(null):n(v.score_change*100/75,1)}</p><p>가까운 목표: ${fmt(z.near_reversal_target??z.reversal_target)} · 주요 목표: ${fmt(z.major_reversal_target)} · 무효화: ${fmt(z.invalidation)}</p></div>`;\n }).join(\'\')+\'</section>\';\n}\n\nfunction breakoutContext514(x){\n const data=x.reversal_path_514?.breakout_context_reference||{};\n const frames=x.mode===\'swing\'?[\'1H\',\'4H\',\'1D\']:[\'5m\',\'15m\',\'30m\',\'1H\'];\n const labels={UP_CLOSE_BREAK:\'저항 위에서 마감 · 상승 돌파\',DOWN_CLOSE_BREAK:\'지지 아래에서 마감 · 하락 돌파\',BOTH_WICK_PROBES:\'위아래 모두 이탈 후 복귀\',UP_WICK_PROBE:\'저항을 넘었지만 다시 내려옴\',DOWN_WICK_PROBE:\'지지를 깼지만 다시 올라옴\',INSIDE_RANGE:\'아직 가격 범위 안\'};\n return \'<section class="section"><h3>돌파 상황</h3>\'+frames.map(tf=>{\n const c=data[tf];if(!c)return \'<p>\'+e(tf)+\' · 자료 부족</p>\';\n const guide={UP_CLOSE_BREAK:\'넘어선 상단을 이후에도 지키는지 확인하세요.\',DOWN_CLOSE_BREAK:\'깨진 하단을 다시 회복하는지 확인하세요.\',UP_WICK_PROBE:\'상단 위에서 종가를 유지하지 못했습니다. 다음 봉을 확인하세요.\',DOWN_WICK_PROBE:\'하단 아래에서 종가를 유지하지 못했습니다. 다음 봉을 확인하세요.\',BOTH_WICK_PROBES:\'양쪽으로 흔들렸습니다. 방향은 아직 불확실합니다.\',INSIDE_RANGE:\'상단과 하단 중 어느 쪽을 종가로 벗어나는지 확인하세요.\'};\n const fmt=v=>Number.isFinite(v)?n(v,6):\'미확인\';\n const evidence=q=>q?\'<p>돌파 폭 \'+(Number.isFinite(q.width_atr)?n(q.width_atr,2)+\' ATR\':\'미확인\')+\' · 당시 거래량 \'+(Number.isFinite(q.relative_volume_20)?n(q.relative_volume_20,2)+\'배\':\'미확인\')+\' · EMA20 방향 \'+(q.ema20_slope_aligned===true?\'일치\':q.ema20_slope_aligned===false?\'불일치\':\'미확인\')+\'</p>\':\'\';\n const f=c.recent_breakout_followup; const states={HOLDING_WITHOUT_RETEST:\'돌파 가격을 유지 중이며 재접촉은 아직 없습니다.\',RETEST_HELD:\'돌파 가격에 다시 닿은 뒤 종가를 지켰습니다.\',CLOSE_BACK_INSIDE:\'돌파 가격을 다시 넘어 반대쪽에서 마감한 봉이 있습니다.\',AT_BOUNDARY:\'돌파 가격에서 마감한 봉이 있습니다.\'};\n return \'<div><b>\'+e(tf)+\' · \'+e(labels[c.status]||\'미확인\')+\'</b><p>\'+e(guide[c.status]||\'자료를 확인하세요.\')+\'</p><p>상단 \'+fmt(c.prior_high)+\' · 하단 \'+fmt(c.prior_low)+\' · 확정 종가 \'+fmt(c.close)+\'</p><p>거래량 \'+(Number.isFinite(c.candle_context?.relative_volume_20)?n(c.candle_context.relative_volume_20,2)+\'배\':\'미확인\')+\'</p>\'+(f?\'<p>최근 \'+(f.direction===\'UP\'?\'상승\':\'하락\')+\' 돌파 기준 \'+fmt(f.level)+\' · \'+e(states[f.status]||\'미확인\')+\' (이후 \'+n(f.observed_bars,0)+\'봉 관찰)</p>\':\'\')+evidence(c.breakout_evidence)+evidence(f?.breakout_evidence)+\'</div>\';\n }).join(\'\')+\'<small>직전 20봉의 가격 범위 기준. 종가 돌파는 추세 지속 확정이 아닙니다. 돌파 근거는 참고용이며 점수 및 확률에 미반영.</small></section>\';\n}\nfunction emaContext514(x){\n if(Object.prototype.hasOwnProperty.call(x,\'ema_context_539\'))return emaSummary539(x,true);\n const data=x.reversal_path_514?.ema_context_reference||{};\n const frames=x.mode===\'swing\'?[\'1H\',\'4H\',\'1D\']:[\'5m\',\'15m\',\'30m\',\'1H\'];\n return \'<section class="section"><h3>시간봉별 이동평균선</h3>\'+frames.map(tf=>{\n const ctx=data[tf]||{},vals=ctx.values||{}; const spread=ctx.spread_change_pp; const spreadText=!Number.isFinite(spread)?\'이평선 간격 변화 미확인\':spread>0?\'이평선 사이 간격이 5봉 전보다 넓어졌습니다.\':spread<0?\'이평선 사이 간격이 5봉 전보다 좁아졌습니다.\':\'이평선 사이 간격 변화가 없습니다.\';\n const periods=[20,50,120,200,365], p=periods.map(k=>vals[k]?.price);\n const complete=p.every(v=>Number.isFinite(v)&&v>0);\n const order=!complete?\'자료 부족\':p.every((v,i)=>i===0||p[i-1]>v)?\'정배열\':p.every((v,i)=>i===0||p[i-1]<v)?\'역배열\':\'혼합 배열\';\n const explanation=!complete?\'일부 이평선 자료가 부족해 전체 배열은 판단하지 않습니다.\':order===\'정배열\'?\'짧은 이평선이 긴 이평선보다 높습니다. 상승 흐름의 근거지만 추가 상승을 보장하지 않습니다.\':order===\'역배열\'?\'짧은 이평선이 긴 이평선보다 낮습니다. 하락 흐름의 근거입니다.\':\'이평선 순서가 섞여 있어 배열만으로 방향을 판단하기 어렵습니다.\';\n return \'<div><b>\'+e(tf)+\' · \'+order+\'</b><p>\'+e(explanation)+\'</p><p>\'+e(spreadText)+\'</p><table class="prices">\'+periods.map(k=>{const v=vals[k];return \'<tr><td>EMA \'+k+\'</td><td>\'+(Number.isFinite(v?.price)?n(v.price,6):\'미확인\')+\'</td><td>\'+(Number.isFinite(v?.distance_pct)?n(v.distance_pct,2)+\'%\':\'미확인\')+\'</td><td>\'+(Number.isFinite(v?.slope_5bar_pct)?\'5봉 변화 \'+n(v.slope_5bar_pct,3)+\'%\':\'기울기 미확인\')+\'</td></tr>\';}).join(\'\')+\'</table></div>\';\n }).join(\'\')+\'<small>확정봉 기준 가격 및 이격률. 신규 EMA는 참고용이며 점수 미반영.</small></section>\';\n}\nfunction candleSeries514(c,ema,zones,breakout,tf,waves){\n const bs=c.chart_bars||[];\n if(bs.length<2||!bs.every(b=>[b.open,b.high,b.low,b.close,b.volume].every(Number.isFinite)&&b.low>0&&b.high>=Math.max(b.open,b.close)&&b.low<=Math.min(b.open,b.close)&&b.volume>=0))return \'\';\n const periods=[20,50,120,200,365],colors=[\'#60a5fa\',\'#fbbf24\',\'#c084fc\',\'#f472b6\',\'#94a3b8\'];\n const traces=periods.map((k,i)=>({k,color:colors[i],map:new Map((ema?.[k]?.chart_trace||[]).filter(v=>Number.isFinite(v.price)&&v.price>0).map(v=>[v.open_time_ms,v.price]))}));\n const aligned=traces.flatMap(t=>bs.map(b=>t.map.get(b.open_time_ms)).filter(Number.isFinite));\n const lo=Math.min(...bs.map(b=>b.low),...aligned),hi=Math.max(...bs.map(b=>b.high),...aligned),span=hi-lo||hi*.001,vol=Math.max(...bs.map(b=>b.volume))||1;\n const y=v=>12+(hi-v)/span*100,step=300/bs.length;\n const bands=(zones||[]).filter(z=>Number.isFinite(z.low)&&Number.isFinite(z.high)&&z.low<=z.high&&z.high>=lo&&z.low<=hi).map(z=>\'<rect x="10" y="\'+y(Math.min(hi,z.high))+\'" width="300" height="\'+Math.max(1,y(Math.max(lo,z.low))-y(Math.min(hi,z.high)))+\'" fill="\'+(z.dir===\'UP\'?\'#fbbf24\':\'#22c55e\')+\'" opacity=".13"/>\').join(\'\');\n const f=breakout?.recent_breakout_followup,ms={\'5m\':300000,\'15m\':900000,\'30m\':1800000,\'1H\':3600000,\'4H\':14400000,\'1D\':86400000}[tf];\n const idx=bs.findIndex(b=>b.open_time_ms+ms===f?.breakout_close_ms);\n const ri=bs.findIndex(b=>b.open_time_ms+ms===f?.retest_close_ms);\n const marker=(i,label)=>i>=0?\'<circle cx="\'+(10+step*(i+.5))+\'" cy="\'+y(bs[i].close)+\'" r="3" fill="#fbbf24"/><text x="\'+Math.min(275,10+step*(i+.5))+\'" y="\'+Math.max(10,y(bs[i].close)-5)+\'" font-size="9" fill="currentColor">\'+label+\'</text>\':\'\';\n const event=f&&Number.isFinite(f.level)&&f.level>=lo&&f.level<=hi?\'<path d="M10 \'+y(f.level)+\'H310" stroke="#fbbf24" stroke-dasharray="4 3"/>\'+marker(idx,\'돌파\')+marker(ri,\'재접촉\'):\'\';\n const waveLines=(waves||[]).filter(w=>Array.isArray(w.pivot_times)&&Array.isArray(w.pivot_prices)&&w.pivot_times.length===w.pivot_prices.length&&[3,5].includes(w.wave)).slice(0,2).map(w=>{\n const pts=w.pivot_times.map((t,i)=>{const ts=Number(t),ms=ts<1e12?ts*1000:ts,idx=bs.findIndex(b=>b.open_time_ms===ms),v=w.pivot_prices[i];return idx>=0&&Number.isFinite(v)&&v>=bs[idx].low&&v<=bs[idx].high?{idx,v,i}:null;});\n const col=w.direction===\'UP\'?\'#22c55e\':\'#ef4444\';\n let d=\'\',prev=false;pts.forEach(q=>{if(!q){prev=false;return;}d+=(prev?\'L\':\'M\')+(10+step*(q.idx+.5))+\' \'+y(q.v)+\' \';prev=true;});\n return \'<path d="\'+d+\'" stroke="\'+col+\'" stroke-width="1.8" stroke-dasharray="3 2" fill="none"/>\'+pts.filter(Boolean).map(q=>\'<circle cx="\'+(10+step*(q.idx+.5))+\'" cy="\'+y(q.v)+\'" r="2.5" fill="\'+col+\'"/><text x="\'+(10+step*(q.idx+.5))+\'" y="\'+Math.max(9,y(q.v)-5)+\'" font-size="9" fill="currentColor">\'+(q.i===0?\'시작\':q.i)+\'</text>\').join(\'\');\n }).join(\'\');\n const marks=bs.map((b,i)=>{const x=10+step*(i+.5),col=b.close>=b.open?\'#22c55e\':\'#ef4444\',h=b.volume/vol*30;return \'<line x1="\'+x+\'" x2="\'+x+\'" y1="\'+y(b.high)+\'" y2="\'+y(b.low)+\'" stroke="\'+col+\'"/><rect x="\'+(x-step*.3)+\'" y="\'+Math.min(y(b.open),y(b.close))+\'" width="\'+step*.6+\'" height="\'+Math.max(1,Math.abs(y(b.open)-y(b.close)))+\'" fill="\'+col+\'"/><rect x="\'+(x-step*.3)+\'" y="\'+(154-h)+\'" width="\'+step*.6+\'" height="\'+h+\'" fill="\'+col+\'" opacity=".65"/>\';}).join(\'\');\n const lines=traces.map(t=>{let d=\'\',prev=false;bs.forEach((b,i)=>{const v=t.map.get(b.open_time_ms);if(!Number.isFinite(v)){prev=false;return;}d+=(prev?\'L\':\'M\')+(10+step*(i+.5))+\' \'+y(v)+\' \';prev=true;});return d?\'<path d="\'+d+\'" stroke="\'+t.color+\'" stroke-width="1.5" fill="none"/>\':\'\';}).join(\'\');\n const legend=traces.map(t=>\'<span style="color:\'+t.color+\';margin-right:9px">EMA\'+t.k+(bs.some(b=>t.map.has(b.open_time_ms))?\'\':\' 미확인\')+\'</span>\').join(\'\');\n return \'<div class="chart-controls" style="display:flex;flex-wrap:wrap;gap:10px">\'+[[\'ema\',\'이평선\'],[\'zones\',\'지지·저항\'],[\'breakout\',\'돌파\'],[\'wave\',\'파동\']].map(([key,label])=>`<label style="font-size:12px"><input type="checkbox" checked onchange="this.closest(\'div.chart-controls\').nextElementSibling.querySelector(\'[data-layer=${key}]\').style.display=this.checked?\'\':\'none\'"> ${label}</label>`).join(\'\')+\'</div><svg viewBox="0 0 390 165" width="100%" role="img" aria-label="최근 확정 캔들과 거래량">\'+\'<g data-layer="zones">\'+bands+\'</g>\'+marks+\'<g data-layer="ema">\'+lines+\'</g><g data-layer="breakout">\'+event+\'</g><g data-layer="wave">\'+waveLines+\'</g>\'+\'<text x="316" y="16" font-size="10" fill="currentColor">\'+n(hi,6)+\'</text><text x="316" y="112" font-size="10" fill="currentColor">\'+n(lo,6)+\'</text><text x="316" y="150" font-size="10" fill="currentColor">거래량</text></svg><small><b>최신 확정봉 종가 \'+levelPrice533(bs.at(-1).close)+\' USDT</b> · 최근 \'+bs.length+\'개 Bitget 확정봉 · 아래 막대는 거래량 · 색칠 영역은 현재 종합 분석 기준 지지·저항이며 과거 시점의 예측이 아닙니다</small><div>\'+legend+\'</div>\';\n}\nfunction candleContext514(x){\n const data=x.reversal_path_514?.candle_context_reference||{};\n const frames=x.mode===\'swing\'?[\'1H\',\'4H\',\'1D\']:[\'5m\',\'15m\',\'30m\',\'1H\'];\n const trends=x.timeframe_trends||{};\n const known=frames.filter(tf=>[\'UP\',\'DOWN\'].includes(trends[tf]));\n const higher=known[known.length-1],lower=known[0];\n const direction=tf=>trends[tf]===\'UP\'?\'상승\':\'하락\';\n const summary=known.length<2?\'상·하위 추세 비교 자료 부족\':known.every(tf=>trends[tf]===trends[higher])?\'확인된 \'+known.length+\'개 시간봉의 추세가 \'+direction(higher)+\' 방향으로 같습니다.\':higher+\' \'+direction(higher)+\' 추세와 다른 시간봉의 움직임이 섞여 있습니다. \'+(trends[lower]!==trends[higher]?lower+\'의 \'+direction(lower)+\' 움직임은 상위 추세 속 조정 또는 반등일 수 있습니다. \':\'\')+\'추세 전환 여부는 별도 확인이 필요합니다.\';\n const frameSummary=\'<p><b>상·하위 시간봉 종합:</b> \'+e(summary)+\'</p><p>\'+frames.map(tf=>e(tf)+\' \'+(known.includes(tf)?direction(tf):\'혼조·미확인\')).join(\' · \')+\'</p>\';\n const pct=v=>Number.isFinite(v)?n(v*100,1)+\'%\':\'미확인\';\n return \'<section class="section"><h3>시간봉별 확정 캔들 분석</h3>\'+frameSummary+frames.map(tf=>{\n const c=data[tf];\n if(!c)return \'<p>\'+e(tf)+\' · 자료 부족</p>\';\n const u=c.upper_wick_ratio,l=c.lower_wick_ratio,b=c.body_ratio;\n const valid=[u,l,b].every(v=>Number.isFinite(v)&&v>=0&&v<=1)&&Math.abs(u+l+b-1)<.001;\n const color=c.direction===\'UP\'?\'#22c55e\':c.direction===\'DOWN\'?\'#ef4444\':\'#999\';\n const notes=[];\n if(valid){\n if(u>=.45&&u>b&&u>l)notes.push(\'높은 가격까지 올랐지만 그 가격을 유지하지 못했습니다.\');\n else if(l>=.45&&l>b&&l>u)notes.push(\'낮은 가격까지 내려갔지만 일부 회복했습니다.\');\n else if(b>=.55&&c.direction===\'UP\')notes.push(\'봉 안에서 상승 움직임이 비교적 뚜렷했습니다.\');\n else if(b>=.55&&c.direction===\'DOWN\')notes.push(\'봉 안에서 하락 움직임이 비교적 뚜렷했습니다.\');\n else notes.push(\'이 봉의 모양만으로 다음 방향을 판단하기 어렵습니다.\');\n }\n const ds=c.recent_three_directions;\n if(Array.isArray(ds)&&ds.length===3){\n if(ds.every(d=>d===\'UP\'))notes.push(\'양봉이 세 번 연속 나타났습니다.\');\n else if(ds.every(d=>d===\'DOWN\'))notes.push(\'음봉이 세 번 연속 나타났습니다.\');\n else if(ds[0]===\'UP\'&&ds[1]===\'DOWN\'&&ds[2]===\'DOWN\')notes.push(\'양봉 뒤 음봉이 두 번 이어졌습니다.\');\n else if(ds[0]===\'DOWN\'&&ds[1]===\'UP\'&&ds[2]===\'UP\')notes.push(\'음봉 뒤 양봉이 두 번 이어졌습니다.\');\n }\n if(Number.isFinite(c.relative_volume_20))notes.push(c.relative_volume_20<.8?\'거래량이 직전 평균보다 적어 움직임의 지속 여부를 더 확인해야 합니다.\':c.relative_volume_20>=1.5?\'거래량이 직전 평균보다 많습니다. 다음 봉의 가격 유지 여부를 확인하세요.\':\'거래량은 직전 평균과 비교해 큰 차이가 없는 범위입니다.\');\n const last=(c.chart_bars||[]).slice(-1)[0];\n if(last&&Number.isFinite(last.high)&&Number.isFinite(last.low)&&last.high>=last.low)notes.push(\'최근 확정봉 고가 \'+n(last.high,6)+\' / 저가 \'+n(last.low,6)+\' USDT.\');\n const watch=valid&&u>=.45&&u>b&&u>l?\'다음 봉이 최근 고점을 회복하는지 확인하세요.\':valid&&l>=.45&&l>b&&l>u?\'다음 봉이 최근 저점을 지키는지 확인하세요.\':\'다음 확정봉과 가까운 지지·저항 구간을 함께 확인하세요.\';\n const rv=x.reversal_path_514||{},trend=x.timeframe_trends||{},ext=emaFrame539(x,tf),ema=ext&&ext.reference_close_ms===c.close_time_ms?ext.values:rv.ema_context_reference?.[tf]?.values||{};\n const context=[];\n if(trend[tf]===\'UP\'||trend[tf]===\'DOWN\')context.push(\'같은 시간봉 추세는 \'+(trend[tf]===\'UP\'?\'상승\':\'하락\')+\'입니다.\');\n if(Number.isFinite(ema[20]?.distance_pct))context.push(\'확정 종가는 EMA20 \'+(ema[20].distance_pct>0?\'위\':ema[20].distance_pct<0?\'아래\':\'부근\')+\'에 있습니다.\');\n const waves=(x.structure_427?.[tf]?.wave?.alternatives||[]).filter(w=>[3,5].includes(w.wave)&&[\'UP\',\'DOWN\'].includes(w.direction));\n if(waves.length)context.push(\'파동 후보: \'+waves.map(w=>(w.direction===\'UP\'?\'상승\':\'하락\')+\' \'+w.wave+\'파\').join(\' / \')+\' (미확정).\');\n if(trend[tf]===\'UP\'&&c.direction===\'DOWN\')context.push(\'상승 추세 속 하락 봉입니다. 조정인지 전환인지는 아직 구분할 수 없습니다.\');\n if(trend[tf]===\'DOWN\'&&c.direction===\'UP\')context.push(\'하락 추세 속 상승 봉입니다. 반등인지 전환인지는 아직 구분할 수 없습니다.\');\n const divs=(x.divergence_explained_46?.[tf]||[]).filter(d=>d.status!==\'INVALIDATED\'&&Number.isFinite(Number(d.bars_since_second_pivot))&&Number(d.bars_since_second_pivot)>=0&&Number(d.bars_since_second_pivot)<=({\'5m\':12,\'15m\':12,\'30m\':8,\'1H\':6,\'4H\':3,\'1D\':3}[tf]??6)&&[\'regular_bullish\',\'hidden_bullish\',\'regular_bearish\',\'hidden_bearish\'].includes(d.type));\n const evidence=[...new Set(waves.map(w=>w.direction)),...new Set(divs.map(d=>d.type.includes(\'bullish\')?\'UP\':\'DOWN\'))];\n if(divs.length)context.push(\'RSI 근거: \'+[...new Set(divs.map(d=>({regular_bullish:\'일반 상승\',hidden_bullish:\'숨은 상승\',regular_bearish:\'일반 하락\',hidden_bearish:\'숨은 하락\'}[d.type])))].join(\' / \')+\'.\');\n if(new Set(evidence).size>1)context.push(\'파동 또는 RSI 근거가 서로 다른 방향을 가리킵니다. 방향을 단정하지 않습니다.\');\n else if(waves.length&&divs.length&&evidence.length&&c.direction===evidence[0])context.push(\'파동 후보, RSI 신호, 최근 캔들 방향이 같습니다. 서로 독립적인 확인이나 반전 확정은 아닙니다.\');\n else if(evidence.length&&c.direction!==evidence[0]&&[\'UP\',\'DOWN\'].includes(c.direction))context.push(\'최근 캔들과 파동 또는 RSI 근거의 방향이 다릅니다. 다음 봉의 움직임을 확인하세요.\');\n if(Number.isFinite(c.relative_volume_20)&&c.relative_volume_20<.8)context.push(\'최근 거래량은 적은 편이므로 방향 일치만으로 강한 움직임이라 판단하지 않습니다.\');\n const ref=rv.reference_price;\n const zs=(rv.paths||[]).flatMap(p=>(p.zones||[]).map(z=>({...z,dir:p.direction}))).filter(z=>Number.isFinite(z.low)&&Number.isFinite(z.high)&&z.low<=z.high&&Number.isFinite(ref));\n const sup=zs.filter(z=>z.dir===\'DOWN\'&&z.high<ref).sort((a,b)=>b.high-a.high)[0],res=zs.filter(z=>z.dir===\'UP\'&&z.low>ref).sort((a,b)=>a.low-b.low)[0];\n const levels=[sup?\'지지 \'+n(sup.low,6)+\' ~ \'+n(sup.high,6):\'\',res?\'저항 \'+n(res.low,6)+\' ~ \'+n(res.high,6):\'\'].filter(Boolean).join(\' / \');\n const nearWatch=[sup?\'하락 시 \'+n(sup.high,6)+\'부터 지지 반응을 확인하고, \'+n(sup.low,6)+\' 아래 확정 마감 시 해당 구간의 지지 해석을 재검토합니다.\':\'\',res?\'상승 시 \'+n(res.low,6)+\'부터 저항 반응을 확인하고, \'+n(res.high,6)+\' 위 확정 마감 시 해당 구간의 저항 해석을 재검토합니다.\':\'\'].filter(Boolean).join(\' \');\n const top=8+64*u, height=64*b;\n const chart=valid?`<svg viewBox="0 0 50 80" width="42" height="68" role="img" aria-label="확정 캔들 형태"><line x1="25" x2="25" y1="8" y2="72" stroke="${color}" stroke-width="2"/><rect x="15" y="${top}" width="20" height="${Math.max(1,height)}" fill="${color}"/></svg>`:\'\';\n return `<div style="display:block;margin:12px 0"><div style="min-width:0"><b>${e(tf)} · ${c.direction===\'UP\'?\'양봉\':c.direction===\'DOWN\'?\'음봉\':\'보합\'}</b>${candleSeries514(c,ema,zs,rv.breakout_context_reference?.[tf],tf,waves)||chart}<p><b>쉬운 해석:</b> ${e(notes.join(\' \')||\'자료 부족\')}</p><p><b>확인할 사항:</b> ${e(watch)}</p><p><b>추세·파동과 함께 보기:</b> ${e(context.join(\' \')||\'연계 근거 부족\')}</p>${levels?`<p>종합 분석의 가까운 대응 구간: ${e(levels)}</p><p><b>가격별 대응:</b> ${e(nearWatch)} 구간 이탈만으로 전체 추세 전환을 확정하지 않습니다.</p>`:\'\'}<details><summary>캔들 수치 자세히 보기</summary><p>몸통 ${pct(b)} · 윗꼬리 ${pct(u)} · 아랫꼬리 ${pct(l)}</p><p>종가 위치 ${pct(c.close_location)} · 상대 거래량 ${Number.isFinite(c.relative_volume_20)?n(c.relative_volume_20,2)+\'배\':\'미확인\'}</p><p>최근 3봉(과거→최근): ${Array.isArray(c.recent_three_directions)?c.recent_three_directions.map((d,i)=>(d===\'UP\'?\'양봉\':d===\'DOWN\'?\'음봉\':\'보합\')+\' \'+pct(c.recent_three_body_ratios?.[i])).join(\' → \'):\'자료 부족\'}</p><p>첫 봉 종가 대비 최근 종가: ${pct(Number.isFinite(c.recent_three_close_change_pct)?c.recent_three_close_change_pct/100:null)}</p></details></div></div>`;\n }).join(\'\')+\'<small>각 시간봉 마지막 Bitget 확정봉 기준. 거래량은 직전 20봉 평균 대비. 캔들 형태만으로 반전·돌파를 확정하지 않으며 점수에는 반영하지 않습니다.</small></section>\';\n}\nfunction waveFrame542(x,tf){\n const r=x.wave_timeline_542||{},f=r.frames?.[tf],s=x.structure_427?.[tf],step={\'5m\':300000,\'15m\':900000,\'30m\':1800000,\'1H\':3600000,\'4H\':14400000,\'1D\':86400000}[tf];\n const positive=q=>Number.isFinite(q)&&q>0,integer=q=>Number.isSafeInteger(q)&&q>=0,bs=f?.bars,end=f?.reference_close_ms,ref=f?.reference_price;\n if(!step||r.version!==\'5.42\'||r.status!==\'AVAILABLE\'||r.symbol!==x.symbol||r.source_exchange!==\'bitget\'||r.as_of_ms!==x.analysis_as_of_ms||!integer(r.as_of_ms)||r.used_in_score!==false||r.entry_gate_changed!==false||r.order_authorized!==false||r.is_probability!==false||r.lookback!==64||r.pivot_confirmation_bars!==3||!f||f.status!==\'AVAILABLE\'||f.timeframe!==tf||s?.status!==\'OK\'||s.timeframe!==tf||!integer(end)||!integer(f.reference_open_ms)||end!==f.reference_open_ms+step||end>r.as_of_ms||r.as_of_ms-end>=step||s.last_closed_time!==f.reference_open_ms||s.last_closed_price!==ref||!positive(ref)||!Array.isArray(bs)||bs.length!==64||!bs.every((b,i)=>b&&b.open_ms===end-(bs.length-i)*step&&positive(b.high)&&positive(b.low)&&positive(b.close)&&b.low<=b.close&&b.close<=b.high)||bs.at(-1).close!==ref)return null;\n // Reconstruct the exact three-right-closed-bar confirmed turning points.\n const expected=[];\n for(let i=3;i<bs.length-3;i++){\n  const b=bs[i],left=bs.slice(i-3,i),right=bs.slice(i+1,i+4);\n  const hi=left.every(t=>b.high>t.high)&&right.every(t=>b.high>=t.high),lo=left.every(t=>b.low<t.low)&&right.every(t=>b.low<=t.low);\n  if(hi===lo)continue;\n  const v={open_ms:b.open_ms,close_ms:b.open_ms+step,price:hi?b.high:b.low,kind:hi?\'H\':\'L\',confirmed_close_ms:bs[i+3].open_ms+step,bars_since_pivot:(end-b.open_ms-step)/step};\n  const last=expected.at(-1);\n  if(last?.kind===v.kind){if(v.kind===\'H\'?v.price>last.price:v.price<last.price)expected[expected.length-1]=v}\n  else expected.push(v);\n }\n const samePoints=(a,b)=>Array.isArray(a)&&a.length===b.length&&a.every((p,i)=>p&&[\'open_ms\',\'close_ms\',\'price\',\'kind\',\'confirmed_close_ms\',\'bars_since_pivot\'].every(k=>p[k]===b[i][k]));\n if(!samePoints(f.confirmed_points,expected)||!Array.isArray(f.candidates)||!integer(f.candidate_rejections))return null;\n const range=p=>{\n  const a=bs.filter(b=>b.open_ms>p.open_ms);\n  if(!a.length)return null;\n  const hi=a.reduce((best,b)=>b.high>=best.high?b:best),lo=a.reduce((best,b)=>b.low<=best.low?b:best);\n  return {from_close_ms:p.close_ms,to_close_ms:end,bar_count:a.length,high:hi.high,high_close_ms:hi.open_ms+step,low:lo.low,low_close_ms:lo.open_ms+step};\n };\n const actual=expected.length?range(expected.at(-1)):null,rr=f.current_range;\n if(actual?(!rr||!Object.keys(actual).every(k=>rr[k]===actual[k])):rr!==null)return null;\n const alts=s.wave?.alternatives||[],seen=new Set();\n for(const c of f.candidates){\n  if(!c||![3,5].includes(c.wave)||![\'UP\',\'DOWN\'].includes(c.direction)||seen.has(c.wave+\'/\'+c.direction))return null;\n  seen.add(c.wave+\'/\'+c.direction);\n  const a=alts.find(a=>a.wave===c.wave&&a.direction===c.direction),p=expected.slice(-c.wave),up=c.direction===\'UP\';\n  if(!a||a.reference_price!==ref||a.stage!==c.stage||!samePoints(c.points,p)||p.length!==c.wave||!Array.isArray(a.pivot_times)||a.pivot_times.length!==p.length||!Array.isArray(a.pivot_prices)||a.pivot_prices.length!==p.length||p.some((v,i)=>a.pivot_times[i]!==v.open_ms||!positive(a.pivot_prices[i])||Math.abs(a.pivot_prices[i]-v.price)>5.00001e-9)||a.last_pivot_confirmed_close_ms!==p.at(-1).confirmed_close_ms||!actual||c.extreme_is_confirmed_pivot!==false||c.observed_extreme!==(up?actual.high:actual.low)||c.observed_extreme_close_ms!==(up?actual.high_close_ms:actual.low_close_ms)||c.observed_extreme_age_bars!==(end-c.observed_extreme_close_ms)/step||!Number.isFinite(c.latest_to_extreme_pct)||Math.abs(c.latest_to_extreme_pct-(ref/c.observed_extreme-1)*100)>1e-8||c.active_leg_invalidation!==p.at(-1).price||c.structural_invalidation!==p[c.wave===3?0:1].price||c.bars_since_last_confirmed_pivot!==p.at(-1).bars_since_pivot||c.bars_since_pivot_confirmation!==(end-p.at(-1).confirmed_close_ms)/step)return null;\n }\n if(f.candidates.length+f.candidate_rejections!==alts.length)return null;\n return f;\n}\nfunction waveTime542(ms,tf){\n if(!Number.isSafeInteger(ms)||ms<=0)return \'미확인\';\n return new Date(ms).toLocaleString(\'ko-KR\',{timeZone:\'Asia/Seoul\',month:\'numeric\',day:\'numeric\',hour:\'2-digit\',minute:\'2-digit\',hour12:false});\n}\nfunction waveGraph542(f,c){\n const bs=f.bars,step=f.reference_close_ms-f.reference_open_ms,ref=f.reference_price,end=f.reference_close_ms;\n const pts=c?c.points:f.confirmed_points.slice(-5),lo=Math.min(...bs.map(b=>b.low)),hi=Math.max(...bs.map(b=>b.high)),span=hi-lo||hi*.001;\n const first=bs[0].open_ms+step,X=t=>18+(t-first)/(end-first)*302,Y=p=>34+(hi-p)/span*98;\n const priceLine=bs.map(b=>X(b.open_ms+step).toFixed(2)+\',\'+Y(b.close).toFixed(2)).join(\' \');\n const guides=bs.map(b=>\'<line x1="\'+X(b.open_ms+step)+\'" x2="\'+X(b.open_ms+step)+\'" y1="\'+Y(b.high)+\'" y2="\'+Y(b.low)+\'" stroke="#6c8199" opacity=".35" stroke-width="1"/>\').join(\'\');\n const col=c?.direction===\'DOWN\'?\'#ff9696\':\'#ffcc80\';\n const pivotLine=pts.map(p=>X(p.close_ms).toFixed(2)+\',\'+Y(p.price).toFixed(2)).join(\' \');\n const markers=pts.map((p,i)=>{const px=X(p.close_ms),py=Y(p.price),label=c?(i===0?\'시작\':i+\'파\'):(p.kind===\'H\'?\'고점\':\'저점\');\n  return \'<circle cx="\'+px+\'" cy="\'+py+\'" r="3.2" fill="\'+col+\'"/><text x="\'+Math.max(20,Math.min(310,px))+\'" y="\'+Math.max(13,Math.min(153,py+(p.kind===\'H\'?-9:15)))+\'" text-anchor="middle" font-size="9" fill="\'+col+\'">\'+label+\'</text>\';\n }).join(\'\');\n const active=c?\'<circle cx="\'+X(c.observed_extreme_close_ms)+\'" cy="\'+Y(c.observed_extreme)+\'" r="4.2" fill="none" stroke="#fbbf24" stroke-width="2"/>\':\'\';\n const latestLabel=\'현재 \'+levelPrice533(ref);\n return \'<svg viewBox="0 0 340 182" width="100%" role="img" aria-label="실제 확정봉 종가와 과거 전환점, 최신 종가" style="max-width:560px;background:#101f32;border-radius:10px"><line x1="18" x2="320" y1="\'+Y(ref)+\'" y2="\'+Y(ref)+\'" stroke="#60a5fa" opacity=".36" stroke-dasharray="2 3"/>\'+guides+\'<polyline points="\'+priceLine+\'" fill="none" stroke="#60a5fa" stroke-width="1.8"/>\'+(pts.length>1?\'<polyline points="\'+pivotLine+\'" fill="none" stroke="\'+col+\'" stroke-width="1.4" stroke-dasharray="3 3"/>\':\'\')+markers+active+\'<circle data-current-close="\'+ref+\'" cx="320" cy="\'+Y(ref)+\'" r="4.4" fill="#60a5fa" stroke="white" stroke-width="1.1"/><text x="315" y="14" text-anchor="end" font-size="11" font-weight="bold" fill="#b7dbff">\'+e(latestLabel)+\'</text><text x="18" y="171" font-size="9" fill="#bdcfe0">\'+e(waveTime542(first,f.timeframe))+\'</text><text x="320" y="171" font-size="9" fill="#bdcfe0" text-anchor="end">\'+e(waveTime542(end,f.timeframe))+\'</text></svg>\';\n}\nfunction alignedFrame543(x,tf){\n const root=x.technical_alignment_543||{},a=root.frames?.[tf],w=waveFrame542(x,tf),step={\'5m\':300000,\'15m\':900000,\'30m\':1800000,\'1H\':3600000,\'4H\':14400000,\'1D\':86400000}[tf];\n if(!w||root.version!==\'5.43\'||root.status!==\'AVAILABLE\'||root.symbol!==x.symbol||root.source_exchange!==\'bitget\'||root.as_of_ms!==x.analysis_as_of_ms||root.used_in_score!==false||root.entry_gate_changed!==false||root.order_authorized!==false||root.is_probability!==false||a?.status!==\'AVAILABLE\'||a.timeframe!==tf||a.reference_close_ms!==w.reference_close_ms||a.reference_price!==w.reference_price)return null;\n const same=(a,b)=>a&&b&&[\'open_ms\',\'close_ms\',\'price\',\'kind\',\'confirmed_close_ms\',\'bars_since_pivot\'].every(k=>a[k]===b[k]);\n const p=w.confirmed_points,z=a.fibonacci,last=p.at(-1),prev=p.at(-2),near=(n,v)=>Number.isFinite(n)&&Math.abs(n-v)<=Math.max(1e-12,Math.abs(v)*1e-10);\n if(last?!same(a.latest_turn,last):a.latest_turn!==null)return null;\n if(z?.status===\'AVAILABLE\'){\n  if(!same(z.origin,prev)||!same(z.end,last))return null;\n  const up=prev.kind===\'L\',sign=up?1:-1,range=w.current_range,r=(last.price-w.reference_price)/(last.price-prev.price),origin=up?range.low:range.high,ex=up?range.high:range.low,ratios=[.236,.382,.5,.618,.786];\n  const pos=r<0?\'BEYOND_END\':r===0?\'AT_END\':r<1?\'INSIDE_RANGE\':r===1?\'AT_ORIGIN\':\'BEYOND_ORIGIN\';\n  if(z.direction!==(up?\'UP\':\'DOWN\')||!near(z.current_retracement,r)||z.current_position!==pos||z.origin_status!==((origin-prev.price)*sign<0?\'BROKEN\':origin===prev.price?\'TOUCHED\':\'UNBROKEN\')||z.end_extended!==((ex-last.price)*sign>0)||z.origin_extreme!==origin||z.post_end_extreme!==ex||!Array.isArray(z.levels)||z.levels.length!==5||!z.levels.every((l,i)=>l.ratio===ratios[i]&&near(l.price,last.price-(last.price-prev.price)*l.ratio)))return null;\n }else if(z?.status!==\'UNAVAILABLE\'||(prev&&(last.price-prev.price)*(prev.kind===\'L\'?1:-1)>0))return null;\n if(!Array.isArray(a.divergences)||a.divergences.length!==2)return null;\n const dirs=[];\n for(const [i,kind] of [\'L\',\'H\'].entries()){\n  const d=a.divergences[i],ps=p.filter(p=>p.kind===kind),b=ps.at(-1),c=ps.at(-2),sign=kind===\'L\'?1:-1,dir=sign===1?\'UP\':\'DOWN\';\n  if(d.direction!==dir||!Array.isArray(d.indicators))return null;\n  if(!c){if(d.status!==\'UNAVAILABLE\'||d.indicators.length)return null;continue}\n  const after=w.bars.filter(t=>t.open_ms>b.open_ms),ext=sign===1?Math.min(...after.map(t=>t.low)):Math.max(...after.map(t=>t.high)),breach=(ext-b.price)*sign<0,age=(w.reference_close_ms-b.confirmed_close_ms)/step,dist=(b.open_ms-c.open_ms)/step;\n  if(d.status!==\'AVAILABLE\'||!same(d.prior,c)||!same(d.latest,b)||d.is_latest_turn!==same(b,last)||d.post_pivot_extreme!==ext||d.boundary_status!==(breach?\'BROKEN\':ext===b.price?\'TOUCHED\':\'UNBROKEN\')||d.bars_since_confirmation!==age||d.distance_bars!==dist||d.indicators.length!==2)return null;\n  for(const [j,name] of [\'RSI\',\'MACD\'].entries()){\n   const k=d.indicators[j];if(k.indicator!==name)return null;\n   if(!Number.isFinite(k.prior_value)||!Number.isFinite(k.latest_value)){if(k.status!==\'UNAVAILABLE\')return null;continue}\n   const dp=(b.price-c.price)*sign,di=(k.latest_value-k.prior_value)*sign,typ=dp<0&&di>0?\'REGULAR\':dp>0&&di<0?\'HIDDEN\':null,strong=!!(typ&&Math.abs(dp)/c.price>=.0012&&Math.abs(di)>=(j===0?3:b.price*.0002)&&dist>=5&&dist<=65),status=!typ?\'NOT_OBSERVED\':!strong?\'BELOW_EXISTING_FILTER\':breach?\'BROKEN\':age>17?\'OLDER_THAN_FILTER\':\'UNBROKEN\';\n   if(k.type!==typ||k.status!==status||k.passes_existing_geometry_filter!==strong)return null;\n  }\n  if(d.indicators.some(k=>k.status===\'UNBROKEN\'))dirs.push(dir);\n }\n if(JSON.stringify(a.divergence_directions)!==JSON.stringify(dirs)||a.opposing_evidence!==(dirs.length>1))return null;\n return a;\n}\nfunction balanceFrame544(x,tf){\n const root=x.market_balance_544||{},f=root.frames?.[tf],w=waveFrame542(x,tf),step={\'5m\':300000,\'15m\':900000,\'30m\':1800000,\'1H\':3600000,\'4H\':14400000,\'1D\':86400000}[tf];\n if(!w||!step||root.version!==\'5.44\'||root.status!==\'AVAILABLE\'||root.symbol!==x.symbol||root.source_exchange!==\'bitget\'||root.as_of_ms!==x.analysis_as_of_ms||root.used_in_score!==false||root.entry_gate_changed!==false||root.order_authorized!==false||root.is_probability!==false||f?.status!==\'AVAILABLE\'||f.timeframe!==tf||f.reference_close_ms!==w.reference_close_ms||f.reference_price!==w.reference_price||!Array.isArray(f.windows)||f.windows.length!==2)return null;\n const end=f.reference_close_ms,ref=f.reference_price,dir=v=>v>0?\'UP\':v<0?\'DOWN\':\'FLAT\',near=(a,b,tol=1e-9)=>Number.isFinite(a)&&Number.isFinite(b)&&Math.abs(a-b)<=tol*Math.max(1,Math.abs(b)),round5=n=>Math.round(n*1e5)/1e5,posit=v=>Number.isFinite(v)&&v>0;\n const periods={\'5m\':300000,\'15m\':900000,\'1h\':3600000,\'4h\':14400000,\'1d\':86400000};\n let oiCount=0;\n for(const [i,n] of [1,4].entries()){\n  const c=f.windows[i],a=end-n*step,p=w.bars.find(b=>b.open_ms===a-step)?.close;\n  if(!posit(p)||c.start_ms!==a||c.end_ms!==end||c.price_frame!==tf||c.bar_count!==n||c.end_close!==ref||c.start_close!==p||c.source_exchange!==\'bitget\'||c.used_in_score!==false||c.baseline_bars!==20||!near(c.price_change_pct,round5((ref/p-1)*100))||c.price_direction!==dir(c.price_change_pct)||![\'PRICE_VOLUME_AVAILABLE\',\'ALIGNED_CONTEXT_AVAILABLE\'].includes(c.status))return null;\n  if(c.volume_ratio!==null){\n   if(!posit(c.baseline_volume_mean)||!Number.isFinite(c.interval_volume_mean)||c.interval_volume_mean<0||!near(c.volume_ratio,round5(c.interval_volume_mean/c.baseline_volume_mean))||c.volume_context!==(c.volume_ratio>1?\'ABOVE\':c.volume_ratio<1?\'BELOW\':\'EQUAL\')&&Math.abs(c.interval_volume_mean/c.baseline_volume_mean-1)>1e-5)return null;\n  }else if(c.volume_context!==\'UNKNOWN\')return null;\n  const o=c.oi;\n  if(!o||![\'AVAILABLE\',\'UNAVAILABLE\'].includes(o.status)||o.latest_compatible_end_ms!==null&&(!Number.isSafeInteger(o.latest_compatible_end_ms)||o.latest_compatible_end_ms>end))return null;\n  if(o.status===\'AVAILABLE\'){\n   const e=o.evidence,k=periods[e?.source_period];\n   if(!k||a%k||end%k||e.start_ms!==a||e.end_ms!==end||e.timestamp_kind!==\'COMPLETED_BUCKET_END\'||e.value_kind!==\'LAST_OBSERVATION_WITHIN_BUCKET\'||e.unit!==\'base_coin\'||!posit(e.start_oi)||!Number.isFinite(e.end_oi)||e.end_oi<0||![\'DIRECT\',\'ARCHIVE_SUPPLEMENTED\'].includes(e.source)||!near(e.oi_change_pct,round5((e.end_oi/e.start_oi-1)*100))||c.oi_change_pct!==e.oi_change_pct||c.oi_direction!==dir(e.oi_change_pct)||c.status!==\'ALIGNED_CONTEXT_AVAILABLE\'||o.latest_compatible_end_ms!==end)return null;\n   oiCount++;\n  }else if(o.evidence!==null||c.oi_change_pct!==null||c.oi_direction!==\'UNKNOWN\'||c.status!==\'PRICE_VOLUME_AVAILABLE\'||![\'NO_VERIFIED_SERIES\',\'LATEST_BUCKET_MISSING\',\'EXACT_START_MISSING\',\'BOUNDARY_MISMATCH\',\'ARCHIVE_CONFLICT\',\'CONFLICTING_VERIFIED_SERIES\'].includes(o.reason))return null;\n }\n if(oiCount!==f.oi_available_windows)return null;\n const E=f.ema,M=f.momentum,base=emaFrame539(x,tf),values=E?.values;\n if(!values||!M||![\'AVAILABLE\',\'UNAVAILABLE\'].includes(E.status))return null;\n for(const [k,v] of Object.entries(values)){\n  const b=base?.values?.[k];\n  if(![\'20\',\'50\',\'200\'].includes(k)||!b||base.reference_close_ms!==end||base.reference_price!==ref||v.price!==b.price||v.previous_5bar_price!==b.previous_5bar_price||!posit(v.price)||v.position!==dir(ref-v.price)||!(v.slope_5bar_pct===null&&b.slope_5bar_pct===null)&&!near(v.slope_5bar_pct,b.slope_5bar_pct))return null;\n }\n const a=values[\'20\'],b=values[\'50\'],ed=a&&b&&a.previous_5bar_price!==null?(ref>a.price&&a.price>b.price&&a.price>a.previous_5bar_price?\'UP\':ref<a.price&&a.price<b.price&&a.price<a.previous_5bar_price?\'DOWN\':\'MIXED\'):\'UNKNOWN\';\n if(E.direction!==ed||(E.status===\'AVAILABLE\')!==!!Object.keys(values).length)return null;\n const trend=(v,p,m)=>v>m&&v>p?\'UP\':v<m&&v<p?\'DOWN\':\'MIXED\';\n const last=w.bars.at(-1),prev=w.bars.at(-2),tr=Math.max(last.high-last.low,Math.abs(last.high-prev.close),Math.abs(last.low-prev.close));\n if(![M.rsi14,M.rsi14_prior4].every(v=>Number.isFinite(v)&&v>=0&&v<=100)||![M.macd_histogram,M.macd_histogram_prior4,M.atr14,M.previous_atr14,M.true_range].every(Number.isFinite)||M.atr14<0||M.previous_atr14<0||!near(M.true_range,tr)||!near(M.atr14,(13*M.previous_atr14+tr)/14)||Math.abs(M.atr14-x.structure_427[tf].atr14)>5.01e-9||M.rsi_direction!==trend(M.rsi14,M.rsi14_prior4,50)||M.macd_direction!==trend(M.macd_histogram,M.macd_histogram_prior4,0)||!(M.previous_atr14>0?near(M.range_vs_prior_atr,tr/M.previous_atr14):M.range_vs_prior_atr===null))return null;\n const D={PRICE_4_BARS:f.windows[1].price_direction,EMA_20_50:ed,RSI_14:M.rsi_direction,MACD_HISTOGRAM:M.macd_direction,PRICE_VS_EMA_200:values[\'200\']?.position||\'UNKNOWN\'},ta=alignedFrame543(x,tf);\n if(ta)for(const d of ta.divergences)if(d.is_latest_turn===true&&d.indicators.some(k=>k.status===\'UNBROKEN\'))D[\'LATEST_PIVOT_DIVERGENCE_\'+d.direction]=d.direction;\n if(Object.keys(D).length!==Object.keys(f.directions||{}).length||!Object.entries(D).every(([k,v])=>f.directions[k]===v)||f.opposing_evidence!==(Object.values(D).includes(\'UP\')&&Object.values(D).includes(\'DOWN\')))return null;\n return f;\n}\nfunction marketBalance544(x){\n const tfs=x.mode===\'swing\'?[\'1H\',\'4H\',\'1D\']:[\'5m\',\'15m\',\'30m\',\'1H\'],primary=x.mode===\'swing\'?\'1H\':\'15m\',label={PRICE_4_BARS:\'최근 4봉 가격\',EMA_20_50:\'단기 EMA\',RSI_14:\'RSI 흐름\',MACD_HISTOGRAM:\'MACD 힘\',PRICE_VS_EMA_200:\'EMA200 위·아래\',LATEST_PIVOT_DIVERGENCE_UP:\'최신 저점 다이버전스\',LATEST_PIVOT_DIVERGENCE_DOWN:\'최신 고점 다이버전스\'},pct=v=>Number.isFinite(v)?(v>0?\'+\':\'\')+v.toFixed(3)+\'%\':\'미확인\';\n const cards=tfs.map(tf=>{\n  const f=balanceFrame544(x,tf),name=emaFrameName539(tf);\n  if(!f)return \'<p><b>\'+name+\'</b> · 동일 최신 확정봉 분석 자료 미확인</p>\';\n  const ups=Object.keys(f.directions).filter(k=>f.directions[k]===\'UP\').map(k=>label[k]),downs=Object.keys(f.directions).filter(k=>f.directions[k]===\'DOWN\').map(k=>label[k]);\n  const brief=f.opposing_evidence?\'상승·하락 근거가 함께 있어요\':ups.length?\'상승 쪽 기술적 단서가 있어요\':downs.length?\'하락 쪽 기술적 단서가 있어요\':\'뚜렷한 방향 근거가 부족해요\';\n  const rows=f.windows.map((c,i)=>{\n   const o=c.oi,ev=o.evidence,vol=c.volume_ratio===null?\'직전 20봉 비교 자료 부족\':c.volume_ratio.toFixed(2)+\'배 (\'+(c.volume_context===\'ABOVE\'?\'많음\':c.volume_context===\'BELOW\'?\'적음\':\'비슷함\')+\')\';\n   const reason={NO_VERIFIED_SERIES:\'검증된 OI 자료 없음\',LATEST_BUCKET_MISSING:\'최신 봉에 맞는 OI가 아직 없음\',EXACT_START_MISSING:\'비교 시작 시각의 OI 없음\',BOUNDARY_MISMATCH:\'시간 기준이 다름\',ARCHIVE_CONFLICT:\'직접·보관 OI가 달라 보완하지 않음\',CONFLICTING_VERIFIED_SERIES:\'시간대별 OI가 달라 판단 보류\'}[o.reason];\n   const oi=o.status===\'AVAILABLE\'?pct(ev.oi_change_pct)+\' (\'+(ev.source===\'DIRECT\'?\'직접 조회\':\'보관 자료 보완\')+\' · \'+ev.source_period+\')\':reason+(o.latest_compatible_end_ms!==null?\' · 마지막 확인 \'+e(waveTime542(o.latest_compatible_end_ms,tf)):\'\');\n   const interpretation=ev?(c.price_change_pct>0&&ev.oi_change_pct>0?\'가격 상승과 미결제 규모 증가가 함께 나타났어요.\':c.price_change_pct>0&&ev.oi_change_pct<0?\'가격은 올랐지만 미결제 규모는 줄었어요.\':c.price_change_pct<0&&ev.oi_change_pct>0?\'가격은 내려가고 미결제 규모는 늘었어요.\':c.price_change_pct<0&&ev.oi_change_pct<0?\'가격과 미결제 규모가 함께 감소했어요.\':\'가격 또는 OI 변화가 크지 않아요.\'):\'현재 가격과 정확히 같은 구간의 OI를 비교할 수 없어요.\';\n   return \'<p><b>최근 \'+(i===0?\'1\':\'4\')+\'봉</b> · 가격 \'+pct(c.price_change_pct)+\' · 거래량 \'+vol+\'<br>OI \'+oi+\'<br><small>\'+interpretation+\'</small></p>\';\n  }).join(\'\');\n  const ema=f.ema.values,m=f.momentum,emaText=Object.entries(ema).map(([k,v])=>\'EMA\'+k+\' \'+(v.position===\'UP\'?\'위\':v.position===\'DOWN\'?\'아래\':\'같음\')+\' (\'+levelPrice533(v.price)+\')\').join(\' · \')||\'EMA 자료 미확인\';\n  const atr=m.range_vs_prior_atr===null?\'변동폭 비교 자료 부족\':\'최근 봉 실제 변동폭은 직전 평균 변동폭(ATR14)의 \'+m.range_vs_prior_atr.toFixed(2)+\'배예요.\';\n  const details=\'<p data-balance-close="\'+f.reference_price+\'">최신 확정봉 \'+levelPrice533(f.reference_price)+\' USDT · \'+e(waveTime542(f.reference_close_ms,tf))+\'</p><p><b>상승 근거:</b> \'+(ups.join(\' · \')||\'뚜렷한 상승 단서 없음\')+\'</p><p><b>하락 근거:</b> \'+(downs.join(\' · \')||\'뚜렷한 하락 단서 없음\')+\'</p>\'+rows+\'<p>\'+emaText+\'</p><p>RSI \'+m.rsi14.toFixed(1)+\' (4봉 전 \'+m.rsi14_prior4.toFixed(1)+\') · MACD 막대 \'+(m.macd_histogram>0?\'양수\':m.macd_histogram<0?\'음수\':\'0\')+\' · \'+(m.macd_histogram>m.macd_histogram_prior4?\'4봉 전보다 증가\':m.macd_histogram<m.macd_histogram_prior4?\'4봉 전보다 감소\':\'변화 없음\')+\'</p><p>\'+atr+\'</p>\';\n  return \'<details \'+(tf===primary?\'open\':\'\')+\'><summary><b>\'+name+\' · \'+brief+\'</b></summary>\'+details+\'</details>\';\n }).join(\'\');\n return \'<section class="section"><h3>상승·하락 근거 함께 보기</h3>\'+cards+\'<small>시간봉마다 최신 마감 시각을 별도로 확인해요. OI의 증감은 롱·숏의 어느 쪽이 늘었는지 말해주지 않으며 거래량·ATR은 방향 자체가 아니에요. 점수·진입 조건은 변경하지 않아요.</small></section>\';\n}\n\nfunction technicalAlignment543(x){\n const tfs=x.mode===\'swing\'?[\'1H\',\'4H\',\'1D\']:[\'5m\',\'15m\',\'30m\',\'1H\'],price=p=>levelPrice533(p)+\' USDT\',time=(p,t)=>e(waveTime542(p,t));\n const cards=tfs.map(tf=>{\n  const a=alignedFrame543(x,tf),name=emaFrameName539(tf);\n  if(!a)return \'<p><b>\'+name+\'</b> · 동일 확정봉 기준 자료 확인 불가</p>\';\n  const z=a.fibonacci,summary=z.status===\'AVAILABLE\'?(z.direction===\'UP\'?\'최근 확정 상승 구간\':\'최근 확정 하락 구간\'):\'되돌림 기준 미확정\';\n  let fib=\'<p>피보나치 · 확정된 전환점 두 개가 필요해요.</p>\';\n  if(z.status===\'AVAILABLE\'){\n   const ratio=z.current_retracement,desc=ratio<0?\'기존 끝점을 넘어선 종가\':ratio>1?\'기존 시작점을 넘어선 종가\':\'기존 구간의 \'+(ratio*100).toFixed(1)+\'% 되돌림\';\n   const notice=z.origin_status===\'BROKEN\'?\'기존 시작점 이탈 · 기존 구간을 현재 지지·저항으로 해석하지 마세요.\':z.origin_status===\'TOUCHED\'?\'기존 시작점 재접촉 · 추가 확인 필요.\':\'시작점 이탈은 관측되지 않았어요.\';\n   const extension=z.end_extended?\' 새 극값 \'+price(z.post_end_extreme)+\' 관측 · 새 전환점 미확정.\':\'\';\n   fib=\'<p><b>피보나치 · \'+summary+\'</b> \'+price(z.origin.price)+\' → \'+price(z.end.price)+\'</p><small>기준 봉 마감 \'+time(z.origin.close_ms,tf)+\' → \'+time(z.end.close_ms,tf)+\'</small><p>\'+desc+\' · \'+notice+extension+\'</p><p>\'+z.levels.map(l=>((l.ratio*100).toFixed(1)+\'% \'+price(l.price))).join(\' · \')+\'</p><small>과거 확정 구간의 되돌림 참고 가격이며 매수·매도 목표나 강한 지지선 확정값이 아니에요.</small>\';\n  }\n  const div=a.divergences.map(d=>{\n   const side=d.direction===\'UP\'?\'상승\':\'하락\',label=d.direction===\'UP\'?\'저점\':\'고점\';\n   if(d.status!==\'AVAILABLE\')return \'<p>\'+side+\' 다이버전스 · 비교할 확정 \'+label+\' 두 개 부족</p>\';\n   const evidence=d.indicators.map(k=>{\n    const state={UNBROKEN:\'기존 기준 충족 · 기준점 미이탈\',BROKEN:\'기준점 이탈 · 무효\',OLDER_THAN_FILTER:\'오래된 신호 · 현재 기준 밖\',BELOW_EXISTING_FILTER:\'움직임 약함 또는 간격 기준 밖\',NOT_OBSERVED:\'다이버전스 없음\',UNAVAILABLE:\'지표 자료 부족\'}[k.status];\n    const kind=k.type===\'REGULAR\'?\'일반 \'+side+\' 반전 단서\':k.type===\'HIDDEN\'?\'숨은 \'+side+\' 추세 지속 단서\':\'\';\n    const scale=k.indicator===\'RSI\'?v=>v.toFixed(2):v=>Number(v.toPrecision(5)).toString();\n    const vals=Number.isFinite(k.prior_value)&&Number.isFinite(k.latest_value)?\' (\'+scale(k.prior_value)+\' → \'+scale(k.latest_value)+\')\':\'\';\n    return \'<li><b>\'+k.indicator+(k.indicator===\'MACD\'?\'선\':\'\')+\'</b>\'+vals+\' · \'+(kind?kind+\' · \':\'\')+state+\'</li>\';\n   }).join(\'\');\n   return \'<p><b>\'+side+\' 단서 · \'+label+\' \'+price(d.prior.price)+\' → \'+price(d.latest.price)+\'</b></p><small>\'+time(d.prior.close_ms,tf)+\' → \'+time(d.latest.close_ms,tf)+\' · 확인 후 \'+d.bars_since_confirmation+\'봉 · \'+(d.is_latest_turn?\'최신 전환점\':\'이전 전환점\')+\'</small><ul>\'+evidence+\'</ul>\';\n  }).join(\'\');\n  const conflict=a.opposing_evidence?\'상승과 하락 단서가 함께 있어요. 한 방향으로 결론 내리지 않아요.\':a.divergence_directions.length?\'기존 필터를 통과한 \'+(a.divergence_directions[0]===\'UP\'?\'상승\':\'하락\')+\' 단서가 있어요. 반전 확정은 아니에요.\':\'현재 기존 필터를 통과한 미이탈 다이버전스는 확인되지 않았어요.\';\n  return \'<details \'+(tf===(x.mode===\'swing\'?\'1H\':\'15m\')?\'open\':\'\')+\'><summary><b>\'+name+\' · \'+summary+\'</b></summary><p data-aligned-close="\'+a.reference_price+\'">최신 확정봉 \'+price(a.reference_price)+\' · \'+time(a.reference_close_ms,tf)+\'</p>\'+fib+\'<p><b>RSI·MACD · \'+conflict+\'</b></p>\'+div+\'</details>\';\n }).join(\'\');\n return \'<section class="section"><h3>기술적 분석 · 같은 전환점으로 비교</h3>\'+cards+\'<small>각 시간봉별 확정봉 기준. 과거 전환점과 새로 관측된 극값을 구분하며, 기존 RSI·MACD 필터를 사용해요. 종합점수·진입 조건에는 반영하지 않아요.</small></section>\';\n}\n\nfunction swingContextData555(x){\n const r=x.swing_context_555||{},ts=[\'1H\',\'4H\',\'1D\'],hour=3600000,steps={\'1H\':hour,\'4H\':4*hour,\'1D\':24*hour},known=[\'UP\',\'DOWN\'],pos=v=>Number.isFinite(v)&&v>0,dir=(a,b)=>a>b?\'UP\':a<b?\'DOWN\':\'FLAT\';\n if(x.mode!==\'swing\'||r.mode!==\'swing\'||r.version!==\'5.55\'||![\'AVAILABLE\',\'PARTIAL\'].includes(r.status)||r.symbol!==x.symbol||r.source_exchange!==\'bitget\'||r.as_of_ms!==x.analysis_as_of_ms||!Number.isSafeInteger(r.as_of_ms)||r.lookback!==260||r.used_in_score!==false||r.entry_gate_changed!==false||r.order_authorized!==false||r.performance_validated!==false||r.is_probability!==false)return null;\n const rel=(a,b)=>!known.includes(a)||!known.includes(b)?([a,b].includes(\'UNAVAILABLE\')?\'UNAVAILABLE\':\'NEUTRAL\'):(a===b?\'ALIGNED\':\'OPPOSED\');\n const ds=[];\n for(const tf of ts){\n  const f=r.frames?.[tf],step=steps[tf],off=tf===\'1D\'?16*hour:0,end=Math.floor((r.as_of_ms-off)/step)*step+off;\n  if(!f||f.timeframe!==tf||f.reference_close_ms!==end||!Number.isSafeInteger(f.closed_count)||f.closed_count<0)return null;\n  if(f.status===\'AVAILABLE\'){\n   const s=x.structure_427?.[tf];\n   if(f.reason!==null||f.closed_count<260||f.first_open_ms!==end-260*step||!pos(f.ema20)||!pos(f.ema50)||!pos(f.reference_price)||f.ema_direction!==dir(f.ema20,f.ema50)||s?.status!==\'OK\'||s.last_closed_time+step!==end||s.last_closed_price!==f.reference_price)return null;\n  }else if(f.status!==\'UNAVAILABLE\'||![\'CANDLE_UNVERIFIED\',\'PARENT_CHILD_UNVERIFIED\',\'INSUFFICIENT_260_CLOSED_BARS\'].includes(f.reason)||f.ema_direction!==\'UNAVAILABLE\'||f.ema20!==null||f.ema50!==null||f.reference_price!==null||f.first_open_ms!==null)return null;\n  ds.push(f.ema_direction);\n }\n const p=r.prior4_price,end=Math.floor(r.as_of_ms/hour)*hour,ref=x.analysis_reference_price;\n if(!p||p.status!==\'AVAILABLE\'||p.bar_count!==4||p.first_open_ms!==end-4*hour||p.end_close_ms!==end||!pos(p.first_open_price)||!pos(p.last_close_price)||p.last_close_price!==ref||p.direction!==dir(p.last_close_price,p.first_open_price)||!Number.isFinite(p.change_pct)||Math.abs(p.change_pct-(p.last_close_price/p.first_open_price-1)*100)>1e-8)return null;\n const state=ds.includes(\'UNAVAILABLE\')?\'UNAVAILABLE\':ds.every(d=>d===ds[0])&&known.includes(ds[0])?\'ALIGNED\':known.every(d=>ds.includes(d))?\'OPPOSED\':\'NEUTRAL\';\n const cand={LONG:\'UP\',SHORT:\'DOWN\'}[x.technical_side]||\'UNAVAILABLE\',conf=ts.filter((t,i)=>rel(cand,ds[i])===\'OPPOSED\');\n if(rel(cand,p.direction)===\'OPPOSED\')conf.push(\'PRIOR4_PRICE\');\n if(r.status!==(ds.includes(\'UNAVAILABLE\')?\'PARTIAL\':\'AVAILABLE\')||r.ema_alignment!==state||r.price_vs_1h_ema!==rel(ds[0],p.direction)||r.candidate_direction!==cand||!Array.isArray(r.candidate_conflicts)||r.candidate_conflicts.join(\'|\')!==conf.join(\'|\'))return null;\n return r;\n}\nfunction swingContext555(x){\n if(x.mode!==\'swing\')return \'\';\n const r=swingContextData555(x),header=\'<div class="section" style="margin:8px 0;padding:10px;border:1px solid #38506d;border-radius:10px"><b>스윙 방향 교차 점검</b>\';\n if(!r)return header+\'<p>확정봉 근거 확인 불가 · 방향 일치 여부를 단정하지 않아요.</p></div>\';\n const ts=[\'1H\',\'4H\',\'1D\'],name={\'1H\':\'1시간\',\'4H\':\'4시간\',\'1D\':\'일봉\',PRIOR4_PRICE:\'최근 4시간 가격\'},label={UP:\'상승\',DOWN:\'하락\',FLAT:\'보합\',UNAVAILABLE:\'자료 부족\'},p=r.prior4_price;\n const direction=ts.map(tf=>name[tf]+\' EMA \'+label[r.frames[tf].ema_direction]).join(\' · \');\n const pct=(p.change_pct>0?\'+\':\'\')+p.change_pct.toFixed(Math.abs(p.change_pct)<.01?4:2)+\'%\';\n const notes=[];\n if(r.ema_alignment===\'OPPOSED\')notes.push(\'시간봉 EMA 방향이 서로 달라요.\');\n else if(r.ema_alignment===\'ALIGNED\')notes.push(\'세 시간봉 EMA 방향 일치 (상승·하락 보장 아님).\');\n else if(r.ema_alignment===\'UNAVAILABLE\')notes.push(\'일부 시간봉 자료가 부족하거나 일치하지 않아 전체 방향을 확인할 수 없어요.\');\n else notes.push(\'EMA 방향이 중립 또는 혼조예요.\');\n if(r.price_vs_1h_ema===\'OPPOSED\')notes.push(\'최근 실제 가격 움직임과 1시간 EMA 방향이 반대예요.\');\n if(r.candidate_conflicts.length)notes.push(\'현재 기술적 후보와 반대인 근거: \'+r.candidate_conflicts.map(t=>name[t]).join(\', \')+\'.\');\n const warning=r.ema_alignment===\'OPPOSED\'||r.price_vs_1h_ema===\'OPPOSED\'||r.candidate_conflicts.length;\n const times=ts.map(t=>name[t]+\' \'+waveTime542(r.frames[t].reference_close_ms,t)+\' 마감\').join(\' · \');\n return header+\'<p>\'+direction+\'</p><p>직전 4시간 실제 가격 <b>\'+label[p.direction]+\' (\'+pct+\')</b></p><p style="\'+(warning?\'color:#ffd28a\':\'\')+\'">\'+notes.join(\' \')+\'</p><small>\'+times+\' (한국시간). EMA20/50은 정확히 260개 확정봉 기준이며, 최근 가격 방향은 과거 움직임이에요. 점수·진입 조건·승률 추정에 반영하지 않아요.</small></div>\';\n}\n\nfunction waveValidityFrame553(x,tf){\n const r=x.wave_validity_553||{},f=r.frames?.[tf],s=x.structure_427?.[tf],hour=3600000,step={\'4H\':4*hour,\'1D\':24*hour}[tf],off=tf===\'1D\'?16*hour:0;\n if(!step||x.mode!==\'swing\'||r.version!==\'5.53\'||r.status!==\'AVAILABLE\'||r.symbol!==x.symbol||r.source_exchange!==\'bitget\'||r.mode!==\'swing\'||r.as_of_ms!==x.analysis_as_of_ms||!Number.isSafeInteger(r.as_of_ms)||r.used_in_score!==false||r.entry_gate_changed!==false||r.order_authorized!==false||r.performance_validated!==false||!f||f.status!==\'AVAILABLE\'||f.timeframe!==tf||f.reason!==null||s?.status!==\'OK\'||s.timeframe!==tf)return null;\n const end=Math.floor((r.as_of_ms-off)/step)*step+off,latest=Math.floor(r.as_of_ms/hour)*hour,n=(latest-end)/hour;\n if(f.reference_close_ms!==end||s.last_closed_time+step!==end||f.child_reference_close_ms!==latest||f.expected_child_bars!==n||f.checked_child_bars!==n||!Array.isArray(f.candidates))return null;\n const candidates=[...(s.wave?.alternatives||[]).map(c=>({kind:\'IMPULSE\',c})),...(s.pullback_wave_candidates||[]).map(c=>({kind:\'PULLBACK\',c}))];\n if(candidates.length!==f.candidates.length)return null;\n const pos=p=>Number.isFinite(p)&&p>0;\n for(let i=0;i<candidates.length;i++){\n  const {kind,c}=candidates[i],v=f.candidates[i],pull=kind===\'PULLBACK\',up=c.direction===\'UP\',origin=c.structural_invalidation,trigger=pull?origin:c.active_leg_invalidation,ext=pull?c.pivot_prices?.at(-1):null,known=pull?c.known_at_ms:c.last_pivot_confirmed_close_ms;\n  if(!v||v.kind!==kind||v.wave!==c.wave||v.direction!==c.direction||![\'UP\',\'DOWN\'].includes(v.direction)||v.known_at_ms!==known||!Number.isSafeInteger(known)||known>end||!pos(trigger)||!pos(origin)||v.trigger_level!==trigger||v.structural_level!==origin||v.wave_end!==ext||(pull&&!pos(ext)))return null;\n  const good=(hit,level,extend=false)=>hit===null||(level!==null&&hit&&hit.level===level&&pos(hit.observed_price)&&Number.isSafeInteger(hit.close_ms)&&hit.close_ms>end&&hit.close_ms<=latest&&hit.close_ms%hour===0&&(extend?(up?hit.observed_price>level:hit.observed_price<level):(up?hit.observed_price<=level:hit.observed_price>=level)));\n  if(!good(v.first_trigger_touch,trigger)||!good(v.first_structural_touch,origin)||!good(v.first_end_extension,ext,true))return null;\n  const state=v.first_trigger_touch?\'BROKEN_ORIGIN\':v.first_end_extension?\'EXTENDED_PAST_END\':n?\'ACTIVE_HYPOTHESIS\':\'NO_NEWER_CLOSED_1H\';\n  if(v.state!==state||v.same_candle_both!==Boolean(v.first_trigger_touch&&v.first_end_extension&&v.first_trigger_touch.close_ms===v.first_end_extension.close_ms))return null;\n }\n return f;\n}\nfunction waveValidity553(x,tf){\n if(x.mode!==\'swing\'||![\'4H\',\'1D\'].includes(tf))return \'\';\n const f=waveValidityFrame553(x,tf),name=tf===\'4H\'?\'4시간봉\':\'일봉\',prefix=\'<div class="section"><b>\'+name+\' 파동 · 최신 1시간봉 재확인</b>\';\n if(!f)return prefix+\'<p>자료 확인 불가 · 현재 파동의 유효성을 단정하지 않아요.</p></div>\';\n const price=p=>levelPrice533(p)+\' USDT\',time=t=>waveTime542(t,\'1H\');\n const rows=f.candidates.map(v=>{\n  const pull=v.kind===\'PULLBACK\',tag=(v.direction===\'UP\'?\'상승\':\'하락\')+\' \'+v.wave+\'파 \'+(pull?\'눌림목\':\'진행\')+\' 후보\',hit=v.first_trigger_touch,ext=v.first_end_extension;\n  let msg=\'\';\n  if(v.state===\'BROKEN_ORIGIN\')msg=\'무효화 기준 도달 · \'+price(v.trigger_level)+\' / 실제 \'+price(hit.observed_price)+\' (\'+time(hit.close_ms)+\')\';\n  else if(v.state===\'EXTENDED_PAST_END\')msg=\'기존 눌림목 범위 벗어남 · 파동 끝 \'+price(v.wave_end)+\' / 실제 \'+price(ext.observed_price)+\' (\'+time(ext.close_ms)+\')\';\n  else if(v.state===\'NO_NEWER_CLOSED_1H\')msg=\'상위봉 마감 이후 추가 확정 1시간봉 없음\';\n  else msg=\'아직 무효화 기준에 닿지 않음 · 가설 유지(확정 아님)\';\n  if(!pull&&v.first_structural_touch)msg+=\' · 전체 구조 기준도 도달\';\n  if(hit&&ext)msg+=v.same_candle_both?\' · 같은 봉에서 두 기준 모두 도달(순서 미확인)\':\' · 파동 끝도 돌파\';\n  return \'<p style="\'+([\'BROKEN_ORIGIN\',\'EXTENDED_PAST_END\'].includes(v.state)?\'color:#ffd28a\':\'\')+\'"><b>\'+tag+\'</b> · \'+msg+\'</p>\';\n }).join(\'\');\n return prefix+\'<p><small>상위봉 마감 이후 1시간 확정봉 \'+f.checked_child_bars+\'개 · 한국시간 \'+time(f.child_reference_close_ms)+\'까지</small></p>\'+(rows||\'<p>현재 2·3·4·5파 후보 없음</p>\')+\'<small>진행 중인 봉 제외. 무효화 미발생은 방향 예측이나 매수·매도 근거가 아니에요.</small></div>\';\n}\n\nfunction waveTimeline542(x){\n const tfs=x.mode===\'swing\'?[\'1H\',\'4H\',\'1D\']:[\'5m\',\'15m\',\'30m\',\'1H\'],trends=x.timeframe_trends||{};\n const price=p=>levelPrice533(p)+\' USDT\',time=(p,tf)=>e(waveTime542(p,tf));\n const cards=tfs.map(tf=>{\n  const f=waveFrame542(x,tf),name=emaFrameName539(tf);\n  const validity=waveValidity553(x,tf);\n  if(!f)return validity+\'<p><b>\'+name+\'</b> · 최신 확정봉과 연결되는 파동 그래프 미확인</p>\';\n  const last=f.confirmed_points.at(-1),r=f.current_range;\n  const head=validity+\'<p><b>\'+name+\' · 최신 확정봉 \'+price(f.reference_price)+\'</b><br><small>한국시간 \'+time(f.reference_close_ms,tf)+\' 마감 · 실시간 호가와 다를 수 있어요.</small></p>\';\n  const history=last?\'<p>마지막 확정 \'+(last.kind===\'H\'?\'고점\':\'저점\')+\': \'+price(last.price)+\' (\'+time(last.close_ms,tf)+\') · \'+last.bars_since_pivot+\'봉 전</p>\':\'<p>확정 전환점 미확인</p>\';\n  const rangeText=r?\'<p>그 이후 실제 확정봉 최고가 \'+price(r.high)+\' · 최저가 \'+price(r.low)+\'</p>\':\'\';\n  if(!f.candidates.length)return \'<div class="section">\'+head+\'<p><b>현재 파동 번호 미확정</b> · 추세 \'+({UP:\'상승\',DOWN:\'하락\'}[trends[tf]]||\'혼조·미확인\')+\'</p>\'+waveGraph542(f,null)+history+rangeText+\'<small>최근 64개 확정봉 종가(파란선)와 확인된 고점·저점(점선). 억지로 파동 번호를 붙이지 않아요.</small></div>\';\n  const rows=f.candidates.map(c=>{\n   const a=x.structure_427[tf].wave.alternatives.find(a=>a.wave===c.wave&&a.direction===c.direction),up=c.direction===\'UP\',cross=waveValidityFrame553(x,tf),upper=x.mode===\'swing\'&&[\'4H\',\'1D\'].includes(tf),cv=cross?.candidates.find(v=>v.kind===\'IMPULSE\'&&v.wave===c.wave&&v.direction===c.direction),goal=upper&&(!cv||cv.state===\'BROKEN_ORIGIN\')?null:(a.future_targets||[]).find(t=>Number.isFinite(t.price)&&t.price>0&&(t.price-f.reference_price)*(up?1:-1)>0);\n   const labels=c.points.map((p,i)=>\'<tr><td>\'+(i===0?\'시작 후보\':i+\'파 종료 후보\')+\'</td><td>\'+price(p.price)+\'</td><td>\'+time(p.close_ms,tf)+\'<br><small>확인 \'+time(p.confirmed_close_ms,tf)+\'</small></td></tr>\').join(\'\');\n   const extremeText=c.observed_extreme_age_bars<3?\'극값 이후 확정봉 3개가 아직 지나지 않았어요.\':\'현재 마지막 확정 전환점 이후 관측된 극값이며, 새 파동 종료점은 확인되지 않았어요.\';\n   const pct=c.latest_to_extreme_pct,move=Math.abs(pct)<1e-9?\'극값과 현재 종가가 같아요.\':\'극값 대비 최신 종가 \'+(pct>0?\'+\':\'\')+pct.toFixed(2)+\'% · \'+(up?\'고가에서 밀림\':\'저가에서 반등\')+\'.\';\n   const legs=(a.flow_validation?.oi_legs||[]).map((leg,i)=>\'<li>\'+(i+1)+\'파 후보 구간 · \'+e(marketFlowText517(leg.market_context_517))+\'</li>\').join(\'\');\n   const conflict=[\'UP\',\'DOWN\'].includes(trends[tf])&&trends[tf]!==c.direction?\'<p class="warning">같은 시간봉 추세와 파동 후보 방향이 달라요. 조정인지 추세 전환인지는 미확정이에요.</p>\':\'\';\n   return \'<div style="margin:12px 0"><p><b>\'+(up?\'상승\':\'하락\')+\' \'+c.wave+\'파 진행 후보</b> · 종료 미확정</p>\'+conflict+waveGraph542(f,c)+\'<small>파란 실선: 실제 종가 · 점선: 과거 전환점 연결 · 동그라미: 진행 후보 구간 관측 극값 (종료점 아님)</small><p><b>현재 \'+c.wave+\'파 후보 구간 관측 \'+(up?\'최고가\':\'최저가\')+\': \'+price(c.observed_extreme)+\'</b> (\'+time(c.observed_extreme_close_ms,tf)+\')</p><p>\'+e(move)+\' \'+e(extremeText)+\'</p><table class="prices"><tr><th>파동 후보</th><th>실제 가격</th><th>봉 마감·확인 시각</th></tr>\'+labels+\'<tr><td><b>진행 중 · 최신 종가</b></td><td><b>\'+price(f.reference_price)+\'</b></td><td>\'+time(f.reference_close_ms,tf)+\'</td></tr></table><p>현재 파동 해석 재검토 가격: \'+price(c.active_leg_invalidation)+\' · 전체 구조 무효화 \'+price(c.structural_invalidation)+\'</p><p>조건부 피보나치 참고 목표: \'+(goal?price(goal.price):upper&&(!cv||cv.state===\'BROKEN_ORIGIN\')?\'상위봉 파동 재확인 필요\':\'미확인\')+\' (그래프의 실제 가격과 별도)</p>\'+(legs?\'<details><summary>과거 완료 후보 구간의 가격·OI·거래량</summary><ul>\'+legs+\'</ul></details>\':\'\')+\'</div>\';\n  }).join(\'\');\n  return \'<div class="section">\'+head+rows+(f.candidates.length>1?\'<p>여러 해석이 가능해요. 단일 파동 번호로 확정하지 않아요.</p>\':\'\')+\'</div>\';\n }).join(\'\');\n return \'<section class="section"><h3>엘리엇 파동 · 최신 확정봉 기준</h3>\'+cards+\'<small>파동 번호는 확정 전환점에 대한 가설이에요. 과거 후보 가격을 현재 종가로 바꾸지 않고 최신 움직임을 별도 표시해요. 확정봉 기준이며 점수·진입 조건은 변경하지 않아요.</small></section>\';\n}\n\nfunction easyWave514(x){return waveTimeline542(x)+technicalAlignment543(x);}\n\nfunction overview514(x,plan,entryPlanShown){\n const r=x.reversal_path_514||{}, good=v=>Number.isFinite(v)&&v>0, fmt=v=>good(v)?n(v,6):\'미확인\';\n const hist=(r.history||[]).map(h=>h.price), ref=r.reference_price;\n const zones=(r.paths||[]).flatMap(p=>(p.zones||[]).slice(0,3).map((z,i)=>({...z,dir:p.direction,rank:i+1}))).filter(z=>good(z.low)&&good(z.high)&&z.low<=z.high&&good(z.center)&&z.center>=z.low&&z.center<=z.high&&((z.dir===\'UP\'&&z.low>ref)||(z.dir===\'DOWN\'&&z.high<ref)));\n const score=(v,label,color)=>\'<div style="flex:1;min-width:0"><b>\'+label+\' \'+(Number.isFinite(v)?n(v,0):\'미확인\')+\'</b><div style="height:8px;background:#415b77;border-radius:8px"><div style="height:8px;border-radius:8px;background:\'+color+\';width:\'+(Number.isFinite(v)?Math.max(0,Math.min(100,v)):0)+\'%"></div></div></div>\';\n const bars=\'<div style="display:flex;gap:16px">\'+score(x.long_score,\'기술적 롱\',\'#22c55e\')+score(x.short_score,\'기술적 숏\',\'#ef4444\')+\'</div>\';\n if(r.status!==\'AVAILABLE\'||!good(ref)||hist.length<2||!hist.every(good))return \'<section class="section"><h3>시장 한눈에 보기</h3>\'+bars+\'<p>가격 차트 자료 부족</p></section>\';\n const planLevels=[[\'1차 목표\',plan?.tp1],[\'2차 목표\',plan?.tp2],[\'손절 기준\',plan?.stop]].filter(a=>good(a[1]));\n const planText=planLevels.length?\'<p><b>\'+(entryPlanShown?\'진입 계획\':\'기술적 참고 가격\')+\'</b> · \'+planLevels.map(a=>a[0]+\' \'+fmt(a[1])).join(\' / \')+\'</p>\':\'\';\n const vals=[...hist,ref,...zones.flatMap(z=>[z.low,z.high])],lo=Math.min(...vals),hi=Math.max(...vals),span=hi-lo||ref*.01;\n const y=v=>20+(hi-v)/span*210;\n const line=hist.map((v,i)=>(i?\'L\':\'M\')+(8+172*i/(hist.length-1))+\' \'+y(v)).join(\' \');\n const bands=zones.map(z=>\'<rect x="8" y="\'+y(z.high)+\'" width="240" height="\'+Math.max(1,y(z.low)-y(z.high))+\'" fill="\'+(z.dir===\'UP\'?\'#dba532\':\'#22c55e\')+\'" opacity=".16"/><path d="M8 \'+y(z.center)+\'H248" stroke="\'+(z.dir===\'UP\'?\'#dba532\':\'#22c55e\')+\'" stroke-dasharray="4 4"/>\').join(\'\');\n const paths=[\'UP\',\'DOWN\'].map(dir=>{const zs=zones.filter(z=>z.dir===dir).sort((a,b)=>dir===\'UP\'?a.center-b.center:b.center-a.center);return zs.length?\'<path d="M180 \'+y(hist[hist.length-1])+\' \'+zs.map((z,i)=>\'L\'+(202+i*22)+\' \'+y(z.center)).join(\' \')+\'" fill="none" stroke="\'+(dir===\'UP\'?\'#22c55e\':\'#ef4444\')+\'" stroke-width="2" stroke-dasharray="5 4"/>\':\'\';}).join(\'\');\n const labels=[...zones].sort((a,b)=>y(a.center)-y(b.center)).map(z=>({z,py:y(z.center)}));\n labels.forEach((a,i)=>a.ly=Math.max(a.py,i?labels[i-1].ly+29:14));\n if(labels.length&&labels[labels.length-1].ly>232){const shift=labels[labels.length-1].ly-232;labels.forEach(a=>a.ly-=shift);}\n const planSvg=planLevels.filter(a=>a[1]>=lo&&a[1]<=hi).map(([label,v])=>\'<path d="M8 \'+y(v)+\'H180" stroke="\'+(label===\'손절 기준\'?\'#ef4444\':\'#60a5fa\')+\'" stroke-dasharray="2 4"/><text x="10" y="\'+Math.max(10,y(v)-3)+\'" font-size="9" fill="currentColor">\'+label+\'</text>\').join(\'\');\n const labelSvg=labels.map(({z,py,ly})=>\'<path d="M248 \'+py+\' L258 \'+ly+\'" stroke="currentColor" opacity=".5"/><text x="262" y="\'+(ly-2)+\'" font-size="10" fill="currentColor">\'+z.rank+\'차 \'+(z.dir===\'UP\'?\'저항\':\'지지\')+\'</text><text x="262" y="\'+(ly+10)+\'" font-size="10" fill="currentColor">\'+fmt(z.center)+\'</text>\').join(\'\');\n const list=zones.map(z=>\'<div style="display:flex;justify-content:space-between;gap:8px"><span>\'+z.rank+\'차 \'+(z.dir===\'UP\'?\'저항\':\'지지\')+\'</span><b>\'+fmt(z.low)+\' ~ \'+fmt(z.high)+\'</b></div>\').join(\'\');\n const up=zones.filter(z=>z.dir===\'UP\').sort((a,b)=>a.low-b.low)[0],down=zones.filter(z=>z.dir===\'DOWN\').sort((a,b)=>b.high-a.high)[0];\n return \'<section class="section"><h3>시장 한눈에 보기</h3><p>확정봉 기준 \'+fmt(ref)+\' USDT · \'+e(r.history_timeframe||\'\')+\'</p>\'+bars+\'<svg viewBox="0 0 370 250" width="100%" role="img" aria-label="실제 종가와 양방향 조건부 대응 구간">\'+bands+\'<path d="\'+line+\'" stroke="currentColor" stroke-width="2" fill="none"/>\'+paths+\'<circle cx="180" cy="\'+y(hist[hist.length-1])+\'" r="3" fill="currentColor"/>\'+planSvg+labelSvg+\'</svg><small>실선: 확정봉 종가 · 점선: 조건부 대응 경로 (시간 예측 아님)</small>\'+list+planText+\'<p>위로 움직이면 \'+(up?fmt(up.low)+\' ~ \'+fmt(up.high)+\' 저항\':\'확인된 저항 없음\')+\', 아래로 움직이면 \'+(down?fmt(down.low)+\' ~ \'+fmt(down.high)+\' 지지\':\'확인된 지지 없음\')+\'를 확인하세요.</p><small>점수는 기술적 근거이며 승률이 아닙니다.</small></section>\';\n}\nfunction chaseAlert522(a){\n const v=a?.price_location_522||{}, status=v.status;\n const pct=Number.isFinite(v.position_pct)?v.position_pct.toFixed(1)+\'%\':\'미확인\';\n const where=(v.timeframe||\'\')+\'봉 · 최근 \'+Number(v.lookback_used||0)+\'개 관찰 범위 위치 \'+pct;\n if(status===\'CHASE_LONG\'||status===\'CHASE_SHORT\'){\n   const isLong=status===\'CHASE_LONG\';\n   const label=isLong?\'추격 롱 주의\':\'추격 숏 주의\';\n   const why=isLong?\'최근 가격 범위의 높은 쪽(상단 20%)에 있어요. 이미 오른 가격을 따라가는 상황일 수 있어요.\':\'최근 가격 범위의 낮은 쪽(하단 20%)에 있어요. 이미 내린 가격을 따라가는 상황일 수 있어요.\';\n   return \'<div class="position-alert"><b>⚠ \'+label+\'</b><p>\'+e(why)+\' \'+e(where)+\'</p><small>기술적 우세 방향 기준 · 점수·진입 판단과 별도인 위치 경고</small></div>\';\n }\n if(status===\'RANGE_OUTSIDE\')return \'<div class="position-alert"><b>⚠ 범위 이탈 · 돌파 확인 필요</b><p>\'+e(where)+\' · 돌파 지속 여부 미확정</p></div>\';\n if(status===\'NO_EDGE_WARNING\')return \'\';\n if(status===\'DIRECTION_UNKNOWN\')return \'<p class="muted">방향 미확정 · 추격 주의 판정 보류</p>\';\n return \'<p class="muted">가격 위치 판단 보류 · 검증된 범위 자료 부족</p>\';\n}\nfunction watch523(x){\n const w=x.pullback_watch_523||{};\n return w.status===\'PULLBACK_WATCH\'||w.status===\'PULLBACK_REBOUND\';\n}\nfunction pullback523(x){\n const w=x.pullback_watch_523||{};\n if(!watch523(x))return x.technical_side===\'LONG\'&&Number(x.technical_score)>=80&&w.reason?\'<p class="muted">눌림목 관찰 보류 · \'+e(w.reason)+\'</p>\':\'\';\n const p=v=>Number.isFinite(v)?v.toLocaleString(\'en-US\',{maximumSignificantDigits:9}):\'미확인\';\n const confirmed=w.status===\'PULLBACK_REBOUND\';\n const title=confirmed?\'눌림목 반등 확인 · 관찰 후보\':\'눌림목 형성 · 반등 대기\';\n const frames=(w.upper_frames||[]).join(\'·\');\n return \'<div class="position-alert" style="background:#123e3a;border-color:#31736b;color:#bbf7df"><b>\'+title+\'</b><p>\'+e(frames)+\' 상승 · \'+e(w.timeframe)+\' \'+e(w.support_basis)+\' 관찰대 \'+p(w.zone_low)+\' ~ \'+p(w.zone_high)+\'</p>\'\n +\'<p>\'+(confirmed?\'최근 확정봉이 반등 기준을 상향 마감\':\'확정봉 종가 \'+p(w.rebound_reference)+\' 상향 확인 필요\')+\' · 관찰대 하단 \'+p(w.invalidation_reference)+\' 아래 마감 시 관찰 종료</p>\'\n +\'<p>이전 고점 참고 \'+p(w.previous_high)+\' · 종가 \'+p(w.reference_price)+\'</p><small>실험적 관찰 후보 · 수익성 미검증 · 기존 진입 판단과 별도</small></div>\';\n}\nfunction combined524(x){\n const c=x.combined_score_524||{};\n if(c.version!==\'5.24\'||!Number.isInteger(c.score)||c.score<0||c.score>100)return null;\n if(c.score>=90){\n   if(c.review_eligible!==true||c.status!==\'REVIEW_ONLY\'||x.summary_audit_521?.status!==\'REVIEW_ONLY\'||x.decision_427?.state!==\'READY_REVIEW\'||x.integrated_audit_439?.status!==\'REVIEW_ONLY\')return null;\n }else if(c.review_eligible!==false||c.status===\'REVIEW_ONLY\')return null;\n return c;\n}\nfunction ready524(x){\n const c=combined524(x);\n return !!c&&c.review_eligible===true&&c.status===\'REVIEW_ONLY\'&&c.score>=90&&x.summary_audit_521?.status===\'REVIEW_ONLY\'&&x.decision_427?.state===\'READY_REVIEW\'&&x.integrated_audit_439?.status===\'REVIEW_ONLY\';\n}\nfunction combinedPanel524(x){\n const c=combined524(x), raw=x.combined_score_524||{}, ready=ready524(x);\n if(!c)return \'<p class="warning"><b>\'+(raw.status===\'NEUTRAL\'?\'방향 중립 · 관찰\':\'종합점수 미확인 · 진입 대기\')+\'</b></p><p>\'+e((raw.reasons||[])[0]||\'통합 근거 검증 필요\')+\'</p>\';\n const label=ready?\'진입 검토 가능 · 수동 확인\':c.review_eligible?\'진입 대기 · 검토 상태 불일치\':c.label_ko;\n const bars=(c.components||[]).map(v=>\'<div style="margin:8px 0"><div style="display:flex;justify-content:space-between;gap:8px"><b>\'+e(v.label_ko)+\'</b><b>\'+e(v.points)+\' / \'+e(v.max)+\'</b></div><div style="height:5px;background:#40536a;border-radius:5px"><div style="height:5px;border-radius:5px;background:\'+(v.points===v.max?\'#31c8a0\':\'#d8a44d\')+\';width:\'+Math.max(0,Math.min(100,Number(v.points)/Number(v.max)*100))+\'%"></div></div><small>\'+e(v.detail_ko||\'\')+\'</small></div>\').join(\'\');\n const cap=c.gate_adjustment<0?\'<p class="warning">기존 검증 미통과 · \'+e(c.raw_score)+\'점에서 \'+e(c.score)+\'점으로 제한</p>\':\'\';\n return \'<p class="\'+(ready?\'\':\'warning\')+\'"><b style="font-size:1.45em">종합점수 \'+e(c.score)+\'점 / 100</b></p><p class="\'+(ready?\'\':\'warning\')+\'"><b>\'+e(label)+\'</b></p>\'+bars+cap+\'<p class="muted">기술적 방향·추세·시점·위험을 합친 조건 충족 점수 (승률 아님). 90점 이상은 기존 검토 조건을 통과한 경우만 표시.</p>\';\n}\n\nfunction opportunity525(x){\n const o=x.opportunity_525||{};\n if(o.version!==\'5.25\'||!Number.isInteger(o.score)||o.score<0||o.score>100||o.review_eligible!==ready524(x)||o.order_authorized!==false)return null;\n if((o.score>=90&&!ready524(x))||(o.watch_candidate===true&&ready524(x)))return null;\n return o;\n}\nfunction priority525(x){const o=opportunity525(x);return !!o&&(o.watch_candidate===true||o.review_eligible===true);}\n\nfunction candidateContext526(x){\n const c=x.candidate_context_526||{};\n if(c.version!==\'5.26\'||c.status!==\'AVAILABLE\'||c.score_changed!==false||c.entry_gate_changed!==false||c.order_authorized!==false)return null;\n return c;\n}\nfunction room526(x){\n const c=candidateContext526(x);\n if(!c)return \'\';\n if(c.room_status===\'UNAVAILABLE\')return \'<p class="muted">가까운 지지·저항까지 가격 여유 미확인</p>\';\n const good=c.room_status===\'ROOM_AT_LEAST_1R\';\n const v=[c.room_pct,c.cost_pct,c.net_room_pct,c.net_rr_reference,c.level];\n if(!v.every(Number.isFinite))return \'<p class="muted">가격 여유 계산 확인 필요</p>\';\n const pct=v=>v.toFixed(3)+\'%\';\n const n=v=>v.toLocaleString(\'en-US\',{maximumSignificantDigits:9});\n const label=x.technical_side===\'LONG\'?\'저항\':\'지지\';\n return \'<div class="\'+(good?\'\':\'warning\')+\'"><p><b>\'+e(c.room_label_ko)+\'</b></p><p>가까운 \'+label+\' \'+n(c.level)+\' (\'+e(c.level_frame)+\') · 가격 폭 \'+pct(c.room_pct)+\' / 비용 가정 \'+pct(c.cost_pct)+\' · 비용 반영 \'+n(c.net_rr_reference)+\'R</p></div>\'\n +\'<p><b>다음 확인:</b> \'+e(c.next_check_ko)+\'</p><small>가까운 관측 가격대 기준 · 주문이나 목표가 아님</small>\';\n}\nfunction oi526(x){\n const c=candidateContext526(x);\n if(!c||c.oi_status!==\'AVAILABLE\')return \'\';\n return \'<p><b>1시간 수급 해석:</b> \'+e(c.oi_label_ko)+\'</p>\';\n}\n\nfunction opportunityPanel525(x){\n const o=opportunity525(x),ready=ready524(x);\n if(!x.opportunity_525)return combinedPanel524(x);\n if(!o)return \'<p class="warning"><b>후보 점수 미확인 · 기존 진입 준비도 참조</b></p>\'+combinedPanel524(x);\n const n=v=>Number.isFinite(v)?v.toLocaleString(\'en-US\',{maximumSignificantDigits:9}):\'미확인\';\n const pct=v=>Number.isFinite(v)?(v>0?\'+\':\'\')+v.toFixed(3)+\'%\':\'미확인\';\n const oi=o.oi||{},rows=(oi.windows||[]).filter(w=>Number.isFinite(w.price_change_pct)&&Number.isFinite(w.oi_change_pct));\n const flow=rows.length&&[\'AVAILABLE\',\'PARTIAL\'].includes(oi.status)?\'<p><b>미결제약정 · Bitget\'+(oi.status===\'PARTIAL\'?\' (일부 구간)\':\'\')+\'</b> \'+rows.map(w=>e(w.window)+\' 가격 \'+pct(w.price_change_pct)+\' / OI \'+pct(w.oi_change_pct)).join(\' · \')+\'</p><small>같은 확정 구간 변화 · 매수·매도 방향을 단정하지 않음 · 점수 가산 없음</small>\':\'<p class="muted">미결제약정 · 같은 구간 가격/OI 비교 미확인</p>\';\n const room=o.structure_room||{};\n const rr=room.status===\'AVAILABLE\'?\'<p class="\'+(room.net_rr_reference<1?\'warning\':\'\')+\'"><b>\'+e(room.label_ko)+\' \'+n(room.near_level)+\'</b> (\'+e(room.near_level_frame)+\') · 비용 반영 참고 손익비 \'+n(room.net_rr_reference)+\'R\'+(room.net_rr_reference<1?\' · 여유 부족\':\'\')+\'</p><small>가까운 관측 가격대 기준 · 주문·목표가 아님</small>\':\'<p class="muted">가까운 지지·저항 손익 여유 미확인</p>\';\n const bars=(o.components||[]).map(v=>\'<p>\'+e(v.label_ko)+\' \'+n(v.points)+\' / \'+n(v.max)+\' · \'+e(v.detail_ko||\'\')+\'</p>\').join(\'\');\n const cap=o.gate_adjustment<0?\'<p class="muted">기존 진입 검증 미통과로 89점 상한 적용</p>\':\'\';\n return \'<p><b style="font-size:1.45em">종합 후보점수 \'+n(o.score)+\'점 / 100</b></p><p class="\'+(priority525(x)?\'\':\'warning\')+\'"><b>\'+e(o.label_ko)+\'</b> · \'+(ready?\'기존 진입 조건 통과\':\'직접 판단용 · 진입 검증 미통과\')+\'</p>\'+(room526(x)||room)+flow+oi526(x)\n +\'<p class="muted">진입 준비도 \'+n(o.entry_readiness_score)+\'점 / 100 · 후보점수는 관찰 순위이며 즉시 진입 우위·승률은 검증되지 않았습니다.</p>\'\n +\'<details><summary>후보점수 구성 및 기존 진입 준비도</summary>\'+bars+cap+combinedPanel524(x)+\'</details>\';\n}\n\n\n\nfunction plainOI527(raw,side){\n const oi=raw?.oi||{};\n const pct=v=>Number.isFinite(v)?(v>0?\'+\':\'\')+(Math.abs(v)>0&&Math.abs(v)<.001?v.toFixed(5):v.toFixed(3))+\'%\':\'미확인\';\n const w=oi.source_exchange===\'bitget\'&&[\'AVAILABLE\',\'PARTIAL\'].includes(oi.status)&&oi.used_in_opportunity_score===false&&Array.isArray(oi.windows)?oi.windows.find(w=>w&&w.window===\'1h\'&&Number.isFinite(w.price_change_pct)&&Number.isFinite(w.oi_change_pct)&&Number.isInteger(w.start_ms)&&Number.isInteger(w.end_ms)&&w.end_ms-w.start_ms===3600000&&w.end_ms===oi.anchor_ms):null;\n if(!w)return \'<p><b>미결제약정(OI):</b> 마감된 1시간 가격과 계약 규모를 함께 비교할 자료가 부족해요. 다른 구간은 세부 수치에서 확인할 수 있어요.</p>\';\n const p=w.price_change_pct,z=w.oi_change_pct;\n const price=p>0?\'올랐고\':p<0?\'내렸고\':\'변화 없고\';\n const size=z>0?\'늘었어요\':z<0?\'줄었어요\':\'변화 없어요\';\n const relation=![\'LONG\',\'SHORT\'].includes(side)?\'\':p===0?\' 가격은 보합이에요.\':p*(side===\'LONG\'?1:-1)>0?\' 가격은 분석 방향과 같은 움직임이었어요.\':\' 가격은 분석 방향과 반대로 움직였어요.\';\n return \'<p><b>미결제약정(OI) · 마감된 1시간:</b> 가격은 \'+price+\' (\'+pct(p)+\'), 아직 정리되지 않은 계약 규모는 \'+size+\' (\'+pct(z)+\').\'+relation+\' 계약 규모만으로 매수·매도 힘을 판단할 수는 없어요.</p>\';\n}\n\n\nfunction priceStory528(x){\n const c=x.price_story_528||{},cur=c.current||{};\n if(c.version!==\'5.28\'||c.status!==\'AVAILABLE\'||c.used_in_score!==false||c.entry_gate_changed!==false||c.order_authorized!==false||!Number.isFinite(cur.reference_price)||cur.reference_price!==x.analysis_reference_price)return null;\n return c;\n}\nfunction next528(x){\n const c=priceStory528(x);if(!c)return \'\';\n const cur=c.current,ref=cur.reference_price;\n const frames={\'15m\':\'15분\',\'30m\':\'30분\',\'1H\':\'1시간\',\'4H\':\'4시간\',\'1D\':\'일봉\'};\n const n=v=>v.toLocaleString(\'en-US\',{maximumSignificantDigits:9});\n const distance=v=>{const pct=Math.abs(v/ref-1)*100;return pct<0.01?\'0.01% 미만\':pct.toFixed(2)+\'%\'};\n const tf=frames[cur.reference_frame];\n const stamp=Number.isFinite(cur.reference_close_ms)&&cur.reference_close_ms>0&&cur.reference_close_ms<=x.analysis_as_of_ms?\n new Intl.DateTimeFormat(\'ko-KR\',{timeZone:\'Asia/Seoul\',month:\'numeric\',day:\'numeric\',hour:\'2-digit\',minute:\'2-digit\',hourCycle:\'h23\'}).format(cur.reference_close_ms):null;\n const reference=stamp&&tf?\'확정봉 기준 \'+n(ref)+\' USDT · \'+stamp+\' (\'+tf+\'봉 마감, 한국시간)\':\'확정봉 기준 \'+n(ref)+\' USDT · 마감 시각 미확인\';\n const up=cur.resistance,down=cur.support;\n const good=(v,sign)=>v&&Number.isFinite(v.price)&&v.price>0&&(v.price-ref)*sign>0&&frames[v.frame];\n if(!good(up,1)&&!good(down,-1))return \'\';\n const upper=good(up,1)?n(up.price)+\' USDT (\'+frames[up.frame]+\', 기준가보다 \'+distance(up.price)+\' 위) 부근에서 상승이 막히는지, 그 가격 위로 마감하는지 확인.\':\'위쪽 저항 미확인.\';\n const lower=good(down,-1)?n(down.price)+\' USDT (\'+frames[down.frame]+\', 기준가보다 \'+distance(down.price)+\' 아래) 부근에서 반등하는지, 그 가격 아래로 마감하는지 확인.\':\'아래쪽 지지 미확인.\';\n return \'<div class="price-story-528"><p><b>가격 기준:</b> \'+e(reference)+\'</p><p><b>다음 확인 · 가격이 오른다면:</b> \'+e(upper)+\'</p><p><b>가격이 내린다면:</b> \'+e(lower)+\'</p><small>거리는 확정봉 기준이에요. 실시간 가격과 청산가는 거래소에서 별도로 확인하세요. 지지·저항은 진입가나 목표가가 아니에요.</small></div>\';\n}\nfunction prior528(x){\n const c=priceStory528(x),b=c?.prior_breakout, f=b?.followup;\n if(!b||!f||b.historical_band_not_current_level!==true||![\'UP\',\'DOWN\'].includes(b.direction)||![b.lower,b.upper,b.event_close_ms].every(Number.isFinite)||b.lower<=0||b.lower>=b.upper)return \'\';\n const n=v=>v.toLocaleString(\'en-US\',{maximumSignificantDigits:8});\n const up=b.direction===\'UP\',toward=up?\'위\':\'아래\',opposite=up?\'아래\':\'위\';\n const frames={\'15m\':\'15분\',\'1H\':\'1시간\'};\n if(!frames[b.frame])return \'\';\n const time=new Intl.DateTimeFormat(\'ko-KR\',{timeZone:\'Asia/Seoul\',month:\'numeric\',day:\'numeric\',hour:\'2-digit\',minute:\'2-digit\',hourCycle:\'h23\'}).format(b.event_close_ms);\n const labels={ALL_HELD:\'그 뒤 \'+f.bars+\'개 봉 모두 \'+toward+\'에서 마감했어요.\',\n   OUTSIDE_AGAIN:\'중간에 되돌아온 뒤 \'+f.bars+\'번째 봉은 다시 \'+toward+\'에서 마감했어요.\',\n   INSIDE_AGAIN:\'그 뒤 \'+f.bars+\'번째 봉은 이전 가격대 안으로 돌아와 마감했어요.\',\n   OPPOSITE_CLOSE:\'그 뒤 \'+f.bars+\'번째 봉은 반대쪽(\'+opposite+\')으로 돌아가 마감했어요.\',\n   PENDING:\'그 뒤 마감된 봉은 아직 없어요.\',UNAVAILABLE:\'그 뒤 움직임은 검증할 자료가 부족해요.\'};\n if(!(f.status in labels)||(![\'PENDING\',\'UNAVAILABLE\'].includes(f.status)&&![1,3,6].includes(f.bars)))return \'\';\n return \'<p class="prior-story-528"><b>이전 가격대 \'+(up?\'돌파\':\'이탈\')+\' 이후:</b> \'+e(time)+\' (\'+frames[b.frame]+\'봉), \'+n(b.lower)+\' ~ \'+n(b.upper)+\' USDT \'+toward+\'에서 마감. \'+e(labels[f.status])+\' 이건 과거 가격대의 움직임이며 현재 지지·저항과는 별개예요.</p>\';\n}\n\nfunction reaction529(x){\n const r=x.price_reaction_529||{},ev=r.event||{},c=priceStory528(x);\n if(!c||r.version!==\'5.29\'||r.status!==\'AVAILABLE\'||r.used_in_score!==false||r.entry_gate_changed!==false||r.order_authorized!==false||ev.historical_band_not_current_level!==true||![\'SUPPORT\',\'RESISTANCE\'].includes(ev.side)||![\'SUPPORT_REACTION_CLOSE\',\'RESISTANCE_REACTION_CLOSE\',\'INSIDE_CLOSE\'].includes(ev.state)||![ev.lower,ev.upper,ev.event_close_ms,ev.latest_close_ms,ev.latest_close,ev.later_closed_bars].every(Number.isFinite)||ev.lower<=0||ev.upper<=ev.lower||ev.latest_close!==c.current.reference_price||ev.latest_close_ms!==c.current.reference_close_ms||ev.event_close_ms>ev.latest_close_ms||ev.later_closed_bars<0||ev.later_closed_bars>11||![\'ABOVE\',\'INSIDE\',\'BELOW\'].includes(ev.latest_position))return \'\';\n const f={\'15m\':\'15분\',\'1H\':\'1시간\'}[ev.frame];if(!f||ev.frame!==c.current.reference_frame)return \'\';\n const n=v=>v.toLocaleString(\'en-US\',{maximumSignificantDigits:8}),time=new Intl.DateTimeFormat(\'ko-KR\',{timeZone:\'Asia/Seoul\',month:\'numeric\',day:\'numeric\',hour:\'2-digit\',minute:\'2-digit\',hourCycle:\'h23\'}).format(ev.event_close_ms);\n const label=ev.state===\'SUPPORT_REACTION_CLOSE\'?\'지지 가격대에 닿은 뒤 위에서 마감했어요.\':ev.state===\'RESISTANCE_REACTION_CLOSE\'?\'저항 가격대에 닿은 뒤 아래에서 마감했어요.\':(ev.side===\'SUPPORT\'?\'지지\':\'저항\')+\' 가격대 안에서 마감했어요. 방향은 아직 확실하지 않아요.\';\n const now=ev.later_closed_bars===0?\'아직 다음 봉 마감 전이에요.\':\'이후 \'+ev.later_closed_bars+\'개 봉이 마감됐고, 최신 확정봉은 그 가격대 \'+({\'ABOVE\':\'위\',\'INSIDE\':\'안\',\'BELOW\':\'아래\'}[ev.latest_position])+\'에 있어요.\';\n return \'<p class="recent-reaction-529"><b>최근 지지·저항 반응:</b> \'+e(time+\' (\'+f+\'봉), \'+n(ev.lower)+\' ~ \'+n(ev.upper)+\' USDT. \'+label+\' \'+now)+\' 과거 가격대이며 현재 지지·저항과는 별개예요.</p>\';\n}\n\nfunction rebound532(x){\n const r=x.rebound_532||{},v=r.episode||{},c=priceStory528(x);\n if(!c||r.version!==\'5.32\'||r.status!==\'AVAILABLE\'||r.source_exchange!==\'bitget\'||r.used_in_score!==false||r.entry_gate_changed!==false||r.order_authorized!==false||v.historical_band_not_current_level!==true)return \'\';\n const steps={\'15m\':900000,\'1H\':3600000},step=steps[v.frame],f={\'15m\':\'15분\',\'1H\':\'1시간\'}[v.frame];\n const texts={\n  BELOW_SUPPORT:\'기존 지지 아래에 있어요. 아직 후속 종가 반등은 확인되지 않았어요.\',\n  BOUNCE_BELOW_SUPPORT:\'저점 이후 반등했지만 깨진 지지를 아직 회복하지 못했어요.\',\n  RECOVERY_IN_BAND:\'깨진 지지 구간 안으로 돌아왔어요. 상단 위 마감이 다음 확인 기준이에요.\',\n  RECLAIMED:\'기존 지지 상단을 다시 넘었어요. 다음 눌림에서 지켜지는지 확인해요.\',\n  RETEST_PENDING:\'회복한 가격대를 다시 시험 중이에요. 아직 지지가 확인되지 않았어요.\',\n  RETEST_HELD:\'회복 후 후속 봉에서도 가격대에 닿고 상단 위에서 마감했어요.\',\n  RECLAIM_FAILED:\'한 차례 상단 위로 회복했지만 다시 하단 아래에서 마감했어요. 회복 재확인이 필요해요.\',\n  SUPPORT_BOUNCE:\'지지 구간에서 반등했어요. 아직 별도 재접촉에서 지지가 확인되지는 않았어요.\',\n  SUPPORT_TESTING:\'지지 구간 안에서 마감했어요. 방향을 더 확인해요.\',\n  SUPPORT_RETEST_HELD:\'처음 반등 후 후속 봉도 가격대에 닿고 상단 위로 마감했어요.\'\n };\n if(!step||!texts[v.stage]||v.frame!==c.current.reference_frame||![v.lower,v.upper,v.event_close_ms,v.reference_close_ms,v.reference_price,v.observed_low,v.observed_low_close_ms,v.low_candle_close,v.from_low_pct].every(Number.isFinite)||v.lower<=0||v.upper<=v.lower||v.observed_low<=0||v.observed_low>v.reference_price||v.low_candle_close<v.observed_low||v.reference_price!==c.current.reference_price||v.reference_close_ms!==c.current.reference_close_ms||v.observed_low_close_ms<v.event_close_ms||v.observed_low_close_ms>v.reference_close_ms||!Number.isInteger(v.later_closed_bars)||v.later_closed_bars<0||v.later_closed_bars>11||v.reference_close_ms-v.event_close_ms!==v.later_closed_bars*step||(v.observed_low_close_ms-v.event_close_ms)%step)return \'\';\n const n=z=>z.toLocaleString(\'en-US\',{maximumSignificantDigits:9}),pct=z=>(z>0?\'+\':\'\')+z.toFixed(2)+\'%\';\n function flow(a,start,end,basis){\n  if(!a||a.used_in_score!==false||a.source_exchange!==\'bitget\'||a.basis!==basis||a.start_ms!==start||a.end_ms!==end||end<=start||a.price_frame!==v.frame||!Number.isFinite(a.price_change_pct)||![\'PRICE_VOLUME_AVAILABLE\',\'ALIGNED_CONTEXT_AVAILABLE\'].includes(a.status))return \'\';\n  const oi=a.status===\'ALIGNED_CONTEXT_AVAILABLE\'&&Number.isFinite(a.oi_change_pct)&&a.oi_value_kind===\'LAST_OBSERVATION_WITHIN_BUCKET\'?pct(a.oi_change_pct):\'동일 구간 미확인\';\n  const volume=Number.isFinite(a.volume_ratio)&&a.volume_ratio>=0?\' · 거래량 \'+a.volume_ratio.toFixed(2)+\'배\':\' · 거래량 비교 미확인\';\n  return \'가격 \'+pct(a.price_change_pct)+\' · OI \'+oi+volume;\n }\n const before=flow(r.before_flow,v.event_close_ms-step,v.observed_low_close_ms,\'EVENT_OPEN_TO_LOW_CANDLE_CLOSE\');\n const after=flow(r.flow,v.observed_low_close_ms,v.reference_close_ms,\'LOW_CANDLE_CLOSE_TO_LATEST_CLOSE\');\n return \'<div class="price-story-528"><p><b>반등 분석 · \'+f+\'봉:</b> \'+e(texts[v.stage])+\'</p><p>이전 지지 구간 \'+n(v.lower)+\' ~ \'+n(v.upper)+\' USDT · 관측 저점 \'+n(v.observed_low)+\' · 저점 대비 \'+pct(v.from_low_pct)+\'</p>\'+\n  (before?\'<p><b>이탈~저점 포함 봉:</b> \'+e(before)+\'</p>\':\'\')+\n  \'<p><b>저점 봉 마감 이후:</b> \'+e(after||(v.observed_low_close_ms===v.reference_close_ms?\'아직 다음 확정봉이 없어요.\':\'동일 구간 비교 자료가 부족해요.\'))+\'</p><small>거래량은 구간 전 20봉 평균 대비. OI는 열린 계약 규모이며 롱·숏 주체를 단정할 수 없어요. 과거 지지 구간의 반응 관측이며 전체 추세 전환이나 진입 신호가 아니에요.</small></div>\';\n}\n\nfunction reboundAlignment535(x){\n const a=x.rebound_alignment_535||{},v=a.episode||{},r=x.rebound_532||{},p=r.episode||{},d=a.divergence||{},f=a.flow,step={\'15m\':900000,\'1H\':3600000}[p.frame];\n const missing=\'<div class="price-story-528"><p><b>반등 근거 함께 보기:</b> 같은 구간의 근거를 확인하지 못했어요.</p></div>\';\n if(!step||a.version!==\'5.35\'||a.status!==\'AVAILABLE\'||a.source_exchange!==\'bitget\'||a.used_in_score!==false||a.entry_gate_changed!==false||a.order_authorized!==false||a.is_probability!==false||![\'stage\',\'frame\',\'lower\',\'upper\',\'reference_close_ms\',\'reference_price\',\'observed_low_close_ms\',\'observed_low\',\'event_close_ms\'].every(k=>v[k]===p[k]))return missing;\n const wait=p.reference_close_ms===p.observed_low_close_ms;\n const prior=r.flow||{};\n const same=!!f&&f.source_exchange===\'bitget\'&&f.used_in_score===false&&[\'PRICE_VOLUME_AVAILABLE\',\'ALIGNED_CONTEXT_AVAILABLE\'].includes(f.status)&&f.price_frame===p.frame&&f.start_ms===p.observed_low_close_ms&&f.end_ms===p.reference_close_ms&&f.end_ms>f.start_ms&&f.start_close===p.low_candle_close&&f.end_close===p.reference_price&&[\'start_ms\',\'end_ms\',\'price_change_pct\',\'oi_change_pct\',\'volume_ratio\',\'status\'].every(k=>f[k]===prior[k]);\n const dir=same&&Number.isFinite(f.price_change_pct)?(f.price_change_pct>0?\'UP\':f.price_change_pct<0?\'DOWN\':\'FLAT\'):\'UNKNOWN\';\n const vol=same&&Number.isFinite(f.volume_ratio)&&f.volume_ratio>=0&&[\'ABOVE\',\'BELOW\',\'EQUAL\'].includes(f.volume_context)?f.volume_context:\'UNKNOWN\';\n const oi=same&&f.status===\'ALIGNED_CONTEXT_AVAILABLE\'&&f.oi_value_kind===\'LAST_OBSERVATION_WITHIN_BUCKET\'&&Number.isFinite(f.oi_change_pct)?(f.oi_change_pct>0?\'UP\':f.oi_change_pct<0?\'DOWN\':\'FLAT\'):\'UNKNOWN\';\n const indicatorList=l=>Array.isArray(l)&&l.length<=2&&l.every(k=>[\'RSI\',\'MACD\'].includes(k));\n let ds=\'UNKNOWN\';\n if(d.used_in_score===false&&d.observed_low_open_ms===p.observed_low_close_ms-step&&indicatorList(d.indicators)&&indicatorList(d.opposing_indicators)){\n  const known=p.observed_low_close_ms+3*step;\n  if([\'MATCHED_BULLISH\',\'CONFLICT\'].includes(d.status)&&d.indicators.length>0&&d.observable_close_ms===known&&known<=p.reference_close_ms&&((d.status===\'CONFLICT\')===(d.opposing_indicators.length>0)))ds=d.status;\n  else if(d.indicators.length===0&&d.observable_close_ms===null){\n   if(d.status===\'PIVOT_PENDING\'&&known>p.reference_close_ms)ds=d.status;\n   else if(known<=p.reference_close_ms&&((d.status===\'NO_MATCHED_BULLISH\'&&d.opposing_indicators.length===0)||(d.status===\'OPPOSING_ONLY\'&&d.opposing_indicators.length>0)))ds=d.status;\n  }\n }\n const dt={MATCHED_BULLISH:\'이번 저점에서 상승 단서 확인\',CONFLICT:\'상승·하락 단서가 서로 충돌\',OPPOSING_ONLY:\'하락 단서만 확인\',PIVOT_PENDING:\'저점 이후 확정봉 3개가 아직 안 지났어요\',NO_MATCHED_BULLISH:\'이번 저점의 상승 단서 미확인\',UNKNOWN:\'확인 자료 부족\'}[ds];\n const price={UP:\'저점 봉 마감 이후 상승\',DOWN:\'저점 봉 마감 이후 하락\',FLAT:\'변화 없음\',UNKNOWN:wait?\'다음 확정봉 대기\':\'동일 구간 미확인\'}[dir];\n const volume={ABOVE:\'평소보다 많음\',BELOW:\'평소보다 적음\',EQUAL:\'평소 수준\',UNKNOWN:\'동일 구간 미확인\'}[vol];\n const open={UP:\'열린 계약 규모 증가\',DOWN:\'열린 계약 규모 감소\',FLAT:\'변화 없음\',UNKNOWN:\'동일 구간 미확인\'}[oi];\n const full=a.context_state===\'OBSERVED_CONFLUENCE\'&&dir===\'UP\'&&vol===\'ABOVE\'&&oi===\'UP\'&&ds===\'MATCHED_BULLISH\';\n const conclusion=full?\'여러 상승 근거가 한 구간에서 동시에 확인됐어요. 반등 지속을 보장하지는 않아요.\':dir===\'UP\'?\'가격은 반등했지만 거래량·OI·상승 단서가 모두 일치한 것은 아니에요.\':wait?\'아직 반등 지속 여부를 비교할 다음 봉이 없어요.\':dir===\'UNKNOWN\'?\'동일 구간 비교 자료가 부족해요.\':\'저점 봉 마감 후 상승이 확인되지 않았어요.\';\n return \'<div class="price-story-528"><p><b>반등 근거 함께 보기:</b> \'+conclusion+\'</p><p>가격: \'+price+\' · 거래량: \'+volume+\'</p><p>OI: \'+open+\' · 다이버전스: \'+dt+(ds===\'MATCHED_BULLISH\'?\' (\'+d.indicators.join(\'·\')+\')\':\'\')+\'</p><small>확인된 사실만 표시하며 점수·진입 조건에는 반영하지 않아요. OI 증가만으로 롱·숏을 판단할 수 없어요.</small></div>\';\n}\nfunction oiArchive536(x){\n const a=x.oi_archive_536||{},p=x.mode===\'scalp\'?\'15m\':x.mode===\'swing\'?\'1h\':null,s=a.periods?.[p],r=a.rebound,e=x.rebound_532?.episode;\n if(!p||a.version!==\'5.36\'||a.status!==\'AVAILABLE\'||a.symbol!==x.symbol||a.source_exchange!==\'bitget\'||a.used_in_score!==false||a.entry_gate_changed!==false||a.order_authorized!==false||a.continuous_collection!==false||a.storage_kind!==\'VERSIONED_REPOSITORY_SNAPSHOT\'||!s)return \'\';\n if(![\'direct_count\',\'archive_count\',\'added_count\',\'matching_overlap\',\'conflicting_overlap\'].every(k=>Number.isInteger(s[k])&&s[k]>=0))return \'\';\n const period=p===\'15m\'?\'15분\':\'1시간\';\n const txt={DIRECT:\'저점 봉과 최신 확정봉의 OI를 거래소에서 직접 확인했어요.\',\n ARCHIVE_SUPPLEMENTED:\'부족했던 OI를 동일 시간대의 검증된 보관 자료로 보완했어요.\',\n WAIT_NEXT_CLOSE:\'아직 다음 확정봉이 없어 OI 변화를 비교할 수 없어요.\',\n DIRECT_UNVERIFIED:\'거래소 직접 자료의 시간 기준을 확인하지 못했거나 조회가 실패했어요.\',\n ARCHIVE_CONFLICT:\'직접 자료와 보관 자료가 서로 달라 보완하지 않았어요.\',\n LATEST_BUCKET_MISSING:\'최신 확정봉과 같은 시간의 OI가 아직 없어요.\',\n HISTORY_TOO_SHORT:\'저점이 보관·직접 조회 범위보다 오래됐어요.\',\n EXACT_ENDPOINT_MISSING:\'저점 또는 최신 확정봉의 정확한 시간에 OI 값이 없어요.\',\n BOUNDARY_MISMATCH:\'가격 봉과 OI의 시간 기준이 맞지 않아요.\',\n NO_VERIFIED_SERIES:\'검증된 OI 자료가 없어요.\'};\n const verified=r&&e&&r.used_in_score===false&&r.continuous_coverage_verified===false&&r.period===p&&r.start_ms===e.observed_low_close_ms&&r.end_ms===e.reference_close_ms&&r.start_ms<=r.end_ms&&r.end_ms<=a.as_of_ms&&txt[r.reason];\n let explanation=verified?txt[r.reason]:s.status===\'DIRECT_UNVERIFIED\'?\'직접 자료를 확인하지 못했어요. 보관 자료만으로 현재 반등을 판단하지 않아요.\':s.status===\'ARCHIVE_CONFLICT\'?\'보관 자료가 직접 자료와 달라 사용하지 않았어요.\':\'반등 구간이 확인되면 같은 시간의 OI를 비교해요.\';\n if(verified&&[\'DIRECT\',\'ARCHIVE_SUPPLEMENTED\'].includes(r.reason)){\n  const f=x.rebound_alignment_535?.flow;\n  if(!Number.isFinite(r.oi_change_pct)||!f||f.start_ms!==r.start_ms||f.end_ms!==r.end_ms||f.oi_change_pct!==r.oi_change_pct||f.status!==\'ALIGNED_CONTEXT_AVAILABLE\')explanation=\'OI 끝값은 조회됐지만 가격과 같은 구간의 비교는 아직 확인되지 않았어요.\';\n }\n const archiveLabel=a.archive_status===\'AVAILABLE\'?\'보관 \'+s.archive_count+\'개 · 보완 가능 \'+s.added_count+\'개\':\'보관 자료 미확인\';\n return \'<div class="price-story-528"><p><b>OI 확인 상태 (\'+period+\' 기준):</b> \'+explanation+\'</p><p>직접 확인 \'+s.direct_count+\'개 · \'+archiveLabel+\'</p><small>보관 자료는 확인된 시점만 사용해요. 자동 연속 수집은 아직 연결하지 않았고, 점수에는 반영하지 않아요.</small></div>\';\n}\n\nfunction reboundQuality537(x){\n const q=x.rebound_quality_537||{},e=q.episode||{},p=x.rebound_532?.episode||{},a=q.prior||{},r=q.recovery||{},s={\'15m\':900000,\'1H\':3600000}[p.frame];\n if(!s||q.version!==\'5.37\'||q.status!==\'AVAILABLE\'||q.source_exchange!==\'bitget\'||q.used_in_score!==false||q.entry_gate_changed!==false||q.order_authorized!==false||q.is_probability!==false||![\'stage\',\'frame\',\'lower\',\'upper\',\'reference_close_ms\',\'reference_price\',\'observed_low_close_ms\',\'observed_low\',\'event_close_ms\'].every(k=>e[k]===p[k]))return \'\';\n const num=v=>Number.isSafeInteger(v)&&v>=0;\n if(![e.reference_close_ms,e.event_close_ms,a.known_at_ms,a.pre_event_end_ms,a.separate_reactions,r.separate_contacts].every(num)||a.lookback_bars!==64||a.same_frame_only!==true||a.historical_band_not_current_level!==true||a.pre_event_end_ms!==e.event_close_ms-s||a.known_at_ms>a.pre_event_end_ms||a.separate_reactions>64||(a.separate_reactions>0&&(!num(a.last_reaction_close_ms)||a.last_reaction_close_ms>a.pre_event_end_ms||a.last_reaction_close_ms<=a.known_at_ms))||r.above_band_now!==(e.reference_price>e.upper))return \'\';\n let prior=\'\';\n if(a.label===\'PRIOR_REPEATED\'&&a.separate_reactions>=2)prior=\'반등 시작 전, 같은 가격대에서 별도의 지지 반응이 \'+a.separate_reactions+\'번 확인됐어요.\';\n else if(a.label===\'PRIOR_ONCE\'&&a.separate_reactions===1)prior=\'반등 시작 전, 같은 가격대에서 별도의 지지 반응이 1번 확인됐어요.\';\n else if(a.label===\'PRIOR_BROKEN\'&&a.separate_reactions===0&&num(a.last_break_close_ms)&&a.last_break_close_ms<=a.pre_event_end_ms)prior=\'이전 이탈 뒤 확인된 별도 지지 반응이 없어요.\';\n else if(a.label===\'PIVOT_ONLY\'&&a.separate_reactions===0&&a.last_break_close_ms===null)prior=\'확정 저점은 있었지만 이전의 별도 지지 반응은 확인되지 않았어요.\';\n if(!prior)return \'\';\n let recovery=\'\';\n if(r.above_band_now&&num(r.first_above_close_ms)&&r.first_above_close_ms>=e.event_close_ms&&r.first_above_close_ms<=e.reference_close_ms){\n  if(r.label===\'ABOVE_NOT_SEPARATELY_TESTED\'&&r.separate_contacts===0)recovery=\'지지 상단은 회복했지만, 가격이 완전히 벗어났다가 다시 닿은 재시험은 아직 확인되지 않았어요.\';\n  else if(r.separate_contacts>0&&num(r.last_contact_close_ms)&&r.last_contact_close_ms>r.first_above_close_ms&&r.last_contact_close_ms<=e.reference_close_ms){\n   if(r.label===\'ABOVE_SEPARATE_HELD\'&&r.last_contact_result===\'HELD\')recovery=\'가격대에서 완전히 벗어난 뒤 다시 닿은 봉이 지지 상단 위에서 마감했어요.\';\n   if(r.label===\'ABOVE_RETEST_UNCONFIRMED\'&&r.last_contact_result===\'INSIDE\')recovery=\'가격대에서 벗어났다가 다시 닿았지만 지지 유지가 명확하지 않았어요.\';\n  }\n }else if(!r.above_band_now&&r.separate_contacts===0){\n  if(e.reference_price<e.lower&&r.label===\'BELOW_AFTER_ABOVE\')recovery=\'지지 상단을 회복했다가 다시 지지 아래로 내려왔어요.\';\n  if(e.reference_price<e.lower&&r.label===\'BELOW_BAND\')recovery=\'아직 지지 가격대 아래에서 마감했어요.\';\n  if(e.reference_price>=e.lower&&e.reference_price<=e.upper&&r.label===\'INSIDE_BAND\')recovery=\'지지 가격대 안으로 들어왔지만 아직 상단 위로 회복하지 못했어요.\';\n }\n if(!recovery)return \'\';\n return \'<div class="price-story-528"><p><b>반등 구조 다시 확인</b></p><p>\'+prior+\'</p><p>\'+recovery+\'</p><p>이전 지지 가격대의 관측 근거이며 현재 지지선 등급이나 상승 확률을 뜻하지 않아요.</p></div>\';\n}\n\nfunction reboundEma541(x){\n const q=x.rebound_quality_537||{},b=q.episode||{},r=x.rebound_532?.episode||{},a=x.rebound_alignment_535||{},v=x.rebound_ema_541||{},ep=v.episode||{};\n if(q.status!==\'AVAILABLE\'||!reboundQuality537(x))return \'\';\n const missing=\'<div class="price-story-528"><p><b>반등과 이동평균선:</b> 이 반등과 같은 시간의 EMA 근거를 확인하지 못했어요.</p></div>\';\n if(!Object.prototype.hasOwnProperty.call(x,\'rebound_ema_541\'))return \'\';\n const tf=x.mode===\'scalp\'?\'15m\':x.mode===\'swing\'?\'1H\':null,step={\'15m\':900000,\'1H\':3600000}[tf];\n const keys=[\'stage\',\'frame\',\'lower\',\'upper\',\'reference_close_ms\',\'reference_price\',\'observed_low_close_ms\',\'observed_low\',\'event_close_ms\'];\n if(!step||v.version!==\'5.41\'||v.status!==\'AVAILABLE\'||v.source_exchange!==\'bitget\'||v.symbol!==x.symbol||v.as_of_ms!==x.analysis_as_of_ms||v.used_in_score!==false||v.entry_gate_changed!==false||v.order_authorized!==false||v.is_probability!==false||b.frame!==tf||!keys.every(k=>ep[k]===b[k]&&b[k]===r[k]&&b[k]===a.episode?.[k]))return missing;\n const f=emaFrame539(x,tf),end=ep.reference_close_ms,start=ep.observed_low_close_ms,p0=ep.low_close_price,p1=ep.reference_price;\n const positive=n=>Number.isFinite(n)&&n>0,sign=n=>n>0?\'UP\':n<0?\'DOWN\':\'FLAT\',close=(a,b)=>Number.isFinite(a)&&Number.isFinite(b)&&Math.abs(a-b)<=1e-8*Math.max(1,Math.abs(b));\n if(!f||f.reference_close_ms!==end||f.reference_price!==p1||!positive(p0)||p0!==r.low_candle_close||!positive(p1)||!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||start>end||end-start>11*step||(end-start)%step||v.bars_since_low!==(end-start)/step||v.window_status!==(start===end?\'WAIT_NEXT_CLOSE\':\'OBSERVED\')||ep.position!==(p1>ep.upper?\'ABOVE\':p1<ep.lower?\'BELOW\':\'INSIDE\'))return missing;\n const values=v.ema||{},low=[],current=[],rows=[];\n for(const k of [20,50,120,200,365]){\n  const z=f.values[k],w=values[k],s=z?.chart_trace?.find(t=>t.open_time_ms===start-step)?.price,t=z?.price;\n  if(!positive(s)||!positive(t)){if(w)return missing;continue}\n  const ab=p0>s,ae=p1>t,trans=start===end?\'WAIT_NEXT_CLOSE\':ae?(ab?\'HELD_ABOVE\':\'RECOVERED\'):(ab?\'LOST\':\'NOT_ABOVE\');\n  if(!w||w.period!==k||w.low_close_ema!==s||w.reference_close_ema!==t||!close(w.change_pct,(t/s-1)*100)||w.direction!==sign(t-s)||w.transition!==trans||w.low_in_band!==(ep.lower<=s&&s<=ep.upper)||w.current_in_band!==(ep.lower<=t&&t<=ep.upper))return missing;\n  if(w.low_in_band)low.push(k);if(w.current_in_band)current.push(k);\n  const labels={RECOVERED:\'저점 이후 위로 회복\',HELD_ABOVE:\'두 시점 모두 위\',LOST:\'저점 이후 아래로 이탈\',NOT_ABOVE:\'아직 위로 회복하지 못함\',WAIT_NEXT_CLOSE:\'다음 확정봉 대기\'};\n  rows.push({k,text:\'EMA\'+k+\' \'+labels[trans]+\' · 이평선 \'+({UP:\'상승\',DOWN:\'하락\',FLAT:\'보합\'}[w.direction])});\n }\n if(!rows.length||Object.keys(values).length!==rows.length||JSON.stringify(low)!==JSON.stringify(v.low_band_periods)||JSON.stringify(current)!==JSON.stringify(v.current_band_periods))return missing;\n if(start===end)return \'<div class="price-story-528"><p><b>반등과 이동평균선 (\'+emaFrameName539(tf)+\'):</b> 저점 봉이 방금 확정됐어요. 다음 봉부터 변화와 OI를 비교해요.</p></div>\';\n const flow=v.flow||{},af=a.flow||{},qf=q.flow||{},same=af.start_ms===start&&af.end_ms===end&&af.price_frame===tf&&af.start_close===p0&&af.end_close===p1&&af.source_exchange===\'bitget\'&&af.used_in_score===false&&[\'PRICE_VOLUME_AVAILABLE\',\'ALIGNED_CONTEXT_AVAILABLE\'].includes(af.status);\n const good=(key,name)=>same&&Number.isFinite(flow[key])&&flow[key]===af[key]&&flow[name]===qf[name];\n const pd=good(\'price_change_pct\',\'price_direction\')&&flow.price_direction===sign(flow.price_change_pct)?flow.price_direction:\'UNKNOWN\';\n const vd=good(\'volume_ratio\',\'volume_context\')&&flow.volume_ratio>=0&&[\'ABOVE\',\'BELOW\',\'EQUAL\'].includes(flow.volume_context)&&flow.volume_context===af.volume_context?flow.volume_context:\'UNKNOWN\';\n const od=good(\'oi_change_pct\',\'oi_direction\')&&af.status===\'ALIGNED_CONTEXT_AVAILABLE\'&&af.oi_value_kind===\'LAST_OBSERVATION_WITHIN_BUCKET\'&&flow.oi_direction===sign(flow.oi_change_pct)?flow.oi_direction:\'UNKNOWN\';\n const word={UP:\'상승\',DOWN:\'하락\',FLAT:\'변화 없음\',UNKNOWN:\'미확인\'},vol={ABOVE:\'평소보다 많음\',BELOW:\'평소보다 적음\',EQUAL:\'평소 수준\',UNKNOWN:\'미확인\'};\n const position={ABOVE:\'이전 지지 가격대 위에서 마감\',BELOW:\'이전 지지 가격대 아래에서 마감\',INSIDE:\'이전 지지 가격대 안에서 마감\'}[ep.position];\n const price=pd===\'UNKNOWN\'?\'미확인\':word[pd]+\' \'+(flow.price_change_pct>0?\'+\':\'\')+flow.price_change_pct.toFixed(2)+\'%\';\n const oi=od===\'UNKNOWN\'?\'같은 시각 자료 미확인\':({UP:\'증가\',DOWN:\'감소\',FLAT:\'변화 없음\'}[od])+\' \'+(flow.oi_change_pct>0?\'+\':\'\')+flow.oi_change_pct.toFixed(2)+\'%\';\n const volText=vol[vd]+(vd===\'UNKNOWN\'?\'\':\' (\'+flow.volume_ratio.toFixed(2)+\'배)\');\n const fast=rows.filter(w=>w.k===20||w.k===50),others=rows.filter(w=>w.k!==20&&w.k!==50);\n const overlap=\'저점 봉 마감: \'+(low.length?low.map(k=>\'EMA\'+k).join(\'·\'):\'겹침 없음\')+\' / 현재 확정봉: \'+(current.length?current.map(k=>\'EMA\'+k).join(\'·\'):\'겹침 없음\');\n return \'<div class="price-story-528"><p><b>반등과 이평선 함께 확인 (\'+emaFrameName539(tf)+\')</b></p><p><b>\'+position+\'</b> · 저점 봉 마감 이후 \'+v.bars_since_low+\'개 확정봉</p><p>\'+e((fast.length?fast:rows).map(w=>w.text).join(\' / \'))+\'</p><p>가격: \'+e(price)+\' · 거래량: \'+e(volText)+\'</p><p>미결제약정(OI): \'+e(oi)+\'</p><details><summary>다른 EMA와 이전 지지 가격대 겹침</summary><p>\'+e(others.map(w=>w.text).join(\' / \'))+\'</p><p>\'+e(overlap)+\'</p></details><small>저점 봉 마감과 현재 확정봉을 비교했어요. 봉 중간의 실제 반응이나 롱·숏의 증가를 단정하지 않으며 점수와 진입 기준에는 반영하지 않아요.</small></div>\';\n}\n\nfunction reboundPanel535(x){const r=rebound532(x);return (r?r+reboundAlignment535(x)+reboundQuality537(x)+reboundEma541(x):reaction529(x))+oiArchive536(x);}\n\nfunction levelData533(x){\n const r=x.level_strength_533||{},p=x.reversal_path_514||{};\n const f={\'5m\':\'5분\',\'15m\':\'15분\',\'30m\':\'30분\',\'1H\':\'1시간\',\'4H\':\'4시간\',\'1D\':\'1일\'};\n if(r.version!==\'5.33\'||r.status!==\'AVAILABLE\'||p.status!==\'AVAILABLE\'||r.lookback_bars!==96||!Number.isFinite(x.analysis_as_of_ms)||r.source_exchange!==\'bitget\'||r.used_in_score!==false||r.entry_gate_changed!==false||r.order_authorized!==false||r.is_probability!==false||!f[r.reference_frame]||p.history_timeframe!==r.reference_frame||p.reference_price!==r.reference_price||p.reference_close_ms!==r.reference_close_ms||!Number.isFinite(r.reference_price)||r.reference_price<=0||!Number.isFinite(r.reference_close_ms)||r.reference_close_ms>x.analysis_as_of_ms||!Array.isArray(r.verified_frames)||!r.verified_frames.includes(r.reference_frame))return null;\n return r;\n}\nfunction levelPrice533(v){return Number.isFinite(v)&&v>0?v.toLocaleString(\'en-US\',{maximumSignificantDigits:9}):\'미확인\';}\nfunction levelLabel533(z){\n const name=z.side===\'SUPPORT\'?\'지지\':\'저항\';\n return ({STRONG:\'강한 \'+name+\' 후보\',WATCH:\'주목할 \'+name+\' 후보\',BASIC:\'일반 \'+name+\' 후보\',LIMITED:\'근거 적음\',RECHECK:\'이탈 뒤 재확인 필요\',CONTACT:\'가격대 내부 · 방향 미확정\',WRONG_SIDE:\'반대편 마감 · 재검토\'})[z.grade]||\'근거 미확인\';\n}\nfunction levelReason533(z){\n const fn={\'5m\':\'5분\',\'15m\':\'15분\',\'30m\':\'30분\',\'1H\':\'1시간\',\'4H\':\'4시간\',\'1D\':\'1일\'};\n const frames=z.pivot_frames||[],word=z.side===\'SUPPORT\'?\'별도 반등\':\'다시 상승이 막힌 경우\';\n const a=frames.length?frames.map(f=>fn[f]).join(\'·\')+\'봉에서 과거 \'+(z.side===\'SUPPORT\'?\'저점\':\'고점\')+\' 확인\':\'해당 가격대의 확정 저점·고점 근거 부족\';\n const b=z.separate_reactions>0?\' · 이후 \'+word+\' \'+z.separate_reactions+\'회\':\' · 이후 별도 반응 미확인\';\n return a+b+(z.grade===\'RECHECK\'?\' · 반대편으로 마감한 뒤 재시험 필요\':\'\');\n}\nfunction levelZone533(r,side,z){\n const d=r?.sides?.[side];if(!d||!Array.isArray(d.zones)||!z)return null;\n const v=d.zones.find(q=>q.side===side&&q.low===z.low&&q.high===z.high);\n if(!v||!Number.isFinite(v.low)||v.low<=0||!Number.isFinite(v.high)||v.high<=v.low||![\'STRONG\',\'WATCH\',\'BASIC\',\'LIMITED\',\'RECHECK\',\'CONTACT\',\'WRONG_SIDE\'].includes(v.grade)||!Array.isArray(v.pivot_frames)||!v.pivot_frames.every(f=>r.verified_frames.includes(f))||!Number.isInteger(v.separate_reactions)||v.separate_reactions<0||!Number.isFinite(v.distance_pct)||v.distance_pct<0||(v.grade===\'STRONG\'&&(r.complete_coverage!==true||v.pivot_frames.length===0||!(v.separate_reactions>=2||(v.pivot_frames.length>=2&&v.separate_reactions>=1)))))return null;\n const p=r.reference_price,position=p>=v.low&&p<=v.high?\'INSIDE\':(side===\'SUPPORT\'?p>v.high:p<v.low)?\'EXPECTED_SIDE\':\'OPPOSITE_SIDE\';\n if(position!==v.position||(v.grade===\'STRONG\'&&position!==\'EXPECTED_SIDE\'))return null;\n return v;\n}\nfunction emaData539(x){\n const r=x.ema_context_539||{};\n if(r.version!==\'5.39\'||r.status!==\'AVAILABLE\'||r.source_exchange!==\'bitget\'||r.symbol!==x.symbol||r.as_of_ms!==x.analysis_as_of_ms||!Number.isSafeInteger(r.as_of_ms)||r.used_in_score!==false||r.entry_gate_changed!==false||r.order_authorized!==false||r.is_probability!==false||r.method!==\'SMA_SEED_THEN_RECURSIVE_EMA\'||r.target_closed_bars!==540||JSON.stringify(r.periods)!==\'[20,50,120,200,365]\')return null;\n return r;\n}\nfunction emaFrame539(x,tf){\n const r=emaData539(x),v=r?.frames?.[tf],ms={\'5m\':300000,\'15m\':900000,\'30m\':1800000,\'1H\':3600000,\'4H\':14400000,\'1D\':86400000}[tf],periods=[20,50,120,200,365];\n const integer=n=>Number.isSafeInteger(n)&&n>=0,positive=n=>Number.isFinite(n)&&n>0,eq=(a,b)=>Number.isFinite(a)&&Number.isFinite(b)&&Math.abs(a-b)<1e-7*Math.max(1,Math.abs(b));\n if(!v||v.status!==\'AVAILABLE\'||v.timeframe!==tf||!ms||!integer(v.reference_close_ms)||v.reference_close_ms>r.as_of_ms||r.as_of_ms-v.reference_close_ms>ms+120000||!positive(v.reference_price)||!integer(v.closed_bar_count)||!integer(v.base_closed_count)||v.base_closed_count<64||v.closed_bar_count<v.base_closed_count||v.added_count!==v.closed_bar_count-v.base_closed_count||v.closed_bar_count>5000||!integer(v.first_open_ms)||v.first_open_ms+ms*v.closed_bar_count!==v.reference_close_ms||!integer(v.pages)||v.pages>2)return null;\n const values=v.values||{},ready=[],missing=[],comp=[];\n for(const k of periods){\n  const a=values[k];\n  if(v.closed_bar_count<k){if(a!==null)return null;missing.push(k);continue}\n  if(!a||!positive(a.price)||a.warmup_after_seed!==v.closed_bar_count-k||!eq(a.distance_pct,(v.reference_price/a.price-1)*100))return null;\n  if(v.closed_bar_count>=k+5){if(!positive(a.previous_5bar_price)||!eq(a.slope_5bar_pct,(a.price/a.previous_5bar_price-1)*100))return null;comp.push(k)}\n  else if(a.previous_5bar_price!==null||a.slope_5bar_pct!==null)return null;\n  if(!Array.isArray(a.chart_trace)||a.chart_trace.length!==Math.min(24,v.closed_bar_count-k+1)||!a.chart_trace.every((b,i)=>positive(b.price)&&b.open_time_ms===v.reference_close_ms-(a.chart_trace.length-i)*ms)||!eq(a.chart_trace.at(-1).price,a.price))return null;\n  ready.push(k);\n }\n const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b),prices=ready.map(k=>values[k].price);\n const order=prices.length<2?\'UNAVAILABLE\':prices.every((a,i)=>i===0||prices[i-1]>a)?\'BULLISH\':prices.every((a,i)=>i===0||prices[i-1]<a)?\'BEARISH\':\'MIXED\';\n if(!same(v.ready_periods,ready)||!same(v.missing_periods,missing)||v.array!==order)return null;\n if(comp.length>=2){\n  const a=comp.map(k=>values[k].price),b=comp.map(k=>values[k].previous_5bar_price),now=(Math.max(...a)/Math.min(...a)-1)*100,prev=(Math.max(...b)/Math.min(...b)-1)*100,s=v.spread;\n  if(!s||!same(s.periods,comp)||!eq(s.now_pct,now)||!eq(s.previous_pct,prev)||!eq(s.change_pp,now-prev))return null;\n }else if(v.spread!==null)return null;\n return v;\n}\nfunction emaFrameName539(tf){return ({\'5m\':\'5분봉\',\'15m\':\'15분봉\',\'30m\':\'30분봉\',\'1H\':\'1시간봉\',\'4H\':\'4시간봉\',\'1D\':\'일봉\'})[tf]||\'시간봉\';}\nfunction emaSummary539(x,detail=false){\n if(!Object.prototype.hasOwnProperty.call(x,\'ema_context_539\'))return \'\';\n const r=emaData539(x),tfs=x.mode===\'swing\'?[\'1H\',\'4H\',\'1D\']:[\'5m\',\'15m\',\'30m\',\'1H\'],heading=\'이동평균선(EMA) 분석\';\n if(!r)return \'<div class="price-story-528"><b>\'+heading+\'</b><p>현재 확인 가능한 EMA 참고 자료가 없어요. 기존 기술적 점수는 그대로예요.</p></div>\';\n const rows=tfs.map(tf=>{\n  const v=emaFrame539(x,tf),name=emaFrameName539(tf);if(!v)return \'<p><b>\'+name+\'</b> · 확정봉 자료 미확인</p>\';\n  const count=v.ready_periods.length,order=({BULLISH:\'정배열\',BEARISH:\'역배열\',MIXED:\'혼합 배열\',UNAVAILABLE:\'배열 미확인\'})[v.array],color=v.array===\'BULLISH\'?\'#6ce3c6\':v.array===\'BEARISH\'?\'#ffb2b2\':\'inherit\';\n  const prefix=count===5?\'5개 EMA\':(\'확인된 \'+count+\'개 EMA\');\n  const missing=v.missing_periods.length?\' · \'+v.missing_periods.map(k=>\'EMA\'+k).join(\'·\')+\' 미확인\':\'\';\n  const s=v.spread,spread=s?\'5봉 전과 비교해 \'+s.periods.length+\'개 이평선 간격이 \'+(Math.abs(s.change_pp)<.005?\'거의 그대로예요.\':s.change_pp>0?\'넓어졌어요(확산).\':\'좁아졌어요(수렴).\'):\'이평선 간격 변화 미확인\';\n  const change=v.ready_periods.map(k=>v.values[k].slope_5bar_pct).filter(Number.isFinite),up=change.filter(a=>a>0).length,down=change.filter(a=>a<0).length;\n  const slope=change.length?\' · 5봉 기울기: 상승 \'+up+\'개, 하락 \'+down+\'개\'+(change.length-up-down?\' 보합 \'+(change.length-up-down)+\'개\':\'\'):\' · 기울기 미확인\';\n  const table=\'<table class="prices">\'+r.periods.map(k=>{const a=v.values[k];return \'<tr><td>EMA \'+k+\'</td><td>\'+(a?levelPrice533(a.price):\'최소 \'+k+\'봉 필요\')+\'</td><td>\'+(a&&Number.isFinite(a.slope_5bar_pct)?\'5봉 \'+(a.slope_5bar_pct>0?\'+\':\'\')+a.slope_5bar_pct.toFixed(3)+\'%\':a?\'5봉 변화 확인에 \'+(k+5)+\'봉 필요\':\'미확인\')+\'</td></tr>\';}).join(\'\')+\'</table>\';\n  return \'<div style="margin:10px 0"><b>\'+name+\' · <span style="color:\'+color+\'">\'+prefix+\' \'+order+\'</span></b><p><small>확정봉 \'+v.closed_bar_count+\'개(추가 \'+v.added_count+\'개)\'+missing+e(slope)+\'</small></p><p>\'+e(spread)+\'</p>\'+(detail?table:\'<details><summary>EMA별 가격·기울기</summary>\'+table+\'</details>\')+\'</div>\';\n }).join(\'\');\n return \'<div class="price-story-528"><b>\'+heading+\'</b>\'+rows+\'<small>별도 과거 확정봉으로 계산한 참고값이며 종합점수와 진입 기준에는 반영하지 않아요. 자료 기간·초기값에 따라 거래소 차트와 차이가 날 수 있고 배열이나 수렴만으로 반전을 단정하지 않아요.</small></div>\';\n}\nfunction emaOverlap539(x,group,side,z){\n const r=emaData539(x),rank=levelData538(x),list=r?.overlaps?.[group]?.[side];\n if(!rank||!Array.isArray(list)||!z||![\'SUPPORT\',\'RESISTANCE\'].includes(side))return \'\';\n const item=list.find(v=>v.ordinal===z.ordinal&&v.low===z.low&&v.high===z.high);\n if(!item||!Array.isArray(item.matches))return \'\';\n const groups={},seen=new Set(),directions=[];\n for(const v of item.matches){\n  if(!v||typeof v!==\'object\')continue;\n  const f=emaFrame539(x,v.frame),a=f?.values?.[v.period],key=v.frame+\'/\'+v.period;\n  if(!f||!a||!rank.required_frames.includes(v.frame)||![20,50,120,200,365].includes(v.period)||f.reference_close_ms!==v.reference_close_ms||v.reference_close_ms>rank.reference_close_ms||a.price!==v.price||v.price<z.low||v.price>z.high||seen.has(key))continue;\n  seen.add(key);\n  const s=a.slope_5bar_pct,valid=Number.isFinite(s),direction=!valid?\'변화 미확인\':s>0?\'상승\':s<0?\'하락\':\'보합\';\n  if(valid)directions.push(Math.sign(s));\n  const change=!valid?\'\':s===0?\' 0%\':Math.abs(s)<.001?\' (변화폭 0.001% 미만)\':\' \'+(s>0?\'+\':\'\')+s.toFixed(3)+\'%\';\n  (groups[v.frame]??=[]).push({k:v.period,t:\'EMA \'+v.period+\' \'+direction+change+\' (\'+levelPrice533(a.price)+\')\'});\n }\n const out=Object.entries(groups).map(([tf,ks])=>emaFrameName539(tf)+\' \'+ks.sort((a,b)=>a.k-b.k).map(v=>v.t).join(\' · \'));\n if(!out.length)return \'\';\n const aligned=side===\'SUPPORT\'?1:-1;\n const note=directions.length!==seen.size?\'일부 이평선 방향 미확인\':directions.every(d=>d===aligned)?(side===\'SUPPORT\'?\'겹친 이평선이 모두 상승 중\':\'겹친 이평선이 모두 하락 중\'):directions.every(d=>d===-aligned)?(side===\'SUPPORT\'?\'겹친 이평선이 모두 하락 중\':\'겹친 이평선이 모두 상승 중\'):directions.every(d=>d===0)?\'겹친 이평선이 모두 보합\':\'겹친 이평선 방향이 섞여 있어요\';\n return \'<br><small>같은 가격대 이평선: \'+e(out.join(\' / \'))+\'<br>\'+e(note)+\' · 최근 5개 확정봉 동안의 변화예요. 실제 지지·저항 반응은 별도로 확인하며 점수에는 더하지 않아요.</small>\';\n}\n\nfunction levelData538(x){\n const r=x.level_rank_538||{},p=x.reversal_path_514||{},frames=x.mode===\'scalp\'?[\'5m\',\'15m\',\'30m\',\'1H\']:x.mode===\'swing\'?[\'1H\',\'4H\',\'1D\']:null;\n if(!frames||r.version!==\'5.38\'||r.status!==\'AVAILABLE\'||r.source_exchange!==\'bitget\'||r.used_in_score!==false||r.entry_gate_changed!==false||r.order_authorized!==false||r.is_probability!==false||r.ranking_basis!==\'CONFIRMED_MULTIFRAME_NO_DISTANCE\'||r.lookback_bars!==160||p.status!==\'AVAILABLE\'||p.score_is_probability!==false||p.history_timeframe!==r.reference_frame||r.reference_frame!==frames[0]||p.reference_price!==r.reference_price||p.reference_close_ms!==r.reference_close_ms||!Number.isFinite(r.reference_price)||r.reference_price<=0||!Number.isSafeInteger(r.reference_close_ms)||r.reference_close_ms>x.analysis_as_of_ms||!Array.isArray(r.required_frames)||JSON.stringify(r.required_frames)!==JSON.stringify(frames)||!Array.isArray(r.verified_frames)||!r.verified_frames.includes(frames[0])||new Set(r.verified_frames).size!==r.verified_frames.length||!r.verified_frames.every(t=>frames.includes(t))||r.complete_coverage!==(r.verified_frames.length===frames.length))return null;\n return r;\n}\nfunction levelGroup538(x,r,group,side){\n const g=r?.groups?.[group]?.[side],dir=side===\'SUPPORT\'?\'DOWN\':\'UP\',p=x.reversal_path_514||{},paths=p[group];\n if(!Array.isArray(paths)||!g||!Array.isArray(g.zones)||!Array.isArray(g.best_ordinals))return null;\n const m=paths.filter(v=>v.direction===dir);if(m.length!==1||!Array.isArray(m[0].zones)||m[0].zones.length!==g.zones.length||g.zones.length>(group===\'paths\'?3:5))return null;\n const order={STRONG:4,WATCH:3,BASIC:2,LIMITED:1,RECHECK:0,CONTACT:-1,WRONG_SIDE:-2},ms={\'5m\':300000,\'15m\':900000,\'30m\':1800000,\'1H\':3600000,\'4H\':14400000,\'1D\':86400000};\n const max=(v)=>Math.max(0,...v); const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);\n const ni=v=>Number.isSafeInteger(v)&&v>=0;\n for(let i=0;i<g.zones.length;i++){\n  const z=g.zones[i],orig=m[0].zones[i],b=z.by_frame||{};\n  if(z.ordinal!==i+1||z.side!==side||z.low!==orig.low||z.high!==orig.high||!Number.isFinite(z.low)||z.low<=0||!Number.isFinite(z.high)||z.high<=z.low||!Number.isFinite(z.distance_pct)||z.distance_pct<0||(Object.keys(b).length!==r.verified_frames.length||!r.verified_frames.every(t=>Object.prototype.hasOwnProperty.call(b,t)))||!r.verified_frames.every(t=>ni(b[t].pivot_count)&&ni(b[t].reactions)&&ni(b[t].closed_bars)&&b[t].closed_bars>=64&&b[t].closed_bars<=160&&b[t].reactions<=b[t].closed_bars&&(b[t].reactions===0?b[t].last_reaction_ms===null:ni(b[t].last_reaction_ms)&&b[t].last_reaction_ms<=r.reference_close_ms&&(z.last_break_ms===null||b[t].last_reaction_ms>z.last_break_ms))))return null;\n  const pf=r.verified_frames.filter(t=>b[t].pivot_count>0),rf=r.verified_frames.filter(t=>b[t].reactions>0),hits=max(rf.map(t=>b[t].reactions));\n  const countTF=rf.slice().sort((a,c)=>b[c].reactions-b[a].reactions||ms[c]-ms[a])[0]||null;\n  const pos=r.reference_price>=z.low&&r.reference_price<=z.high?\'INSIDE\':(side===\'SUPPORT\'?r.reference_price>z.high:r.reference_price<z.low)?\'EXPECTED_SIDE\':\'OPPOSITE_SIDE\';\n  if(!same(z.pivot_frames,pf)||!same(z.reaction_frames,rf)||z.max_separate_reactions!==hits||z.reaction_count_frame!==countTF||pos!==z.position||!(z.last_break_ms===null||ni(z.last_break_ms)&&z.last_break_ms<=r.reference_close_ms))return null;\n  const grade=pos!==\'EXPECTED_SIDE\'?(pos===\'INSIDE\'?\'CONTACT\':\'WRONG_SIDE\'):z.last_break_ms!==null&&!hits?\'RECHECK\':r.complete_coverage&&pf.length&&(hits>=2||(pf.length>=2&&hits>=1))?\'STRONG\':hits||pf.length>=2?\'WATCH\':pf.length?\'BASIC\':\'LIMITED\';\n  if(z.grade!==grade||!same(z.evidence_key,[order[grade],hits,max(rf.map(t=>ms[t])),max(pf.map(t=>ms[t])),pf.length]))return null;\n }\n const eligible=g.zones.filter(z=>z.position===\'EXPECTED_SIDE\'&&order[z.grade]>=2);\n const cmp=(a,b)=>{for(let i=0;i<a.length;i++)if(a[i]!==b[i])return b[i]-a[i];return 0};\n const sorted=eligible.slice().sort((a,b)=>cmp(a.evidence_key,b.evidence_key));\n const best=sorted.length?eligible.filter(v=>cmp(v.evidence_key,sorted[0].evidence_key)===0).map(v=>v.ordinal):[];\n if(!same(best,g.best_ordinals)||g.tie!==(best.length>1)||g.has_strong!==g.zones.some(z=>z.grade===\'STRONG\'))return null;\n return g;\n}\nfunction levelReason538(z){\n const tf={\'5m\':\'5분\',\'15m\':\'15분\',\'30m\':\'30분\',\'1H\':\'1시간\',\'4H\':\'4시간\',\'1D\':\'일\'};\n const p=z.pivot_frames.length?z.pivot_frames.map(t=>tf[t]+\'봉\').join(\'·\')+\' 확정 \'+(z.side===\'SUPPORT\'?\'저점\':\'고점\'):\'확정 \'+(z.side===\'SUPPORT\'?\'저점\':\'고점\')+\' 미확인\';\n const react=z.reaction_frames.length?z.reaction_frames.map(t=>tf[t]+\'봉 \'+z.by_frame[t].reactions+\'회\').join(\'·\')+\' \'+(z.side===\'SUPPORT\'?\'별도 반등\':\'별도 저항 반응\'):\'별도 반응 미확인\';\n return p+\' · \'+react+(z.last_break_ms!==null?\' · 이전 이탈 이후의 반응만 비교\':\'\');\n}\nfunction levelBadge538(g,z){\n const side=z.side===\'SUPPORT\'?\'지지\':\'저항\',best=g.best_ordinals.includes(z.ordinal);\n if(best&&z.grade===\'STRONG\')return (g.tie?\'공동 최강 \':\'가장 강한 \')+side+\' 후보\';\n if(best)return (g.tie?\'공동 근거 우선\':\'근거 우선\')+\' · 강한 \'+side+\' 기준 미충족\';\n return levelLabel533(z);\n}\nfunction levelSummary538(x){\n const r=levelData538(x),missing=\'<div class="price-story-528"><b>중요 지지·저항 한눈에</b><p>가격대별 비교 자료가 부족해 가장 강한 후보를 구분하지 못했어요.</p></div>\';\n if(!r)return missing;\n const range=z=>levelPrice533(z.low)+\' ~ \'+levelPrice533(z.high)+\' USDT\';\n const list=(group,side)=>{\n  const g=levelGroup538(x,r,group,side),label=side===\'SUPPORT\'?\'지지\':\'저항\';\n  if(!g||!g.zones.length)return \'<p><b>\'+label+\':</b> 비교할 가격대 자료 부족</p>\';\n  const best=g.best_ordinals.map(i=>i+\'차\').join(\'·\');\n  const intro=g.has_strong?\'<p><b style="color:#6ce3c6">\'+best+\' \'+(g.tie?\'공동 최강 \':\'가장 강한 \')+label+\' 후보</b></p>\':best?\'<p><b>\'+best+\' 근거 우선</b> · 강한 \'+label+\' 기준 미충족</p>\':\'<p>강한 \'+label+\' 근거 미확인</p>\';\n  const rows=g.zones.map(z=>\'<p style="margin:6px 0"><b>\'+z.ordinal+\'차 \'+label+\' · \'+e(range(z))+\'</b><br><span style="color:\'+(g.best_ordinals.includes(z.ordinal)&&z.grade===\'STRONG\'?\'#6ce3c6\':z.grade===\'WATCH\'?\'#ffd99d\':\'inherit\')+\'">\'+e(levelBadge538(g,z))+\'</span><br><small>\'+e(levelReason538(z))+\'</small>\'+emaOverlap539(x,group,side,z)+\'</p>\').join(\'\');\n  const absent=group===\'paths\'&&g.zones.length<3?\'<small>나머지 차수는 확인된 가격대가 없어요.</small>\':\'\';\n  return \'<div style="margin:10px 0"><b>\'+label+\' 가격대 비교</b>\'+intro+rows+absent+\'</div>\';\n };\n const both=g=>list(g,\'SUPPORT\')+list(g,\'RESISTANCE\');\n const near=r.groups?.nearby_paths;\n return \'<div class="price-story-528"><p><b>중요 지지·저항 한눈에</b></p><small>차수는 기존 가격대의 순서, 강도는 확정봉 근거로 별도 비교해요.</small>\'+both(\'paths\')+(near&&Object.values(near).some(g=>g.zones?.length)?\'<details><summary>가까운 1시간봉 가격대 별도 비교</summary>\'+both(\'nearby_paths\')+\'</details>\':\'\')+\'<small>\'+(r.complete_coverage?\'각 시간봉에서 최근 최대 160개 확정봉의 근거를 비교했어요.\':\'일부 시간봉 자료가 부족해 강한 후보를 확정하지 않아요.\')+\' 같은 가격 반응을 여러 시간봉에서 중복 합산하지 않아요. 거리는 강도 순위에 반영하지 않으며, 강한 후보도 이탈할 수 있어요. 점수·승률·주문 신호가 아니에요.</small></div>\';\n}\n\nfunction levelTag533(x,direction,z,group=\'paths\'){\n if(Object.prototype.hasOwnProperty.call(x,\'level_rank_538\')){\n  const r=levelData538(x),g=levelGroup538(x,r,group,direction===\'DOWN\'?\'SUPPORT\':\'RESISTANCE\'),v=g?.zones.find(q=>q.low===z.low&&q.high===z.high);\n  return v?\'<span style="display:block;margin:5px 0"><b style="color:\'+(g.best_ordinals.includes(v.ordinal)&&v.grade===\'STRONG\'?\'#6ce3c6\':\'inherit\')+\'">\'+e(v.ordinal+\'차 · \'+levelBadge538(g,v))+\'</b> · \'+e(levelReason538(v))+emaOverlap539(x,group,direction===\'DOWN\'?\'SUPPORT\':\'RESISTANCE\',v)+\'</span>\':\'\';\n }\n\n const r=levelData533(x);if(!r)return \'\';\n const v=levelZone533(r,direction===\'DOWN\'?\'SUPPORT\':\'RESISTANCE\',z);if(!v)return \'\';\n const color=v.grade===\'STRONG\'?\'#6ce3c6\':v.grade===\'WATCH\'?\'#ffd99d\':v.grade===\'RECHECK\'||v.grade===\'WRONG_SIDE\'?\'#ffb2b2\':\'inherit\';\n return \'<span style="display:block;margin:5px 0"><b style="color:\'+color+\'">\'+e(levelLabel533(v))+\'</b> · \'+e(levelReason533(v))+\'</span>\';\n}\nfunction levelContext534(x,r,side,key,z){\n const c=x.level_context_534,p=x.reversal_path_514||{},d=c?.sides?.[side]?.[key];\n if(!z||!d||c.version!==\'5.34\'||c.status!==\'AVAILABLE\'||c.source_exchange!==\'bitget\'||c.used_in_score!==false||c.entry_gate_changed!==false||c.order_authorized!==false||c.is_probability!==false||c.distance_basis!==\'WILDER_ATR14_SAME_FRAME\'||c.reference_frame!==r.reference_frame||c.reference_price!==r.reference_price||c.reference_close_ms!==r.reference_close_ms||!Number.isFinite(c.atr14)||c.atr14<=0||c.atr14!==p.atr14_wilder||d.side!==side||d.low!==z.low||d.high!==z.high||z.position!==\'EXPECTED_SIDE\')return \'\';\n const gap=side===\'SUPPORT\'?r.reference_price-z.high:z.low-r.reference_price;\n if(!Number.isFinite(d.gap_to_near_edge_atr)||d.gap_to_near_edge_atr<0||Math.abs(d.gap_to_near_edge_atr-gap/c.atr14)>0.000001||d.recheck_boundary!==(side===\'SUPPORT\'?z.low:z.high)||d.recheck_on_close!==(side===\'SUPPORT\'?\'BELOW\':\'ABOVE\'))return \'\';\n const tf=r.reference_frame===\'5m\'?\'5분\':\'1시간\';\n const ratio=d.gap_to_near_edge_atr<0.05?\'0.1배 미만\':\'약 \'+d.gap_to_near_edge_atr.toFixed(1)+\'배\';\n const last=d.last_reaction_close_ms;\n const stamp=Number.isInteger(last)&&last>0&&last<=r.reference_close_ms&&last===z.last_reaction_ms&&z.separate_reactions>0?new Intl.DateTimeFormat(\'ko-KR\',{timeZone:\'Asia/Seoul\',month:\'numeric\',day:\'numeric\',hour:\'2-digit\',minute:\'2-digit\',hourCycle:\'h23\'}).format(last):null;\n return \'<small style="display:block;margin:4px 0">평소 \'+tf+\'봉 움직임의 \'+ratio+\' 거리. \'+(side===\'SUPPORT\'?\'구간 아래쪽보다 더 아래에서\':\'구간 위쪽보다 더 위에서\')+\' \'+tf+\'봉이 마감되면 \'+(side===\'SUPPORT\'?\'지지\':\'저항\')+\' 근거를 다시 확인해요.\'+(stamp?\' 최근 별도 반응: \'+stamp+\'(한국시간).\':\'\')+\'</small>\';\n}\nfunction levelSummary533(x){\n if(Object.prototype.hasOwnProperty.call(x,\'level_rank_538\'))return levelSummary538(x);\n const r=levelData533(x);if(!r)return x.level_strength_533?\'<div class="price-story-528"><b>중요 지지·저항 한눈에</b><p>검증 가능한 가격대 또는 확정봉 자료가 부족해 강한 후보를 구분하지 못했어요.</p></div>\':\'\';\n const frames={\'5m\':\'5분\',\'15m\':\'15분\',\'30m\':\'30분\',\'1H\':\'1시간\',\'4H\':\'4시간\',\'1D\':\'1일\'};\n const t=new Intl.DateTimeFormat(\'ko-KR\',{timeZone:\'Asia/Seoul\',month:\'numeric\',day:\'numeric\',hour:\'2-digit\',minute:\'2-digit\',hourCycle:\'h23\'}).format(r.reference_close_ms);\n const compact=v=>v.toLocaleString(\'en-US\',{maximumSignificantDigits:6});\n const range=v=>compact(v.low)===compact(v.high)?levelPrice533(v.low)+\' ~ \'+levelPrice533(v.high)+\' USDT\':compact(v.low)+\' ~ \'+compact(v.high)+\' USDT\';\n const dist=v=>v.distance_pct===0?\'0%\':v.distance_pct<.01?\'0.01% 미만\':v.distance_pct.toFixed(2)+\'%\';\n const parts=[\'SUPPORT\',\'RESISTANCE\'].map(side=>{\n  const d=r.sides?.[side],label=side===\'SUPPORT\'?\'지지(내려갈 때)\':\'저항(올라갈 때)\';\n  const near=levelZone533(r,side,d?.nearest),best=levelZone533(r,side,d?.best);\n  const showBest=best&&best.position===\'EXPECTED_SIDE\'&&[\'STRONG\',\'WATCH\',\'BASIC\'].includes(best.grade);\n  const showNear=near&&near.position===\'EXPECTED_SIDE\';\n  const b=showBest?\'<p><b style="color:\'+(best.grade===\'STRONG\'?\'#6ce3c6\':\'#ffd99d\')+\'">\'+e((best.grade===\'STRONG\'?levelLabel533(best):\'근거 우선 · \'+levelLabel533(best)))+\' · \'+e(range(best))+\'</b><br><small>\'+e(levelReason533(best))+\' · 기준가에서 \'+dist(best)+\'</small></p>\'+levelContext534(x,r,side,\'best\',best):\'<p><b>강한 \'+(side===\'SUPPORT\'?\'지지\':\'저항\')+\' 근거 미확인</b></p>\';\n  const same=showBest&&showNear&&near.low===best.low&&near.high===best.high;\n  return \'<div style="margin:10px 0"><b>\'+label+\'</b>\'+b+(showNear?\'<p>가장 가까운 가격대: \'+(same?\'위 후보와 같아요.\':e(range(near))+\' · \'+e(levelLabel533(near))+\' · \'+dist(near))+\'</p>\'+(!same?levelContext534(x,r,side,\'nearest\',near):\'\'):\'<p>가까운 가격대 자료 부족</p>\')+\'</div>\';\n });\n return \'<div class="price-story-528"><p><b>중요 지지·저항 한눈에</b> <small>가격 기준 \'+levelPrice533(r.reference_price)+\' · \'+e(t+\' \'+frames[r.reference_frame]+\'봉 마감(한국시간)\')+\'</small></p>\'+parts.join(\'\')+\'<small>\'+(r.complete_coverage?\'최근 최대 \'+r.lookback_bars+\'개 확정봉 근거를 비교했어요.\':\'일부 시간봉 자료가 부족해 강한 후보를 확정하지 않아요.\')+\' 강한 후보는 여러 번 반응했거나, 여러 시간봉 근거와 실제 반응이 함께 확인된 경우예요. 평소 봉 움직임 비교는 거리 설명이며 도달 시간이나 확률을 뜻하지 않아요. 요약 가격은 읽기 쉽게 반올림했어요. 가까운 구간이 가장 강한 것은 아니에요. 강한 후보도 이탈할 수 있으며, 실제 반등 성공률이 더 높다고 확인된 것은 아니에요.</small><details><summary>과거 실제 가격대 검증 결과</summary><p>2026년 12월 26~28일 한국시간, Bitget 6개 종목의 단타·스윙 확정봉 216개 관찰 시점. 가장 가까운 강한 후보에 실제로 닿은 78개 관찰 기록 중 36개는 이후 3개 봉까지 반대편 종가 이탈 없이 버텼고, 36개는 종가로 이탈했으며, 6개는 구간 안에 남았어요. 55개는 관찰 기간에 닿지 않았어요.</p><small>짧은 기간의 과거 기록으로 서로 겹치는 시장·시간봉이 포함되며, 매매 승률이나 수익률이 아니에요. 점수에는 반영하지 않아요.</small></details></div>\';\n}\nfunction easyTerms533(){\n return \'<details><summary>분석 용어 쉽게 보기</summary><p><b>지지·저항:</b> 하락이 멈추기 쉬웠던 가격대 / 상승이 막혔던 가격대.</p><p><b>재시험·눌림목:</b> 넘었던 가격대를 다시 확인하는 움직임 / 상승 뒤 잠깐 내려오는 움직임.</p><p><b>EMA·RSI·MACD:</b> 최근 가격의 평균 흐름, 상승·하락 힘의 균형, 추세의 힘이 강해지거나 약해지는 모습.</p><p><b>다이버전스·OBV:</b> 가격과 보조 지표의 방향이 엇갈리는 단서 / 거래량을 이용해 흐름을 보는 지표. 반전 확정은 아니에요.</p><p><b>엘리엇·피보나치:</b> 반복되는 상승·조정 구조의 가설 / 되돌림·목표 가격을 추정하는 비율.</p><p><b>ATR·OI·CVD:</b> 평소 가격 움직임 폭 / 미결제 계약 규모 / 매수·매도 체결량의 차이 누적(전체 자료가 확인될 때만 사용).</p><p><b>반전·목표 점수:</b> 확인된 기술적 근거를 숫자로 나타낸 참고값. 실제 확률이나 약속된 수익이 아니에요.</p></details>\';\n}\n\nfunction plainPanel527(x,a){\n const o=opportunity525(x),c=candidateContext526(x);\n if(!o&&x.opportunity_525?.version===\'5.25\'&&x.opportunity_525.score===null){\n   const neutral=x.opportunity_525.status===\'NEUTRAL\';\n   return \'<div class="plain-summary-527"><p><b>\'+(neutral?\'상승과 하락 방향이 비슷해요.\':\'분석에 필요한 자료를 충분히 확인하지 못했어요.\')+\'</b></p><p>후보점수는 표시하지 않아요. 방향과 자료를 다시 확인해요.</p>\'+plainOI527(x.opportunity_525,null)+levelSummary533(x)+emaSummary539(x)+reboundPanel535(x)+prior528(x)+next528(x)+\'<small>OI는 확인된 참고 자료이며 점수에는 더하지 않아요.</small>\'+\'</div>\';\n }\n if(!o||!c||![\'LONG\',\'SHORT\'].includes(o.technical_side)||o.technical_side!==a.technical_side||o.technical_side!==x.technical_side)return \'\';\n const up=o.technical_side===\'LONG\',direction=up?\'상승\':\'하락\',ready=ready524(x);\n const n=v=>Number.isFinite(v)?v.toLocaleString(\'en-US\',{maximumSignificantDigits:9}):\'미확인\';\n const pct=v=>Number.isFinite(v)?v.toFixed(3)+\'%\':\'미확인\';\n const frameNames={\'15m\':\'15분\',\'30m\':\'30분\',\'1H\':\'1시간\',\'4H\':\'4시간\',\'1D\':\'일봉\'};\n const frameDirections={UP:\'상승\',DOWN:\'하락\',NEUTRAL:\'횡보\',UNAVAILABLE:\'미확인\'};\n const frames=(a.timeframes||[]).filter(f=>frameNames[f.timeframe]).map(f=>frameNames[f.timeframe]+\' \'+(f.verified?frameDirections[f.direction]||\'미확인\':\'자료 미확인\'));\n const status=ready?\'진입 검토 조건 통과\':o.status===\'PRIORITY_REBOUND\'?\'우선 관찰 후보 · 반등 근거 있음\':o.watch_candidate?\'우선 관찰 후보\':o.status===\'PULLBACK_WATCH\'?\'눌림목 관찰 후보\':o.status===\'PULLBACK_REBOUND\'?\'반등 관찰 후보\':\'일반 관찰\';\n const situation=ready?\'기존 진입 검토 조건을 충족했어요. 실제 매매는 직접 판단하세요.\':o.watch_candidate?\'기술적 지표는 \'+direction+\' 쪽이 우세해요. 다만 실제 진입 조건은 아직 모두 확인되지 않았어요.\':\'기술적 지표는 \'+direction+\' 쪽을 가리키지만, 우선 관찰 또는 진입 조건은 아직 부족해요.\';\n const warning=c.room_status!==\'ROOM_AT_LEAST_1R\';\n let room=\'<p><b>가격 여유:</b> 가까운 지지·저항까지 얼마나 움직일 수 있을지 아직 계산하지 못했어요.</p>\';\n let next=\'가격이 어느 방향으로 움직이는지, 가까운 지지·저항이 어디인지 다시 확인해요.\';\n const valid=[\'COST_EXCEEDS_ROOM\',\'LOW_ROOM\',\'ROOM_AT_LEAST_1R\'].includes(c.room_status)&&[c.level,c.room_pct,c.cost_pct,c.net_rr_reference].every(Number.isFinite)&&c.level>0&&c.room_pct>=0&&c.cost_pct>=0;\n if(valid){\n   const levelType=up?\'위쪽 저항(상승이 막힐 수 있는 가격)\':\'아래쪽 지지(반등이 나올 수 있는 가격)\';\n   const level=n(c.level)+\' USDT\';\n   const message=c.room_status===\'COST_EXCEEDS_ROOM\'?\'이 가격까지 움직이더라도 남는 폭이 예상 거래비용보다 작거나 같아요.\':\n       c.room_status===\'LOW_ROOM\'?\'이 가격에 도달한다고 가정해도 비용을 뺀 이익 폭이 예상 손절 시 손실 폭보다 작아요.\':\n       \'이 가격에 도달한다고 가정하면 비용을 뺀 이익 폭이 예상 손절 시 손실 폭과 같거나 커요.\';\n   room=\'<p class="\'+(warning?\'warning\':\'\')+\'"><b>가격 여유:</b> \'+e(message)+\'</p><p>\'+e(levelType)+\' \'+level+\' (\'+e(frameNames[c.level_frame]||\'기준봉\')+\') · 남은 폭 \'+pct(c.room_pct)+\' / 예상 왕복 거래비용 \'+pct(c.cost_pct)+\'.</p>\';\n   next=warning?(frameNames[c.level_frame]||\'기준\')+\'봉이 끝났을 때 \'+level+(up?\' 위\':\' 아래\')+\'에 있는지, 이후에도 그 가격을 유지하는지 확인해요.\':\'가격이 \'+direction+\' 흐름을 유지하는지, 반대 방향으로 바뀌는지 확인해요.\';\n }\n const oi=plainOI527(o,o.technical_side);\n return \'<div class="plain-summary-527"><p><b style="font-size:1.45em">종합 후보점수 \'+n(o.score)+\'점 / 100</b></p><p><b>\'+e(status)+\'</b></p><p><b>지금 상황:</b> \'+e(situation)+\'</p>\'+(frames.length?\'<p><b>시간별 흐름:</b> \'+e(frames.join(\' · \'))+\'</p>\':\'\')+room+oi+levelSummary533(x)+emaSummary539(x)+reboundPanel535(x)+prior528(x)+(next528(x)||\'<p><b>다음 확인:</b> \'+e(next)+\'</p>\')+\'<small>가격 도달과 비용은 가정이며, 점수는 승률이 아니에요. OI는 참고 자료이며 점수에는 더하지 않아요.</small>\'+\'</div>\';\n}\nfunction plainPullback527(x){\n const w=x.pullback_watch_523||{};\n if(!watch523(x))return \'\';\n const n=v=>Number.isFinite(v)?v.toLocaleString(\'en-US\',{maximumSignificantDigits:9}):\'미확인\';\n const confirmed=w.status===\'PULLBACK_REBOUND\';\n if(![w.zone_low,w.zone_high,w.rebound_reference,w.invalidation_reference].every(Number.isFinite)||w.zone_low>w.zone_high)return pullback523(x);\n const body=confirmed?\'가격이 눌렸다가 최근 봉에서 반등 기준을 넘어 마감했어요.\':\'상승 흐름 중 가격이 잠시 내려와 지지 가격대에 가까워졌어요.\';\n return \'<div class="position-alert" style="background:#123e3a;border-color:#31736b;color:#bbf7df"><b>\'+(confirmed?\'눌림목 반등 확인 · 관찰 후보\':\'눌림목 형성 · 반등 대기\')+\'</b><p>\'+body+\'</p><p>살펴볼 가격대 \'+n(w.zone_low)+\' ~ \'+n(w.zone_high)+\' USDT. \'+(confirmed?\'반등이 유지되는지\':\'봉이 끝날 때 \'+n(w.rebound_reference)+\' 위에 있는지\')+\' 확인하고, \'+n(w.invalidation_reference)+\' 아래에서 마감하면 이 반등 후보는 더 이상 유효하지 않아요.</p><small>추가 상승이나 수익을 보장하지 않아요.</small></div>\';\n}\n\nfunction summaryAudit521(x){\n const a=x.summary_audit_521||{}, state=a.status, side=a.technical_side;\n const sideKo=side===\'LONG\'?\'롱\':side===\'SHORT\'?\'숏\':\'중립\';\n const tfKo={UP:\'상승\',DOWN:\'하락\',NEUTRAL:\'중립\',UNAVAILABLE:\'미확인\'};\n const lab={EMA:\'EMA\',MACD:\'MACD\',RSI:\'RSI·다이버전스\',VOLUME:\'거래량\',TRENDLINE:\'추세선\',FUNDING:\'펀딩\',OI:\'OI\',OTHER:\'기타\'};\n const checks=a.checks||[], reasons=a.reasons||[], tr=a.timeframes||[];\n const b=a.score_breakdown?.[side], families=b?.families||[];\n const score=Number.isFinite(a.technical_score)?a.technical_score+\'점\':\'미확인\';\n const color=state===\'REVIEW_ONLY\'?\'\':\'warning\';\n const title=state===\'REVIEW_ONLY\'?\'기존 진입 조건 통과 · 수동 검토\':state===\'WAIT\'?\'진입 대기 · 점수와 별도\':\'진입 대기 · 종합 판단 검증 불가\';\n const math=b?\'기본 50\'+families.map(z=>\' + \'+(lab[z.family]||\'기타\')+\' \'+Number(z.points)).join(\'\')+\' = \'+Number(b.raw_score)+\'점\'+(b.capped_points?\' (100점 상한)\':\'\'):\'가산 근거 확인 불가\';\n const missing=(a.missing_flow||[]).join(\' · \');\n const frame=tr.map(f=>f.timeframe+\' \'+(tfKo[f.direction]||\'미확인\')+(f.verified?\'\':\' (데이터 미검증)\')).join(\' · \');\n const reasonsHtml=reasons.length?\'<p class="warning"><b>대기 사유:</b> \'+reasons.slice(0,3).map(e).join(\' · \')+\'</p>\':\'\';\n const more=reasons.length>3?\'<details><summary>나머지 검증 사유 (\'+Number(reasons.length-3)+\')</summary><p>\'+reasons.slice(3).map(e).join(\' · \')+\'</p></details>\':\'\';\n const prior=opportunityPanel525(x)+\'<p class="muted"><b>기존 기술적 \'+sideKo+\' 방향 점수 참고: \'+e(score)+\'</b></p>\'\n  +reasonsHtml+\'<details><summary>기존 기술적 점수 구성</summary><p>\'+e(math)+\'</p><p class="muted">지표 일치 점수 (승률 아님). 동일 계열 가산은 독립적인 확인이 아닙니다.</p></details>\'\n  +(frame?\'<p><b>기준봉 추세:</b> \'+e(frame)+\'</p>\':\'\')\n  +(state===\'REVIEW_ONLY\'?\'<p>비용 가정 반영 1차 손익비 \'+e(Number.isFinite(a.rr1_net_estimate)?a.rr1_net_estimate+\'R\':\'미확인\')+\' · 실시간 체결·청산 위험은 별도</p>\':\'\')\n  +(a.oi_in_score===false?\'<p class="muted">현재 OI는 기술적 점수에 미반영 · 파동 및 수급 자료는 별도 참고.</p>\':\'\')\n  +(missing?\'<p class="muted">\'+e(missing)+\'</p>\':\'\')\n  +more+\'<details><summary>기존 진입 조건별 확인</summary>\'+checks.map(c=>\'<p>\'+e(c.label_ko)+\' · \'+({PASS:\'통과\',FAIL:\'미통과\',PENDING:\'판정 대기\',UNKNOWN:\'미확인\'}[c.status]||\'미확인\')+(c.status!==\'PASS\'&&c.reason?\' — \'+e(c.reason):\'\')+\'</p>\').join(\'\')+\'</details>\';\n const plain=plainPanel527(x,a);\n return \'<div class="section"><h3>바당의 종합 판단</h3>\'+chaseAlert522(a)+(plain?plainPullback527(x)+plain+\'<details><summary>세부 수치와 분석 근거 보기</summary>\'+pullback523(x)+prior+\'</details>\':pullback523(x)+prior)+easyTerms533()+\'</div>\';\n}\nfunction card(x){\n const a=x.price_action_45||{};\n const candidate=x.recommendation||\'WAIT\';\n const finalReady=ready524(x);\n const scoredSide=x.technical_side===\'LONG\'||x.technical_side===\'SHORT\'?x.technical_side:\'WAIT\';\n const scoredValue=opportunity525(x)?.score??combined524(x)?.score;\n const technicalCandidate=x.technical_candidate===true?scoredSide:\'WAIT\';\n const d=technicalCandidate!==\'WAIT\'?technicalCandidate:\'WAIT\';\n const side=scoredSide===\'LONG\'?\'롱\':scoredSide===\'SHORT\'?\'숏\':\'중립\';\n const color=finalReady?(d===\'LONG\'?\'long\':d===\'SHORT\'?\'short\':\'wait\'):\'wait\';\n const fmt=v=>Number.isFinite(Number(v))&&v!==null&&v!==undefined?n(v,6)+\' USDT\':\'미확인\';\n const structureReference=!finalReady&&x.mode===\'swing\'&&x.technical_plan?.method===\'NEARBY_CONFIRMED_STRUCTURE\';\n const plan=finalReady?x.decision_427?.plan:x.technical_plan;\n const entryPlanShown=finalReady;\n const rr1=entryPlanShown?plan?.rr1_net_estimate:plan?.rr1_gross;\n const referencePlan=plan&&(d!==\'WAIT\'||structureReference)\n   ? \'<div class="section"><h3>\'+(entryPlanShown?\'검증된 진입 계획\':\'기술적 참고 가격 · 진입 확정 아님\')+\'</h3><div class="metrics">\'\n     +\'<div>진입 기준가<strong>\'+fmt(plan.entry)+\'</strong></div><div>손절 기준<strong>\'+fmt(plan.stop)\n     +\'</strong></div><div>1차 목표<strong>\'+fmt(plan.tp1)+\'</strong></div><div>2차 목표<strong>\'+fmt(plan.tp2)\n     +\'</strong></div><div>\'+(entryPlanShown?\'1차 순손익비\':\'1차 가격 손익비\')+\'<strong>\'\n     +(rr1==null?\'미확인\':n(rr1,2)+\'R\')+\'</strong></div></div></div>\'\n   : \'\';\n const trend=x.timeframe_trends||{};\n const times=Object.entries(trend).map(([tf,v])=>tf+\' \'+tr(v)).join(\' · \');\n const rationale=a.reason||\'가격 움직임 검증 대기\';\n const technical=x.technical_side===\'LONG\'?\'롱\':x.technical_side===\'SHORT\'?\'숏\':\'중립\';\n const score=scoredValue;\n const warnings=(x.entry_blockers||[]).map(v=>why[v]||v);\n const frameRows=[\'5m\',\'15m\',\'30m\',\'1H\',\'4H\',\'1D\'].map(tf=>{const v=trend[tf];const label=v===\'UP\'?\'↑ 상승\':v===\'DOWN\'?\'↓ 하락\':v===\'FLAT\'||v===\'NEUTRAL\'||v===\'SIDEWAYS\'?\'→ 횡보\':\'미확인\';return `<tr><td>${e(tf)}</td><td class="${v===\'UP\'?\'long\':v===\'DOWN\'?\'short\':\'wait\'}">${label}</td></tr>`}).join(\'\');\n const trendContext=x.trend_score_context_38===\'COUNTER_TREND_REBOUND\'?\'롱 점수가 높지만 상위 추세와 충돌합니다. 역추세 반등 가능성이지 상승 전환 확정이 아닙니다.\':x.trend_score_context_38===\'COUNTER_TREND_PULLBACK\'?\'숏 점수가 높지만 상위 추세와 충돌합니다. 역추세 조정 가능성이지 하락 전환 확정이 아닙니다.\':\'\';\n const audit=x.timeframe_data_audit_49||{}; const auditText=Object.entries(audit).map(([tf,v])=>tf+\' \'+(v.status===\'OK\'?\'형식 정상\':\'점검 필요\')+(v.timestamp_gaps?\' · 시간 간격 오류 \'+v.timestamp_gaps+\'곳\':\'\')+(v.reason?\' · \'+v.reason:\'\')).join(\' / \');\n const auditExamples=Object.entries(audit).flatMap(([tf,v])=>(v.gap_examples||[]).map(g=>`${tf}: ${g.before_utc} → ${g.after_utc} UTC · 실제 ${g.actual_minutes}분 / 예상 ${g.expected_minutes}분`));\n const auditFresh=Object.entries(audit).map(([tf,v])=>v.last_closed_time_utc?`${tf}: 마지막 확정봉 ${v.last_closed_time_utc} UTC · 확정 후 ${n(v.last_closed_age_minutes,1)}분`:null).filter(Boolean);\n const details=`<details><summary>기술지표·엘리엇·다이버전스 상세 보기</summary><p>기술적 롱/숏 점수: ${n(x.long_score,0)} / ${n(x.short_score,0)} (승률 아님)</p><p>엘리엇파동·피보나치·수급은 참고 근거이며 독립적인 매수 허가가 아닙니다.</p><details><summary>엘리엇파동 후보</summary><p class="warning">과거 전환점 후보를 표시합니다. 현재 파동 그래프와 구분하며 5파 후보만으로 롱 전환을 판단하지 마세요.</p><p>${wave(x)}</p></details><details><summary>피보나치 참고</summary>${fib(x)}</details><details><summary>다이버전스</summary><p>${divergence(x)}</p><p class="muted">가격 고점·저점과 같은 봉의 RSI를 비교하며, 전환점 확정과 추세 반전 확정은 다릅니다. 무효화된 과거 신호는 진입 근거가 아닙니다.</p></details><details><summary>거래량·파생상품 자료</summary>${derivative(x)}</details><details><summary>자료 출처·한계</summary><p><b>시간봉 데이터 형식 점검:</b> ${e(auditText||\'자료 없음\')}</p><p><b>시간 간격 오류 실제 구간:</b> ${e(auditExamples.join(\' / \')||\'기록된 오류 없음\')}</p><p><b>확정봉 최신성:</b> ${e(auditFresh.join(\' / \')||\'확인 불가\')}</p><p>캔들 ${e(x.exchange||\'미확인\')} · 분석시각 ${e(dateKo(x))}. 종가 기반 참고 신호이며 실시간 주문 호가가 아닙니다. 체결·슬리피지·수수료 및 미래 성과 미검증.</p></details></details>`;\n return `<article class="item"><div class="top"><div><strong>${e(x.symbol)}</strong><small>${e(x.exchange||\'\')} · ${e(x.mode===\'scalp\'?\'단타\':\'스윙\')} · ${e(dateKo(x))}</small></div><div class="signal ${color}">${side} · 후보 ${Number.isFinite(score)?n(score,0)+\'점\':\'미확인\'}</div></div>${summaryAudit521(x)}${swingContext555(x)}<div class="metrics"><div>분석 기준가<strong>${fmt(x.entry_reference)}</strong></div><div>RSI<strong>${n(x.rsi,1)}</strong></div><div>기술적 롱 / 숏 점수<strong>${n(x.long_score,0)} / ${n(x.short_score,0)}</strong></div><div>기술적 우세<strong>${technical}</strong></div></div>${marketBalance544(x)}${overview514(x,referencePlan?plan:null,entryPlanShown)}${nearbySummary514(x)}${topTargets514(x)}${referencePlan}<details><summary>지지·저항 상세 및 반전 추적</summary>${reversalPanel514(x)}${reversalTracking514(x)}</details>${reactionPanel519(x)}${marketContextPanel517(x)}<details><summary>엘리엇 파동 분석</summary>${easyWave514(x)}</details><details><summary>가격 움직임과 거래량 분석</summary>${candleContext514(x)}</details><details><summary>이동평균선(EMA)으로 보는 추세</summary>${emaContext514(x)}</details><details><summary>가격대 돌파와 다시 지키는지 확인</summary>${breakoutContext514(x)}</details><details><summary>시간봉별 추세</summary><table class="prices">${frameRows}</table></details><details><summary>최종 진입 검증 및 파동·지지·저항 상세</summary>${unifiedPanel427(x)}</details>${x.data_quality_warning_411?`<p class="warning"><b>데이터 검증 경고:</b> ${e(x.data_quality_warning_411)}</p>`:\'\'}${x.direction_conflict_415?`<p class="warning"><b>방향 충돌:</b> ${e(x.direction_conflict_415)}</p>`:\'\'}<div class="section"><h3>${d===\'WAIT\'?\'아직 진입 신호 없음\':e(a.kind||\'가격 행동 신호\')+(a.countertrend?\' · 역추세 주의\':\'\')}</h3><p>${e(rationale)}</p>${warnings.length?`<details><summary>전체 위험 요인 ${warnings.length}건</summary><p class="warning">${warnings.map(e).join(\' · \')}</p></details>`:\'\'}<p class="muted">기술적 점수는 조건 충족도이며 승률이 아닙니다. 진입 여부는 가격 행동 신호와 위험을 별도로 확인하세요.</p></div><details><summary>가격 위치·추격 위험 상세</summary>${structureReview(x)}</details><details><summary>진입 위험·손익비 점검</summary>${entryRiskReview(x)}</details><details><summary>돌파·재시험 점검</summary>${breakoutReview(x)}</details>${details}<details><summary>실시간 시장 자료</summary><div class="live428" style="padding:12px;border:1px solid #415b77;border-radius:10px;margin-bottom:14px"><b>시장 최신 스냅샷 · 진행봉 별도 표시</b><button class="secondary" style="padding:6px 10px;margin-left:10px" data-live428-button="${e(x.symbol)}">지금 갱신</button><div id="live428-${e(x.symbol)}" data-live428="${e(x.symbol)}" style="font-size:13px;line-height:1.8;margin-top:8px">${live428Markup(x.symbol)}</div></div></details><details id="depth430-${e(x.symbol)}" class="section"><summary>추가 데이터 교차 확인</summary><div class="muted">필요할 때만 눌러 지지·저항과 EMA를 추가 확인합니다. 이 결과는 진입 승인이나 점수 변경이 아닙니다.</div><button type="button" class="secondary" data-integrate431="${e(x.symbol)}" style="margin-top:8px">이 종목 심층 분석 연결</button><div id="integrate431-${e(x.symbol)}" class="muted" style="margin-top:9px"></div></details></article>`;\n}\n\n// 4.31: explicit per-symbol deep evidence cross-check. Do not treat scores as probabilities.\nasync function integrate431(sym){\n const el=document.getElementById(\'integrate431-\'+sym);if(!el)return;\n el.textContent=\'동일 거래소 심층 캔들 조회 및 교차 검증 중…\';\n try{\n  const r=await fetch(\'/api/depth-429?symbol=\'+encodeURIComponent(sym),{cache:\'no-store\'});\n  const d=await r.json();if(!r.ok)throw Error(d.error||\'조회 실패\');\n  const item=items.find(z=>z.symbol===sym), direction=item?.technical_side||\'UNKNOWN\';\n  const details=[];let aligned=0,opposed=0,unknown=0;\n  for(const tf of [\'15m\',\'30m\',\'1H\',\'4H\']){\n   const v=d.timeframes?.[tf];if(!v){details.push(tf+\' 데이터 없음\');unknown++;continue}\n   const p=Number(v.current_price), e20=Number(v.ema20),e50=Number(v.ema50),e200=Number(v.ema200);\n   const valid=v.analysis_status===\'VALID\'&&v.ema200_ready&&[p,e20,e50,e200].every(Number.isFinite);\n   const trend=!valid?\'UNKNOWN\':p>e20&&e20>e50&&e50>e200?\'LONG\':p<e20&&e20<e50&&e50<e200?\'SHORT\':\'MIXED\';\n   if(trend===\'UNKNOWN\'||trend===\'MIXED\'||direction===\'UNKNOWN\')unknown++;\n   else if(trend===direction)aligned++;else opposed++;\n   const levels=v.levels||{}, supports=(levels.supports||[]).filter(z=>Number(z.price)<p).sort((a,b)=>b.price-a.price), resistances=(levels.resistances||[]).filter(z=>Number(z.price)>p).sort((a,b)=>a.price-b.price);\n   const fmt=z=>Number.isFinite(Number(z))?Number(z).toLocaleString(\'ko-KR\',{maximumFractionDigits:6}):\'없음\';\n   details.push(tf+\' · EMA 정렬 \'+(trend===\'LONG\'?\'상승\':trend===\'SHORT\'?\'하락\':trend===\'MIXED\'?\'혼조\':\'검증 불가\')+\' · 지지 \'+fmt(supports[0]?.price)+\' / 저항 \'+fmt(resistances[0]?.price)+\' · 확정봉 \'+(v.quality?.closed_count??\'?\')+\'개\');\n  }\n  const conclusion=opposed?\'기술적 우위 방향과 반대인 EMA 정렬이 존재함\':aligned>=2?\'기술적 우위 방향과 일치하는 시간봉 \'+aligned+\'개\':\'방향 일치 근거 부족\';\n  el.replaceChildren();const summary=document.createElement(\'p\');summary.textContent=\'교차 검증: \'+conclusion+\' · 혼조/미확인 \'+unknown+\'개 · 기존 기술 점수 \'+(item?.technical_score??\'미확인\')+\'점 (점수 변경 없음)\';el.append(summary);\n  for(const line of details){const div=document.createElement(\'div\');div.textContent=line;el.append(div)}\n  const note=document.createElement(\'p\');note.className=\'muted\';note.textContent=\'데이터 기준: Bitget 확정봉 REST 스냅샷. 진행봉·실제 체결 CVD·OI 변화 미반영. 스윙 가격대는 지지·저항 후보이며 자동 진입 신호가 아닙니다.\';el.append(note);\n }catch(err){el.textContent=\'심층 연결 실패: \'+err.message}\n}\ndocument.addEventListener(\'click\',ev=>{const b=ev.target.closest(\'[data-integrate431]\');if(b)integrate431(b.dataset.integrate431)});\n\nlet includeSingleDetail=false;\nfunction render(){const f=$(\'filter\').value;const list=items.filter(x=>(includeSingleDetail||x.technical_candidate===true||watch523(x)||priority525(x))&&(f===\'ALL\'||(f===\'PRIORITY\'?priority525(x):f===\'READY\'?ready524(x):f===\'WAIT\'?!ready524(x):f===\'PULLBACK\'?watch523(x):f===\'CHASE\'?locationFlag(x).kind===\'CHASE\':dir(x)===f))).sort((a,b)=>(f===\'PULLBACK\'?(Number(b.pullback_watch_523?.status===\'PULLBACK_REBOUND\')-Number(a.pullback_watch_523?.status===\'PULLBACK_REBOUND\')):0)||(opportunity525(b)?.score??combined524(b)?.score??-1)-(opportunity525(a)?.score??combined524(a)?.score??-1));$(\'results\').innerHTML=list.length?list.map(card).join(\'\'):\'<div class="empty">조건에 맞는 기술적·우선 관찰·눌림목 후보가 없습니다.</div>\';$(\'count\').textContent=items.length;$(\'longCount\').textContent=items.filter(x=>dir(x)===\'LONG\').length;$(\'shortCount\').textContent=items.filter(x=>dir(x)===\'SHORT\').length}\nconst wait=ms=>new Promise(r=>setTimeout(r,ms));\nasync function getJSON(url,ms=45000){controller=new AbortController();const timer=setTimeout(()=>controller.abort(),ms);try{const r=await fetch(url,{cache:\'no-store\',signal:controller.signal});const j=await r.json();if(!r.ok||j.error)throw Error(j.error||`서버 오류 ${r.status}`);return j}finally{clearTimeout(timer);controller=null}}\nasync function request(url){let last;for(let attempt=1;attempt<=2&&!cancel;attempt++){try{return await getJSON(url)}catch(err){last=err;if(cancel)break;$(\'status\').textContent=`요청 ${attempt}회 실패: ${err.name===\'AbortError\'?\'응답 시간 초과\':err.message}${attempt===1?\' · 한 번 더 시도합니다.\':\'\'}`;if(attempt===1)await wait(1000)}}throw last||Error(\'분석이 중단됐습니다\')}\nfunction busy(v){running=v;$(\'scan\').disabled=v;$(\'single\').disabled=v;$(\'stop\').disabled=!v}\nasync function start(single){if(running)return;cancel=false;includeSingleDetail=single;items=[];render();refreshVisibleLive428();$(\'bar\').style.width=\'0%\';busy(true);let offset=0,failed=0;const mode=$(\'mode\').value;const limit=Number($(\'limit\').value);let sym=\'\';if(single){sym=$(\'symbol\').value.trim().toUpperCase().replace(/[\\s\\/-]/g,\'\');if(!/^[A-Z0-9]{2,25}(USDT)?$/.test(sym)){busy(false);$(\'status\').textContent=\'코인 이름은 영문·숫자로 입력하세요. 예: XRP 또는 XRPUSDT\';return}if(!sym.endsWith(\'USDT\'))sym+=\'USDT\';if(sym===\'USDT\'){busy(false);$(\'status\').textContent=\'검색할 코인 이름을 입력하세요.\';return}}let target=single?1:limit;try{while(!cancel){$(\'status\').textContent=`${single?sym+\' 개별 분석\':\'자동 스캔\'} 중… ${offset}종목 확인 · 성공 ${items.length}건 · 실패 ${failed}건`;const url=`/api/v13-scan?mode=${encodeURIComponent(mode)}&offset=${offset}${single?\'&symbol=\'+encodeURIComponent(sym):\'\'}`;let j;try{j=await request(url)}catch(err){if(cancel)break;failed++;if(single)throw err;offset++;$(\'status\').textContent=`${offset}번째 종목 요청 실패 · 다음 종목으로 진행합니다. (${err.message})`;if(failed>=5&&items.length===0)throw Error(\'연속 오류가 발생했습니다. 잠시 후 다시 시도하세요.\');}if(j){items.push(...(j.results||[]));failed+=(j.errors||[]).length;const next=Number(j.next_offset);if(!Number.isFinite(next)||next<=offset)throw Error(\'서버가 다음 분석 위치를 반환하지 않았습니다.\');offset=next;if(!single){target=limit?Math.min(limit,Number(j.total)||limit):Number(j.total)||offset;}if(single&&j.errors?.length)throw Error(j.errors.map(z=>z.error||\'상장 여부 또는 캔들 조회 실패\').join(\' / \'));}render();$(\'bar\').style.width=`${Math.min(100,Math.round(offset/Math.max(1,target)*100))}%`;if(single||offset>=target)break;}$(\'status\').textContent=cancel?`분석 중지 · 성공 ${items.length}건 · 실패 ${failed}건`:`분석 완료 · 성공 ${items.length}건 · 실패 ${failed}건 (${new Date().toLocaleTimeString(\'ko-KR\')})`;}catch(err){$(\'status\').textContent=`분석 오류: ${err.message} · 성공 ${items.length}건 · 실패 ${failed}건`;}finally{busy(false);controller=null}}\nasync function refreshCollector(){const target=$(\'collectorStatus\');target.textContent=\'보관 상태 조회 중…\';try{const r=await fetch(\'/api/oi-archive-536\',{cache:\'no-store\'});const j=await r.json();if(!r.ok||j.version!==\'5.36\')throw Error(\'보관 자료 확인 실패\');const n=Number.isInteger(j.completed_buckets)?j.completed_buckets:0;const count=Number.isInteger(j.symbol_count)?j.symbol_count:0;const time=Number.isFinite(j.last_capture_ms)?new Date(j.last_capture_ms).toLocaleString(\'ko-KR\',{timeZone:\'Asia/Seoul\'}):\'없음\';target.textContent=\'방식: 직접 조회 + 검증 보관 자료 · \'+count+\'종목 · 완료 구간 \'+n+\'개 · 마지막 보관 \'+time+\' · 자동 연속 수집 미연결 · PostgreSQL \'+(j.database_configured?\'설정됨(연결 별도 확인 필요)\':\'미설정\');}catch(err){target.textContent=\'보관 상태 확인 실패: \'+err.message;}}\n$(\'collectorRefresh\').addEventListener(\'click\',refreshCollector);\n$(\'scan\').addEventListener(\'click\',()=>start(false));$(\'single\').addEventListener(\'click\',()=>start(true));$(\'symbol\').addEventListener(\'keydown\',ev=>{if(ev.key===\'Enter\'){ev.preventDefault();start(true)}});$(\'stop\').addEventListener(\'click\',()=>{cancel=true;controller?.abort();$(\'status\').textContent=\'중지 요청 중…\'});$(\'filter\').addEventListener(\'change\',render);\n\n\n// BADANG 4.28 live snapshots: separate provisional candles from closed-candle signals.\nconst live428Cache=new Map();\nfunction live428Markup(sym){const d=live428Cache.get(sym);if(!d)return \'<span class="muted">실시간 조회 대기 · 아래 버튼으로 갱신</span>\';if(d.error)return \'<span class="warning">실시간 조회 실패: \'+e(d.error)+\'</span>\';\n const px=(v)=>v==null?\'미확인\':n(v,4)+\' USDT\';\n const candle=Object.entries(d.candles||{}).map(([tf,z])=>{const c=z.current;if(!c)return \'\';const change=c.open?((c.close/c.open-1)*100):0;return \'<div>\'+e(tf)+\' \'+(c.forming?\'진행봉(변동 가능)\':\'확정봉\')+\' \'+px(c.close)+\' · 봉 변화 \'+n(change,2)+\'% · 고/저 \'+px(c.high)+\' / \'+px(c.low)+\'</div>\'}).join(\'\');\n const flow=d.flow||{};return \'<div><b>Bitget 최근 조회가 \'+px(d.last_price)+\'</b> · 매수/매도 호가 \'+px(d.bid)+\' / \'+px(d.ask)+\'</div><div class="muted">조회 시각 \'+new Date(d.fetched_at_ms).toLocaleTimeString(\'ko-KR\')+\' · REST 스냅샷(실시간 스트림 아님)</div>\'+candle+\'<div class="muted">펀딩비 \'+(flow.funding_rate==null?\'미확인\':n(flow.funding_rate*100,5)+\'%\')+\' · OI 단일 표본 \'+(flow.oi_snapshot??\'미확인\')+\' · OI 변화/CVD 미검증</div>\';\n}\nasync function refreshLive428(sym){const el=document.getElementById(\'live428-\'+sym);if(!el)return;try{const r=await fetch(\'/api/live-428?symbol=\'+encodeURIComponent(sym),{cache:\'no-store\'});const j=await r.json();if(!r.ok)throw Error(j.error||\'API 오류\');live428Cache.set(sym,j)}catch(err){live428Cache.set(sym,{error:err.message})}const current=document.getElementById(\'live428-\'+sym);if(current)current.innerHTML=live428Markup(sym);}\nfunction refreshVisibleLive428(){for(const el of document.querySelectorAll(\'[data-live428]\')){const box=el.getBoundingClientRect();if(box.bottom>=0&&box.top<window.innerHeight)refreshLive428(el.dataset.live428)}}\nsetInterval(refreshVisibleLive428,20000);\ndocument.addEventListener(\'click\',ev=>{const b=ev.target.closest(\'[data-live428-button]\');if(b)refreshLive428(b.dataset.live428Button)});\n\n// 4.49: read-only OI history display. Never create observations from a public browser.\nasync function refreshOI449(symbol){\n const el=document.getElementById(\'oi449status\');if(!el)return;\n el.textContent=\'Bitget OI 기록 조회 중…\';\n try{\n  const response=await fetch(\'/api/oi-history-442?symbol=\'+encodeURIComponent(symbol),{cache:\'no-store\'});\n  const data=await response.json();\n  if(!response.ok)throw Error(data.error||\'OI 조회 오류\');\n  if(data.source_exchange!==\'bitget\'||data.symbol!==symbol)throw Error(\'OI 데이터 출처 불일치\');\n  const fmt=value=>value===null||value===undefined||!Number.isFinite(Number(value))?\'자료 부족\':Number(value).toFixed(3)+\'%\';\n  const valid=[\'HISTORY_AVAILABLE\',\'PARTIAL_HISTORY\'].includes(data.status);\n  el.textContent=\'Bitget OI 기록 · 15분 \'+(valid?fmt(data.oi_change_15m_pct):\'자료 부족\')+\n   \' · 1시간 \'+(valid?fmt(data.oi_change_1h_pct):\'자료 부족\')+\n   \' · \'+(data.storage_durable?\'영구 저장소 연결\':\'임시 저장소\')+\n   \' · \'+(data.continuous_collection?\'연속 수집 설정 표시\':\'연속 수집 미확인\')+\n   \' · CVD 미검증 · 매매 점수 미반영\';\n }catch(err){el.textContent=\'OI 기록 확인 불가: \'+err.message+\' · 매매 점수 미반영\';}\n}\n\n// 4.50: bounded REST fills are NOT continuous CVD.\nasync function refreshTrades450(symbol){\n const el=document.getElementById(\'trades450status\');if(!el)return;\n el.textContent=\'Bitget 최근 체결 표본 조회 중…\';\n try{\n  const response=await fetch(\'/api/trade-sample-450?symbol=\'+encodeURIComponent(symbol),{cache:\'no-store\'});\n  const data=await response.json();\n  if(!response.ok)throw Error(data.error||\'체결 조회 오류\');\n  if(data.source_exchange!==\'bitget\'||data.symbol!==symbol||data.is_cvd!==false||data.coverage_confirmed!==false)throw Error(\'표본 출처/검증 상태 불일치\');\n  el.textContent=\'최근 체결 표본 \'+data.sample_count+\'건 · 매수 수량 \'+data.sample_buy_size+\' / 매도 수량 \'+data.sample_sell_size+\' · 순차이 \'+data.sample_net_size+\' · 전체 CVD 아님 · 매매 점수 미반영\';\n }catch(err){el.textContent=\'최근 체결 표본 확인 불가: \'+err.message+\' · CVD 미제공\';}\n}\n\n// 4.58: persisted REST snapshot status, read-only and never a trading score.\nasync function refreshTradeStore458(symbol){\n const el=document.getElementById(\'trades458status\');if(!el)return;\n el.textContent=\'저장된 체결 표본 상태 조회 중…\';\n try{\n  const r=await fetch(\'/api/trade-collection-458?symbol=\'+encodeURIComponent(symbol),{cache:\'no-store\'});\n  const d=await r.json();if(!r.ok)throw Error(d.error||\'조회 실패\');\n  if(d.symbol!==symbol||d.source_exchange!==\'bitget\'||d.is_cvd!==false||d.coverage_confirmed!==false)throw Error(\'검증 상태 불일치\');\n  const age=d.latest_age_ms==null?\'기록 없음\':Math.round(d.latest_age_ms/1000)+\'초 전\';\n  const gap=d.largest_collection_gap_ms==null?\'측정 불가\':Math.round(d.largest_collection_gap_ms/1000)+\'초\';\n  el.textContent=\'저장 표본 \'+d.snapshot_count+\'회(최대 최근 1000회) · 마지막 수집 \'+age+\' · 최대 수집 간격 \'+gap+\' · \'+(d.collection_status===\'RECENT\'?\'최근 기록 있음\':\'기록 없거나 오래됨\')+\' · 전체 CVD 아님 · 점수 미반영\';\n }catch(err){el.textContent=\'저장 체결 표본 확인 불가 · PostgreSQL/수집기 설정 확인 · 전체 CVD 아님\';}\n}\n\n// 4.62: show worker lifecycle separately from fill completeness.\nasync function refreshWorker462(){\n const el=document.getElementById(\'worker462status\');if(!el)return;\n el.textContent=\'수집기 실행 기록 조회 중…\';\n try{\n  const r=await fetch(\'/api/trade-worker-462\',{cache:\'no-store\'});\n  const d=await r.json();if(!r.ok)throw Error(\'조회 실패\');\n  if(d.source!==\'postgres_worker_audit\'||d.coverage_confirmed!==false||d.is_cvd!==false||d.used_in_trading_score!==false)throw Error(\'검증 상태 불일치\');\n  const labels={NO_RUNS:\'실행 기록 없음\',CLOCK_ANOMALY:\'시각 이상\',INTERRUPTED_OR_RUNNING:\'장시간 실행/중단 가능\',RUNNING:\'실행 중\',FAILED:\'최근 실행 실패\',STALE:\'최근 실행 기록 오래됨\',RECENT_OK:\'최근 실행 완료\',INVALID_STATE:\'기록 상태 오류\'};\n  const date=x=>Number.isFinite(Number(x))&&x!=null?new Date(Number(x)).toLocaleString(\'ko-KR\'):\'미확인\';\n  el.textContent=\'자동 수집기: \'+(labels[d.status]||\'상태 미확인\')+\' · 시작 \'+date(d.latest_started_ms)+\' · 종료 \'+date(d.latest_finished_ms)+\' · 재시작 복구 미검증 · 전체 CVD 아님 · 매매 점수 미반영\';\n }catch(_err){el.textContent=\'수집기 실행 기록 확인 불가 · PostgreSQL 연결/실행 설정 확인 · CVD 미제공\';}\n}\n\n// 4.64: read-only restart audit, separate from worker health and fill coverage.\nasync function refreshRecovery464(){\n const el=document.getElementById(\'recovery464status\');if(!el)return;\n el.textContent=\'수집 중단·재시작 이력 조회 중…\';\n try{\n  const r=await fetch(\'/api/trade-recovery-463\',{cache:\'no-store\'});\n  const d=await r.json();if(!r.ok)throw Error(\'조회 실패\');\n  if(d.source!==\'postgres_worker_run_history\'||d.coverage_confirmed!==false||d.is_cvd!==false||d.used_in_trading_score!==false||d.backfill_verified!==false||d.restart_cause_known!==false)throw Error(\'검증 상태 불일치\');\n  const labels={NO_HISTORY:\'실행 이력 없음\',PREVIOUS_UNFINISHED_RUN:\'과거 미종료 작업 발견\',LATEST_RUN_OVERDUE:\'최근 작업 장시간 미종료\',LATEST_FAILED:\'최근 작업 실패\',NO_INTERRUPTION_EVIDENCE:\'조회 범위에서 미종료 흔적 없음\'};\n  const count=Number.isInteger(d.previous_unfinished_runs)&&d.previous_unfinished_runs>=0?d.previous_unfinished_runs:\'미확인\';\n  const limited=d.history_limited===true?\' · 최근 일부 기록만 검사\':\' · 조회된 이력 기준\';\n  el.textContent=\'수집 재시작 진단: \'+(labels[d.status]||\'상태 미확인\')+\' · 과거 미종료 \'+count+\'회\'+limited+\' · 원인 미확인 · 누락 복구 미검증 · CVD/점수 미반영\';\n }catch(_err){el.textContent=\'수집 재시작 이력 조회 불가 · PostgreSQL 연결/기록 확인 필요 · 누락 복구 미검증\';}\n}\n\n// 4.29: user-triggered deep candle diagnostics; no false real-time trading score.\n(function(){const btn=document.getElementById(\'depth429btn\'),out=document.getElementById(\'depth429out\');if(!btn||!out)return;\nbtn.addEventListener(\'click\',async()=>{btn.disabled=true;out.textContent=\'Bitget 15분·30분·1시간·4시간 캔들 분석 중…\';try{let sym=document.getElementById(\'depth429symbol\').value.toUpperCase().trim();if(!sym.endsWith(\'USDT\'))sym+=\'USDT\';const r=await fetch(\'/api/depth-429?symbol=\'+encodeURIComponent(sym),{cache:\'no-store\'});const d=await r.json();if(!r.ok)throw Error(d.error||\'API error\');out.replaceChildren();lastDepth430=d;refreshOI449(sym);refreshTrades450(sym);refreshTradeStore458(sym);refreshWorker462();refreshRecovery464();const head=document.createElement(\'p\');head.textContent=\'조회: \'+new Date(d.fetched_at_ms).toLocaleTimeString(\'ko-KR\')+\' · \'+d.source;out.append(head);for(const [tf,v] of Object.entries(d.timeframes||{})){const section=document.createElement(\'div\');section.style.borderTop=\'1px solid #354960\';section.style.padding=\'8px 0\';const q=v.quality||{},lev=v.levels||{};const fmt=z=>z!==null&&z!==undefined&&Number.isFinite(Number(z))?Number(z).toLocaleString(\'en-US\',{maximumFractionDigits:5}):\'미확인\';const line=document.createElement(\'div\');line.textContent=tf+\' · \'+v.analysis_status+\' · 확정봉 \'+q.closed_count+\'개 · 누락 \'+q.gaps+\'구간 · 최신 확정봉 지연 \'+q.last_closed_age_seconds+\'초\';section.append(line);const m=document.createElement(\'div\');m.textContent=\'EMA20/50/200 \'+[v.ema20,v.ema50,v.ema200].map(fmt).join(\' / \')+\' · ATR14 \'+fmt(v.atr14)+\' · EMA200 \'+(v.ema200_ready?\'정상 계산\':\'자료 부족\');section.append(m);for(const [key,label] of [[\'supports\',\'지지\'],[\'resistances\',\'저항\']]){const x=document.createElement(\'div\');x.textContent=label+\': \'+(lev[key]||[]).map(z=>fmt(z.price)+\' (전환점 \'+z.touches+\'회)\').join(\' · \') || \'확인 불가\';section.append(x)}const note=document.createElement(\'div\');note.className=\'muted\';note.textContent=\'파동 상세는 상단 통합 검증에 최신 후보만 표시 · 진행봉 \'+(v.forming?\'있음(잠정)\':\'없음\');section.append(note);out.append(section)}renderIntegrated432(d,out);const cardPanel=document.getElementById(\'depth430-\'+sym);if(cardPanel){const fmt2=z=>z!==null&&z!==undefined&&Number.isFinite(Number(z))?Number(z).toLocaleString(\'en-US\',{maximumFractionDigits:5}):\'미확인\';const lines=Object.entries(d.timeframes||{}).map(([tf,v])=>{const l=v.levels||{},p=v.current_price;const ss=(l.supports||[]).filter(z=>z.price<p).sort((a,b)=>b.price-a.price).slice(0,2);const rr=(l.resistances||[]).filter(z=>z.price>p).sort((a,b)=>a.price-b.price).slice(0,2);return tf+\' · 지지 \'+(ss.map(z=>fmt2(z.price)).join(\', \')||\'없음\')+\' / 저항 \'+(rr.map(z=>fmt2(z.price)).join(\', \')||\'없음\')});cardPanel.textContent=\'심층 지지·저항 (별도 조회, 점수 미반영) · \'+lines.join(\' | \')}if(Object.keys(d.errors||{}).length){const err=document.createElement(\'p\');err.className=\'warning\';err.textContent=\'일부 조회 실패: \'+JSON.stringify(d.errors);out.append(err)}}catch(err){out.textContent=\'심층 조회 실패: \'+err.message}finally{btn.disabled=false}})})();\n\ndocument.getElementById(\'depth430copy\')?.addEventListener(\'click\',async()=>{if(!lastDepth430){alert(\'먼저 심층 조회를 실행하세요.\');return;}const report=JSON.stringify(lastDepth430,null,2);try{await navigator.clipboard.writeText(report);alert(\'분석 진단을 복사했습니다.\');}catch(err){const box=document.createElement(\'textarea\');box.value=report;box.style.width=\'100%\';box.rows=8;document.getElementById(\'depth429out\').prepend(box);box.select();alert(\'직접 복사해 주세요.\');}});\n\nfunction renderIntegrated432(d,out){\n const report=d.integrated_432;if(!report)return;\n const section=document.createElement(\'section\');section.style.cssText=\'border:1px solid #3b6574;border-radius:12px;padding:12px;margin:12px 0\';\n const title=document.createElement(\'h3\');title.textContent=\'통합 추세·파동 검증 · \'+report.trend_reading;section.append(title);\n const add=t=>{const p=document.createElement(\'p\');p.textContent=t;section.append(p)};\n add(\'데이터 검증: \'+(report.data_coverage||\'미확인\')+\' · 유효 시간봉 \'+(report.valid_frame_count??0)+\'/\'+(report.required_frame_count??4)+\' · 불충분 시 매매 판단 보류\');\n add(\'방향: \'+(report.frame_trends||[]).map(x=>x.timeframe+\' \'+x.direction).join(\' / \'));\n for(const [key,label] of [[\'key_supports\',\'핵심 지지\'],[\'key_resistances\',\'핵심 저항\']]){\n  add(label+\': \'+((report[key]||[]).map(x=>x.price.toLocaleString(\'en-US\')+\' (\'+x.timeframes.join(\',\')+\', 스윙 \'+x.pivot_count+\'회)\').join(\' · \')||\'자료 부족\'));\n }\n add(\'파동 후보 (확정봉 기준, 최근 유효 후보만):\');\n for(const [tf,v] of Object.entries(d.timeframes||{})){\n  const audit=v.wave_audit_434||{};\n  const excluded=audit.excluded||{};\n  if(!(audit.ranked||[]).length){add(tf+\': 활성 후보 없음\');continue;}\n  for(const [idx,c] of audit.ranked.entries()){\n   const fmtNum=x=>x==null?\'미확인\':Number(x).toLocaleString(\'en-US\',{maximumFractionDigits:5});\n   add(tf+\' 후보 \'+(idx+1)+\': \'+c.label+\' · 구조 적합도 \'+c.structural_fit_score+\'/100 (승률 아님) · \'+c.age_bars+\'봉 전\');\n   add(\'전환점 \'+(c.pivot_prices||[]).map(fmtNum).join(\' → \')+\' · 되돌림 \'+fmtNum(c.retrace_ratio)+\' · 확장 \'+fmtNum(c.extension_ratio)+\' · 참고 무효화 \'+fmtNum(c.reference_invalidation));\n  }\n  add(tf+\' 제외: 오래됨 \'+(excluded.stale||0)+\' · 기준 이탈 \'+(excluded.reference_breached||0)+\' · 중복 \'+(excluded.duplicate||0));\n }\n add(\'수급 검증: Bitget REST 캔들 거래량은 조회됨. 연속 체결 CVD·OI 변화는 이 조회에서 수집하지 않음. 펀딩비·OI 단일 스냅샷은 개별 코인 카드의 실시간 조회에서 별도 확인하며 파동 점수에 미반영.\');\n add(\'한계: \'+(report.limitations||[]).join(\' / \'));add(report.signal);out.prepend(section);\n}\n\n</script></body></html>\n'
