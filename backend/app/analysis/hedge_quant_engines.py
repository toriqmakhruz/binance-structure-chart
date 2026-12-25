"""
4 Institutional Hedge-Fund Quant Engines for Multi-Bot Arena:
  1. evaluate_macro_turtle          -> 1h Donchian(20) Breakout + 4h Trend Filter + 3-Stage Chandelier Trailing Runner
  2. evaluate_vpvr_auction          -> 36-Bin Volume Profile (POC/VAH/VAL/LVN): 80% Value Area Rotation & LVN Vacuum Breakout
  3. evaluate_market_neutral_basket -> Cross-Sectional Momentum Ranking -> Simultaneous Dollar-Neutral LONG Strongest + SHORT Weakest
  4. evaluate_darwin_meta           -> Live Darwinian Multi-Manager Allocator copying consensus/leaders from top-performing Arena bots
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
    return round(price, 5)


def _ema(values: List[float], period: int) -> List[float]:
    if not values:
        return []
    k = 2.0 / (period + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1.0 - k))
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


# =====================================================================
# 1. MACRO SWING TURTLE (1h Donchian 20 Breakout + 4h Trend + Trailing)
# =====================================================================
def evaluate_macro_turtle(
    symbol: str,
    candles_1h: List[Any],
    candles_4h: Optional[List[Any]],
    live_price: float,
    min_rr: float = 5.0,
    rt_fee_rate: float = 0.0010,
) -> Optional[Dict[str, Any]]:
    """CTA Macro Swing Trend Follower: 4h EMA20/50 trend + 1h 20-bar Donchian breakout + wide 2*ATR SL + 3-stage trailing runner."""
    c1h = candles_1h[:-1] if candles_1h and not getattr(candles_1h[-1], "is_closed", False) else list(candles_1h or [])
    if len(c1h) < 35 or live_price <= 0:
        return None

    # 4h Macro Trend Filter (optional graceful fallback to 1h EMA50/100 if 4h short)
    htf_bull = False
    htf_bear = False
    c4h = candles_4h[:-1] if candles_4h and not getattr(candles_4h[-1], "is_closed", False) else list(candles_4h or [])
    if len(c4h) >= 52:
        h4_closes = [float(c.close) for c in c4h]
        h4_e20 = _ema(h4_closes, 20)
        h4_e50 = _ema(h4_closes, 50)
        htf_bull = h4_e20[-1] > h4_e50[-1] and h4_closes[-1] > h4_e50[-1]
        htf_bear = h4_e20[-1] < h4_e50[-1] and h4_closes[-1] < h4_e50[-1]
    else:
        c1_closes = [float(c.close) for c in c1h]
        e20, e50 = _ema(c1_closes, 20), _ema(c1_closes, 50)
        htf_bull = e20[-1] > e50[-1]
        htf_bear = e20[-1] < e50[-1]

    closes = [float(c.close) for c in c1h]
    highs = [float(c.high) for c in c1h]
    lows = [float(c.low) for c in c1h]
    opens = [float(c.open) for c in c1h]
    vols = [float(c.volume) for c in c1h]

    c_last = c1h[-1]
    c_time = int(getattr(c_last, "time", 0))
    atr_1h = _atr(highs, lows, closes, 14) or (live_price * 0.008)
    vol_sma = sum(vols[-21:-1]) / 20.0 if len(vols) >= 21 else (sum(vols) / max(1, len(vols)))
    vol_ratio = (vols[-1] / vol_sma) if vol_sma > 0 else 1.0
    bdom = _buy_dom(c_last)

    don20_high = max(highs[-21:-1])
    don20_low = min(lows[-21:-1])
    don10_low = min(lows[-11:-1])
    don10_high = max(highs[-11:-1])

    direction: Optional[str] = None
    reason = ""
    sl_dist = max(2.0 * atr_1h, live_price * 0.015)

    if (
        htf_bull
        and closes[-1] > don20_high
        and closes[-2] <= don20_high * 1.002
        and closes[-1] > opens[-1]
        and vol_ratio >= 1.15
        and bdom >= 0.52
        and (live_price - don20_high) <= 2.2 * atr_1h
    ):
        direction = "LONG"
        sl_dist = max(live_price - don10_low, 1.8 * atr_1h, live_price * 0.015)
        sl_dist = min(sl_dist, live_price * 0.045)
        reason = f"4h Uptrend + 1h Donchian20 Breakout > ${don20_high:.4g} (Vol {vol_ratio:.1f}x, BuyDom {bdom*100:.0f}%)"
    elif (
        htf_bear
        and closes[-1] < don20_low
        and closes[-2] >= don20_low * 0.998
        and closes[-1] < opens[-1]
        and vol_ratio >= 1.15
        and bdom <= 0.48
        and (don20_low - live_price) <= 2.2 * atr_1h
    ):
        direction = "SHORT"
        sl_dist = max(don10_high - live_price, 1.8 * atr_1h, live_price * 0.015)
        sl_dist = min(sl_dist, live_price * 0.045)
        reason = f"4h Downtrend + 1h Donchian20 Breakdown < ${don20_low:.4g} (Vol {vol_ratio:.1f}x, SellDom {(1-bdom)*100:.0f}%)"

    if not direction:
        return None

    fee_unit = live_price * rt_fee_rate
    net_sl_dist = sl_dist + fee_unit
    target_rr = max(min_rr, 4.5)
    tp_dist = (net_sl_dist * target_rr) + fee_unit
    sl_p = _round_price(live_price - sl_dist) if direction == "LONG" else _round_price(live_price + sl_dist)
    tp_p = _round_price(live_price + tp_dist) if direction == "LONG" else _round_price(live_price - tp_dist)

    return {
        "symbol": symbol,
        "direction": direction,
        "entry_price": live_price,
        "stop_loss": sl_p,
        "take_profit": tp_p,
        "sl_dist": sl_dist,
        "net_sl_dist": net_sl_dist,
        "net_rr": round(target_rr, 2),
        "candle_time": c_time,
        "trailing_enabled": True,
        "three_stage_exit": True,
        "custom_step_label": "Turtle 1h+4h",
        "reason": reason,
    }


# =====================================================================
# 2. VPVR AUCTION MARKET THEORY BOT (POC / VAH / VAL / LVN)
# =====================================================================
def _compute_volume_profile(candles: List[Any], num_bins: int = 36) -> Optional[Dict[str, Any]]:
    if len(candles) < 30:
        return None
    lows = [float(c.low) for c in candles]
    highs = [float(c.high) for c in candles]
    min_p = min(lows)
    max_p = max(highs)
    span = max_p - min_p
    if min_p <= 0 or span <= 1e-9 or (span / min_p) < 0.008:
        return None

    step = span / num_bins
    bins = [0.0] * num_bins
    for c in candles:
        lo = float(c.low)
        hi = float(c.high)
        vol = max(0.0, float(c.volume))
        if vol <= 0:
            continue
        i0 = max(0, min(num_bins - 1, int((lo - min_p) / step)))
        i1 = max(0, min(num_bins - 1, int((hi - min_p) / step)))
        count = (i1 - i0) + 1
        per_bin = vol / count
        for idx in range(i0, i1 + 1):
            bins[idx] += per_bin

    total_vol = sum(bins)
    if total_vol <= 0:
        return None

    poc_idx = max(range(num_bins), key=lambda i: bins[i])
    poc_price = min_p + (poc_idx + 0.5) * step

    # Expand Value Area outward from POC until >= 70% of total volume
    va_vol = bins[poc_idx]
    lo_idx = poc_idx
    hi_idx = poc_idx
    target_vol = total_vol * 0.70
    while va_vol < target_vol and (lo_idx > 0 or hi_idx < num_bins - 1):
        left_v = bins[lo_idx - 1] if lo_idx > 0 else -1.0
        right_v = bins[hi_idx + 1] if hi_idx < num_bins - 1 else -1.0
        if right_v >= left_v and hi_idx < num_bins - 1:
            hi_idx += 1
            va_vol += bins[hi_idx]
        elif lo_idx > 0:
            lo_idx -= 1
            va_vol += bins[lo_idx]
        else:
            break

    val_price = min_p + lo_idx * step
    vah_price = min_p + (hi_idx + 1) * step
    avg_bin_vol = total_vol / num_bins
    return {
        "poc": _round_price(poc_price),
        "val": _round_price(val_price),
        "vah": _round_price(vah_price),
        "bins": bins,
        "min_p": min_p,
        "step": step,
        "avg_bin_vol": avg_bin_vol,
        "lo_idx": lo_idx,
        "hi_idx": hi_idx,
    }


def evaluate_vpvr_auction(
    symbol: str,
    candles: List[Any],
    live_price: float,
    min_rr: float = 1.8,
    rt_fee_rate: float = 0.0010,
) -> Optional[Dict[str, Any]]:
    """
    Auction Market Theory (VPVR):
      - Setup A (80% Value Area Rule): Failed breakout above VAH / below VAL returning inside Value Area -> sweep to opposite VA edge.
      - Setup B (LVN Vacuum Breakout): Initiative volume breakout outside VAH/VAL into a Low Volume Node vacuum.
    """
    closed = candles[:-1] if candles and not getattr(candles[-1], "is_closed", False) else list(candles or [])
    if len(closed) < 60 or live_price <= 0:
        return None

    # Compute profile on prior 100 bars (excluding the latest 2 reaction bars to avoid look-ahead distortion)
    vp = _compute_volume_profile(closed[-102:-2], num_bins=36)
    if not vp:
        return None

    vah, poc, val = vp["vah"], vp["poc"], vp["val"]
    va_width = vah - val
    if val <= 0 or (va_width / val) < 0.010:
        return None

    closes = [float(c.close) for c in closed]
    highs = [float(c.high) for c in closed]
    lows = [float(c.low) for c in closed]
    opens = [float(c.open) for c in closed]
    vols = [float(c.volume) for c in closed]

    c_last = closed[-1]
    c_time = int(getattr(c_last, "time", 0))
    atr14 = _atr(highs, lows, closes, 14) or (live_price * 0.004)
    vol_sma = sum(vols[-21:-1]) / 20.0 if len(vols) >= 21 else (sum(vols) / max(1, len(vols)))
    vol_ratio = (vols[-1] / vol_sma) if vol_sma > 0 else 1.0
    bdom = _buy_dom(c_last)
    is_bull = closes[-1] > opens[-1]
    is_bear = closes[-1] < opens[-1]
    fee_unit = live_price * rt_fee_rate

    # --- Setup A: 80% Rule (Value Area Rotation) ---
    # Bearish 80% Rule: Bar -3 was above VAH, bars -2 and -1 closed back INSIDE below VAH
    if closes[-3] > vah and closes[-2] < vah and closes[-1] < vah and closes[-1] > poc and is_bear and bdom <= 0.49:
        sl_raw = max(highs[-3], highs[-2], highs[-1]) + 0.45 * atr14
        sl_dist = max(sl_raw - live_price, live_price * 0.0072)
        tp_target = _round_price(val * 1.0015)  # Front-run VAL
        tp_dist = live_price - tp_target
        net_sl = sl_dist + fee_unit
        net_rr = (tp_dist - fee_unit) / max(1e-9, net_sl)
        if net_rr >= min_rr:
            return {
                "symbol": symbol,
                "direction": "SHORT",
                "entry_price": live_price,
                "stop_loss": _round_price(live_price + sl_dist),
                "take_profit": tp_target,
                "sl_dist": sl_dist,
                "net_sl_dist": net_sl,
                "net_rr": round(net_rr, 2),
                "candle_time": c_time,
                "trailing_enabled": False,
                "custom_step_label": "VPVR 80% Rule",
                "reason": f"80% Rule SHORT: Gagal di atas VAH ${vah} -> Rotasi ke VAL ${val} (POC ${poc}, Net 1:{net_rr:.2f})",
            }

    # Bullish 80% Rule: Bar -3 was below VAL, bars -2 and -1 closed back INSIDE above VAL
    if closes[-3] < val and closes[-2] > val and closes[-1] > val and closes[-1] < poc and is_bull and bdom >= 0.51:
        sl_raw = min(lows[-3], lows[-2], lows[-1]) - 0.45 * atr14
        sl_dist = max(live_price - sl_raw, live_price * 0.0072)
        tp_target = _round_price(vah * 0.9985)  # Front-run VAH
        tp_dist = tp_target - live_price
        net_sl = sl_dist + fee_unit
        net_rr = (tp_dist - fee_unit) / max(1e-9, net_sl)
        if net_rr >= min_rr:
            return {
                "symbol": symbol,
                "direction": "LONG",
                "entry_price": live_price,
                "stop_loss": _round_price(live_price - sl_dist),
                "take_profit": tp_target,
                "sl_dist": sl_dist,
                "net_sl_dist": net_sl,
                "net_rr": round(net_rr, 2),
                "candle_time": c_time,
                "trailing_enabled": False,
                "custom_step_label": "VPVR 80% Rule",
                "reason": f"80% Rule LONG: Reclaim VAL ${val} -> Rotasi ke VAH ${vah} (POC ${poc}, Net 1:{net_rr:.2f})",
            }

    # --- Setup B: LVN Vacuum Breakout ---
    bins = vp["bins"]
    avg_bv = vp["avg_bin_vol"]
    hi_i = vp["hi_idx"]
    lo_i = vp["lo_idx"]
    above_is_lvn = (hi_i + 1 < len(bins)) and (bins[hi_i + 1] <= avg_bv * 0.55)
    below_is_lvn = (lo_i - 1 >= 0) and (bins[lo_i - 1] <= avg_bv * 0.55)

    if closes[-2] <= vah and closes[-1] > vah and above_is_lvn and is_bull and vol_ratio >= 1.35 and bdom >= 0.55:
        sl_dist = max((live_price - vah) + 0.8 * atr14, live_price * 0.0075)
        net_sl = sl_dist + fee_unit
        target_rr = max(min_rr, 2.3)
        tp_p = _round_price(live_price + (net_sl * target_rr) + fee_unit)
        return {
            "symbol": symbol,
            "direction": "LONG",
            "entry_price": live_price,
            "stop_loss": _round_price(live_price - sl_dist),
            "take_profit": tp_p,
            "sl_dist": sl_dist,
            "net_sl_dist": net_sl,
            "net_rr": round(target_rr, 2),
            "candle_time": c_time,
            "trailing_enabled": True,
            "custom_step_label": "VPVR Vacuum",
            "reason": f"LVN Vacuum Breakout UP > VAH ${vah} (Vol {vol_ratio:.1f}x, BuyDom {bdom*100:.0f}%)",
        }

    if closes[-2] >= val and closes[-1] < val and below_is_lvn and is_bear and vol_ratio >= 1.35 and bdom <= 0.45:
        sl_dist = max((val - live_price) + 0.8 * atr14, live_price * 0.0075)
        net_sl = sl_dist + fee_unit
        target_rr = max(min_rr, 2.3)
        tp_p = _round_price(live_price - (net_sl * target_rr) - fee_unit)
        return {
            "symbol": symbol,
            "direction": "SHORT",
            "entry_price": live_price,
            "stop_loss": _round_price(live_price + sl_dist),
            "take_profit": tp_p,
            "sl_dist": sl_dist,
            "net_sl_dist": net_sl,
            "net_rr": round(target_rr, 2),
            "candle_time": c_time,
            "trailing_enabled": True,
            "custom_step_label": "VPVR Vacuum",
            "reason": f"LVN Vacuum Breakdown < VAL ${val} (Vol {vol_ratio:.1f}x, SellDom {(1-bdom)*100:.0f}%)",
        }

    return None


# =====================================================================
# 3. MARKET-NEUTRAL LONG/SHORT BASKET (Dollar-Neutral Relative Momentum)
# =====================================================================
def evaluate_market_neutral_basket(
    candles_by_symbol: Dict[str, List[Any]],
    prices: Dict[str, float],
    min_rr: float = 2.0,
    rt_fee_rate: float = 0.0010,
) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """
    Ranks all watchlist coins by Cross-Sectional Momentum (16-bar ROC + 6-bar ROC + Taker Buy Dom).
    Returns a synchronized (LONG_strongest_signal, SHORT_weakest_signal) dollar-neutral pair
    when dispersion spread >= 1.35%.
    """
    scored: List[Dict[str, Any]] = []
    for sym, raw in candles_by_symbol.items():
        closed = raw[:-1] if raw and not getattr(raw[-1], "is_closed", False) else list(raw or [])
        live_p = prices.get(sym, 0.0)
        if len(closed) < 25 or live_p <= 0:
            continue
        closes = [float(c.close) for c in closed]
        highs = [float(c.high) for c in closed]
        lows = [float(c.low) for c in closed]
        ret16 = ((closes[-1] - closes[-17]) / max(1e-9, closes[-17])) * 100.0
        ret6 = ((closes[-1] - closes[-7]) / max(1e-9, closes[-7])) * 100.0
        avg_bdom = sum(_buy_dom(c) for c in closed[-4:]) / 4.0
        mom_score = 0.45 * ret16 + 0.35 * ret6 + 0.20 * ((avg_bdom - 0.5) * 12.0)
        atr14 = _atr(highs, lows, closes, 14) or (live_p * 0.006)
        scored.append(
            {
                "symbol": sym,
                "score": mom_score,
                "ret16": ret16,
                "ret6": ret6,
                "bdom": avg_bdom,
                "live_p": live_p,
                "atr": atr14,
                "c_time": int(getattr(closed[-1], "time", 0)),
            }
        )

    if len(scored) < 4:
        return None

    scored.sort(key=lambda x: x["score"], reverse=True)
    leader = scored[0]
    laggard = scored[-1]
    spread = leader["score"] - laggard["score"]
    if spread < 1.35 or leader["symbol"] == laggard["symbol"]:
        return None

    def _build_leg(item: Dict[str, Any], direction: str, peer: str) -> Dict[str, Any]:
        lp = item["live_p"]
        sl_dist = max(2.2 * item["atr"], lp * 0.014)
        fee_unit = lp * rt_fee_rate
        net_sl = sl_dist + fee_unit
        tp_dist = (net_sl * min_rr) + fee_unit
        sl_p = _round_price(lp - sl_dist) if direction == "LONG" else _round_price(lp + sl_dist)
        tp_p = _round_price(lp + tp_dist) if direction == "LONG" else _round_price(lp - tp_dist)
        return {
            "symbol": item["symbol"],
            "direction": direction,
            "entry_price": lp,
            "stop_loss": sl_p,
            "take_profit": tp_p,
            "sl_dist": sl_dist,
            "net_sl_dist": net_sl,
            "net_rr": round(min_rr, 2),
            "candle_time": item["c_time"],
            "trailing_enabled": False,
            "time_stop_seconds": 21600,  # 6h rebalance rotation
            "custom_step_label": f"Hedge Δ{spread:.1f}%",
            "reason": f"Market-Neutral {direction} vs {peer} (Score {item['score']:+.2f} | Spread {spread:.2f}% | 16bar {item['ret16']:+.2f}%)",
        }

    return _build_leg(leader, "LONG", laggard["symbol"]), _build_leg(laggard, "SHORT", leader["symbol"])


# =====================================================================
# 4. DARWINIAN META-ALLOCATOR (Copies Top Performing Live Arena Bots)
# =====================================================================
def evaluate_darwin_meta(
    all_bots: Dict[str, Dict[str, Any]],
    prices: Dict[str, float],
    open_syms: set,
    min_rr: float = 1.6,
    rt_fee_rate: float = 0.0010,
) -> List[Dict[str, Any]]:
    """
    Inspects live performance across all other Arena bots, selects the Top 5 Hot Elite Bots
    (in-regime winners), and generates copy-signals whenever:
      - >= 2 Elite Bots agree on the same (symbol, direction), OR
      - The #1 Top Elite Bot (PF >= 1.40, ROI >= +3.5%) holds a fresh active position near entry.
    """
    ranked: List[Tuple[float, str, Dict[str, Any], float, float]] = []
    for bid, b in all_bots.items():
        if bid in ("darwin_meta", "market_neutral"):
            continue
        if not b.get("config", {}).get("enabled"):
            continue
        journal = b.get("journal", [])
        init_bal = float(b.get("initial_balance", 500.0) or 500.0)
        free = float(b.get("wallet_usdt", 0.0))
        locked = sum(float(p.get("margin", 0.0)) for p in b.get("positions", []) if p.get("status") in ("FILLED", "NEW"))
        unpnl = 0.0
        for p in b.get("positions", []):
            if p.get("status") == "FILLED":
                mp = prices.get(p["symbol"], float(p["entry_price"]))
                diff = (mp - float(p["entry_price"])) if p["side"] == "LONG" else (float(p["entry_price"]) - mp)
                unpnl += diff * float(p["qty"])
        eq = free + locked + unpnl
        roi = ((eq - init_bal) / init_bal) * 100.0

        wins = [j for j in journal if float(j.get("realized_pnl", 0)) > 0]
        losses = [j for j in journal if float(j.get("realized_pnl", 0)) < 0]
        sum_w = sum(float(j.get("realized_pnl", 0)) for j in wins)
        sum_l = abs(sum(float(j.get("realized_pnl", 0)) for j in losses))
        pf = (sum_w / sum_l) if sum_l > 0 else (3.0 if sum_w > 0 else 0.0)

        # Require positive ROI and at least 3 closed trades with healthy PF >= 1.15
        if len(journal) >= 3 and roi > 0.5 and pf >= 1.15:
            # Penalize high drawdown so Darwin prefers smooth institutional equity curves
            dd = float(b.get("max_drawdown_pct", 0.0) or 0.0)
            fitness = roi * min(2.5, pf) - (dd * 0.35)
            ranked.append((fitness, bid, b, roi, pf))

    if not ranked:
        return []

    ranked.sort(key=lambda x: x[0], reverse=True)
    elites = ranked[:5]
    now = time.time()

    # Aggregate active FILLED positions by (symbol, side) across Top 5 Elite Bots
    votes: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for rank_idx, (_, bid, b, roi, pf) in enumerate(elites):
        weight = [2.2, 1.7, 1.4, 1.15, 1.0][rank_idx]
        for p in b.get("positions", []):
            if p.get("status") != "FILLED":
                continue
            sym = str(p["symbol"]).upper()
            side = str(p["side"]).upper()
            if sym in open_syms:
                continue
            live_p = prices.get(sym, 0.0)
            ep = float(p.get("entry_price", 0.0))
            sl = float(p.get("stop_loss", 0.0))
            tp = float(p.get("take_profit", 0.0))
            if live_p <= 0 or ep <= 0 or sl <= 0 or tp <= 0:
                continue
            # Ensure live price hasn't chased too far (> 0.65% away from elite's entry)
            chase_pct = ((live_p - ep) / ep) if side == "LONG" else ((ep - live_p) / ep)
            if chase_pct > 0.0065:
                continue
            key = (sym, side)
            bucket = votes.setdefault(
                key,
                {
                    "symbol": sym,
                    "direction": side,
                    "weight": 0.0,
                    "count": 0,
                    "has_rank1_fresh": False,
                    "sources": [],
                    "sls": [],
                    "tps": [],
                },
            )
            bucket["weight"] += weight
            bucket["count"] += 1
            bucket["sources"].append(f"{b['badge']}(#{rank_idx+1})")
            bucket["sls"].append(sl)
            bucket["tps"].append(tp)
            age_s = now - float(p.get("opened_at", 0) or 0)
            if rank_idx == 0 and roi >= 3.5 and pf >= 1.35 and age_s <= 2400:
                bucket["has_rank1_fresh"] = True

    signals: List[Dict[str, Any]] = []
    # Sort buckets by highest elite consensus weight
    for bucket in sorted(votes.values(), key=lambda x: (x["count"], x["weight"]), reverse=True):
        if bucket["count"] < 2 and not bucket["has_rank1_fresh"]:
            continue
        sym = bucket["symbol"]
        side = bucket["direction"]
        live_p = prices.get(sym, 0.0)
        if live_p <= 0:
            continue

        avg_sl = sum(bucket["sls"]) / len(bucket["sls"])
        avg_tp = sum(bucket["tps"]) / len(bucket["tps"])
        sl_dist = (live_p - avg_sl) if side == "LONG" else (avg_sl - live_p)
        tp_dist = (avg_tp - live_p) if side == "LONG" else (live_p - avg_tp)

        # Ensure safe minimum SL distance (>= 0.72%) & Net R:R >= min_rr
        if sl_dist < live_p * 0.0072:
            sl_dist = live_p * 0.0080
        fee_unit = live_p * rt_fee_rate
        net_sl = sl_dist + fee_unit
        if tp_dist <= fee_unit:
            continue
        net_rr = (tp_dist - fee_unit) / net_sl
        if net_rr < min_rr:
            # Adjust TP to min_rr if consensus is >= 2 elites
            if bucket["count"] >= 2:
                tp_dist = (net_sl * max(min_rr, 1.85)) + fee_unit
                net_rr = max(min_rr, 1.85)
            else:
                continue

        sl_p = _round_price(live_p - sl_dist) if side == "LONG" else _round_price(live_p + sl_dist)
        tp_p = _round_price(live_p + tp_dist) if side == "LONG" else _round_price(live_p - tp_dist)
        src_txt = " + ".join(bucket["sources"][:3])
        signals.append(
            {
                "symbol": sym,
                "direction": side,
                "entry_price": live_p,
                "stop_loss": sl_p,
                "take_profit": tp_p,
                "sl_dist": sl_dist,
                "net_sl_dist": net_sl,
                "net_rr": round(net_rr, 2),
                "candle_time": int(now // 300),
                "trailing_enabled": True,
                "three_stage_exit": True,
                "custom_step_label": f"Copy {bucket['count']} Elite",
                "reason": f"Darwinian Copy [{src_txt}] (Consensus W:{bucket['weight']:.1f}, Net 1:{net_rr:.2f})",
            }
        )
    return signals
