"""Unit & integration tests for Bot #35: TITAN SOVEREIGN High-WR Dual-Alpha Engine."""

from types import SimpleNamespace

from app.analysis.titan_sovereign_engine import evaluate_titan_sovereign
from app.services.bot_arena_service import BOT_TEMPLATES, BotArenaService


def _mk(t, o, h, l, c, v=1000.0, bdom=0.52):
    return SimpleNamespace(
        time=t, open=o, high=h, low=l, close=c, volume=v, taker_buy_volume=v * bdom, is_closed=True
    )


def _trend(n, start, step, interval=900, amp=0.004, bdom=0.55):
    out = []
    p = start
    for i in range(n):
        o = p
        c = p * (1.0 + step)
        out.append(_mk(1700000000 + i * interval, o, max(o, c) * (1 + amp), min(o, c) * (1 - amp), c, 1000.0, bdom))
        p = c
    return out


def _cardwell_reignition_15m():
    # Base oscillation near RSI ~52, then 4-bar pullback into RSI 43-47, then crisp bullish turn > 48 & > RSI_EMA9
    c15 = []
    p = 100.0
    for i in range(72):
        if i < 67:
            step = -0.0040 if (i % 2 == 1) else 0.0044
        elif i < 71:
            step = -0.0038  # Pullback drops RSI to ~44
        else:
            step = 0.0120   # Rebound lifts RSI > 52 and decisively above RSI_EMA9
        o = p
        c = p * (1.0 + step)
        bdom = 0.62 if c > o else 0.42
        c15.append(_mk(1700000000 + i * 900, o, max(o, c) * 1.003, min(o, c) * 0.997, c, 1200.0, bdom))
        p = c
    return c15


def test_titan_sovereign_fires_pullback_limit_long_in_macro_bull_and_blocks_in_macro_bear():
    c15 = _cardwell_reignition_15m()
    h1_bull = _trend(70, 80.0, 0.003, interval=3600, bdom=0.58)
    btc_15 = _trend(72, 90000.0, 0.0005, interval=900, bdom=0.54)
    btc_4h_bull = _trend(70, 75000.0, 0.005, interval=14400, bdom=0.58)
    btc_4h_bear = _trend(70, 95000.0, -0.005, interval=14400, bdom=0.42)

    sig = evaluate_titan_sovereign(
        symbol="SOLUSDT",
        candles_15m=c15,
        htf_1h_candles=h1_bull,
        btc_15m_candles=btc_15,
        btc_4h_candles=btc_4h_bull,
        live_price=c15[-1].close,
    )
    assert sig is not None
    assert sig["direction"] == "LONG"
    assert sig["entry_price"] < c15[-1].close  # Resting Smart Pullback LIMIT entry
    assert sig["take_profit"] > sig["entry_price"] > sig["stop_loss"]
    assert sig["trailing_enabled"] is True

    # Must be VETOED when BTC 4h Macro Compass is BEAR!
    sig_veto = evaluate_titan_sovereign(
        symbol="SOLUSDT",
        candles_15m=c15,
        htf_1h_candles=h1_bull,
        btc_15m_candles=btc_15,
        btc_4h_candles=btc_4h_bear,
        live_price=c15[-1].close,
    )
    assert sig_veto is None


def test_titan_sovereign_registered_as_bot_35_in_arena():
    assert "titan_sovereign" in BOT_TEMPLATES
    cfg = BOT_TEMPLATES["titan_sovereign"]["default_config"]
    assert cfg["order_type"] == "LIMIT"
    assert cfg["partial_tp_r"] == 0.85
    assert cfg["min_rr"] == 3.2
    svc = BotArenaService()
    assert len(svc.bots) == len(BOT_TEMPLATES) == 10
    assert "titan_sovereign" in svc.bots
    _, lbl = svc._compute_effective_risk_pct(svc.bots["titan_sovereign"])
    assert lbl == "Titan 60% WR"
