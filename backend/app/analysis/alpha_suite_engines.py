"""
3 Institutional High-Edge Alpha Engines for Multi-Bot Arena (15m + 1h):
  1. evaluate_spot_led_alpha       -> Bot #32: SPOT-LED ALPHA (Spot vs Futures Basis, Taker Flow Divergence & Perp Trap Reversal)
  2. evaluate_leader_laggard_batch -> Bot #33: LEADER-LAGGARD ROTATOR (BTC-Regime-Aligned Cross-Sectional Momentum Factor)
  3. evaluate_apex_regime_rider    -> Bot #34: APEX REGIME RIDER (Cardwell RSI Regime + HTF 1h + Volatility Squeeze + Asymmetric Chandelier Runner)
"""

import math
from typing import Any, Dict, List, Optional, Tuple


def _round_price(price: float) -> float:
    if price >= 1000:
        return round(price, 2)
    if price >= 10:
        return round(price, 3)
    if price >= 1:
        return round(price, 4)
    return round(price, 5)


def _closed_candles(candles: Optional[List[Any]]) -> List[Any]:
    if not candles:
        return []
    if len(candles) >= 2 and not getattr(candles[-1], "is_closed", True):
        return list(candles[:-1])
    return list(candles)


def _ema(values: List[float], period: int) -> List[float]:
    if not values:
        return []
    k = 2.0 / (period + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1.0 - k))
    return out


def _rsi_series(closes: List[float], period: int = 14) -> List[float]:
    n = len(closes)
    if n < period + 2:
        return [50.0] * n
    out = [50.0] * n
    gains = [max(closes[i] - closes[i - 1], 0.0) for i in range(1, n)]
    losses = [max(closes[i - 1] - closes[i], 0.0) for i in range(1, n)]
    avg_g = sum(gains[:period]) / period
    avg_l = sum(losses[:period]) / period
    out[period] = 100.0 if avg_l <= 1e-12 else 100.0 - (100.0 / (1.0 + avg_g / avg_l))
    for i in range(period, len(gains)):
        avg_g = (avg_g * (period - 1) + gains[i]) / period
        avg_l = (avg_l * (period - 1) + losses[i]) / period
        out[i + 1] = 100.0 if avg_l <= 1e-12 else 100.0 - (100.0 / (1.0 + avg_g / avg_l))
    return out


def _atr(highs: List[float], lows: List[float], closes: List[float], period: int = 14) -> float:
    if len(closes) < period + 2:
        return 0.0
    trs = [
        max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        for i in range(1, len(closes))
    ]
    if len(trs) < period:
        return sum(trs) / max(1, len(trs))
    val = sum(trs[:period]) / period
    for tr in trs[period:]:
        val = (val * (period - 1) + tr) / period
    return val


def _buy_dom(candle: Any) -> float:
    vol = float(getattr(candle, "volume", 0.0) or 0.0)
    tbv = float(getattr(candle, "taker_buy_volume", 0.0) or 0.0)
    if vol > 0 and tbv > 0:
        return max(0.0, min(1.0, tbv / vol))
    rng = max(1e-9, float(candle.high) - float(candle.low))
    return max(0.0, min(1.0, (float(candle.close) - float(candle.low)) / rng))


def _norm_cvd(candles: List[Any], lookback: int = 6) -> float:
    """Normalized net taker flow in [-1.0, +1.0] over the last `lookback` closed candles."""
    seg = candles[-lookback:] if len(candles) >= lookback else candles
    total_vol = 0.0
    net_delta = 0.0
    for c in seg:
        v = float(getattr(c, "volume", 0.0) or 0.0)
        if v <= 0:
            continue
        bd = _buy_dom(c)
        total_vol += v
        net_delta += v * (2.0 * bd - 1.0)
    if total_vol <= 1e-12:
        return 0.0
    return max(-1.0, min(1.0, net_delta / total_vol))


def _htf_bias(htf_candles: Optional[List[Any]]) -> Tuple[str, float, float]:
    """Returns ('BULL'|'BEAR'|'NEUTRAL', htf_rsi, ema_spread_pct) from 1h closed candles."""
    c1h = _closed_candles(htf_candles)
    if len(c1h) < 55:
        return "NEUTRAL", 50.0, 0.0
    closes = [float(c.close) for c in c1h]
    e20 = _ema(closes, 20)
    e50 = _ema(closes, 50)
    rsi_s = _rsi_series(closes, 14)
    r_last = rsi_s[-1]
    spread_pct = ((e20[-1] - e50[-1]) / max(1e-9, e50[-1])) * 100.0
    if e20[-1] > e50[-1] and closes[-1] > e50[-1] and r_last >= 49.0:
        return "BULL", r_last, spread_pct
    if e20[-1] < e50[-1] and closes[-1] < e50[-1] and r_last <= 51.0:
        return "BEAR", r_last, spread_pct
    return "NEUTRAL", r_last, spread_pct


def _build_signal(
    direction: str,
    live_price: float,
    raw_sl: float,
    target_rr: float,
    min_rr: float,
    rt_fee_rate: float,
    candle_time: int,
    reason: str,
    confidence_score: int,
    custom_step_label: str,
    trailing_enabled: bool = True,
    three_stage_exit: bool = True,
    time_stop_seconds: int = 21600,
    min_sl_pct: float = 0.0065,
    max_sl_pct: float = 0.032,
) -> Optional[Dict[str, Any]]:
    if live_price <= 0:
        return None
    is_long = direction == "LONG"
    sl_dist = (live_price - raw_sl) if is_long else (raw_sl - live_price)
    sl_dist = max(live_price * min_sl_pct, min(live_price * max_sl_pct, sl_dist))
    if sl_dist <= 0:
        return None

    # Fee-ratio firewall: round-trip fee must not exceed 15% of 1R
    fee_cost_per_unit = live_price * rt_fee_rate
    if fee_cost_per_unit / sl_dist > 0.15:
        return None

    stop_loss = _round_price(live_price - sl_dist) if is_long else _round_price(live_price + sl_dist)
    net_sl_dist = sl_dist + fee_cost_per_unit
    eff_rr = max(min_rr, target_rr)
    tp_dist = net_sl_dist * eff_rr + fee_cost_per_unit
    take_profit = _round_price(live_price + tp_dist) if is_long else _round_price(live_price - tp_dist)

    return {
        "direction": direction,
        "entry_price": _round_price(live_price),
        "stop_loss": stop_loss,
        "take_profit": take_profit,
        "sl_dist": sl_dist,
        "net_sl_dist": net_sl_dist,
        "candle_time": int(candle_time),
        "reason": reason,
        "confidence_score": int(max(50, min(99, confidence_score))),
        "custom_step_label": custom_step_label,
        "trailing_enabled": trailing_enabled,
        "three_stage_exit": three_stage_exit,
        "time_stop_seconds": int(time_stop_seconds),
    }


# =====================================================================
# BOT #32: SPOT-LED ALPHA (Spot vs Futures Basis & Taker Flow Engine)
# =====================================================================
def evaluate_spot_led_alpha(
    symbol: str,
    fut_candles: List[Any],
    spot_candles: List[Any],
    htf_1h_candles: Optional[List[Any]],
    live_price: float,
    funding_info: Optional[Dict[str, Any]] = None,
    min_rr: float = 2.1,
    rt_fee_rate: float = 0.0010,
) -> Optional[Dict[str, Any]]:
    """
    Compares aligned Binance Spot vs Futures closed 15m bars + 1h bias + Funding Rate:
      - Playbook A (SPOT-LED BREAKOUT): Real Spot buying/selling leads breakout while Perp stays cool/unheated.
      - Playbook B (PERP-FOMO TRAP): Futures stretches with elevated Basis/Funding while Spot fades against retail FOMO.
    """
    cf = _closed_candles(fut_candles)
    cs = _closed_candles(spot_candles)
    if len(cf) < 40 or len(cs) < 40 or live_price <= 0:
        return None

    # Align Spot & Futures bars by candle timestamp
    spot_by_t = {int(getattr(c, "time", 0)): c for c in cs}
    aligned: List[Tuple[Any, Any]] = []
    for fc in cf:
        ft = int(getattr(fc, "time", 0))
        sc = spot_by_t.get(ft)
        if sc is not None and float(sc.close) > 0:
            aligned.append((fc, sc))

    if len(aligned) < 30:
        return None

    f_list = [p[0] for p in aligned]
    s_list = [p[1] for p in aligned]

    f_closes = [float(c.close) for c in f_list]
    f_highs = [float(c.high) for c in f_list]
    f_lows = [float(c.low) for c in f_list]
    f_opens = [float(c.open) for c in f_list]
    s_vols = [float(getattr(c, "volume", 0.0) or 0.0) for c in s_list]

    atr = _atr(f_highs, f_lows, f_closes, 14)
    if atr <= 0 or (atr / live_price) < 0.0020:
        return None  # Dead/choppy volatility floor

    e20 = _ema(f_closes, 20)
    e50 = _ema(f_closes, 50)
    rsi_s = _rsi_series(f_closes, 14)
    rsi_now = rsi_s[-1]

    # Basis series: ((Fut - Spot) / Spot) * 100
    basis_series = [
        ((float(fc.close) - float(sc.close)) / float(sc.close)) * 100.0
        for fc, sc in aligned[-25:]
    ]
    basis_now = basis_series[-1]
    b_mean = sum(basis_series[:-1]) / max(1, len(basis_series) - 1)
    b_var = sum((x - b_mean) ** 2 for x in basis_series[:-1]) / max(1, len(basis_series) - 1)
    b_std = max(0.012, math.sqrt(b_var))
    basis_z = (basis_now - b_mean) / b_std

    # Spot vs Futures Taker Dominance & 6-bar normalized CVD
    spot_bdom = _buy_dom(s_list[-1])
    fut_bdom = _buy_dom(f_list[-1])
    spot_lead_delta = spot_bdom - fut_bdom
    spot_cvd_6 = _norm_cvd(s_list, 6)
    fut_cvd_6 = _norm_cvd(f_list, 6)

    spot_vol_sma = sum(s_vols[-21:-1]) / 20.0 if len(s_vols) >= 21 else (sum(s_vols) / max(1, len(s_vols)))
    spot_vol_ratio = (s_vols[-1] / spot_vol_sma) if spot_vol_sma > 0 else 1.0

    funding_pct = float((funding_info or {}).get("funding_rate_pct", 0.0) or 0.0)
    htf_dir, htf_rsi, _ = _htf_bias(htf_1h_candles)

    c_last = f_list[-1]
    c_time = int(getattr(c_last, "time", 0))
    prev_high_12 = max(f_highs[-13:-1])
    prev_low_12 = min(f_lows[-13:-1])
    dist_e20_atr = (f_closes[-1] - e20[-1]) / atr

    # -------------------------------------------------------------
    # Playbook A: SPOT-LED BREAKOUT (Real Spot Money Leads)
    # -------------------------------------------------------------
    # LONG: Breakout above 12-bar high OR strong impulse above EMA20 led by Spot accumulation
    if (
        f_closes[-1] > f_opens[-1]
        and f_closes[-1] > e20[-1]
        and (f_closes[-1] >= prev_high_12 * 0.9992 or (f_closes[-2] <= e20[-2] and f_closes[-1] > e20[-1] + 0.35 * atr))
        and spot_bdom >= 0.56
        and spot_vol_ratio >= 1.35
        and spot_cvd_6 >= 0.14
        and basis_now <= 0.08
        and funding_pct <= 0.03
        and htf_dir != "BEAR"
        and 50.0 <= rsi_now <= 77.0
        and dist_e20_atr <= 2.4
    ):
        swing_low = min(f_lows[-6:])
        raw_sl = min(swing_low - 0.35 * atr, live_price - 1.45 * atr)
        score = int(
            74
            + min(10, (spot_vol_ratio - 1.35) * 8)
            + min(8, spot_cvd_6 * 20)
            + (5 if basis_now <= 0.0 else 0)
            + (4 if htf_dir == "BULL" else 0)
        )
        reason = (
            f"Spot-Led LONG | SpotBuy {spot_bdom*100:.0f}% (Vol {spot_vol_ratio:.1f}x, CVD {spot_cvd_6:+.2f}) "
            f"| Basis {basis_now:+.3f}% | Fund {funding_pct:+.3f}% | 1h={htf_dir}"
        )
        return _build_signal(
            direction="LONG",
            live_price=live_price,
            raw_sl=raw_sl,
            target_rr=max(min_rr, 2.8),
            min_rr=min_rr,
            rt_fee_rate=rt_fee_rate,
            candle_time=c_time,
            reason=reason,
            confidence_score=score,
            custom_step_label="Spot-Led Break",
            trailing_enabled=True,
            three_stage_exit=True,
            time_stop_seconds=21600,
        )

    # SHORT: Breakdown below 12-bar low OR impulse below EMA20 led by Spot distribution
    if (
        f_closes[-1] < f_opens[-1]
        and f_closes[-1] < e20[-1]
        and (f_closes[-1] <= prev_low_12 * 1.0008 or (f_closes[-2] >= e20[-2] and f_closes[-1] < e20[-1] - 0.35 * atr))
        and spot_bdom <= 0.44
        and spot_vol_ratio >= 1.35
        and spot_cvd_6 <= -0.14
        and basis_now >= -0.08
        and funding_pct >= -0.03
        and htf_dir != "BULL"
        and 23.0 <= rsi_now <= 50.0
        and dist_e20_atr >= -2.4
    ):
        swing_high = max(f_highs[-6:])
        raw_sl = max(swing_high + 0.35 * atr, live_price + 1.45 * atr)
        score = int(
            74
            + min(10, (spot_vol_ratio - 1.35) * 8)
            + min(8, abs(spot_cvd_6) * 20)
            + (5 if basis_now >= 0.0 else 0)
            + (4 if htf_dir == "BEAR" else 0)
        )
        reason = (
            f"Spot-Led SHORT | SpotSell {(1-spot_bdom)*100:.0f}% (Vol {spot_vol_ratio:.1f}x, CVD {spot_cvd_6:+.2f}) "
            f"| Basis {basis_now:+.3f}% | Fund {funding_pct:+.3f}% | 1h={htf_dir}"
        )
        return _build_signal(
            direction="SHORT",
            live_price=live_price,
            raw_sl=raw_sl,
            target_rr=max(min_rr, 2.8),
            min_rr=min_rr,
            rt_fee_rate=rt_fee_rate,
            candle_time=c_time,
            reason=reason,
            confidence_score=score,
            custom_step_label="Spot-Led Break",
            trailing_enabled=True,
            three_stage_exit=True,
            time_stop_seconds=21600,
        )

    # -------------------------------------------------------------
    # Playbook B: PERP-FOMO TRAP REVERSAL (Spot Fades Leverage FOMO)
    # -------------------------------------------------------------
    # SHORT Trap: Overheated Perp premium/funding while Spot dumps into Futures rally + bearish reversal bar
    if (
        dist_e20_atr >= 1.0
        and (basis_now >= 0.04 or basis_z >= 1.25 or funding_pct >= 0.018)
        and spot_cvd_6 <= -0.12
        and spot_lead_delta <= -0.07
        and f_closes[-1] < f_opens[-1]
        and fut_bdom <= 0.48
        and rsi_now >= 56.0
        and e20[-1] >= e50[-1] * 0.996  # Stretched rally context
    ):
        trap_high = max(f_highs[-4:])
        raw_sl = max(trap_high + 0.40 * atr, live_price + 1.25 * atr)
        score = int(72 + min(12, abs(spot_lead_delta) * 55) + min(10, max(0.0, basis_z) * 5))
        reason = (
            f"Perp-FOMO Trap SHORT | Basis {basis_now:+.3f}% (Z={basis_z:+.1f}) tapi Spot CVD {spot_cvd_6:+.2f} "
            f"vs Fut {fut_cvd_6:+.2f} | Fund {funding_pct:+.3f}%"
        )
        return _build_signal(
            direction="SHORT",
            live_price=live_price,
            raw_sl=raw_sl,
            target_rr=max(min_rr, 2.3),
            min_rr=min_rr,
            rt_fee_rate=rt_fee_rate,
            candle_time=c_time,
            reason=reason,
            confidence_score=score,
            custom_step_label="Perp-Trap Fade",
            trailing_enabled=True,
            three_stage_exit=False,
            time_stop_seconds=14400,
        )

    # LONG Trap: Panic Perp discount/negative funding while Spot absorbs aggressively + bullish reversal bar
    if (
        dist_e20_atr <= -1.0
        and (basis_now <= -0.04 or basis_z <= -1.25 or funding_pct <= -0.018)
        and spot_cvd_6 >= 0.12
        and spot_lead_delta >= 0.07
        and f_closes[-1] > f_opens[-1]
        and fut_bdom >= 0.52
        and rsi_now <= 44.0
        and e20[-1] <= e50[-1] * 1.004
    ):
        trap_low = min(f_lows[-4:])
        raw_sl = min(trap_low - 0.40 * atr, live_price - 1.25 * atr)
        score = int(72 + min(12, abs(spot_lead_delta) * 55) + min(10, max(0.0, -basis_z) * 5))
        reason = (
            f"Perp-Panic Squeeze LONG | Basis {basis_now:+.3f}% (Z={basis_z:+.1f}) tapi Spot CVD {spot_cvd_6:+.2f} "
            f"vs Fut {fut_cvd_6:+.2f} | Fund {funding_pct:+.3f}%"
        )
        return _build_signal(
            direction="LONG",
            live_price=live_price,
            raw_sl=raw_sl,
            target_rr=max(min_rr, 2.3),
            min_rr=min_rr,
            rt_fee_rate=rt_fee_rate,
            candle_time=c_time,
            reason=reason,
            confidence_score=score,
            custom_step_label="Perp-Trap Fade",
            trailing_enabled=True,
            three_stage_exit=False,
            time_stop_seconds=14400,
        )

    return None


# =====================================================================
# BOT #33: LEADER-LAGGARD ROTATOR (Cross-Sectional Directional Momentum)
# =====================================================================
def evaluate_leader_laggard_batch(
    btc_15m_candles: Optional[List[Any]],
    btc_1h_candles: Optional[List[Any]],
    candles_15m_map: Dict[str, List[Any]],
    prices_map: Dict[str, float],
    funding_map: Optional[Dict[str, Dict[str, Any]]] = None,
    min_rr: float = 2.2,
    rt_fee_rate: float = 0.0010,
    top_k: int = 2,
) -> List[Tuple[str, float, Dict[str, Any]]]:
    """
    Directional Cross-Sectional Momentum Factor:
      1. Classifies BTC Macro Regime (1h + 15m): BULL | BEAR | CHOP.
         Stands flat in CHOP so we never bleed in sideways whipsaws.
      2. Ranks all watchlist altcoins by Volatility-Adjusted Relative Strength vs BTC (4h + 1h + RSI).
      3. In BULL regime -> LONG only the Top-K strongest Leaders with healthy non-overheated momentum.
      4. In BEAR regime -> SHORT only the Bottom-K weakest Laggards breaking down.
    """
    b15 = _closed_candles(btc_15m_candles)
    b1h = _closed_candles(btc_1h_candles)
    if len(b15) < 35 or len(b1h) < 55:
        return []

    b1h_dir, b1h_rsi, _ = _htf_bias(b1h)
    b15_closes = [float(c.close) for c in b15]
    b15_e20 = _ema(b15_closes, 20)
    b15_rsi = _rsi_series(b15_closes, 14)[-1]

    btc_ret_16 = (b15_closes[-1] - b15_closes[-17]) / max(1e-9, b15_closes[-17])
    btc_ret_4 = (b15_closes[-1] - b15_closes[-5]) / max(1e-9, b15_closes[-5])

    # Strict BTC Regime Gate
    if b1h_dir == "BULL" and b15_closes[-1] > b15_e20[-1] and b15_rsi >= 50.5 and btc_ret_4 > -0.006:
        regime = "BULL"
    elif b1h_dir == "BEAR" and b15_closes[-1] < b15_e20[-1] and b15_rsi <= 49.5 and btc_ret_4 < 0.006:
        regime = "BEAR"
    else:
        return []  # BTC is choppy/mixed -> do not force rotation trades

    scored: List[Tuple[float, str, float, Dict[str, Any]]] = []
    for sym, raw_c in candles_15m_map.items():
        if sym == "BTCUSDT":
            continue
        live_p = float(prices_map.get(sym, 0.0) or 0.0)
        if live_p <= 0:
            continue
        c15 = _closed_candles(raw_c)
        if len(c15) < 40:
            continue

        closes = [float(c.close) for c in c15]
        highs = [float(c.high) for c in c15]
        lows = [float(c.low) for c in c15]
        opens = [float(c.open) for c in c15]
        vols = [float(getattr(c, "volume", 0.0) or 0.0) for c in c15]

        atr = _atr(highs, lows, closes, 14)
        atr_pct = atr / max(1e-9, live_p)
        if atr <= 0 or atr_pct < 0.0022:
            continue

        e9 = _ema(closes, 9)
        e21 = _ema(closes, 21)
        rsi_now = _rsi_series(closes, 14)[-1]
        vol_sma = sum(vols[-21:-1]) / 20.0 if len(vols) >= 21 else (sum(vols) / max(1, len(vols)))
        vol_ratio = (vols[-1] / vol_sma) if vol_sma > 0 else 1.0
        bdom = _buy_dom(c15[-1])
        funding_pct = float(((funding_map or {}).get(sym) or {}).get("funding_rate_pct", 0.0) or 0.0)

        alt_ret_16 = (closes[-1] - closes[-17]) / max(1e-9, closes[-17])
        alt_ret_4 = (closes[-1] - closes[-5]) / max(1e-9, closes[-5])

        # Volatility-normalized Relative Strength vs BTC (calibrated to 15m ATR scale)
        rs_4h = (alt_ret_16 - btc_ret_16) / max(0.005, atr_pct * 2.5)
        rs_1h = (alt_ret_4 - btc_ret_4) / max(0.003, atr_pct * 1.25)
        rsi_norm = (rsi_now - 50.0) / 22.0
        composite_rs = 0.45 * rs_4h + 0.35 * rs_1h + 0.20 * rsi_norm
        dist_e21_atr = (closes[-1] - e21[-1]) / atr

        c_time = int(getattr(c15[-1], "time", 0))

        if regime == "BULL":
            # Only true Strongest Leaders with clean trend, volume & anti-chase guard
            if (
                composite_rs >= 0.65
                and alt_ret_16 > btc_ret_16
                and closes[-1] > e21[-1]
                and e9[-1] > e21[-1]
                and closes[-1] > opens[-1]
                and 52.0 <= rsi_now <= 76.5
                and dist_e21_atr <= 2.5
                and vol_ratio >= 1.05
                and bdom >= 0.52
                and funding_pct <= 0.04
            ):
                swing_low = min(lows[-6:])
                raw_sl = min(swing_low - 0.30 * atr, live_p - 1.50 * atr)
                score = int(75 + min(15, composite_rs * 8) + min(6, (vol_ratio - 1.0) * 5))
                reason = (
                    f"RS Leader LONG (#Top) | RS={composite_rs:+.2f} (4h {(alt_ret_16-btc_ret_16)*100:+.2f}% vs BTC) "
                    f"| RSI {rsi_now:.1f} | Vol {vol_ratio:.1f}x | BTC 1h={b1h_dir} ({b1h_rsi:.0f})"
                )
                sig = _build_signal(
                    direction="LONG",
                    live_price=live_p,
                    raw_sl=raw_sl,
                    target_rr=max(min_rr, 3.0),
                    min_rr=min_rr,
                    rt_fee_rate=rt_fee_rate,
                    candle_time=c_time,
                    reason=reason,
                    confidence_score=score,
                    custom_step_label="RS Leader",
                    trailing_enabled=True,
                    three_stage_exit=True,
                    time_stop_seconds=21600,
                )
                if sig:
                    scored.append((composite_rs, sym, live_p, sig))

        elif regime == "BEAR":
            # Only true Weakest Laggards breaking down cleanly
            if (
                composite_rs <= -0.65
                and alt_ret_16 < btc_ret_16
                and closes[-1] < e21[-1]
                and e9[-1] < e21[-1]
                and closes[-1] < opens[-1]
                and 23.5 <= rsi_now <= 48.0
                and dist_e21_atr >= -2.5
                and vol_ratio >= 1.05
                and bdom <= 0.48
                and funding_pct >= -0.04
            ):
                swing_high = max(highs[-6:])
                raw_sl = max(swing_high + 0.30 * atr, live_p + 1.50 * atr)
                score = int(75 + min(15, abs(composite_rs) * 8) + min(6, (vol_ratio - 1.0) * 5))
                reason = (
                    f"RS Laggard SHORT (#Bottom) | RS={composite_rs:+.2f} (4h {(alt_ret_16-btc_ret_16)*100:+.2f}% vs BTC) "
                    f"| RSI {rsi_now:.1f} | Vol {vol_ratio:.1f}x | BTC 1h={b1h_dir} ({b1h_rsi:.0f})"
                )
                sig = _build_signal(
                    direction="SHORT",
                    live_price=live_p,
                    raw_sl=raw_sl,
                    target_rr=max(min_rr, 3.0),
                    min_rr=min_rr,
                    rt_fee_rate=rt_fee_rate,
                    candle_time=c_time,
                    reason=reason,
                    confidence_score=score,
                    custom_step_label="RS Laggard",
                    trailing_enabled=True,
                    three_stage_exit=True,
                    time_stop_seconds=21600,
                )
                if sig:
                    scored.append((abs(composite_rs), sym, live_p, sig))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [(sym, live_p, sig) for _, sym, live_p, sig in scored[: max(1, top_k)]]


# =====================================================================
# BOT #34: APEX REGIME RIDER (Cardwell RSI Regime + Squeeze + Runner)
# =====================================================================
def evaluate_apex_regime_rider(
    symbol: str,
    candles_15m: List[Any],
    htf_1h_candles: Optional[List[Any]],
    live_price: float,
    min_rr: float = 2.5,
    rt_fee_rate: float = 0.0010,
) -> Optional[Dict[str, Any]]:
    """
    Empirical evolution of the Arena's #1 (rsi_master) & #2 (rsi_range_shift) champions:
      - Layer 1: 1h HTF Trend Alignment (EMA20/50 + RSI 1h)
      - Layer 2: 15m Cardwell RSI Regime Persistence (24-bar range shift proof)
      - Layer 3: Two Precision Triggers:
          A. Volatility Compression-to-Expansion Breakout (BB/KC Squeeze release)
          B. Cardwell Pullback Spring (RSI 40-50 support bounce in bull / 50-60 reject in bear)
      - Exit: Wide 4.2R Asymmetric Target + 3-Stage Partial + Chandelier Trailing Runner
    """
    c15 = _closed_candles(candles_15m)
    if len(c15) < 65 or live_price <= 0:
        return None

    htf_dir, htf_rsi, htf_spread = _htf_bias(htf_1h_candles)
    if htf_dir == "NEUTRAL":
        return None

    closes = [float(c.close) for c in c15]
    highs = [float(c.high) for c in c15]
    lows = [float(c.low) for c in c15]
    opens = [float(c.open) for c in c15]
    vols = [float(getattr(c, "volume", 0.0) or 0.0) for c in c15]

    atr = _atr(highs, lows, closes, 14)
    if atr <= 0 or (atr / live_price) < 0.0020:
        return None

    e20 = _ema(closes, 20)
    e50 = _ema(closes, 50)
    rsi_s = _rsi_series(closes, 14)
    rsi_now = rsi_s[-1]
    rsi_prev = rsi_s[-2]
    rsi_win24 = rsi_s[-24:]
    min_rsi_24 = min(rsi_win24)
    max_rsi_24 = max(rsi_win24)

    vol_sma = sum(vols[-21:-1]) / 20.0 if len(vols) >= 21 else (sum(vols) / max(1, len(vols)))
    vol_ratio = (vols[-1] / vol_sma) if vol_sma > 0 else 1.0
    bdom = _buy_dom(c15[-1])

    # Compute Bollinger Band width over last 36 bars to detect true volatility compression
    bb_widths: List[float] = []
    for idx in range(len(closes) - 36, len(closes)):
        w = closes[idx - 19 : idx + 1]
        m = sum(w) / 20.0
        sd = math.sqrt(sum((x - m) ** 2 for x in w) / 20.0)
        bb_widths.append((4.0 * sd) / max(1e-9, m))

    prev_bbw = min(bb_widths[-5:-1]) if len(bb_widths) >= 5 else bb_widths[-1]
    sorted_bbw = sorted(bb_widths[:-1])
    p35_bbw = sorted_bbw[int(len(sorted_bbw) * 0.35)] if sorted_bbw else prev_bbw
    was_compressed = prev_bbw <= p35_bbw

    kc_upper = e20[-1] + 1.45 * atr
    kc_lower = e20[-1] - 1.45 * atr
    prev_high_8 = max(highs[-9:-1])
    prev_low_8 = min(lows[-9:-1])
    c_time = int(getattr(c15[-1], "time", 0))

    # -------------------------------------------------------------
    # BULLISH REGIME (1h BULL + 15m Cardwell Bullish Range Shift)
    # -------------------------------------------------------------
    if htf_dir == "BULL" and e20[-1] > e50[-1] and min_rsi_24 >= 36.0 and max_rsi_24 >= 57.0:
        # Trigger A: Volatility Squeeze Expansion Breakout
        if (
            was_compressed
            and closes[-1] > opens[-1]
            and (closes[-1] > prev_high_8 or closes[-1] > kc_upper)
            and 54.0 <= rsi_now <= 74.0
            and vol_ratio >= 1.25
            and bdom >= 0.56
        ):
            swing_low = min(lows[-7:])
            raw_sl = min(swing_low - 0.35 * atr, live_price - 1.60 * atr)
            score = int(80 + min(10, (vol_ratio - 1.25) * 8) + (5 if htf_rsi >= 55 else 0))
            reason = (
                f"Regime Squeeze LONG | 1h BULL (RSI {htf_rsi:.0f}) + Cardwell 15m [{min_rsi_24:.0f}-{max_rsi_24:.0f}] "
                f"| BB Squeeze Release | Vol {vol_ratio:.1f}x | Runner 4.2R"
            )
            return _build_signal(
                direction="LONG",
                live_price=live_price,
                raw_sl=raw_sl,
                target_rr=max(min_rr, 4.2),
                min_rr=min_rr,
                rt_fee_rate=rt_fee_rate,
                candle_time=c_time,
                reason=reason,
                confidence_score=score,
                custom_step_label="Squeeze Runner",
                trailing_enabled=True,
                three_stage_exit=True,
                time_stop_seconds=28800,
            )

        # Trigger B: Cardwell RSI 40-52 Pullback Spring (exact DNA of #1 & #2 Arena Champions)
        recent_rsi_dip = min(rsi_s[-4:-1])
        touched_ema20 = min(lows[-3:]) <= e20[-1] * 1.003 and min(lows[-3:]) >= e50[-1] * 0.992
        if (
            39.0 <= recent_rsi_dip <= 52.0
            and touched_ema20
            and closes[-1] > opens[-1]
            and closes[-1] > e20[-1]
            and (rsi_now - rsi_prev) >= 2.2
            and 48.0 <= rsi_now <= 66.0
            and bdom >= 0.54
            and vol_ratio >= 0.95
        ):
            swing_low = min(lows[-5:])
            raw_sl = min(swing_low - 0.35 * atr, live_price - 1.55 * atr)
            score = int(78 + min(8, (rsi_now - rsi_prev) * 1.5) + (6 if htf_spread >= 0.35 else 0))
            reason = (
                f"Cardwell Spring LONG | 1h BULL (RSI {htf_rsi:.0f}) + 15m Dip RSI {recent_rsi_dip:.1f}->{rsi_now:.1f} "
                f"| EMA20 Hold | Vol {vol_ratio:.1f}x | Runner 4.0R"
            )
            return _build_signal(
                direction="LONG",
                live_price=live_price,
                raw_sl=raw_sl,
                target_rr=max(min_rr, 4.0),
                min_rr=min_rr,
                rt_fee_rate=rt_fee_rate,
                candle_time=c_time,
                reason=reason,
                confidence_score=score,
                custom_step_label="Cardwell Runner",
                trailing_enabled=True,
                three_stage_exit=True,
                time_stop_seconds=28800,
            )

    # -------------------------------------------------------------
    # BEARISH REGIME (1h BEAR + 15m Cardwell Bearish Range Shift)
    # -------------------------------------------------------------
    if htf_dir == "BEAR" and e20[-1] < e50[-1] and max_rsi_24 <= 64.0 and min_rsi_24 <= 43.0:
        # Trigger A: Volatility Squeeze Expansion Breakdown
        if (
            was_compressed
            and closes[-1] < opens[-1]
            and (closes[-1] < prev_low_8 or closes[-1] < kc_lower)
            and 26.0 <= rsi_now <= 46.0
            and vol_ratio >= 1.25
            and bdom <= 0.44
        ):
            swing_high = max(highs[-7:])
            raw_sl = max(swing_high + 0.35 * atr, live_price + 1.60 * atr)
            score = int(80 + min(10, (vol_ratio - 1.25) * 8) + (5 if htf_rsi <= 45 else 0))
            reason = (
                f"Regime Squeeze SHORT | 1h BEAR (RSI {htf_rsi:.0f}) + Cardwell 15m [{min_rsi_24:.0f}-{max_rsi_24:.0f}] "
                f"| BB Squeeze Release | Vol {vol_ratio:.1f}x | Runner 4.2R"
            )
            return _build_signal(
                direction="SHORT",
                live_price=live_price,
                raw_sl=raw_sl,
                target_rr=max(min_rr, 4.2),
                min_rr=min_rr,
                rt_fee_rate=rt_fee_rate,
                candle_time=c_time,
                reason=reason,
                confidence_score=score,
                custom_step_label="Squeeze Runner",
                trailing_enabled=True,
                three_stage_exit=True,
                time_stop_seconds=28800,
            )

        # Trigger B: Cardwell RSI 48-61 Pullback Rejection
        recent_rsi_pop = max(rsi_s[-4:-1])
        touched_ema20 = max(highs[-3:]) >= e20[-1] * 0.997 and max(highs[-3:]) <= e50[-1] * 1.008
        if (
            48.0 <= recent_rsi_pop <= 61.0
            and touched_ema20
            and closes[-1] < opens[-1]
            and closes[-1] < e20[-1]
            and (rsi_prev - rsi_now) >= 2.2
            and 34.0 <= rsi_now <= 52.0
            and bdom <= 0.46
            and vol_ratio >= 0.95
        ):
            swing_high = max(highs[-5:])
            raw_sl = max(swing_high + 0.35 * atr, live_price + 1.55 * atr)
            score = int(78 + min(8, (rsi_prev - rsi_now) * 1.5) + (6 if htf_spread <= -0.35 else 0))
            reason = (
                f"Cardwell Reject SHORT | 1h BEAR (RSI {htf_rsi:.0f}) + 15m Pop RSI {recent_rsi_pop:.1f}->{rsi_now:.1f} "
                f"| EMA20 Reject | Vol {vol_ratio:.1f}x | Runner 4.0R"
            )
            return _build_signal(
                direction="SHORT",
                live_price=live_price,
                raw_sl=raw_sl,
                target_rr=max(min_rr, 4.0),
                min_rr=min_rr,
                rt_fee_rate=rt_fee_rate,
                candle_time=c_time,
                reason=reason,
                confidence_score=score,
                custom_step_label="Cardwell Runner",
                trailing_enabled=True,
                three_stage_exit=True,
                time_stop_seconds=28800,
            )

    return None
