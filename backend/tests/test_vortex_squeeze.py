"""Unit & integration tests for VORTEX SQUEEZE CHOP 70% (Dedicated Sideways/MACRO_CHOP Specialist)."""

from app.models.schemas import Candle
from app.analysis.vortex_squeeze_engine import evaluate_vortex_squeeze
from app.services.bot_arena_service import BOT_TEMPLATES, BotArenaService


def _make_btc_4h(regime: str = "CHOP", n: int = 80):
    candles = []
    p = 90000.0
    t = 1700000000
    for i in range(n):
        if regime == "BULL":
            step = 450.0 if i % 4 != 0 else -120.0
        elif regime == "BEAR":
            step = -450.0 if i % 4 != 0 else 120.0
        else:
            step = 55.0 if i % 2 == 0 else -55.0
        o = p
        c = p + step
        candles.append(
            Candle(
                time=t + i * 14400,
                open=o,
                high=max(o, c) + 180.0,
                low=min(o, c) - 180.0,
                close=c,
                volume=5000.0,
                taker_buy_volume=2500.0,
                is_closed=True,
            )
        )
        p = c
    return candles


def _make_coin_4h(direction: str = "LONG", n: int = 65):
    candles = []
    p = 100.0
    t = 1700000000
    for i in range(n):
        step = 0.65 if direction == "LONG" else -0.65
        o = p
        c = p + step
        candles.append(
            Candle(
                time=t + i * 14400,
                open=o,
                high=max(o, c) + 0.4,
                low=min(o, c) - 0.4,
                close=c,
                volume=4000.0,
                taker_buy_volume=2200.0,
                is_closed=True,
            )
        )
        p = c
    return candles


def _make_1h_coil_breakout(direction: str = "LONG", strong_body: bool = True):
    candles = []
    p = 100.0
    t = 1700000000
    # Bars 0..74: wide volatility swing so 72h BB-Width history has high upper range
    for i in range(75):
        if i < 55:
            # Wide oscillation around gradual trend so EMA20 > EMA50 (LONG) or < (SHORT)
            drift = 0.20 if direction == "LONG" else -0.20
            swing = 2.8 if (i % 4 < 2) else -2.8
            step = drift + swing
            hi_pad, lo_pad = 0.8, 0.8
        else:
            # Bars 55..74: tight volatility coil (BBW compresses into bottom 40%!)
            drift = 0.04 if direction == "LONG" else -0.04
            swing = 0.12 if (i % 2 == 0) else -0.12
            step = drift + swing
            hi_pad, lo_pad = 0.45, 0.45
        o = p
        c = p + step
        candles.append(
            Candle(
                time=t + i * 3600,
                open=o,
                high=max(o, c) + hi_pad,
                low=min(o, c) - lo_pad,
                close=c,
                volume=1000.0,
                taker_buy_volume=520.0,
                is_closed=True,
            )
        )
        p = c

    # Final bar 75: decisive 16h breakout with 1.8x volume expansion
    o = p
    if direction == "LONG":
        c = max(x.high for x in candles[-16:]) + 1.2
        hi = c + (0.2 if strong_body else 4.0)
        lo = o - 0.15
    else:
        c = min(x.low for x in candles[-16:]) - 1.2
        lo = c - (0.2 if strong_body else 4.0)
        hi = o + 0.15
    candles.append(
        Candle(
            time=t + 75 * 3600,
            open=o,
            high=hi,
            low=lo,
            close=c,
            volume=1800.0,
            taker_buy_volume=1100.0 if direction == "LONG" else 700.0,
            is_closed=True,
        )
    )
    return candles


def test_vortex_squeeze_fires_long_and_short_in_btc_chop():
    btc_chop = _make_btc_4h("CHOP")

    c4_l = _make_coin_4h("LONG")
    c1_l = _make_1h_coil_breakout("LONG", strong_body=True)
    sig_l = evaluate_vortex_squeeze("SOLUSDT", c1_l, c4_l, btc_chop, live_price=c1_l[-1].close)
    assert sig_l is not None
    assert sig_l["direction"] == "LONG"
    assert sig_l["entry_price"] < c1_l[-1].close  # Smart Maker LIMIT entry
    assert sig_l["partial_tp_frac"] == 0.60
    assert sig_l["post_partial_sl_r"] == -0.40
    assert sig_l["limit_ttl_seconds"] == 7200

    c4_s = _make_coin_4h("SHORT")
    c1_s = _make_1h_coil_breakout("SHORT", strong_body=True)
    sig_s = evaluate_vortex_squeeze("SOLUSDT", c1_s, c4_s, btc_chop, live_price=c1_s[-1].close)
    assert sig_s is not None
    assert sig_s["direction"] == "SHORT"
    assert sig_s["entry_price"] > c1_s[-1].close


def test_vortex_squeeze_stands_down_in_strong_btc_trend_and_rejects_weak_wick():
    c4_l = _make_coin_4h("LONG")
    c1_l = _make_1h_coil_breakout("LONG", strong_body=True)

    # 0% regime overlap with AEGIS / HYPER AEGIS: must stand down in strong BTC BULL/BEAR trend
    assert evaluate_vortex_squeeze("SOLUSDT", c1_l, c4_l, _make_btc_4h("BULL")) is None
    assert evaluate_vortex_squeeze("SOLUSDT", c1_l, c4_l, _make_btc_4h("BEAR")) is None

    # Reject shooting-star / weak-body exhaustion breakout even in BTC CHOP
    c1_weak = _make_1h_coil_breakout("LONG", strong_body=False)
    assert evaluate_vortex_squeeze("SOLUSDT", c1_weak, c4_l, _make_btc_4h("CHOP")) is None


def test_vortex_squeeze_registered_in_arena():
    assert "vortex_squeeze" in BOT_TEMPLATES
    cfg = BOT_TEMPLATES["vortex_squeeze"]["default_config"]
    assert cfg["order_type"] == "LIMIT"
    assert cfg["partial_tp_r"] == 0.55
    assert cfg["min_rr"] == 3.5
    svc = BotArenaService()
    assert len(svc.bots) == len(BOT_TEMPLATES) == 10
    assert "vortex_squeeze" in svc.bots
    _, lbl = svc._compute_effective_risk_pct(svc.bots["vortex_squeeze"])
    assert lbl == "Vortex Chop 70%"
