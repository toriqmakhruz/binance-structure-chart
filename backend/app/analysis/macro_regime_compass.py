"""
Global Macro Regime & Anti-Chop Compass (BTCUSDT 4h Closed Candles — Zero Lookahead).

Solves the #1 empirical failure mode found in our 180-day Arena stress test:
  - Prevents trend & intraday bots from firing counter-macro trades into a multi-month bear/bull trend.
  - Detects low-ADX tangled-EMA sideways/chop months (MACRO_CHOP) to veto breakout whipsaws
    or throttle pullback/structural risk automatically.
"""

from typing import Any, Dict, List, Optional, Tuple


def _closed(candles: Optional[List[Any]]) -> List[Any]:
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


def _adx(highs: List[float], lows: List[float], closes: List[float], period: int = 14) -> float:
    if len(closes) < period * 2 + 2:
        return 20.0
    trs, plus_dms, minus_dms = [], [], []
    for i in range(1, len(closes)):
        up_m = highs[i] - highs[i - 1]
        dn_m = lows[i - 1] - lows[i]
        plus_dms.append(up_m if (up_m > dn_m and up_m > 0) else 0.0)
        minus_dms.append(dn_m if (dn_m > up_m and dn_m > 0) else 0.0)
        trs.append(
            max(
                highs[i] - lows[i],
                abs(highs[i] - closes[i - 1]),
                abs(lows[i] - closes[i - 1]),
            )
        )
    if len(trs) < period * 2:
        return 20.0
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
    if not dxs:
        return 20.0
    return sum(dxs[-period:]) / min(period, len(dxs))


def classify_macro_regime(btc_4h_candles: Optional[List[Any]]) -> Dict[str, Any]:
    """
    Classifies BTC 4h Macro Regime:
      - MACRO_BULL : EMA20 > EMA50, Close > EMA50, ADX14 >= 18.5, EMA20 slope not collapsing
      - MACRO_BEAR : EMA20 < EMA50, Close < EMA50, ADX14 >= 18.5, EMA20 slope not surging up
      - MACRO_CHOP : Low ADX (< 18.5) or tangled EMAs (sideways whipsaw regime)
    """
    c4 = _closed(btc_4h_candles)
    if len(c4) < 55:
        return {"regime": "MACRO_NEUTRAL", "adx": 20.0, "ema_spread_pct": 0.0, "slope_pct": 0.0}

    closes = [float(c.close) for c in c4]
    highs = [float(c.high) for c in c4]
    lows = [float(c.low) for c in c4]

    e20 = _ema(closes, 20)
    e50 = _ema(closes, 50)
    adx_val = _adx(highs, lows, closes, 14)

    spread_pct = ((e20[-1] - e50[-1]) / max(1e-9, e50[-1])) * 100.0
    slope_pct = ((e20[-1] - e20[-7]) / max(1e-9, e20[-7])) * 100.0 if len(e20) >= 7 else 0.0

    # Tangled / low-ADX sideways chop filter
    if adx_val < 18.5 or abs(spread_pct) < 0.35:
        regime = "MACRO_CHOP"
    elif e20[-1] > e50[-1] and closes[-1] > e50[-1] and slope_pct > -0.25:
        regime = "MACRO_BULL"
    elif e20[-1] < e50[-1] and closes[-1] < e50[-1] and slope_pct < 0.25:
        regime = "MACRO_BEAR"
    else:
        regime = "MACRO_CHOP"

    return {
        "regime": regime,
        "adx": round(adx_val, 1),
        "ema_spread_pct": round(spread_pct, 2),
        "slope_pct": round(slope_pct, 2),
    }


def evaluate_macro_gate(
    direction: str,
    btc_4h_candles: Optional[List[Any]],
    mode: str = "strict_trend",
) -> Tuple[bool, float, str]:
    """
    Applies Global Macro Regime & Anti-Chop Compass to a candidate trade direction.

    Modes:
      - 'strict_trend': Breakout/Momentum bots (macro_turtle, leader_laggard, apex_regime_rider).
          Aligned -> 1.0x | Counter-Macro -> VETO | Chop -> VETO
      - 'pullback_guard': Pullback/Structural bots (smc_master, rsi_range_shift).
          Aligned -> 1.0x | Counter-Macro -> VETO | Chop -> allowed at 0.60x reduced risk
    """
    info = classify_macro_regime(btc_4h_candles)
    reg = info["regime"]
    adx_v = info["adx"]

    if reg == "MACRO_NEUTRAL":
        return True, 0.85, "MacroN/A"

    is_long = direction.upper() == "LONG"
    aligned = (is_long and reg == "MACRO_BULL") or ((not is_long) and reg == "MACRO_BEAR")
    counter = (is_long and reg == "MACRO_BEAR") or ((not is_long) and reg == "MACRO_BULL")

    if aligned:
        return True, 1.0, f"{reg}(ADX {adx_v:.0f})"

    if counter:
        return False, 0.0, f"Veto Counter-{reg}"

    # reg == "MACRO_CHOP"
    if mode == "pullback_guard":
        return True, 0.60, f"Chop 0.6x(ADX {adx_v:.0f})"
    return False, 0.0, f"Veto Chop(ADX {adx_v:.0f})"
