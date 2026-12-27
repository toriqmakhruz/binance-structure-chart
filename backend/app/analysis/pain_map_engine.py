"""
PAIN MAP — Trapped-Positioning Reversal Engine
==============================================
Bot ini TIDAK membaca pola harga seperti bot lain di arena. Ia merekonstruksi PETA BIAYA POSISI
(cost-basis ledger) dari Open Interest per bar, lalu mencari dua momen ketika posisi yang terjebak
memaksa harga bergerak:

  Setup A  "Cascade Exhaustion"  : OI runtuh (likuidasi berantai) + displacement besar + klimaks volume
                                   + rejection + arus taker berbalik  -> entry BERLAWANAN arah cascade.
  Setup B  "Squeeze Fuel"        : posisi satu sisi terjebak dalam jumlah besar, harga menembus swing
                                   dengan OI TURUN (short/long covering, bukan posisi baru) -> ikut squeeze.

Rekonstruksi ledger (stateless, deterministik, tanpa lookahead; hanya memakai bar yang sudah closed):
  * dOI > 0 : posisi baru dibuka di harga hlc3 bar; dibagi LONG/SHORT memakai agresi taker + arah harga.
  * dOI < 0 : posisi ditutup; yang ditutup lebih dulu adalah yang PALING TERJEPIT (kena stop / likuidasi).
  * Lot meluruh eksponensial (half-life 48 bar) karena posisi lama makin tidak relevan.

Kontrak output sama dengan engine arena lain (symbol, direction, entry_price, stop_loss, take_profit,
sl_dist, net_sl_dist, net_rr, candle_time, trailing_enabled, custom_step_label, reason, ...).
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

PAIN_PARAMS: Dict[str, float] = {
    # ledger
    "halflife_bars": 48.0,
    "min_bars": 70,
    # setup A (cascade exhaustion) -- DEFAULT OFF: backtest walk-forward 29 hari tidak menunjukkan edge
    "a_enabled": 0.0,
    "a_k": 4,
    "a_oi_z": 2.0,            # z-score 1-bar OI drop
    "a_oi_sum_drop_pct": 0.9,  # atau total drop K bar (%)
    "a_leg_atr": 2.2,
    "a_vol_climax": 1.9,
    "a_close_pos": 0.55,
    "a_bdom": 0.52,
    "a_room_atr": 1.0,
    "a_retrace": 0.55,
    "a_min_rr": 1.3,           # RR minimum khusus Setup A (reversal; RR struktural lebih rendah)
    "a_sl_buf_atr": 0.35,
    # setup B (squeeze fuel)
    "b_pain_min": 0.030,
    "b_break_lookback": 16,
    "b_oi_2bar_max_pct": 0.10,
    "b_bdom": 0.55,
    "b_vol": 1.25,
    "b_ext_atr": 2.5,
    "b_rr": 2.2,
    "b_sl_buf_atr": 0.30,
    # global gates
    "atr_pct_min": 0.10,
    "atr_pct_max": 2.50,
    "btc_shock_pct": 0.70,
    "time_stop_bars_a": 8,
    "time_stop_bars_b": 16,
}


# ------------------------------------------------------------------ helpers
def _g(c: Any, name: str, default: float = 0.0) -> float:
    try:
        return float(getattr(c, name, default) or default)
    except Exception:
        return default


def _atr(highs: Sequence[float], lows: Sequence[float], closes: Sequence[float], period: int = 14) -> float:
    n = len(closes)
    if n < 2:
        return 0.0
    trs = [highs[0] - lows[0]]
    for i in range(1, n):
        trs.append(max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1])))
    w = trs[-period:]
    return sum(w) / len(w) if w else 0.0


def _ema_last(vals: Sequence[float], period: int) -> float:
    if not vals:
        return 0.0
    a = 2.0 / (period + 1.0)
    e = vals[0]
    for v in vals[1:]:
        e = v * a + e * (1.0 - a)
    return e


def _round_price(price: float) -> float:
    if price >= 1000:
        return round(price, 2)
    if price >= 10:
        return round(price, 3)
    if price >= 1:
        return round(price, 4)
    if price >= 0.1:
        return round(price, 5)
    return round(price, 7)


def _clip(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else hi if x > hi else x


def align_oi(closed: Sequence[Any], oi_series: Sequence[Tuple[int, float]]) -> Tuple[List[Any], List[float]]:
    """
    Selaraskan OI (contracts) dengan candle closed. Hasil riset: sampel OI bertimestamp
    (open_time + durasi_bar) adalah yang paling cocok dengan aktivitas bar tersebut.
    Mengembalikan (candle_suffix, oi_suffix) = potongan terpanjang berurutan yang keduanya tersedia.
    """
    if len(closed) < 3 or not oi_series:
        return [], []
    step = int(closed[-1].time) - int(closed[-2].time)
    if step <= 0:
        return [], []
    m = {int(ts): float(c) for ts, c in oi_series if c and c > 0}
    pairs: List[Tuple[Any, float]] = []
    for c in closed:
        v = m.get(int(c.time) + step)
        pairs.append((c, v if v is not None else -1.0))
    start = len(pairs)
    for i in range(len(pairs) - 1, -1, -1):
        if pairs[i][1] <= 0:
            break
        start = i
    pairs = pairs[start:]
    return [p[0] for p in pairs], [p[1] for p in pairs]


# ------------------------------------------------------------------ ledger
def _consume(lots: List[List[float]], amount: float, most_underwater_first_desc: bool) -> None:
    """Kurangi lot. LONG: harga entry tertinggi dulu (paling terjepit). SHORT: harga entry terendah dulu."""
    if amount <= 0 or not lots:
        return
    order = sorted(range(len(lots)), key=lambda k: lots[k][0], reverse=most_underwater_first_desc)
    for k in order:
        if amount <= 0:
            break
        take = min(lots[k][1], amount)
        lots[k][1] -= take
        amount -= take
    lots[:] = [l for l in lots if l[1] > 1e-12]


def build_ledger(closed: Sequence[Any], oi: Sequence[float], atr_abs: float) -> Tuple[List[List[float]], List[List[float]]]:
    """Return (long_lots, short_lots); lot = [entry_price, size_contracts, bar_index]."""
    longs: List[List[float]] = []
    shorts: List[List[float]] = []
    atr_abs = max(atr_abs, 1e-12)
    for i in range(1, len(closed)):
        d = oi[i] - oi[i - 1]
        if d == 0:
            continue
        c = closed[i]
        vol = _g(c, "volume")
        bdom = (_g(c, "taker_buy_volume") / vol) if vol > 0 else 0.5
        ret_atr = _clip((_g(c, "close") - _g(closed[i - 1], "close")) / atr_abs, -1.0, 1.0)
        s = _clip(0.6 * (2.0 * bdom - 1.0) + 0.4 * ret_atr, -1.0, 1.0)
        ls = 0.5 * (1.0 + s)
        p = (_g(c, "high") + _g(c, "low") + _g(c, "close")) / 3.0
        if d > 0:
            longs.append([p, d * ls, float(i)])
            shorts.append([p, d * (1.0 - ls), float(i)])
        else:
            amt = -d
            _consume(longs, amt * (1.0 - ls), True)
            _consume(shorts, amt * ls, False)
    return longs, shorts


def pain_snapshot(
    longs: List[List[float]], shorts: List[List[float]], price: float, atr_abs: float, last_idx: int, oi_now: float, halflife: float
) -> Dict[str, float]:
    """Intensitas posisi terjebak (relatif terhadap OI) + centroid biaya sisi yang terjebak."""
    atr_abs = max(atr_abs, 1e-12)
    oi_now = max(oi_now, 1e-12)
    out = {"pain_long": 0.0, "pain_short": 0.0, "mass_long": 0.0, "mass_short": 0.0, "cent_long": 0.0, "cent_short": 0.0}
    sw_l = sw_s = 0.0
    for p, sz, idx in longs:
        if p > price:
            w = sz * (0.5 ** ((last_idx - idx) / halflife))
            out["mass_long"] += w
            out["pain_long"] += w * min((p - price) / atr_abs, 4.0)
            out["cent_long"] += w * p
            sw_l += w
    for p, sz, idx in shorts:
        if p < price:
            w = sz * (0.5 ** ((last_idx - idx) / halflife))
            out["mass_short"] += w
            out["pain_short"] += w * min((price - p) / atr_abs, 4.0)
            out["cent_short"] += w * p
            sw_s += w
    out["cent_long"] = out["cent_long"] / sw_l if sw_l > 0 else 0.0
    out["cent_short"] = out["cent_short"] / sw_s if sw_s > 0 else 0.0
    for k in ("pain_long", "pain_short", "mass_long", "mass_short"):
        out[k] /= oi_now
    return out


# ------------------------------------------------------------------ evaluator
def evaluate_pain_map(
    symbol: str,
    candles: List[Any],
    oi_series: Sequence[Tuple[int, float]],
    live_price: float,
    min_rr: float = 1.8,
    rt_fee_rate: float = 0.0010,
    btc_candles: Optional[List[Any]] = None,
    funding_info: Optional[Dict[str, float]] = None,
    params: Optional[Dict[str, float]] = None,
) -> Optional[Dict[str, Any]]:
    P = dict(PAIN_PARAMS)
    if params:
        P.update(params)

    if not candles or live_price <= 0:
        return None
    closed_all = candles[:-1] if not getattr(candles[-1], "is_closed", False) else list(candles)
    closed, oi = align_oi(closed_all, oi_series)
    n = len(closed)
    if n < int(P["min_bars"]):
        return None

    highs = [_g(c, "high") for c in closed]
    lows = [_g(c, "low") for c in closed]
    opens = [_g(c, "open") for c in closed]
    closes = [_g(c, "close") for c in closed]
    vols = [_g(c, "volume") for c in closed]
    last = n - 1
    c_time = int(closed[last].time)

    atr14 = _atr(highs, lows, closes, 14)
    if atr14 <= 0:
        return None
    atr_pct = atr14 / live_price * 100.0
    if atr_pct < P["atr_pct_min"] or atr_pct > P["atr_pct_max"]:
        return None

    fee_unit = live_price * rt_fee_rate
    vol_sma = sum(vols[-21:-1]) / 20.0 if n >= 21 else 0.0
    if vol_sma <= 0:
        return None

    # BTC shock context (satu bar closed terakhir BTC)
    btc_ret = 0.0
    if btc_candles and len(btc_candles) >= 3:
        bc = btc_candles[:-1] if not getattr(btc_candles[-1], "is_closed", False) else btc_candles
        if len(bc) >= 2 and _g(bc[-2], "close") > 0:
            btc_ret = (_g(bc[-1], "close") / _g(bc[-2], "close") - 1.0) * 100.0

    # statistik OI per bar (persen)
    d_pct = [(oi[i] - oi[i - 1]) / oi[i - 1] * 100.0 for i in range(1, n)]  # index j -> bar j+1
    hist = d_pct[-97:-1] if len(d_pct) >= 60 else d_pct[:-1]
    if len(hist) < 30:
        return None
    mu = sum(hist) / len(hist)
    sd = math.sqrt(sum((x - mu) ** 2 for x in hist) / len(hist)) or 1e-9

    K = int(P["a_k"])
    atr_pre = _atr(highs[:-K], lows[:-K], closes[:-K], 14) or atr14
    ema20 = _ema_last(closes[-60:], 20)
    cur = closes[last]
    bdom_last = (_g(closed[last], "taker_buy_volume") / vols[last]) if vols[last] > 0 else 0.5
    vol_ratio_last = vols[last] / vol_sma

    f_rate = float((funding_info or {}).get("funding_rate", (funding_info or {}).get("rate", 0.0)) or 0.0)

    # ============================ Setup A : Cascade Exhaustion ============================
    win = range(last - K + 1, last + 1)
    oi_k_drop = (oi[last] - oi[last - K]) / oi[last - K] * 100.0
    min_z = min((d_pct[b - 1] - mu) / sd for b in win)
    oi_pre = oi[last - K]
    oi_floor48 = min(oi[max(0, last - K - 48): last - K + 1])
    crowded_before = (oi_pre / oi_floor48) if oi_floor48 > 0 else 1.0
    oi_flush = (min_z <= -P["a_oi_z"]) or (oi_k_drop <= -P["a_oi_sum_drop_pct"])
    vmax = max(vols[b] for b in win) / vol_sma
    rng_last = highs[last] - lows[last]

    if P["a_enabled"] >= 1.0 and oi_flush and vmax >= P["a_vol_climax"] and rng_last > 0 and crowded_before >= 1.004:
        lo_i = min(win, key=lambda b: lows[b])
        hi_i = max(win, key=lambda b: highs[b])
        # --- LONG reversal (flush ke bawah) ---
        hi_ref_i = max(range(max(0, last - K - 3), last + 1), key=lambda b: highs[b])
        hi_ref = highs[hi_ref_i]
        leg_dn = hi_ref - lows[lo_i]
        pos_in_rng = (closes[last] - lows[last]) / rng_last
        if (
            hi_ref_i < lo_i
            and leg_dn >= P["a_leg_atr"] * atr_pre
            and pos_in_rng >= P["a_close_pos"]
            and bdom_last >= P["a_bdom"]
            and closes[last] > lows[lo_i] + 0.35 * atr_pre
            and (hi_ref - live_price) >= P["a_room_atr"] * atr_pre
            and btc_ret > -P["btc_shock_pct"]
        ):
            sl_price = lows[lo_i] - P["a_sl_buf_atr"] * atr_pre
            sl_dist = max(live_price - sl_price, live_price * 0.0045)
            tp_price = lows[lo_i] + P["a_retrace"] * leg_dn
            net_sl = sl_dist + fee_unit
            net_rr = ((tp_price - live_price) - fee_unit) / max(1e-9, net_sl)
            if net_rr >= min(min_rr, P["a_min_rr"]) and tp_price > live_price:
                score = _score_a(min_z, vmax, leg_dn / atr_pre, bdom_last, crowded_before, f_rate, True)
                return _pack(symbol, "LONG", live_price, sl_dist, tp_price, net_sl, net_rr, c_time, False,
                             "PAIN A: Long-Flush Reversal", score, P,
                             f"Cascade LONG dibersihkan: OI {oi_k_drop:+.2f}% (z {min_z:.1f}), leg {leg_dn/atr_pre:.1f}ATR, "
                             f"vol {vmax:.1f}x, close {pos_in_rng*100:.0f}% range, BuyDom {bdom_last*100:.0f}% → rebound {P['a_retrace']*100:.0f}% leg (Net 1:{net_rr:.2f})", 2)
        # --- SHORT reversal (flush ke atas / short squeeze habis) ---
        lo_ref_i = min(range(max(0, last - K - 3), last + 1), key=lambda b: lows[b])
        lo_ref = lows[lo_ref_i]
        leg_up = highs[hi_i] - lo_ref
        if (
            lo_ref_i < hi_i
            and leg_up >= P["a_leg_atr"] * atr_pre
            and pos_in_rng <= (1.0 - P["a_close_pos"])
            and bdom_last <= (1.0 - P["a_bdom"])
            and closes[last] < highs[hi_i] - 0.35 * atr_pre
            and (live_price - lo_ref) >= P["a_room_atr"] * atr_pre
            and btc_ret < P["btc_shock_pct"]
        ):
            sl_price = highs[hi_i] + P["a_sl_buf_atr"] * atr_pre
            sl_dist = max(sl_price - live_price, live_price * 0.0045)
            tp_price = highs[hi_i] - P["a_retrace"] * leg_up
            net_sl = sl_dist + fee_unit
            net_rr = ((live_price - tp_price) - fee_unit) / max(1e-9, net_sl)
            if net_rr >= min(min_rr, P["a_min_rr"]) and tp_price < live_price:
                score = _score_a(min_z, vmax, leg_up / atr_pre, 1.0 - bdom_last, crowded_before, f_rate, False)
                return _pack(symbol, "SHORT", live_price, sl_dist, tp_price, net_sl, net_rr, c_time, False,
                             "PAIN A: Short-Flush Reversal", score, P,
                             f"Cascade SHORT dibersihkan: OI {oi_k_drop:+.2f}% (z {min_z:.1f}), leg {leg_up/atr_pre:.1f}ATR, "
                             f"vol {vmax:.1f}x, close {pos_in_rng*100:.0f}% range, SellDom {(1-bdom_last)*100:.0f}% → fade {P['a_retrace']*100:.0f}% leg (Net 1:{net_rr:.2f})", 2)

    # ============================ Setup B : Squeeze Fuel ============================
    L = int(P["b_break_lookback"])
    if n > L + 3:
        longs, shorts = build_ledger(closed, oi, atr14)
        snap = pain_snapshot(longs, shorts, cur, atr14, last, oi[last], P["halflife_bars"])
        oi_2 = (oi[last] - oi[last - 2]) / oi[last - 2] * 100.0
        prior_hi = max(highs[last - L: last])
        prior_lo = min(lows[last - L: last])
        ext = (cur - ema20) / atr14
        # LONG: short terjebak -> squeeze ke atas
        if (
            snap["pain_short"] >= P["b_pain_min"]
            and cur > prior_hi
            and oi_2 <= P["b_oi_2bar_max_pct"]
            and bdom_last >= P["b_bdom"]
            and vol_ratio_last >= P["b_vol"]
            and ext <= P["b_ext_atr"]
            and btc_ret > -P["btc_shock_pct"]
        ):
            sl_price = min(lows[last - 2: last + 1]) - P["b_sl_buf_atr"] * atr14
            sl_dist = max(live_price - sl_price, live_price * 0.0055)
            net_sl = sl_dist + fee_unit
            rr = max(min_rr, P["b_rr"])
            tp_price = live_price + net_sl * rr + fee_unit
            score = _score_b(snap["pain_short"], vol_ratio_last, bdom_last, oi_2, f_rate, True)
            return _pack(symbol, "LONG", live_price, sl_dist, tp_price, net_sl, rr, c_time, True,
                         "PAIN B: Short-Squeeze Fuel", score, P,
                         f"Short terjebak (pain {snap['pain_short']*100:.2f}%, cost ${snap['cent_short']:.4f}) + break high {L} bar, "
                         f"OI2bar {oi_2:+.2f}% (covering), vol {vol_ratio_last:.1f}x, BuyDom {bdom_last*100:.0f}% (Net 1:{rr:.2f})", 3)
        # SHORT: long terjebak -> squeeze ke bawah
        if (
            snap["pain_long"] >= P["b_pain_min"]
            and cur < prior_lo
            and oi_2 <= P["b_oi_2bar_max_pct"]
            and bdom_last <= (1.0 - P["b_bdom"])
            and vol_ratio_last >= P["b_vol"]
            and -ext <= P["b_ext_atr"]
            and btc_ret < P["btc_shock_pct"]
        ):
            sl_price = max(highs[last - 2: last + 1]) + P["b_sl_buf_atr"] * atr14
            sl_dist = max(sl_price - live_price, live_price * 0.0055)
            net_sl = sl_dist + fee_unit
            rr = max(min_rr, P["b_rr"])
            tp_price = live_price - net_sl * rr - fee_unit
            score = _score_b(snap["pain_long"], vol_ratio_last, 1.0 - bdom_last, oi_2, f_rate, False)
            return _pack(symbol, "SHORT", live_price, sl_dist, tp_price, net_sl, rr, c_time, True,
                         "PAIN B: Long-Squeeze Fuel", score, P,
                         f"Long terjebak (pain {snap['pain_long']*100:.2f}%, cost ${snap['cent_long']:.4f}) + break low {L} bar, "
                         f"OI2bar {oi_2:+.2f}% (covering), vol {vol_ratio_last:.1f}x, SellDom {(1-bdom_last)*100:.0f}% (Net 1:{rr:.2f})", 3)

    return None


# ------------------------------------------------------------------ scoring / packing
def _score_a(min_z: float, vmax: float, leg_atr: float, flow: float, crowded: float, f_rate: float, is_long: bool) -> int:
    s = 55.0
    s += _clip((-min_z - 2.0) * 4.0, 0.0, 10.0)
    s += _clip((vmax - 1.9) * 5.0, 0.0, 10.0)
    s += _clip((leg_atr - 2.2) * 4.0, 0.0, 8.0)
    s += _clip((flow - 0.52) * 60.0, 0.0, 8.0)
    s += _clip((crowded - 1.004) * 400.0, 0.0, 6.0)
    # funding mendukung reversal: LONG saat funding negatif / SHORT saat funding positif
    fr = f_rate * (-1.0 if is_long else 1.0)
    s += _clip(fr * 20000.0, -3.0, 5.0)
    return int(_clip(s, 40.0, 97.0))


def _score_b(pain: float, vol_ratio: float, flow: float, oi_2: float, f_rate: float, is_long: bool) -> int:
    s = 52.0
    s += _clip((pain - 0.010) * 800.0, 0.0, 14.0)
    s += _clip((vol_ratio - 1.25) * 8.0, 0.0, 8.0)
    s += _clip((flow - 0.55) * 60.0, 0.0, 8.0)
    s += _clip(-oi_2 * 6.0, 0.0, 6.0)
    fr = f_rate * (-1.0 if is_long else 1.0)
    s += _clip(fr * 15000.0, -3.0, 4.0)
    return int(_clip(s, 40.0, 95.0))


def _pack(symbol: str, direction: str, live_price: float, sl_dist: float, tp_price: float, net_sl: float,
          net_rr: float, c_time: int, trailing: bool, label: str, score: int, P: Dict[str, float],
          reason: str, setup_no: int) -> Dict[str, Any]:
    is_long = direction == "LONG"
    sl_price = live_price - sl_dist if is_long else live_price + sl_dist
    tier = 1.2 if score >= 80 else (0.85 if score < 62 else 1.0)
    return {
        "symbol": symbol,
        "direction": direction,
        "entry_price": live_price,
        "stop_loss": _round_price(sl_price),
        "take_profit": _round_price(tp_price),
        "sl_dist": sl_dist,
        "net_sl_dist": net_sl,
        "net_rr": round(net_rr, 2),
        "candle_time": c_time,
        "trailing_enabled": trailing,
        "custom_step_label": label,
        "confidence_score": score,
        "risk_tier_multiplier": tier,
        "time_stop_seconds": int(P["time_stop_bars_a" if setup_no == 2 else "time_stop_bars_b"]) * 900,
        "pain_setup": setup_no,
        "reason": reason,
    }
