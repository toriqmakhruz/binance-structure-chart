"""
Institutional Multi-Model RSI Quant Engine:
Supports 4 modes:
  1. "divergence"    -> Regular & Hidden RSI(14) Divergence (price swings vs RSI swings)
  2. "range_shift"   -> Cardwell / Constance Brown 40-50 Bull / 50-60 Bear Range-Shift aligned with 1h trend
  3. "failure_swing" -> Extreme RSI (<27.5 / >72.5) + BB touch + Anti-Falling-Knife Hook Reversal (ADX < 28.5)
  4. "master"        -> Combined RSI Quant Master (priority: Divergence -> Range-Shift -> Failure-Swing)
"""

import math
from typing import Any, Dict, List, Optional, Tuple


def _ema(values: List[float], period: int) -> List[float]:
    if not values:
        return []
    k = 2.0 / (period + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1.0 - k))
    return out


def _rsi_series(closes: List[float], period: int = 14) -> List[float]:
    """Compute Wilder's smoothed RSI series aligned 1:1 with closes."""
    n = len(closes)
    if n < period + 2:
        return [50.0] * n
    rsi_vals = [50.0] * n
    gains = [0.0] * n
    losses = [0.0] * n
    for i in range(1, n):
        diff = closes[i] - closes[i - 1]
        gains[i] = max(diff, 0.0)
        losses[i] = max(-diff, 0.0)

    avg_g = sum(gains[1 : period + 1]) / period
    avg_l = sum(losses[1 : period + 1]) / period
    rsi_vals[period] = 100.0 if avg_l <= 1e-12 else 100.0 - (100.0 / (1.0 + avg_g / avg_l))

    for i in range(period + 1, n):
        avg_g = (avg_g * (period - 1) + gains[i]) / period
        avg_l = (avg_l * (period - 1) + losses[i]) / period
        rsi_vals[i] = 100.0 if avg_l <= 1e-12 else 100.0 - (100.0 / (1.0 + avg_g / avg_l))
    return rsi_vals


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


def _bollinger(closes: List[float], period: int = 20, mult: float = 2.0) -> Tuple[float, float, float]:
    if len(closes) < period:
        p = closes[-1] if closes else 0.0
        return p, p, p
    win = closes[-period:]
    mean = sum(win) / period
    var = sum((x - mean) ** 2 for x in win) / period
    std = math.sqrt(max(0.0, var))
    return mean + mult * std, mean, mean - mult * std


def _adx(highs: List[float], lows: List[float], closes: List[float], period: int = 14) -> float:
    if len(closes) < period * 2 + 2:
        return 25.0
    trs, plus_dms, minus_dms = [], [], []
    for i in range(1, len(closes)):
        up_m = highs[i] - highs[i - 1]
        dn_m = lows[i - 1] - lows[i]
        plus_dms.append(up_m if (up_m > dn_m and up_m > 0) else 0.0)
        minus_dms.append(dn_m if (dn_m > up_m and dn_m > 0) else 0.0)
        trs.append(max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1])))
    if len(trs) < period * 2:
        return 25.0
    sm_tr = sum(trs[:period])
    sm_p = sum(plus_dms[:period])
    sm_m = sum(minus_dms[:period])
    dxs = []
    for i in range(period, len(trs)):
        sm_tr = sm_tr - (sm_tr / period) + trs[i]
        sm_p = sm_p - (sm_p / period) + plus_dms[i]
        sm_m = sm_m - (sm_m / period) + minus_dms[i]
        if sm_tr <= 1e-12:
            continue
        pdi = 100.0 * (sm_p / sm_tr)
        mdi = 100.0 * (sm_m / sm_tr)
        denom = pdi + mdi
        dxs.append(100.0 * abs(pdi - mdi) / denom if denom > 1e-12 else 0.0)
    return sum(dxs[-period:]) / min(period, len(dxs)) if dxs else 25.0


def _round_price(price: float) -> float:
    if price >= 1000:
        return round(price, 2)
    if price >= 10:
        return round(price, 3)
    if price >= 1:
        return round(price, 4)
    return round(price, 5)


def _find_swing_points(highs: List[float], lows: List[float], left: int = 2, right: int = 2) -> Tuple[List[int], List[int]]:
    n = len(highs)
    sh_idx, sl_idx = [], []
    for i in range(left, n - right):
        if all(highs[i] >= highs[j] for j in range(i - left, i + right + 1) if j != i):
            sh_idx.append(i)
        if all(lows[i] <= lows[j] for j in range(i - left, i + right + 1) if j != i):
            sl_idx.append(i)
    return sh_idx, sl_idx


def _make_signal(
    symbol: str,
    direction: str,
    live_price: float,
    sl_dist: float,
    min_rr: float,
    rt_fee_rate: float,
    c_time: int,
    step_label: str,
    reason: str,
) -> Dict[str, Any]:
    fee_unit = live_price * rt_fee_rate
    net_sl_dist = sl_dist + fee_unit
    tp_dist = (net_sl_dist * min_rr) + fee_unit
    if direction == "LONG":
        sl_p = _round_price(live_price - sl_dist)
        tp_p = _round_price(live_price + tp_dist)
    else:
        sl_p = _round_price(live_price + sl_dist)
        tp_p = _round_price(live_price - tp_dist)
    return {
        "symbol": symbol,
        "direction": direction,
        "entry_price": live_price,
        "stop_loss": sl_p,
        "take_profit": tp_p,
        "sl_dist": sl_dist,
        "net_sl_dist": net_sl_dist,
        "net_rr": round(min_rr, 2),
        "candle_time": c_time,
        "trailing_enabled": False,
        "custom_step_label": step_label,
        "reason": reason,
    }


def evaluate_rsi_signal(
    mode: str,
    symbol: str,
    htf_candles: List[Any],
    ltf_candles: List[Any],
    live_price: float,
    min_rr: float = 2.0,
    rt_fee_rate: float = 0.0010,
) -> Optional[Dict[str, Any]]:
    """
    Evaluate RSI Quant signals:
      mode == "divergence"    -> Regular & Hidden RSI Divergence
      mode == "range_shift"   -> Cardwell 40-50 Bull / 50-60 Bear Range-Shift (1h trend aligned)
      mode == "failure_swing" -> Extreme RSI Hook Reversal + BB + ADX < 28.5
      mode == "master"        -> Combined (Divergence -> Range-Shift -> Failure-Swing)
    """
    ltf_closed = ltf_candles[:-1] if ltf_candles and not getattr(ltf_candles[-1], "is_closed", False) else list(ltf_candles)
    if len(ltf_closed) < 45 or live_price <= 0:
        return None

    closes = [float(c.close) for c in ltf_closed]
    highs = [float(c.high) for c in ltf_closed]
    lows = [float(c.low) for c in ltf_closed]
    opens = [float(c.open) for c in ltf_closed]
    vols = [float(c.volume) for c in ltf_closed]

    c_last = ltf_closed[-1]
    c_time = int(getattr(c_last, "time", 0))
    rng = max(1e-9, highs[-1] - lows[-1])
    upper_wick = highs[-1] - max(opens[-1], closes[-1])
    lower_wick = min(opens[-1], closes[-1]) - lows[-1]
    is_bull = closes[-1] > opens[-1]
    is_bear = closes[-1] < opens[-1]
    tbv = float(getattr(c_last, "taker_buy_volume", 0.0) or 0.0)
    buy_dom = (tbv / vols[-1]) if (vols[-1] > 0 and tbv > 0) else 0.50

    rsi_arr = _rsi_series(closes, 14)
    rsi_ema9 = _ema(rsi_arr, 9)
    atr14 = _atr(highs, lows, closes, 14) or (live_price * 0.004)
    n = len(closes)

    # Determine HTF 1h bias (used by Hidden Divergence & Range-Shift)
    htf_bull = False
    htf_bear = False
    htf_rsi_val = 50.0
    htf_closed = htf_candles[:-1] if htf_candles and not getattr(htf_candles[-1], "is_closed", False) else list(htf_candles)
    if len(htf_closed) >= 52:
        h_closes = [float(c.close) for c in htf_closed]
        h_e20 = _ema(h_closes, 20)
        h_e50 = _ema(h_closes, 50)
        h_rsi = _rsi_series(h_closes, 14)
        htf_rsi_val = h_rsi[-1]
        htf_bull = h_e20[-1] > h_e50[-1] and h_closes[-1] > h_e50[-1] and htf_rsi_val >= 50.0
        htf_bear = h_e20[-1] < h_e50[-1] and h_closes[-1] < h_e50[-1] and htf_rsi_val <= 50.0

    bull_confirm = (is_bull or (lower_wick / rng) >= 0.35) and buy_dom >= 0.51
    bear_confirm = (is_bear or (upper_wick / rng) >= 0.35) and buy_dom <= 0.49

    # ---------------------------------------------------------
    # 1. RSI DIVERGENCE (REGULAR REVERSAL + HIDDEN CONTINUATION)
    # ---------------------------------------------------------
    if mode in ("divergence", "master"):
        sh_idx, sl_idx = _find_swing_points(highs, lows, left=2, right=2)

        # Bullish Divergences (compare last 2 swing lows)
        if len(sl_idx) >= 2 and bull_confirm:
            i2 = sl_idx[-1]
            i1 = sl_idx[-2]
            if (n - 1 - i2) <= 5 and 4 <= (i2 - i1) <= 32:
                p1, p2 = lows[i1], lows[i2]
                r1, r2 = rsi_arr[i1], rsi_arr[i2]
                sl_dist = max((live_price - min(p2, lows[-1])) + 0.5 * atr14, live_price * 0.0072)

                # Regular Bullish Divergence: Lower Low price + Higher Low RSI
                if p2 < p1 * 0.999 and r2 > r1 + 2.5 and r1 <= 39.0 and rsi_arr[-1] > r2:
                    return _make_signal(
                        symbol, "LONG", live_price, sl_dist, max(min_rr, 2.2), rt_fee_rate, c_time,
                        f"RegDiv Bull",
                        f"Regular Bullish RSI Div (RSI {r1:.0f}->{r2:.0f} naik saat harga LL, BuyDom {buy_dom*100:.0f}%)",
                    )
                # Hidden Bullish Divergence (in 1h Uptrend): Higher Low price + Lower Low RSI
                if htf_bull and p2 > p1 * 1.001 and r2 < r1 - 3.0 and r2 <= 52.0 and rsi_arr[-1] > r2:
                    return _make_signal(
                        symbol, "LONG", live_price, sl_dist, max(min_rr, 2.2), rt_fee_rate, c_time,
                        f"HidDiv Bull",
                        f"Hidden Bullish RSI Div di 1h Uptrend (Harga HL, RSI {r1:.0f}->{r2:.0f} reset)",
                    )

        # Bearish Divergences (compare last 2 swing highs)
        if len(sh_idx) >= 2 and bear_confirm:
            i2 = sh_idx[-1]
            i1 = sh_idx[-2]
            if (n - 1 - i2) <= 5 and 4 <= (i2 - i1) <= 32:
                p1, p2 = highs[i1], highs[i2]
                r1, r2 = rsi_arr[i1], rsi_arr[i2]
                sl_dist = max((max(p2, highs[-1]) - live_price) + 0.5 * atr14, live_price * 0.0072)

                # Regular Bearish Divergence: Higher High price + Lower High RSI
                if p2 > p1 * 1.001 and r2 < r1 - 2.5 and r1 >= 61.0 and rsi_arr[-1] < r2:
                    return _make_signal(
                        symbol, "SHORT", live_price, sl_dist, max(min_rr, 2.2), rt_fee_rate, c_time,
                        f"RegDiv Bear",
                        f"Regular Bearish RSI Div (RSI {r1:.0f}->{r2:.0f} turun saat harga HH, SellDom {(1-buy_dom)*100:.0f}%)",
                    )
                # Hidden Bearish Divergence (in 1h Downtrend): Lower High price + Higher High RSI
                if htf_bear and p2 < p1 * 0.999 and r2 > r1 + 3.0 and r2 >= 48.0 and rsi_arr[-1] < r2:
                    return _make_signal(
                        symbol, "SHORT", live_price, sl_dist, max(min_rr, 2.2), rt_fee_rate, c_time,
                        f"HidDiv Bear",
                        f"Hidden Bearish RSI Div di 1h Downtrend (Harga LH, RSI {r1:.0f}->{r2:.0f} reset)",
                    )

    # ---------------------------------------------------------
    # 2. CARDWELL RSI TREND RANGE-SHIFT (40-48 BULL / 52-60 BEAR)
    # ---------------------------------------------------------
    if mode in ("range_shift", "master"):
        recent_min_rsi = min(rsi_arr[-4:-1])
        recent_max_rsi = max(rsi_arr[-4:-1])
        rsi_now = rsi_arr[-1]
        rsi_prev = rsi_arr[-2]
        sl_dist = max(1.6 * atr14, live_price * 0.0075)

        if (
            htf_bull
            and 38.0 <= recent_min_rsi <= 49.0
            and rsi_now >= 48.0
            and rsi_now > rsi_prev + 1.2
            and rsi_now > rsi_ema9[-1]
            and is_bull
            and buy_dom >= 0.52
        ):
            return _make_signal(
                symbol, "LONG", live_price, sl_dist, max(min_rr, 2.1), rt_fee_rate, c_time,
                f"BullShift {rsi_now:.0f}",
                f"Cardwell Bull Support Bounce (1h RSI {htf_rsi_val:.0f} | 15m RSI {recent_min_rsi:.0f}->{rsi_now:.0f})",
            )

        if (
            htf_bear
            and 51.0 <= recent_max_rsi <= 62.0
            and rsi_now <= 52.0
            and rsi_now < rsi_prev - 1.2
            and rsi_now < rsi_ema9[-1]
            and is_bear
            and buy_dom <= 0.48
        ):
            return _make_signal(
                symbol, "SHORT", live_price, sl_dist, max(min_rr, 2.1), rt_fee_rate, c_time,
                f"BearShift {rsi_now:.0f}",
                f"Cardwell Bear Resist Reject (1h RSI {htf_rsi_val:.0f} | 15m RSI {recent_max_rsi:.0f}->{rsi_now:.0f})",
            )

    # ---------------------------------------------------------
    # 3. RSI EXTREME FAILURE-SWING HOOK (ANTI-FALLING-KNIFE)
    # ---------------------------------------------------------
    if mode in ("failure_swing", "master"):
        adx14 = _adx(highs, lows, closes, 14)
        if adx14 < 28.5:
            bb_up, _, bb_lo = _bollinger(closes, 20, 2.0)
            recent_min_rsi = min(rsi_arr[-4:-1])
            recent_max_rsi = max(rsi_arr[-4:-1])
            recent_low = min(lows[-4:])
            recent_high = max(highs[-4:])
            rsi_now = rsi_arr[-1]
            rsi_prev = rsi_arr[-2]
            sl_dist = max(1.5 * atr14, live_price * 0.0070)
            target_rr = min_rr if mode == "failure_swing" else max(1.8, min_rr * 0.9)

            # Bullish Hook exiting extreme oversold (<27.5 -> >=30.0)
            if (
                recent_min_rsi <= 27.5
                and recent_low <= bb_lo * 1.002
                and rsi_now >= 30.0
                and rsi_now > rsi_prev + 1.5
                and bull_confirm
            ):
                return _make_signal(
                    symbol, "LONG", live_price, sl_dist, target_rr, rt_fee_rate, c_time,
                    f"Hook {recent_min_rsi:.0f}->{rsi_now:.0f}",
                    f"RSI Extreme Hook LONG ({recent_min_rsi:.0f}->{rsi_now:.0f} + BB Lower, ADX {adx14:.0f})",
                )

            # Bearish Hook exiting extreme overbought (>72.5 -> <=70.0)
            if (
                recent_max_rsi >= 72.5
                and recent_high >= bb_up * 0.998
                and rsi_now <= 70.0
                and rsi_now < rsi_prev - 1.5
                and bear_confirm
            ):
                return _make_signal(
                    symbol, "SHORT", live_price, sl_dist, target_rr, rt_fee_rate, c_time,
                    f"Hook {recent_max_rsi:.0f}->{rsi_now:.0f}",
                    f"RSI Extreme Hook SHORT ({recent_max_rsi:.0f}->{rsi_now:.0f} + BB Upper, ADX {adx14:.0f})",
                )

    return None
