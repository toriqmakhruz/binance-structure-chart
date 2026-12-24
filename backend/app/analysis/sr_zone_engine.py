"""
Institutional Multi-Timeframe Support & Resistance (S/R) Zone Engine:
- Clusters 1h & 15m swing highs/lows into real price ZONES (not thin lines)
- Scores Zone Strength (0-100): HTF weight, Freshness (1-2 touches highest, >=5 penalized),
  Departure Impulse, Volume Node & Persistent Whale Wall confluence
- Supports 3 modes:
    * "bounce" : Fresh S/R Zone Bounce with Anti-Falling-Knife & Delta reversal filter
    * "flip"   : S/R Flip (Breakout with volume -> Retest of flipped zone)
    * "both"   : Combined Institutional S/R Master (Flip priority + Fresh Bounce)
- Places Anti-Wick SL outside zone + 0.6 ATR buffer and front-runs opposing S/R zone for TP
  with a strict Room-to-Run Net R:R Gate.
"""

from typing import Any, Dict, List, Optional, Tuple


def _atr(highs: List[float], lows: List[float], closes: List[float], period: int = 14) -> float:
    if len(closes) < period + 2:
        return 0.0
    trs = []
    for i in range(1, len(closes)):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
        trs.append(tr)
    if len(trs) < period:
        return sum(trs) / max(1, len(trs))
    val = sum(trs[:period]) / period
    for tr in trs[period:]:
        val = (val * (period - 1) + tr) / period
    return val


def _round_price(price: float) -> float:
    if price >= 1000:
        return round(price, 2)
    if price >= 10:
        return round(price, 3)
    if price >= 1:
        return round(price, 4)
    return round(price, 5)


def _extract_pivots(
    candles: List[Any],
    tf_label: str,
    left: int,
    right: int,
    atr_ref: float,
) -> List[Dict[str, Any]]:
    n = len(candles)
    if n < left + right + 5:
        return []

    highs = [float(c.high) for c in candles]
    lows = [float(c.low) for c in candles]
    closes = [float(c.close) for c in candles]
    vols = [float(c.volume) for c in candles]
    vol_avg = sum(vols) / max(1, len(vols))
    pivots: List[Dict[str, Any]] = []

    for i in range(left, n - right):
        hi = highs[i]
        lo = lows[i]
        is_sh = all(hi >= highs[j] for j in range(i - left, i + right + 1) if j != i)
        is_sl = all(lo <= lows[j] for j in range(i - left, i + right + 1) if j != i)

        if is_sh:
            # Measure departure impulse downward after swing high
            next_low = min(lows[i + 1 : min(n, i + 5)])
            impulse_atr = ((hi - next_low) / atr_ref) if atr_ref > 0 else 1.0
            pivots.append(
                {
                    "price": hi,
                    "kind": "HIGH",
                    "tf": tf_label,
                    "vol_ratio": (vols[i] / vol_avg) if vol_avg > 0 else 1.0,
                    "impulse_atr": impulse_atr,
                    "index": i,
                }
            )
        if is_sl:
            # Measure departure impulse upward after swing low
            next_high = max(highs[i + 1 : min(n, i + 5)])
            impulse_atr = ((next_high - lo) / atr_ref) if atr_ref > 0 else 1.0
            pivots.append(
                {
                    "price": lo,
                    "kind": "LOW",
                    "tf": tf_label,
                    "vol_ratio": (vols[i] / vol_avg) if vol_avg > 0 else 1.0,
                    "impulse_atr": impulse_atr,
                    "index": i,
                }
            )
    return pivots


def build_mtf_sr_zones(
    htf_candles: List[Any],
    ltf_candles: List[Any],
    live_price: float,
    xray: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Dict[str, Any]], float]:
    """
    Build clustered & strength-scored S/R zones from 1h + 15m closed candles.
    Returns (zones_sorted_by_price, ltf_atr14).
    """
    ltf_closed = ltf_candles[:-1] if ltf_candles and not getattr(ltf_candles[-1], "is_closed", False) else list(ltf_candles)
    htf_closed = htf_candles[:-1] if htf_candles and not getattr(htf_candles[-1], "is_closed", False) else list(htf_candles)

    if len(ltf_closed) < 40 or live_price <= 0:
        return [], 0.0

    l_highs = [float(c.high) for c in ltf_closed]
    l_lows = [float(c.low) for c in ltf_closed]
    l_closes = [float(c.close) for c in ltf_closed]
    atr_ltf = _atr(l_highs, l_lows, l_closes, 14)
    if atr_ltf <= 0:
        atr_ltf = live_price * 0.004

    pivots: List[Dict[str, Any]] = []
    if len(htf_closed) >= 25:
        h_highs = [float(c.high) for c in htf_closed]
        h_lows = [float(c.low) for c in htf_closed]
        h_closes = [float(c.close) for c in htf_closed]
        atr_htf = _atr(h_highs, h_lows, h_closes, 14) or (atr_ltf * 2.0)
        pivots.extend(_extract_pivots(htf_closed[-120:], "1h", left=3, right=3, atr_ref=atr_htf))

    pivots.extend(_extract_pivots(ltf_closed[-120:], "15m", left=4, right=4, atr_ref=atr_ltf))
    if not pivots:
        return [], atr_ltf

    # Cluster nearby pivots into real zones within +/- 0.45 ATR (or 0.28% floor)
    cluster_tol = max(0.45 * atr_ltf, live_price * 0.0028)
    pivots.sort(key=lambda p: p["price"])

    clusters: List[List[Dict[str, Any]]] = []
    for p in pivots:
        if not clusters:
            clusters.append([p])
            continue
        cur_mid = sum(x["price"] for x in clusters[-1]) / len(clusters[-1])
        if abs(p["price"] - cur_mid) <= cluster_tol:
            clusters[-1].append(p)
        else:
            clusters.append([p])

    # Extract non-SPOOF whale walls for confluence bonus
    wall_prices: List[float] = []
    if isinstance(xray, dict):
        fortress = xray.get("whale_fortress") or {}
        for side_key in ("bid_walls", "ask_walls"):
            for w in fortress.get(side_key) or []:
                if w.get("wall_status") != "SPOOF" and float(w.get("price", 0) or 0) > 0:
                    wall_prices.append(float(w["price"]))

    # Score each zone and count distinct visits across recent 80 LTF bars
    scan_bars = ltf_closed[-80:]
    zones: List[Dict[str, Any]] = []
    for cl in clusters:
        prices = [x["price"] for x in cl]
        z_low = min(prices)
        z_high = max(prices)
        mid = sum(prices) / len(prices)
        # Ensure minimum realistic zone thickness (0.18% total width) so zones aren't razor-thin lines
        min_half = max(0.18 * atr_ltf, mid * 0.0009)
        if (z_high - z_low) < min_half * 2.0:
            z_low = mid - min_half
            z_high = mid + min_half

        has_htf = any(x["tf"] == "1h" for x in cl)
        max_impulse = max(x["impulse_atr"] for x in cl)
        max_vol_ratio = max(x["vol_ratio"] for x in cl)

        # Count distinct price visits separated by >= 3 bars
        touches = 0
        last_touch_idx = -10
        for idx, bar in enumerate(scan_bars):
            b_lo = float(bar.low)
            b_hi = float(bar.high)
            if b_lo <= z_high * 1.001 and b_hi >= z_low * 0.999:
                if idx - last_touch_idx >= 3:
                    touches += 1
                    last_touch_idx = idx
        touches = max(1, touches)

        # Strength score (0-100)
        score = 30 if has_htf else 15

        # Freshness bonus / staleness penalty
        if touches <= 2:
            score += 25
        elif touches == 3:
            score += 15
        elif touches == 4:
            score += 5
        else:
            score -= 15

        # Departure impulse score
        if max_impulse >= 2.0:
            score += 20
        elif max_impulse >= 1.2:
            score += 12
        else:
            score += 5

        # Volume node confluence
        if max_vol_ratio >= 1.4:
            score += 15
        elif max_vol_ratio >= 1.1:
            score += 8

        # Whale wall confluence
        has_wall = any(abs(wp - mid) / max(1e-9, mid) <= 0.005 for wp in wall_prices)
        if has_wall:
            score += 10

        # Multi-pivot cluster bonus
        if len(cl) >= 3:
            score += 8
        elif len(cl) == 2:
            score += 4

        score = max(0, min(100, score))
        if score < 58:
            continue

        zones.append(
            {
                "zone_low": _round_price(z_low),
                "zone_high": _round_price(z_high),
                "mid": _round_price(mid),
                "strength": score,
                "touches": touches,
                "has_htf": has_htf,
                "has_wall": has_wall,
                "pivot_count": len(cl),
            }
        )

    zones.sort(key=lambda z: z["mid"])
    return zones, atr_ltf


def _is_falling_knife(bars: List[Any], direction: str) -> bool:
    """
    Anti-Falling-Knife Guard:
    Rejects catching a bounce if the prior 3 candles are consecutive strong marubozu
    slamming INTO the zone with accelerating volume.
    """
    if len(bars) < 4:
        return False
    prev3 = bars[-4:-1]
    strong_cnt = 0
    for b in prev3:
        o, h, l, c = float(b.open), float(b.high), float(b.low), float(b.close)
        rng = max(1e-9, h - l)
        body_r = abs(c - o) / rng
        if direction == "LONG" and c < o and body_r >= 0.62:
            strong_cnt += 1
        elif direction == "SHORT" and c > o and body_r >= 0.62:
            strong_cnt += 1
    if strong_cnt >= 3:
        return True
    # Also reject if last 2 bars are huge directional marubozu with surging volume
    if strong_cnt >= 2:
        v1 = float(prev3[-2].volume)
        v2 = float(prev3[-1].volume)
        if v1 > 0 and v2 >= v1 * 1.25:
            return True
    return False


def _find_opposing_tp(
    zones: List[Dict[str, Any]],
    direction: str,
    entry_price: float,
    sl_dist: float,
    min_rr: float,
    rt_fee_rate: float,
) -> Optional[Tuple[float, float, str]]:
    """
    Room-to-Run Gate:
    Front-runs the nearest opposing S/R zone (strength >= 60) by 0.15%.
    If opposing zone is too close (net R:R < min_rr), returns None to reject trade!
    If clear blue sky (no nearby opposing zone), uses target_rr = max(min_rr, 2.2).
    """
    fee_unit = entry_price * rt_fee_rate
    net_sl_dist = sl_dist + fee_unit
    if net_sl_dist <= 0:
        return None

    if direction == "LONG":
        above = [z for z in zones if z["zone_low"] > entry_price * 1.004 and z["strength"] >= 60]
        if above:
            nxt = above[0]
            tp_p = _round_price(nxt["zone_low"] * 0.9985)  # front-run by 0.15%
            tp_dist = tp_p - entry_price
            net_rr = (tp_dist - fee_unit) / net_sl_dist
            if net_rr < min_rr:
                return None  # Blocked by overhead resistance!
            # Cap overly distant TP at 4.0R so trade actually gets filled
            max_tp_dist = (net_sl_dist * 4.0) + fee_unit
            if tp_dist > max_tp_dist:
                tp_p = _round_price(entry_price + max_tp_dist)
                net_rr = 4.0
            return tp_p, round(net_rr, 2), f"Res ${nxt['zone_low']}"
        default_rr = max(min_rr, 2.2)
        tp_p = _round_price(entry_price + (net_sl_dist * default_rr) + fee_unit)
        return tp_p, round(default_rr, 2), "Clear Sky"
    else:
        below = [z for z in zones if z["zone_high"] < entry_price * 0.996 and z["strength"] >= 60]
        if below:
            nxt = below[-1]
            tp_p = _round_price(nxt["zone_high"] * 1.0015)  # front-run by 0.15%
            tp_dist = entry_price - tp_p
            net_rr = (tp_dist - fee_unit) / net_sl_dist
            if net_rr < min_rr:
                return None  # Blocked by floor support!
            max_tp_dist = (net_sl_dist * 4.0) + fee_unit
            if tp_dist > max_tp_dist:
                tp_p = _round_price(entry_price - max_tp_dist)
                net_rr = 4.0
            return tp_p, round(net_rr, 2), f"Sup ${nxt['zone_high']}"
        default_rr = max(min_rr, 2.2)
        tp_p = _round_price(entry_price - (net_sl_dist * default_rr) - fee_unit)
        return tp_p, round(default_rr, 2), "Clear Sky"


def evaluate_sr_signal(
    mode: str,
    symbol: str,
    htf_candles: List[Any],
    ltf_candles: List[Any],
    live_price: float,
    min_rr: float = 1.8,
    rt_fee_rate: float = 0.0010,
    xray: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Evaluate Institutional S/R signals:
      mode == "bounce" -> Only fresh S/R Zone Bounces
      mode == "flip"   -> Only Break & Retest S/R Flips
      mode == "both"   -> Both (S/R Flip priority, then fresh Bounce)
    """
    ltf_closed = ltf_candles[:-1] if ltf_candles and not getattr(ltf_candles[-1], "is_closed", False) else list(ltf_candles)
    if len(ltf_closed) < 40 or live_price <= 0:
        return None

    zones, atr_ltf = build_mtf_sr_zones(htf_candles, ltf_candles, live_price, xray=xray)
    if not zones or atr_ltf <= 0:
        return None

    c_last = ltf_closed[-1]
    c_prev = ltf_closed[-2]
    c_time = int(getattr(c_last, "time", 0))

    o, h, l, c = float(c_last.open), float(c_last.high), float(c_last.low), float(c_last.close)
    po, pc = float(c_prev.open), float(c_prev.close)
    rng = max(1e-9, h - l)
    body = abs(c - o)
    body_ratio = body / rng
    upper_wick = h - max(o, c)
    lower_wick = min(o, c) - l
    is_bull = c > o
    is_bear = c < o
    bull_engulf = is_bull and (pc < po) and (c >= po) and (o <= pc)
    bear_engulf = is_bear and (pc > po) and (c <= po) and (o >= pc)

    vols = [float(b.volume) for b in ltf_closed[-25:]]
    vol_sma = sum(vols[:-1]) / max(1, len(vols) - 1)
    vol_ratio = (vols[-1] / vol_sma) if vol_sma > 0 else 1.0
    tbv = float(getattr(c_last, "taker_buy_volume", 0.0) or 0.0)
    buy_dom = (tbv / vols[-1]) if (vols[-1] > 0 and tbv > 0) else 0.50

    bull_confirm = (
        ((lower_wick / rng) >= 0.34 or bull_engulf or (is_bull and body_ratio >= 0.42))
        and (buy_dom >= 0.52 or (is_bull and vol_ratio >= 1.15))
    )
    bear_confirm = (
        ((upper_wick / rng) >= 0.34 or bear_engulf or (is_bear and body_ratio >= 0.42))
        and (buy_dom <= 0.48 or (is_bear and vol_ratio >= 1.15))
    )

    # -------------------------------------------------------------
    # MODE B: S/R FLIP (BREAKOUT WITH VOLUME -> PULLBACK RETEST)
    # -------------------------------------------------------------
    if mode in ("flip", "both"):
        lookback = ltf_closed[-15:]  # lookback[-1] is c_last
        if len(lookback) >= 8:
            for z in sorted(zones, key=lambda x: x["strength"], reverse=True):
                if z["strength"] < 62:
                    continue
                zl, zh = z["zone_low"], z["zone_high"]
                tf_tag = "1h+15m" if z["has_htf"] else "15m"

                # Check Bullish S/R Flip (former Resistance broken UP, now retested as Support)
                if bull_confirm and l <= zh * 1.0025 and c >= zl * 0.9985 and live_price >= zl:
                    broke_up_idx = -1
                    for k in range(2, len(lookback) - 2):
                        bk = lookback[k]
                        bk_prev = lookback[k - 1]
                        bk_vol = float(bk.volume)
                        if (
                            float(bk_prev.close) <= zh * 1.001
                            and float(bk.close) > zh * 1.0015
                            and (vol_sma <= 0 or bk_vol >= vol_sma * 1.20)
                        ):
                            broke_up_idx = k
                            break
                    if broke_up_idx >= 0:
                        # Ensure price stayed above zone_low since breakout
                        held = all(float(lookback[j].close) >= zl * 0.997 for j in range(broke_up_idx + 1, len(lookback) - 1))
                        if held:
                            sl_raw = min(zl, l) - 0.6 * atr_ltf
                            sl_dist = max(live_price - sl_raw, live_price * 0.0072)
                            tp_info = _find_opposing_tp(zones, "LONG", live_price, sl_dist, min_rr, rt_fee_rate)
                            if tp_info:
                                tp_p, net_rr, tp_lbl = tp_info
                                sl_p = _round_price(live_price - sl_dist)
                                fee_unit = live_price * rt_fee_rate
                                return {
                                    "symbol": symbol,
                                    "direction": "LONG",
                                    "entry_price": live_price,
                                    "stop_loss": sl_p,
                                    "take_profit": tp_p,
                                    "sl_dist": sl_dist,
                                    "net_sl_dist": sl_dist + fee_unit,
                                    "net_rr": net_rr,
                                    "candle_time": c_time,
                                    "trailing_enabled": False,
                                    "custom_step_label": f"S/R Flip ({z['strength']})",
                                    "reason": f"S/R Flip LONG [{tf_tag} S:{z['strength']}] Retest ${zl}-${zh} -> TP {tp_lbl} (Net 1:{net_rr})",
                                }

                # Check Bearish S/R Flip (former Support broken DOWN, now retested as Resistance)
                if bear_confirm and h >= zl * 0.9975 and c <= zh * 1.0015 and live_price <= zh:
                    broke_dn_idx = -1
                    for k in range(2, len(lookback) - 2):
                        bk = lookback[k]
                        bk_prev = lookback[k - 1]
                        bk_vol = float(bk.volume)
                        if (
                            float(bk_prev.close) >= zl * 0.999
                            and float(bk.close) < zl * 0.9985
                            and (vol_sma <= 0 or bk_vol >= vol_sma * 1.20)
                        ):
                            broke_dn_idx = k
                            break
                    if broke_dn_idx >= 0:
                        held = all(float(lookback[j].close) <= zh * 1.003 for j in range(broke_dn_idx + 1, len(lookback) - 1))
                        if held:
                            sl_raw = max(zh, h) + 0.6 * atr_ltf
                            sl_dist = max(sl_raw - live_price, live_price * 0.0072)
                            tp_info = _find_opposing_tp(zones, "SHORT", live_price, sl_dist, min_rr, rt_fee_rate)
                            if tp_info:
                                tp_p, net_rr, tp_lbl = tp_info
                                sl_p = _round_price(live_price + sl_dist)
                                fee_unit = live_price * rt_fee_rate
                                return {
                                    "symbol": symbol,
                                    "direction": "SHORT",
                                    "entry_price": live_price,
                                    "stop_loss": sl_p,
                                    "take_profit": tp_p,
                                    "sl_dist": sl_dist,
                                    "net_sl_dist": sl_dist + fee_unit,
                                    "net_rr": net_rr,
                                    "candle_time": c_time,
                                    "trailing_enabled": False,
                                    "custom_step_label": f"S/R Flip ({z['strength']})",
                                    "reason": f"S/R Flip SHORT [{tf_tag} S:{z['strength']}] Retest ${zl}-${zh} -> TP {tp_lbl} (Net 1:{net_rr})",
                                }

    # -------------------------------------------------------------
    # MODE A: FRESH S/R ZONE BOUNCE (ANTI-FALLING-KNIFE + DELTA)
    # -------------------------------------------------------------
    if mode in ("bounce", "both"):
        for z in sorted(zones, key=lambda x: x["strength"], reverse=True):
            if z["strength"] < 65 or z["touches"] > 3:
                continue  # Only fresh, high-strength zones!
            zl, zh = z["zone_low"], z["zone_high"]
            tf_tag = "1h+15m" if z["has_htf"] else "15m"
            wall_tag = "+Wall" if z["has_wall"] else ""

            # Support Zone Bounce (LONG)
            if (
                bull_confirm
                and l <= zh * 1.0018
                and c >= zl * 0.9985
                and live_price >= zl
                and not _is_falling_knife(ltf_closed, "LONG")
            ):
                sl_raw = min(zl, l) - 0.6 * atr_ltf
                sl_dist = max(live_price - sl_raw, live_price * 0.0072)
                tp_info = _find_opposing_tp(zones, "LONG", live_price, sl_dist, min_rr, rt_fee_rate)
                if tp_info:
                    tp_p, net_rr, tp_lbl = tp_info
                    sl_p = _round_price(live_price - sl_dist)
                    fee_unit = live_price * rt_fee_rate
                    return {
                        "symbol": symbol,
                        "direction": "LONG",
                        "entry_price": live_price,
                        "stop_loss": sl_p,
                        "take_profit": tp_p,
                        "sl_dist": sl_dist,
                        "net_sl_dist": sl_dist + fee_unit,
                        "net_rr": net_rr,
                        "candle_time": c_time,
                        "trailing_enabled": False,
                        "custom_step_label": f"Bounce T{z['touches']} ({z['strength']})",
                        "reason": f"Support Bounce [{tf_tag}{wall_tag} S:{z['strength']} T{z['touches']}] ${zl}-${zh} -> TP {tp_lbl} (Net 1:{net_rr})",
                    }

            # Resistance Zone Bounce (SHORT)
            if (
                bear_confirm
                and h >= zl * 0.9982
                and c <= zh * 1.0015
                and live_price <= zh
                and not _is_falling_knife(ltf_closed, "SHORT")
            ):
                sl_raw = max(zh, h) + 0.6 * atr_ltf
                sl_dist = max(sl_raw - live_price, live_price * 0.0072)
                tp_info = _find_opposing_tp(zones, "SHORT", live_price, sl_dist, min_rr, rt_fee_rate)
                if tp_info:
                    tp_p, net_rr, tp_lbl = tp_info
                    sl_p = _round_price(live_price + sl_dist)
                    fee_unit = live_price * rt_fee_rate
                    return {
                        "symbol": symbol,
                        "direction": "SHORT",
                        "entry_price": live_price,
                        "stop_loss": sl_p,
                        "take_profit": tp_p,
                        "sl_dist": sl_dist,
                        "net_sl_dist": sl_dist + fee_unit,
                        "net_rr": net_rr,
                        "candle_time": c_time,
                        "trailing_enabled": False,
                        "custom_step_label": f"Bounce T{z['touches']} ({z['strength']})",
                        "reason": f"Resistance Bounce [{tf_tag}{wall_tag} S:{z['strength']} T{z['touches']}] ${zl}-${zh} -> TP {tp_lbl} (Net 1:{net_rr})",
                    }

    return None
