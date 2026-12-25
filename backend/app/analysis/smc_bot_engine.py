"""
Smart Money Concept (SMC) Institutional 3-Mode Bot Engine.

Powers 3 independent Arena bots built directly on top of SmcEngine:
  1. smc_institutional_master : Top-Down 5-Layer SMC (HTF Bias + Premium/Discount + Sweep + OB/FVG + Orderflow)
  2. smc_sweep_choch          : Liquidity Sweep (EQH/EQL/Swing) -> Micro CHoCH/Displacement Reversal Sniper
  3. smc_bos_ote              : Strong BOS Continuation -> LIMIT Maker Pullback at Fresh OB/FVG + OTE (0.618-0.786)
"""

from typing import Any, Dict, List, Optional, Tuple
from ..models.schemas import Candle, SmcAnalysisResult
from .smc_engine import SmcEngine


def _round_p(price: float) -> float:
    if price >= 1000:
        return round(price, 2)
    if price >= 10:
        return round(price, 3)
    if price >= 1:
        return round(price, 4)
    return round(price, 5)


def _ema_series(values: List[float], period: int) -> List[float]:
    if not values:
        return []
    k = 2.0 / (period + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1.0 - k))
    return out


def _calc_atr(candles: List[Candle], period: int = 14) -> float:
    if len(candles) < period + 2:
        return 0.0
    trs: List[float] = []
    for i in range(1, len(candles)):
        tr = max(
            candles[i].high - candles[i].low,
            abs(candles[i].high - candles[i - 1].close),
            abs(candles[i].low - candles[i - 1].close),
        )
        trs.append(tr)
    if len(trs) < period:
        return sum(trs) / max(1, len(trs))
    val = sum(trs[:period]) / period
    for tr in trs[period:]:
        val = (val * (period - 1) + tr) / period
    return val


def _taker_buy_ratio(c: Candle) -> float:
    if c.volume <= 0:
        return 0.5
    if c.taker_buy_volume > 0:
        return max(0.0, min(1.0, c.taker_buy_volume / c.volume))
    rng = max(1e-12, c.high - c.low)
    return max(0.0, min(1.0, (c.close - c.low) / rng))


def _check_orderflow_guard(direction: str, xray: Optional[Dict[str, Any]]) -> Tuple[bool, int, str]:
    """
    Validate SMC signal against live Market X-Ray orderflow / Spot-Futures CVD.
    Returns: (allowed, bonus_score, tag)
    """
    if not isinstance(xray, dict):
        return True, 5, "OF:Neutral"

    summary = xray.get("summary") or {}
    cvd = xray.get("cvd_divergence") or {}
    regime = str(cvd.get("regime") or summary.get("regime") or "").upper()
    bias = str(summary.get("bias") or summary.get("verdict") or "").upper()

    if direction == "LONG":
        if "DISTRIBUTION" in regime or "STRONG_BEARISH" in bias:
            return False, 0, f"OF:Blocked({regime or bias})"
        if "ACCUMULATION" in regime or "BULLISH" in bias:
            return True, 15, f"OF:Bull({regime or bias})"
        return True, 8, "OF:OK"
    else:
        if "ACCUMULATION" in regime or "STRONG_BULLISH" in bias:
            return False, 0, f"OF:Blocked({regime or bias})"
        if "DISTRIBUTION" in regime or "BEARISH" in bias:
            return True, 15, f"OF:Bear({regime or bias})"
        return True, 8, "OF:OK"


def _compute_dealing_range(
    candles: List[Candle], smc: SmcAnalysisResult, fallback_lookback: int = 48
) -> Tuple[float, float, float]:
    """Return (range_low, range_high, equilibrium) from latest structural swings."""
    highs = [s.price for s in smc.swings if s.type in ("H", "HH", "LH")]
    lows = [s.price for s in smc.swings if s.type in ("L", "HL", "LL")]

    if highs and lows:
        rh = max(highs[-3:])
        rl = min(lows[-3:])
    else:
        window = candles[-min(len(candles), fallback_lookback):]
        rh = max(c.high for c in window)
        rl = min(c.low for c in window)

    if rh <= rl:
        window = candles[-min(len(candles), fallback_lookback):]
        rh = max(c.high for c in window)
        rl = min(c.low for c in window)

    eq = (rh + rl) * 0.5
    return rl, rh, eq


def _get_htf_bias(htf_candles: Optional[List[Candle]]) -> Tuple[str, Optional[SmcAnalysisResult], float, float, float]:
    """
    Determine HTF (1H) directional bias + Dealing Range (low, high, eq).
    Returns: (bias: 'BULLISH'|'BEARISH'|'RANGING', htf_smc, rl, rh, eq)
    """
    if not htf_candles or len(htf_candles) < 35:
        return "RANGING", None, 0.0, 0.0, 0.0

    closed_htf = htf_candles[:-1] if len(htf_candles) > 40 else htf_candles
    htf_smc = SmcEngine(swing_length=4, fvg_min_pct=0.05).analyze(closed_htf)
    rl, rh, eq = _compute_dealing_range(closed_htf, htf_smc, fallback_lookback=48)

    bias = str(htf_smc.current_trend or "RANGING").upper()
    if bias not in ("BULLISH", "BEARISH"):
        closes = [c.close for c in closed_htf]
        e21 = _ema_series(closes, 21)[-1]
        e50 = _ema_series(closes, 50)[-1]
        if closes[-1] > e21 > e50:
            bias = "BULLISH"
        elif closes[-1] < e21 < e50:
            bias = "BEARISH"
        else:
            bias = "RANGING"

    return bias, htf_smc, rl, rh, eq


def _detect_recent_sweep(
    closed_candles: List[Candle],
    smc: SmcAnalysisResult,
    lookback_bars: int = 8,
) -> Tuple[Optional[str], float, str]:
    """
    Detect a recent institutional Liquidity Sweep (either from SmcEngine EQH/EQL pool
    or from local swing wick sweep with close back inside structure).
    Returns: (direction: 'LONG'|'SHORT'|None, sweep_extreme_price, detail_label)
    """
    if len(closed_candles) < 20:
        return None, 0.0, ""

    recent = closed_candles[-lookback_bars:]
    min_recent_time = recent[0].time
    last_c = closed_candles[-1]

    # 1. Check SmcEngine swept EQH / EQL pools first (highest quality liquidity!)
    swept_pools = [
        lp for lp in smc.liquidity_pools
        if lp.swept and lp.sweep_time is not None and lp.sweep_time >= min_recent_time
    ]
    if swept_pools:
        latest_lp = max(swept_pools, key=lambda x: x.sweep_time or 0)
        if latest_lp.type == "EQL" and last_c.close > latest_lp.price:
            sweep_low = min(c.low for c in recent)
            return "LONG", sweep_low, f"EQL Sweep @ ${_round_p(latest_lp.price)}"
        if latest_lp.type == "EQH" and last_c.close < latest_lp.price:
            sweep_high = max(c.high for c in recent)
            return "SHORT", sweep_high, f"EQH Sweep @ ${_round_p(latest_lp.price)}"

    # 2. Fallback: Structural Swing High / Swing Low Wick Sweep within last `lookback_bars`
    prior_swings = [s for s in smc.swings if s.time < min_recent_time]
    prior_lows = [s for s in prior_swings if s.type in ("L", "HL", "LL")][-4:]
    prior_highs = [s for s in prior_swings if s.type in ("H", "HH", "LH")][-4:]

    # Bullish sweep: wick below prior swing low, close reclaimed above it
    for sw in reversed(prior_lows):
        for bar in reversed(recent[-5:]):
            if bar.low < sw.price * 0.9997 and last_c.close > sw.price * 1.0002:
                sweep_low = min(c.low for c in recent[-5:])
                return "LONG", sweep_low, f"SSL Swing Sweep @ ${_round_p(sw.price)}"

    # Bearish sweep: wick above prior swing high, close reclaimed below it
    for sw in reversed(prior_highs):
        for bar in reversed(recent[-5:]):
            if bar.high > sw.price * 1.0003 and last_c.close < sw.price * 0.9998:
                sweep_high = max(c.high for c in recent[-5:])
                return "SHORT", sweep_high, f"BSL Swing Sweep @ ${_round_p(sw.price)}"

    return None, 0.0, ""


def _find_best_poi(
    direction: str,
    price: float,
    atr: float,
    smc: SmcAnalysisResult,
    allow_distance_atr: float = 1.35,
) -> Optional[Dict[str, Any]]:
    """
    Find the freshest, highest-confluence Point of Interest (ACTIVE Order Block and/or UNFILLED FVG)
    matching `direction` ('LONG' or 'SHORT') near current price.
    """
    target_dir = "BULLISH" if direction == "LONG" else "BEARISH"
    active_obs = [ob for ob in smc.order_blocks if ob.direction == target_dir and ob.status == "ACTIVE"]
    open_fvgs = [f for f in smc.fvgs if f.direction == target_dir and f.status in ("UNFILLED", "PARTIALLY_FILLED")]

    candidates: List[Dict[str, Any]] = []
    max_dist = max(atr * allow_distance_atr, price * 0.008)

    for ob in active_obs[-6:]:
        zone_top = max(ob.top, ob.bottom)
        zone_bot = min(ob.top, ob.bottom)
        if direction == "LONG":
            # Valid bullish OB should be at or below current price (or price currently inside it)
            if price < zone_bot - atr * 0.25:
                continue
            dist = 0.0 if zone_bot <= price <= zone_top else max(0.0, price - zone_top)
        else:
            if price > zone_top + atr * 0.25:
                continue
            dist = 0.0 if zone_bot <= price <= zone_top else max(0.0, zone_bot - price)

        if dist > max_dist:
            continue

        # Check FVG overlap confluence
        has_fvg_overlap = False
        for f in open_fvgs:
            f_top, f_bot = max(f.top, f.bottom), min(f.top, f.bottom)
            if not (f_top < zone_bot - atr * 0.35 or f_bot > zone_top + atr * 0.35):
                has_fvg_overlap = True
                break

        candidates.append(
            {
                "kind": "OB+FVG" if has_fvg_overlap else "Fresh OB",
                "top": zone_top,
                "bottom": zone_bot,
                "dist": dist,
                "in_zone": zone_bot - atr * 0.15 <= price <= zone_top + atr * 0.15,
                "has_fvg": has_fvg_overlap,
                "priority": (2 if has_fvg_overlap else 1) * 10 - (dist / max(atr, 1e-9)),
            }
        )

    # Also evaluate standalone fresh FVGs if no OB overlaps
    for f in open_fvgs[-6:]:
        f_top, f_bot = max(f.top, f.bottom), min(f.top, f.bottom)
        if direction == "LONG":
            if price < f_bot - atr * 0.2:
                continue
            dist = 0.0 if f_bot <= price <= f_top else max(0.0, price - f_top)
        else:
            if price > f_top + atr * 0.2:
                continue
            dist = 0.0 if f_bot <= price <= f_top else max(0.0, f_bot - price)
        if dist > max_dist:
            continue
        candidates.append(
            {
                "kind": "Fresh FVG",
                "top": f_top,
                "bottom": f_bot,
                "dist": dist,
                "in_zone": f_bot - atr * 0.15 <= price <= f_top + atr * 0.15,
                "has_fvg": True,
                "priority": 6.0 - (dist / max(atr, 1e-9)),
            }
        )

    if not candidates:
        return None
    candidates.sort(key=lambda x: x["priority"], reverse=True)
    return candidates[0]


def _pick_liquidity_tp(
    direction: str,
    entry_price: float,
    net_sl_dist: float,
    fee_unit: float,
    min_rr: float,
    ltf_smc: SmcAnalysisResult,
    htf_smc: Optional[SmcAnalysisResult],
) -> Tuple[float, float, str]:
    """
    Pick structural External Liquidity TP (unswept EQH/EQL or HTF Swing) if it provides >= min_rr
    and <= 4.5R; otherwise return clean `min_rr` target.
    """
    min_tp_dist = (net_sl_dist * min_rr) + fee_unit
    max_tp_dist = (net_sl_dist * 4.5) + fee_unit

    targets: List[Tuple[float, str]] = []
    for smc_obj, tag in ((ltf_smc, "LTF"), (htf_smc, "HTF")):
        if not smc_obj:
            continue
        for lp in smc_obj.liquidity_pools:
            if lp.swept:
                continue
            if direction == "LONG" and lp.type == "EQH" and lp.price > entry_price:
                targets.append((lp.price, f"{tag} EQH"))
            elif direction == "SHORT" and lp.type == "EQL" and lp.price < entry_price:
                targets.append((lp.price, f"{tag} EQL"))
        for sw in smc_obj.swings[-8:]:
            if direction == "LONG" and sw.type in ("H", "HH", "LH") and sw.price > entry_price:
                targets.append((sw.price, f"{tag} Swing High"))
            elif direction == "SHORT" and sw.type in ("L", "HL", "LL") and sw.price < entry_price:
                targets.append((sw.price, f"{tag} Swing Low"))

    valid: List[Tuple[float, float, str]] = []
    for tp_p, lbl in targets:
        dist = abs(tp_p - entry_price)
        if min_tp_dist <= dist <= max_tp_dist:
            rr_val = (dist - fee_unit) / max(1e-9, net_sl_dist)
            valid.append((tp_p, rr_val, lbl))

    if valid:
        # Pick the closest valid external liquidity target >= min_rr for high fill probability
        valid.sort(key=lambda x: abs(x[0] - entry_price))
        tp_p, rr_val, lbl = valid[0]
        return _round_p(tp_p), round(rr_val, 2), lbl

    tp_p = (entry_price + min_tp_dist) if direction == "LONG" else (entry_price - min_tp_dist)
    return _round_p(tp_p), round(min_rr, 2), f"{min_rr:.1f}R Structural"


def evaluate_smc_signal(
    mode: str,
    symbol: str,
    ltf_candles: List[Candle],
    htf_candles: Optional[List[Candle]],
    live_price: float,
    min_rr: float,
    rt_fee_rate: float,
    xray: Optional[Dict[str, Any]] = None,
    timeframe: str = "15m",
) -> Optional[Dict[str, Any]]:
    """
    Evaluate 3 distinct Smart Money Concept trading strategies:
      - 'smc_institutional_master'
      - 'smc_sweep_choch'
      - 'smc_bos_ote'
    """
    if not ltf_candles or len(ltf_candles) < 45 or live_price <= 0:
        return None

    closed = ltf_candles[:-1]
    if len(closed) < 40:
        return None

    last_c = closed[-1]
    prev_c = closed[-2]
    atr = _calc_atr(closed, 14)
    if atr <= 0:
        return None

    swing_len = 3 if timeframe in ("3m", "5m") else 4
    ltf_smc = SmcEngine(swing_length=swing_len, fvg_min_pct=0.04).analyze(closed)
    htf_bias, htf_smc, htf_rl, htf_rh, htf_eq = _get_htf_bias(htf_candles)

    # Dealing range position (0.0 = range bottom / deep discount, 1.0 = range top / deep premium)
    if htf_rh > htf_rl:
        dr_pos = (live_price - htf_rl) / (htf_rh - htf_rl)
    else:
        ltf_rl, ltf_rh, _ = _compute_dealing_range(closed, ltf_smc, fallback_lookback=48)
        dr_pos = (live_price - ltf_rl) / max(1e-9, ltf_rh - ltf_rl)

    delta_last = _taker_buy_ratio(last_c)
    candle_rng = max(1e-12, last_c.high - last_c.low)
    body = abs(last_c.close - last_c.open)
    bull_rejection = (
        (last_c.close > last_c.open and body / candle_rng >= 0.42)
        or ((min(last_c.open, last_c.close) - last_c.low) / candle_rng >= 0.45 and last_c.close >= prev_c.low)
    )
    bear_rejection = (
        (last_c.close < last_c.open and body / candle_rng >= 0.42)
        or ((last_c.high - max(last_c.open, last_c.close)) / candle_rng >= 0.45 and last_c.close <= prev_c.high)
    )

    sweep_dir, sweep_ext, sweep_lbl = _detect_recent_sweep(closed, ltf_smc, lookback_bars=10)
    recent_events = [e for e in ltf_smc.events if e.break_time >= closed[-12].time]

    direction: Optional[str] = None
    entry_price = live_price
    sl_price = 0.0
    confidence = 0
    reason_parts: List[str] = []
    trailing_enabled = True
    three_stage_exit = True
    custom_step_label = "SMC"

    # =========================================================================
    # MODE 1: SMC INSTITUTIONAL MASTER (5-Layer Top-Down All-in-One)
    # =========================================================================
    if mode == "smc_institutional_master":
        # Determine candidate direction from HTF bias or confirmed Sweep + LTF structure
        cand_dir: Optional[str] = None
        if htf_bias == "BULLISH":
            cand_dir = "LONG"
        elif htf_bias == "BEARISH":
            cand_dir = "SHORT"
        elif sweep_dir:
            cand_dir = sweep_dir
        elif ltf_smc.current_trend == "BULLISH":
            cand_dir = "LONG"
        elif ltf_smc.current_trend == "BEARISH":
            cand_dir = "SHORT"

        if not cand_dir:
            return None

        # Strict Premium/Discount Gate (no buying high premium, no selling deep discount)
        if cand_dir == "LONG" and dr_pos > 0.56:
            return None
        if cand_dir == "SHORT" and dr_pos < 0.44:
            return None

        # Orderflow Guard
        of_ok, of_pts, of_tag = _check_orderflow_guard(cand_dir, xray)
        if not of_ok:
            return None

        poi = _find_best_poi(cand_dir, live_price, atr, ltf_smc, allow_distance_atr=1.1)
        if not poi or not poi["in_zone"]:
            return None

        # Must have LTF confirmation candle + taker delta alignment
        if cand_dir == "LONG" and not (bull_rejection and delta_last >= 0.52):
            return None
        if cand_dir == "SHORT" and not (bear_rejection and delta_last <= 0.48):
            return None

        score = 0
        # L1: HTF Bias
        if (cand_dir == "LONG" and htf_bias == "BULLISH") or (cand_dir == "SHORT" and htf_bias == "BEARISH"):
            score += 25
            reason_parts.append(f"HTF 1H {htf_bias}")
        else:
            score += 10
            reason_parts.append("HTF Range")

        # L2: Premium/Discount
        if (cand_dir == "LONG" and dr_pos <= 0.42) or (cand_dir == "SHORT" and dr_pos >= 0.58):
            score += 20
            reason_parts.append(f"{'Deep Discount' if cand_dir == 'LONG' else 'Deep Premium'} ({dr_pos*100:.0f}%)")
        else:
            score += 12
            reason_parts.append(f"{'Discount' if cand_dir == 'LONG' else 'Premium'} ({dr_pos*100:.0f}%)")

        # L3: POI Confluence
        if poi["has_fvg"] and poi["kind"] == "OB+FVG":
            score += 25
        elif poi["kind"] == "Fresh OB":
            score += 20
        else:
            score += 15
        reason_parts.append(poi["kind"])

        # L4: Liquidity Sweep or LTF BOS/CHoCH
        has_struct = any(
            (cand_dir == "LONG" and e.direction == "BULLISH") or (cand_dir == "SHORT" and e.direction == "BEARISH")
            for e in recent_events
        )
        if sweep_dir == cand_dir:
            score += 18
            reason_parts.append(sweep_lbl)
        elif has_struct:
            score += 12
            reason_parts.append("LTF BOS/CHoCH")

        # L5: Orderflow
        score += of_pts
        reason_parts.append(of_tag)

        if score < 68:
            return None

        direction = cand_dir
        confidence = min(100, score)
        entry_price = live_price
        if direction == "LONG":
            struct_low = min(poi["bottom"], sweep_ext if (sweep_dir == "LONG" and sweep_ext > 0) else poi["bottom"], last_c.low)
            sl_price = struct_low - atr * 0.35
        else:
            struct_high = max(poi["top"], sweep_ext if (sweep_dir == "SHORT" and sweep_ext > 0) else poi["top"], last_c.high)
            sl_price = struct_high + atr * 0.35
        custom_step_label = f"SMC Master ({confidence}pt)"

    # =========================================================================
    # MODE 2: SMC LIQUIDITY SWEEP + CHoCH REVERSAL SNIPER (5m High R:R)
    # =========================================================================
    elif mode == "smc_sweep_choch":
        if not sweep_dir or sweep_ext <= 0:
            return None

        # Require micro CHoCH OR strong institutional displacement candle in reversal direction
        choch_match = [
            e for e in recent_events
            if e.type == "CHoCH"
            and ((sweep_dir == "LONG" and e.direction == "BULLISH") or (sweep_dir == "SHORT" and e.direction == "BEARISH"))
        ]
        displacement = (
            (sweep_dir == "LONG" and last_c.close > last_c.open and body >= atr * 0.95 and delta_last >= 0.56)
            or (sweep_dir == "SHORT" and last_c.close < last_c.open and body >= atr * 0.95 and delta_last <= 0.44)
        )
        if not choch_match and not displacement:
            return None

        # Guard against fighting extreme opposite HTF impulse unless at deep premium/discount
        if sweep_dir == "LONG" and htf_bias == "BEARISH" and dr_pos > 0.35:
            return None
        if sweep_dir == "SHORT" and htf_bias == "BULLISH" and dr_pos < 0.65:
            return None

        of_ok, of_pts, of_tag = _check_orderflow_guard(sweep_dir, xray)
        if not of_ok:
            return None

        poi = _find_best_poi(sweep_dir, live_price, atr, ltf_smc, allow_distance_atr=1.4)
        direction = sweep_dir
        entry_price = live_price

        if direction == "LONG":
            sl_price = min(sweep_ext, last_c.low) - atr * 0.30
        else:
            sl_price = max(sweep_ext, last_c.high) + atr * 0.30

        confidence = 72 + (10 if choch_match else 4) + (8 if poi else 0) + (6 if of_pts >= 15 else 0)
        confidence = min(98, confidence)
        reason_parts.append(sweep_lbl)
        reason_parts.append("LTF CHoCH" if choch_match else "Displacement Shift")
        if poi:
            reason_parts.append(poi["kind"])
        reason_parts.append(of_tag)
        custom_step_label = "Sweep+CHoCH"

    # =========================================================================
    # MODE 3: SMC BOS + OTE CONTINUATION (LIMIT Maker at Fresh OB/FVG + OTE)
    # =========================================================================
    elif mode == "smc_bos_ote":
        # Strict trend alignment: HTF 1H bias must be clearly BULLISH or BEARISH
        if htf_bias not in ("BULLISH", "BEARISH"):
            return None
        cand_dir = "LONG" if htf_bias == "BULLISH" else "SHORT"

        # Require recent LTF BOS in the same direction (confirms institutional trend continuation)
        bos_matches = [
            e for e in ltf_smc.events[-6:]
            if e.type == "BOS"
            and ((cand_dir == "LONG" and e.direction == "BULLISH") or (cand_dir == "SHORT" and e.direction == "BEARISH"))
        ]
        if not bos_matches:
            return None

        of_ok, of_pts, of_tag = _check_orderflow_guard(cand_dir, xray)
        if not of_ok:
            return None

        # Compute LTF Impulse Leg for OTE (0.618 - 0.786 retracement)
        ltf_rl, ltf_rh, ltf_eq = _compute_dealing_range(closed, ltf_smc, fallback_lookback=36)
        leg_span = ltf_rh - ltf_rl
        if leg_span <= atr * 1.5:
            return None

        if cand_dir == "LONG":
            ote_top = ltf_rh - leg_span * 0.618
            ote_bot = ltf_rh - leg_span * 0.786
        else:
            ote_bot = ltf_rl + leg_span * 0.618
            ote_top = ltf_rl + leg_span * 0.786

        # Find fresh OB / FVG in Discount (LONG) or Premium (SHORT)
        poi = _find_best_poi(cand_dir, live_price, atr, ltf_smc, allow_distance_atr=2.6)
        if not poi:
            return None

        # Determine LIMIT Maker Entry Price at proximal edge of OB/FVG blended with OTE
        if cand_dir == "LONG":
            # POI must be in Discount (below equilibrium)
            if poi["top"] > ltf_eq * 1.002:
                return None
            # Place limit at OB/FVG top or OTE 0.618 (whichever is closer to optimal discount below live price)
            limit_p = poi["top"]
            if ote_bot <= poi["top"] <= ote_top:
                limit_p = poi["top"]
            elif live_price > ote_top > poi["bottom"]:
                limit_p = (poi["top"] + ote_top) * 0.5
            # Do not place limit above live price or way too far (>2.2% away)
            if limit_p >= live_price * 0.9998 or (live_price - limit_p) / live_price > 0.022:
                return None
            sl_price = min(poi["bottom"], ote_bot) - atr * 0.35
        else:
            if poi["bottom"] < ltf_eq * 0.998:
                return None
            limit_p = poi["bottom"]
            if ote_bot <= poi["bottom"] <= ote_top:
                limit_p = poi["bottom"]
            elif live_price < ote_bot < poi["top"]:
                limit_p = (poi["bottom"] + ote_bot) * 0.5
            if limit_p <= live_price * 1.0002 or (limit_p - live_price) / live_price > 0.022:
                return None
            sl_price = max(poi["top"], ote_top) + atr * 0.35

        direction = cand_dir
        entry_price = _round_p(limit_p)
        confidence = 75 + (10 if poi["has_fvg"] else 4) + (7 if of_pts >= 15 else 0)
        confidence = min(98, confidence)
        reason_parts.append(f"HTF+LTF {htf_bias} BOS")
        reason_parts.append(f"LIMIT @ {poi['kind']} + OTE")
        reason_parts.append(of_tag)
        custom_step_label = "BOS+OTE LIMIT"

    else:
        return None

    # =========================================================================
    # UNIVERSAL STRUCTURAL RISK & FEE GUARDRAILS
    # =========================================================================
    if not direction or entry_price <= 0 or sl_price <= 0:
        return None

    sl_dist = (entry_price - sl_price) if direction == "LONG" else (sl_price - entry_price)
    if sl_dist <= 0:
        return None

    sl_pct = (sl_dist / entry_price) * 100.0
    min_sl_pct = 0.35 if mode == "smc_bos_ote" else 0.52
    max_sl_pct = 2.60

    if sl_pct < min_sl_pct:
        # Widen SL slightly to structural minimum so Binance fees never ruin R:R
        sl_dist = entry_price * (min_sl_pct / 100.0)
        sl_price = (entry_price - sl_dist) if direction == "LONG" else (entry_price + sl_dist)
    elif sl_pct > max_sl_pct:
        # SL too wide -> skip poor R:R setup
        return None

    fee_unit = entry_price * rt_fee_rate
    net_sl_dist = sl_dist + fee_unit

    # Reject if fee eats > 18% of net risk
    if fee_unit / max(1e-9, net_sl_dist) > 0.18:
        return None

    tp_price, actual_rr, tp_lbl = _pick_liquidity_tp(
        direction=direction,
        entry_price=entry_price,
        net_sl_dist=net_sl_dist,
        fee_unit=fee_unit,
        min_rr=min_rr,
        ltf_smc=ltf_smc,
        htf_smc=htf_smc,
    )

    reason_parts.append(f"TP->{tp_lbl} ({actual_rr:.2f}R)")

    return {
        "symbol": symbol,
        "direction": direction,
        "entry_price": _round_p(entry_price),
        "stop_loss": _round_p(sl_price),
        "take_profit": _round_p(tp_price),
        "sl_dist": sl_dist,
        "net_sl_dist": net_sl_dist,
        "net_rr": actual_rr,
        "candle_time": int(last_c.time),
        "reason": " | ".join(reason_parts),
        "trailing_enabled": trailing_enabled,
        "three_stage_exit": three_stage_exit,
        "confidence_score": confidence,
        "custom_step_label": custom_step_label,
    }
