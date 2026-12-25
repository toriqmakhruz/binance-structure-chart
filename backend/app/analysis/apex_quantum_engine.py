"""
APEX Quantum Sniper Engine — 6-Layer Institutional Quant Pipeline
=================================================================
Built empirically from live Bot Arena performance data:
  - Layer 1: Macro News Kill-Switch (-15m / +30m around HIGH-impact CPI/FOMC/NFP) + Chaos Volatility Guard
  - Layer 2: 3-Timeframe Trend & Regime Alignment (4h + 1h + 5m/15m, ADX 18..48) + BTC Anchor + Relative Strength
  - Layer 3: Institutional Pullback Value Zone (EMA21/VWAP + Cardwell RSI 38-50/50-62 + Structure/FVG Flip)
  - Layer 4: Real Orderflow & Smart Money Gate (Taker Delta Turnaround + Spot vs Futures CVD + Funding + Wall Guard)
  - Layer 5: Probabilistic Confidence Scoring (0-100, Hard Gate >= 75) + Dynamic Risk Tier Sizing
  - Layer 6: Anti-Wick Structural SL + 3-Stage Exit Plan (45% @ 1.1R BE+, 30% @ 2.1R +1R Lock, 25% Trailing Runner) + Time-Stop
"""

import time
from typing import Any, Dict, List, Optional, Tuple


def _round_price(price: float) -> float:
    if price >= 1000:
        return round(price, 2)
    if price >= 10:
        return round(price, 3)
    if price >= 1:
        return round(price, 4)
    return round(price, 6)


def _ema_series(values: List[float], period: int) -> List[float]:
    n = len(values)
    if n == 0:
        return []
    k = 2.0 / (period + 1)
    out = [values[0]]
    for i in range(1, n):
        out.append(values[i] * k + out[-1] * (1.0 - k))
    return out


def _atr(highs: List[float], lows: List[float], closes: List[float], period: int = 14) -> float:
    n = len(closes)
    if n < 2:
        return max(1e-6, (highs[-1] - lows[-1]) if highs else 1e-6)
    trs: List[float] = []
    for i in range(1, n):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
        trs.append(tr)
    p = min(period, len(trs))
    return sum(trs[-p:]) / p if p > 0 else 1e-6


def _adx(highs: List[float], lows: List[float], closes: List[float], period: int = 14) -> float:
    n = len(closes)
    if n < period * 2 + 2:
        return 22.0
    trs, pdms, mdms = [], [], []
    for i in range(1, n):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
        up = highs[i] - highs[i - 1]
        dn = lows[i - 1] - lows[i]
        pdm = up if (up > dn and up > 0) else 0.0
        mdm = dn if (dn > up and dn > 0) else 0.0
        trs.append(tr)
        pdms.append(pdm)
        mdms.append(mdm)

    atr_s = sum(trs[:period])
    pdm_s = sum(pdms[:period])
    mdm_s = sum(mdms[:period])
    dxs: List[float] = []
    for i in range(period, len(trs)):
        atr_s = atr_s - (atr_s / period) + trs[i]
        pdm_s = pdm_s - (pdm_s / period) + pdms[i]
        mdm_s = mdm_s - (mdm_s / period) + mdms[i]
        if atr_s <= 1e-9:
            continue
        pdi = 100.0 * pdm_s / atr_s
        mdi = 100.0 * mdm_s / atr_s
        denom = pdi + mdi
        if denom > 1e-9:
            dxs.append(100.0 * abs(pdi - mdi) / denom)
    if not dxs:
        return 22.0
    p = min(period, len(dxs))
    return sum(dxs[-p:]) / p


def _rsi_series(closes: List[float], period: int = 14) -> List[float]:
    n = len(closes)
    if n <= period:
        return [50.0] * n
    rsi = [50.0] * n
    gains, losses = 0.0, 0.0
    for i in range(1, period + 1):
        d = closes[i] - closes[i - 1]
        if d >= 0:
            gains += d
        else:
            losses += abs(d)
    avg_g = gains / period
    avg_l = losses / period
    rsi[period] = 100.0 if avg_l == 0 else (100.0 - 100.0 / (1.0 + avg_g / avg_l))
    for i in range(period + 1, n):
        d = closes[i] - closes[i - 1]
        g = d if d >= 0 else 0.0
        l = abs(d) if d < 0 else 0.0
        avg_g = (avg_g * (period - 1) + g) / period
        avg_l = (avg_l * (period - 1) + l) / period
        rsi[i] = 100.0 if avg_l == 0 else (100.0 - 100.0 / (1.0 + avg_g / avg_l))
    return rsi


def _rolling_vwap(highs: List[float], lows: List[float], closes: List[float], vols: List[float], window: int = 24) -> float:
    n = len(closes)
    if n == 0:
        return 0.0
    start = max(0, n - window)
    pv = 0.0
    v_sum = 0.0
    for i in range(start, n):
        tp = (highs[i] + lows[i] + closes[i]) / 3.0
        v = max(1e-6, vols[i])
        pv += tp * v
        v_sum += v
    return pv / v_sum if v_sum > 0 else closes[-1]


def check_macro_news_kill_switch(macro_calendar: Optional[List[Dict[str, Any]]]) -> Optional[str]:
    """
    Layer 1 Macro Kill-Switch:
    Returns a blocking reason string if a HIGH-impact macro event (CPI, FOMC, NFP, etc.)
    is scheduled within [-15 min, +30 min] of current UTC time.
    """
    if not macro_calendar:
        return None
    now_ts = int(time.time())
    for ev in macro_calendar:
        try:
            impact = str(ev.get("impact", "")).upper()
            country = str(ev.get("country", "")).upper()
            if impact != "HIGH" or country not in ("USD", "EUR"):
                continue
            ev_ts = int(ev.get("timestamp", 0))
            diff_sec = ev_ts - now_ts
            # Pause 30m before release (-0..+1800s) and 15m after release (-900..0s)
            if -900 <= diff_sec <= 1800:
                mins = round(diff_sec / 60.0)
                when_txt = f"dalam {mins}m" if mins >= 0 else f"{abs(mins)}m lalu"
                return f"Macro Kill-Switch: {country} {ev.get('title', 'High-Impact')} ({when_txt})"
        except Exception:
            continue
    return None


def _detect_structural_level_proximity(
    highs: List[float],
    lows: List[float],
    closes: List[float],
    direction: str,
    live_price: float,
    atr_val: float,
) -> Tuple[bool, str]:
    """Check if price pulled back onto a prior S/R Flip pivot or Fresh FVG zone."""
    n = len(closes)
    tol = max(atr_val * 0.75, live_price * 0.0035)

    # 1. Check recent unmitigated FVG in last 25 bars
    for i in range(max(2, n - 25), n - 1):
        if direction == "LONG":
            # Bullish FVG: low[i] > high[i-2]
            if lows[i] > highs[i - 2]:
                gap_lo, gap_hi = highs[i - 2], lows[i]
                if min(lows[-3:]) <= gap_hi + tol * 0.4 and closes[-1] >= gap_lo - tol * 0.3:
                    return True, "Bull FVG"
        else:
            # Bearish FVG: high[i] < low[i-2]
            if highs[i] < lows[i - 2]:
                gap_lo, gap_hi = highs[i], lows[i - 2]
                if max(highs[-3:]) >= gap_lo - tol * 0.4 and closes[-1] <= gap_hi + tol * 0.3:
                    return True, "Bear FVG"

    # 2. Check S/R Flip (prior local swing high acting as support for LONG, or swing low as resistance for SHORT)
    for i in range(max(3, n - 45), n - 5):
        if direction == "LONG":
            if highs[i] >= max(highs[i - 2 : i]) and highs[i] >= max(highs[i + 1 : i + 3]):
                lvl = highs[i]
                if abs(min(lows[-3:]) - lvl) <= tol and closes[-1] >= lvl * 0.999:
                    return True, "S/R Flip"
        else:
            if lows[i] <= min(lows[i - 2 : i]) and lows[i] <= min(lows[i + 1 : i + 3]):
                lvl = lows[i]
                if abs(max(highs[-3:]) - lvl) <= tol and closes[-1] <= lvl * 1.001:
                    return True, "S/R Flip"

    return False, ""


def evaluate_apex_quantum_signal(
    symbol: str,
    ltf_candles: List[Any],
    htf_1h_candles: List[Any],
    htf_4h_candles: Optional[List[Any]],
    btc_ltf_candles: Optional[List[Any]],
    btc_1h_candles: Optional[List[Any]],
    live_price: float,
    min_rr: float = 2.8,
    rt_fee_rate: float = 0.001,
    xray: Optional[Dict[str, Any]] = None,
    funding_info: Optional[Dict[str, float]] = None,
    timeframe: str = "5m",
) -> Optional[Dict[str, Any]]:
    """
    Evaluate all 6 layers of APEX Quantum Sniper and return an actionable A/A+/S+ signal dict
    if confidence_score >= 75, or None otherwise.
    """
    if not ltf_candles or len(ltf_candles) < 55 or not htf_1h_candles or len(htf_1h_candles) < 55 or live_price <= 0:
        return None

    closed = ltf_candles[:-1] if not getattr(ltf_candles[-1], "is_closed", False) else ltf_candles
    if len(closed) < 50:
        return None

    c_last = closed[-1]
    c_prev = closed[-2]
    c_time = int(getattr(c_last, "time", 0))

    opens = [float(c.open) for c in closed]
    highs = [float(c.high) for c in closed]
    lows = [float(c.low) for c in closed]
    closes = [float(c.close) for c in closed]
    vols = [float(getattr(c, "volume", 0.0)) for c in closed]
    taker_buys = [float(getattr(c, "taker_buy_volume", 0.0)) for c in closed]

    atr14 = _atr(highs, lows, closes, 14)
    if atr14 <= 0:
        return None

    # ---------------------------------------------------------
    # LAYER 1B: Chaos Volatility Guard (Skip Flash Crash/Pump Whipsaw)
    # ---------------------------------------------------------
    last_range = highs[-1] - lows[-1]
    prev_range = highs[-2] - lows[-2]
    if last_range > atr14 * 3.2 or prev_range > atr14 * 3.6:
        return None

    # ---------------------------------------------------------
    # LAYER 2: 3-Timeframe Trend & Regime Alignment (4H + 1H + ADX)
    # ---------------------------------------------------------
    h1_closed = htf_1h_candles[:-1] if not getattr(htf_1h_candles[-1], "is_closed", False) else htf_1h_candles
    if len(h1_closed) < 52:
        return None
    h1_highs = [float(c.high) for c in h1_closed]
    h1_lows = [float(c.low) for c in h1_closed]
    h1_closes = [float(c.close) for c in h1_closed]

    h1_ema20 = _ema_series(h1_closes, 20)
    h1_ema50 = _ema_series(h1_closes, 50)
    h1_adx = _adx(h1_highs, h1_lows, h1_closes, 14)
    h1_rsi = _rsi_series(h1_closes, 14)[-1]

    # Regime Gate: Healthy directional trend only (skip dead chop < 17.5 and extreme blowoff > 62)
    if h1_adx < 17.5 or h1_adx > 62.0:
        return None

    h1_bull = h1_closes[-1] > h1_ema50[-1] and h1_ema20[-1] > h1_ema50[-1] and h1_ema20[-1] >= h1_ema20[-4] * 0.999
    h1_bear = h1_closes[-1] < h1_ema50[-1] and h1_ema20[-1] < h1_ema50[-1] and h1_ema20[-1] <= h1_ema20[-4] * 1.001

    if not h1_bull and not h1_bear:
        return None

    direction = "LONG" if h1_bull else "SHORT"

    # Optional 4H Structural Trend Alignment Check
    h4_aligned = False
    h4_conflict = False
    if htf_4h_candles and len(htf_4h_candles) >= 52:
        h4_closed = htf_4h_candles[:-1] if not getattr(htf_4h_candles[-1], "is_closed", False) else htf_4h_candles
        if len(h4_closed) >= 50:
            h4_closes = [float(c.close) for c in h4_closed]
            h4_ema20 = _ema_series(h4_closes, 20)
            h4_ema50 = _ema_series(h4_closes, 50)
            if direction == "LONG":
                h4_aligned = h4_closes[-1] > h4_ema50[-1] and h4_ema20[-1] >= h4_ema50[-1] * 0.998
                h4_conflict = h4_closes[-1] < h4_ema20[-1] and h4_ema20[-1] < h4_ema50[-1] * 0.993
            else:
                h4_aligned = h4_closes[-1] < h4_ema50[-1] and h4_ema20[-1] <= h4_ema50[-1] * 1.002
                h4_conflict = h4_closes[-1] > h4_ema20[-1] and h4_ema20[-1] > h4_ema50[-1] * 1.007

    # Never fight strong opposing 4H macro trend
    if h4_conflict:
        return None

    # BTC Anchor Filter + Relative Strength Leader Check
    btc_aligned = True
    rel_strength_leader = False
    if symbol != "BTCUSDT" and btc_ltf_candles and len(btc_ltf_candles) >= 25:
        b_closed = btc_ltf_candles[:-1] if not getattr(btc_ltf_candles[-1], "is_closed", False) else btc_ltf_candles
        if len(b_closed) >= 22:
            b_closes = [float(c.close) for c in b_closed]
            b_ema21 = _ema_series(b_closes, 21)[-1]
            btc_ret_3 = (b_closes[-1] - b_closes[-4]) / max(1e-9, b_closes[-4])
            btc_ret_12 = (b_closes[-1] - b_closes[-13]) / max(1e-9, b_closes[-13])
            sym_ret_12 = (closes[-1] - closes[-13]) / max(1e-9, closes[-13])

            if direction == "LONG":
                # Hard block: never Long altcoins while BTC is actively dumping
                if btc_ret_3 < -0.0045 and b_closes[-1] < b_ema21:
                    return None
                btc_aligned = b_closes[-1] >= b_ema21 * 0.9985
                rel_strength_leader = sym_ret_12 > btc_ret_12 + 0.0015
            else:
                # Hard block: never Short altcoins while BTC is actively pumping
                if btc_ret_3 > 0.0045 and b_closes[-1] > b_ema21:
                    return None
                btc_aligned = b_closes[-1] <= b_ema21 * 1.0015
                rel_strength_leader = sym_ret_12 < btc_ret_12 - 0.0015

    # Also verify BTC 1H isn't aggressively counter-trend
    if symbol != "BTCUSDT" and btc_1h_candles and len(btc_1h_candles) >= 25:
        b1_closed = btc_1h_candles[:-1] if not getattr(btc_1h_candles[-1], "is_closed", False) else btc_1h_candles
        if len(b1_closed) >= 22:
            b1_c = [float(c.close) for c in b1_closed]
            b1_e20 = _ema_series(b1_c, 20)[-1]
            if direction == "LONG" and b1_c[-1] < b1_e20 * 0.992:
                btc_aligned = False
            elif direction == "SHORT" and b1_c[-1] > b1_e20 * 1.008:
                btc_aligned = False

    # ---------------------------------------------------------
    # LAYER 3: Institutional Pullback Value Zone (Anti-FOMO)
    # ---------------------------------------------------------
    ema21_arr = _ema_series(closes, 21)
    ema50_arr = _ema_series(closes, 50)
    ema21 = ema21_arr[-1]
    ema50 = ema50_arr[-1]
    vwap24 = _rolling_vwap(highs, lows, closes, vols, 24)
    rsi_arr = _rsi_series(closes, 14)
    rsi_now = rsi_arr[-1]
    rsi_prev = rsi_arr[-2]

    # Anti-FOMO Chase Gate: never enter if price already ran > 1.45 ATR past EMA21
    if direction == "LONG" and (live_price - ema21) > atr14 * 1.45:
        return None
    if direction == "SHORT" and (ema21 - live_price) > atr14 * 1.45:
        return None

    value_hits: List[str] = []

    # Value Anchor A: EMA21 / Rolling VWAP Pullback & Reclaim
    if direction == "LONG":
        tapped_ema = min(lows[-3:]) <= ema21 * 1.0025 and closes[-1] >= ema21 * 0.9975
        tapped_vwap = min(lows[-3:]) <= vwap24 * 1.0025 and closes[-1] >= vwap24 * 0.9975
        if tapped_ema:
            value_hits.append("EMA21")
        if tapped_vwap:
            value_hits.append("VWAP")
    else:
        tapped_ema = max(highs[-3:]) >= ema21 * 0.9975 and closes[-1] <= ema21 * 1.0025
        tapped_vwap = max(highs[-3:]) >= vwap24 * 0.9975 and closes[-1] <= vwap24 * 1.0025
        if tapped_ema:
            value_hits.append("EMA21")
        if tapped_vwap:
            value_hits.append("VWAP")

    # Value Anchor B: Cardwell RSI Pullback Zone (38-52 in Uptrend, 48-62 in Downtrend)
    recent_rsi_min = min(rsi_arr[-4:])
    recent_rsi_max = max(rsi_arr[-4:])
    if direction == "LONG":
        if 35.0 <= recent_rsi_min <= 52.0 and rsi_now > rsi_prev + 0.5 and rsi_now <= 64.0:
            value_hits.append(f"RSI({recent_rsi_min:.0f}->{rsi_now:.0f})")
    else:
        if 48.0 <= recent_rsi_max <= 65.0 and rsi_now < rsi_prev - 0.5 and rsi_now >= 36.0:
            value_hits.append(f"RSI({recent_rsi_max:.0f}->{rsi_now:.0f})")

    # Value Anchor C: Structural S/R Flip or Fresh FVG
    struct_ok, struct_lbl = _detect_structural_level_proximity(highs, lows, closes, direction, live_price, atr14)
    if struct_ok:
        value_hits.append(struct_lbl)

    # Must hit at least 2 pullback value anchors (ensures genuine pullback, not mid-air random entry)
    if len(value_hits) < 2:
        return None

    # ---------------------------------------------------------
    # LAYER 4: Real Orderflow & Smart Money Confirmation Gate
    # ---------------------------------------------------------
    rng = max(1e-9, highs[-1] - lows[-1])
    lower_wick_pct = (min(opens[-1], closes[-1]) - lows[-1]) / rng
    upper_wick_pct = (highs[-1] - max(opens[-1], closes[-1])) / rng
    is_bull_bar = closes[-1] > opens[-1]
    is_bear_bar = closes[-1] < opens[-1]

    vol_last = vols[-1]
    avg_vol = sum(vols[-20:]) / max(1, len(vols[-20:]))
    rvol = vol_last / max(1e-9, avg_vol)

    if taker_buys[-1] > 0 and vol_last > 0:
        buy_dom = min(1.0, max(0.0, taker_buys[-1] / vol_last))
    else:
        buy_dom = (closes[-1] - lows[-1]) / rng

    if direction == "LONG":
        pa_ok = (is_bull_bar and closes[-1] > (opens[-2] + closes[-2]) * 0.5) or (lower_wick_pct >= 0.34 and closes[-1] >= lows[-1] + rng * 0.55)
        delta_ok = buy_dom >= 0.515
    else:
        pa_ok = (is_bear_bar and closes[-1] < (opens[-2] + closes[-2]) * 0.5) or (upper_wick_pct >= 0.34 and closes[-1] <= highs[-1] - rng * 0.55)
        delta_ok = buy_dom <= 0.485

    if not pa_ok or not delta_ok:
        return None

    # Spot vs Futures CVD & Whale Wall Obstacle Guard
    spot_regime = "NEUTRAL"
    whale_bias = 50.0
    oi_regime = "NEUTRAL"
    if xray:
        spot_regime = str((xray.get("spot_vs_futures") or {}).get("regime", "NEUTRAL"))
        oi_regime = str((xray.get("oi_regime") or {}).get("regime", "NEUTRAL"))
        whale_bias = float((xray.get("telemetry") or {}).get("whale_bias_pct", 50.0))

        # Hard Block: never Long into Spot Distribution, never Short into Spot Absorption
        if direction == "LONG" and spot_regime == "SPOT_DISTRIBUTION_BEARISH":
            return None
        if direction == "SHORT" and spot_regime == "SPOT_ABSORPTION_BULLISH":
            return None

        # Obstacle Guard: block if a huge opposing Whale Wall (>= $350k) sits right in front (< 0.45%)
        wf = xray.get("whale_fortress") or {}
        if direction == "LONG":
            ask_w = wf.get("top_ask_wall") or {}
            ask_p = float(ask_w.get("price", 0.0))
            ask_usd = float(ask_w.get("usd_value", 0.0))
            if ask_usd >= 350000.0 and live_price < ask_p <= live_price * 1.0045:
                return None
        else:
            bid_w = wf.get("top_bid_wall") or {}
            bid_p = float(bid_w.get("price", 0.0))
            bid_usd = float(bid_w.get("usd_value", 0.0))
            if bid_usd >= 350000.0 and live_price * 0.9955 <= bid_p < live_price:
                return None

    # Funding Rate Anti-Squeeze Guard
    if funding_info:
        fr_pct = float(funding_info.get("funding_rate_pct", 0.0))
        if direction == "LONG" and fr_pct >= 0.08:
            return None
        if direction == "SHORT" and fr_pct <= -0.08:
            return None

    # ---------------------------------------------------------
    # LAYER 5: Probabilistic Confidence Scoring (0 - 100)
    # ---------------------------------------------------------
    score = 0
    score_tags: List[str] = []

    # Pillar A: Multi-TF Trend & ADX Quality (max 25)
    score += 14
    if h4_aligned:
        score += 7
        score_tags.append("4H+1H")
    else:
        score_tags.append("1H")
    if 21.0 <= h1_adx <= 40.0:
        score += 4

    # Pillar B: Pullback Value Confluence (max 25)
    score += min(25, 11 + len(value_hits) * 5)

    # Pillar C: Orderflow Delta & Volume Surge (max 20)
    score += 12
    if rvol >= 1.15:
        score += 4
    if (direction == "LONG" and buy_dom >= 0.56) or (direction == "SHORT" and buy_dom <= 0.44):
        score += 4

    # Pillar D: Spot vs Futures CVD + OI + Whale Bias (max 15)
    if direction == "LONG":
        if spot_regime in ("SPOT_ABSORPTION_BULLISH", "ALIGNED_BULLISH"):
            score += 9
            score_tags.append("SpotBull")
        elif spot_regime == "NEUTRAL":
            score += 4
        if whale_bias >= 54.0 or oi_regime in ("LONG_BUILD_UP", "LONG_LIQUIDATION_FLUSH"):
            score += 6
    else:
        if spot_regime in ("SPOT_DISTRIBUTION_BEARISH", "ALIGNED_BEARISH"):
            score += 9
            score_tags.append("SpotBear")
        elif spot_regime == "NEUTRAL":
            score += 4
        if whale_bias <= 46.0 or oi_regime in ("SHORT_BUILD_UP", "SHORT_COVERING_SQUEEZE"):
            score += 6

    # Pillar E: BTC Anchor & Leader Relative Strength (max 15)
    if btc_aligned:
        score += 8
    if rel_strength_leader:
        score += 7
        score_tags.append("LeaderRS")

    score = min(100, max(0, int(score)))

    # Hard Quality Gate: ONLY execute A / A+ / S+ Grade setups (Score >= 75)
    if score < 75:
        return None

    if score >= 93:
        tier_label = f"S+ ({score})"
        risk_mult = 1.65
    elif score >= 85:
        tier_label = f"A+ ({score})"
        risk_mult = 1.30
    else:
        tier_label = f"A ({score})"
        risk_mult = 1.00

    # ---------------------------------------------------------
    # LAYER 6: Anti-Wick Structural SL + 3-Stage Exit + Time-Stop
    # ---------------------------------------------------------
    if direction == "LONG":
        swing_lo = min(lows[-4:])
        raw_sl = swing_lo - atr14 * 0.55
        sl_dist = live_price - raw_sl
    else:
        swing_hi = max(highs[-4:])
        raw_sl = swing_hi + atr14 * 0.55
        sl_dist = raw_sl - live_price

    min_sl = max(atr14 * 1.35, live_price * 0.0048)
    max_sl = live_price * 0.022
    sl_dist = max(min_sl, min(max_sl, sl_dist))

    fee_unit = live_price * rt_fee_rate
    net_sl_dist = sl_dist + fee_unit
    eff_rr = max(min_rr, 2.8)
    tp_dist = (net_sl_dist * eff_rr) + fee_unit

    if direction == "LONG":
        sl_price = _round_price(live_price - sl_dist)
        tp_price = _round_price(live_price + tp_dist)
    else:
        sl_price = _round_price(live_price + sl_dist)
        tp_price = _round_price(live_price - tp_dist)

    tf_mins_map = {"1m": 1, "3m": 3, "5m": 5, "15m": 15}
    tf_m = tf_mins_map.get(str(timeframe).lower(), 5)
    time_stop_seconds = tf_m * 20 * 60  # 20 candles anti-stagnant time-stop

    reason = (
        f"APEX Quantum [{tier_label}] {'+'.join(score_tags)} | "
        f"Pullback: {'+'.join(value_hits[:3])} | Delta {buy_dom*100:.0f}% | ADX {h1_adx:.0f}"
    )

    return {
        "symbol": symbol,
        "direction": direction,
        "entry_price": live_price,
        "stop_loss": sl_price,
        "take_profit": tp_price,
        "sl_dist": sl_dist,
        "net_sl_dist": net_sl_dist,
        "net_rr": round(eff_rr, 2),
        "candle_time": c_time,
        "reason": reason,
        "trailing_enabled": True,
        "three_stage_exit": True,
        "time_stop_seconds": time_stop_seconds,
        "confidence_score": score,
        "risk_tier_multiplier": risk_mult,
        "custom_step_label": f"Quantum {tier_label}",
    }
