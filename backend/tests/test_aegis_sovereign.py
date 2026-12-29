from app.models.schemas import Candle
from app.analysis.aegis_sovereign_engine import evaluate_aegis_sovereign
from app.analysis.arena_backtest_engine import _simulate_position_on_bar


def _make_btc_4h(direction: str = "BULL", n: int = 80):
    candles = []
    p = 90000.0
    t = 1700000000
    for i in range(n):
        if direction == "BULL":
            step = 420.0 if i % 4 != 0 else -120.0
        elif direction == "BEAR":
            step = -420.0 if i % 4 != 0 else 120.0
        else:
            step = 60.0 if i % 2 == 0 else -60.0
        o = p
        c = p + step
        hi = max(o, c) + 180.0
        lo = min(o, c) - 180.0
        candles.append(Candle(time=t + i * 14400, open=o, high=hi, low=lo, close=c, volume=5000.0, taker_buy_volume=2600.0, is_closed=True))
        p = c
    return candles


def _make_1h_pullback_rebound(direction: str = "LONG", absorb_close: bool = True):
    candles = []
    p = 100.0
    t = 1700000000
    # 60 bars establishing realistic zig-zag 1H EMA20/EMA50 trend with >0.5% ATR
    for i in range(60):
        base = 0.85 if i % 3 != 0 else -0.35
        step = base if direction == "LONG" else -base
        o = p
        c = p + step
        hi = max(o, c) + 0.55
        lo = min(o, c) - 0.55
        candles.append(Candle(time=t + i * 3600, open=o, high=hi, low=lo, close=c, volume=1000.0, taker_buy_volume=550.0, is_closed=True))
        p = c
    # Sharp 3-bar counter-trend pullback so RSI(7) drops <= 33 (or rises >= 67)
    for k in range(3):
        step = -2.20 if direction == "LONG" else 2.20
        o = p
        c = p + step
        hi = max(o, c) + 0.35
        lo = min(o, c) - 0.35
        candles.append(Candle(time=t + (60 + k) * 3600, open=o, high=hi, low=lo, close=c, volume=1400.0, taker_buy_volume=600.0, is_closed=True))
        p = c
    # Final bar: absorption reversal (or continuation if absorb_close=False)
    o = p
    if absorb_close:
        step = 1.60 if direction == "LONG" else -1.60
    else:
        step = -0.80 if direction == "LONG" else 0.80
    c = p + step
    hi = max(o, c) + 0.30
    lo = min(o, c) - 0.30
    candles.append(Candle(time=t + 63 * 3600, open=o, high=hi, low=lo, close=c, volume=1500.0, taker_buy_volume=900.0, is_closed=True))
    return candles


def test_aegis_sovereign_long_and_short_signals():
    btc_bull = _make_btc_4h("BULL")
    c1h_long = _make_1h_pullback_rebound("LONG", absorb_close=True)
    sig_l = evaluate_aegis_sovereign("SOLUSDT", c1h_long, btc_bull, live_price=c1h_long[-1].close)
    assert sig_l is not None
    assert sig_l["direction"] == "LONG"
    assert sig_l["entry_price"] < c1h_long[-1].close  # Smart Maker LIMIT pullback
    assert sig_l["partial_tp_frac"] == 0.60
    assert sig_l["post_partial_sl_r"] == -0.40
    assert sig_l["limit_ttl_seconds"] == 7200

    btc_bear = _make_btc_4h("BEAR")
    c1h_short = _make_1h_pullback_rebound("SHORT", absorb_close=True)
    sig_s = evaluate_aegis_sovereign("SOLUSDT", c1h_short, btc_bear, live_price=c1h_short[-1].close)
    assert sig_s is not None
    assert sig_s["direction"] == "SHORT"
    assert sig_s["entry_price"] > c1h_short[-1].close


def test_aegis_rejects_chop_and_falling_knife():
    btc_chop = _make_btc_4h("CHOP")
    c1h_long = _make_1h_pullback_rebound("LONG", absorb_close=True)
    assert evaluate_aegis_sovereign("SOLUSDT", c1h_long, btc_chop) is None

    btc_bull = _make_btc_4h("BULL")
    c1h_knife = _make_1h_pullback_rebound("LONG", absorb_close=False)
    assert evaluate_aegis_sovereign("SOLUSDT", c1h_knife, btc_bull) is None


def test_breathing_lock_guarantees_net_win_even_on_runner_sl():
    """Verify Breathing-Lock: 60% banked @ +0.55R + remaining 40% stopped at -0.40R is STILL net positive!"""
    pos = {
        "id": "t1", "symbol": "SOLUSDT", "side": "LONG", "timeframe": "15m",
        "status": "FILLED", "entry_price": 100.0, "stop_loss": 96.0, "take_profit": 114.0,
        "init_sl_dist": 4.0, "qty": 10.0, "orig_qty": 10.0, "margin": 100.0, "orig_margin": 100.0,
        "leverage": 10, "partial_tp_done": False, "be_moved": False, "trailing_enabled": True,
        "trailing_active": False, "partial_tp_frac": 0.60, "post_partial_sl_r": -0.40,
        "trail_start_r": 1.8, "trail_mult": 1.2, "opened_at": 1700000000,
    }
    cfg = {"partial_tp_enabled": True, "partial_tp_r": 0.55, "auto_be_enabled": False}
    # Bar 1 hits +0.55R (102.20) -> triggers 60% partial TP and moves SL to 100 - 0.40*4 = 98.40
    bar1 = Candle(time=1700000900, open=100.0, high=102.5, low=99.5, close=101.5, volume=1000.0, taker_buy_volume=600.0, is_closed=True)
    res1 = _simulate_position_on_bar(pos, bar1, cfg, "LIMIT")
    assert res1 is None
    assert pos["partial_tp_done"] is True
    assert abs(pos["stop_loss"] - 98.40) < 0.01

    # Bar 2 drops straight through Breathing-Lock SL (98.40) -> worst-case runner stop-out
    bar2 = Candle(time=1700001800, open=101.0, high=101.2, low=98.0, close=98.2, volume=1000.0, taker_buy_volume=400.0, is_closed=True)
    res2 = _simulate_position_on_bar(pos, bar2, cfg, "LIMIT")
    assert res2 is not None
    # Net PnL MUST still be positive (+0.60*2.20 - 0.40*1.60 - fees > 0)!
    assert res2["realized_pnl"] > 0.0
