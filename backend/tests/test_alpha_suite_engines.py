"""Unit & integration tests for Bots #32, #33, #34 (Alpha Suite Engines)."""

from types import SimpleNamespace
from typing import List

from app.analysis.alpha_suite_engines import (
    evaluate_apex_regime_rider,
    evaluate_leader_laggard_batch,
    evaluate_spot_led_alpha,
)
from app.services.bot_arena_service import BOT_TEMPLATES, BotArenaService


def _mk_candle(
    t: int,
    o: float,
    h: float,
    l: float,
    c: float,
    v: float = 1000.0,
    buy_dom: float = 0.50,
    is_closed: bool = True,
):
    return SimpleNamespace(
        time=t,
        open=o,
        high=h,
        low=l,
        close=c,
        volume=v,
        taker_buy_volume=v * buy_dom,
        is_closed=is_closed,
    )


def _wave_candles(
    n: int,
    start: float,
    up_step: float,
    down_step: float,
    interval_sec: int = 900,
    base_time: int = 1700000000,
    vol: float = 1000.0,
    amp: float = 0.004,
) -> List[SimpleNamespace]:
    """Generates realistic 2-up / 1-down (or 2-down / 1-up) oscillating candles with realistic RSI."""
    out = []
    price = start
    for i in range(n):
        step = down_step if (i % 3 == 1) else up_step
        o = price
        c = price * (1.0 + step)
        hi = max(o, c) * (1.0 + amp)
        lo = min(o, c) * (1.0 - amp)
        bdom = 0.58 if c >= o else 0.43
        out.append(_mk_candle(base_time + i * interval_sec, o, hi, lo, c, vol, bdom))
        price = c
    return out


# =====================================================================
# 1. SPOT-LED ALPHA TESTS (Bot #32)
# =====================================================================
def test_spot_led_breakout_long_triggers_when_spot_leads_and_perp_cool():
    base_t = 1700000000
    fut = _wave_candles(60, start=100.0, up_step=0.0020, down_step=-0.0022, base_time=base_t, vol=1000.0, amp=0.004)
    spot = []
    for i, fc in enumerate(fut):
        s_mult = 1.0003  # Perp trades at -0.03% discount to Spot (cool perp)
        bdom = 0.64 if i >= 54 else (0.55 if fc.close >= fc.open else 0.46)
        spot.append(
            _mk_candle(
                fc.time,
                fc.open * s_mult,
                fc.high * s_mult,
                fc.low * s_mult,
                fc.close * s_mult,
                1000.0,
                bdom,
            )
        )

    prev_h = max(c.high for c in fut[-13:-1])
    last_t = fut[-1].time
    fut[-1] = _mk_candle(last_t, prev_h * 0.996, prev_h * 1.009, prev_h * 0.994, prev_h * 1.006, 1750.0, 0.62)
    spot[-1] = _mk_candle(
        last_t,
        prev_h * 0.9965,
        prev_h * 1.0095,
        prev_h * 0.9945,
        prev_h * 1.0064,
        2400.0,  # 2.4x Spot volume spike
        0.72,    # 72% Spot taker buy
    )
    htf_1h = _wave_candles(70, start=90.0, up_step=0.0040, down_step=-0.0025, interval_sec=3600)

    sig = evaluate_spot_led_alpha(
        symbol="SOLUSDT",
        fut_candles=fut,
        spot_candles=spot,
        htf_1h_candles=htf_1h,
        live_price=fut[-1].close,
        funding_info={"funding_rate_pct": 0.005},
        min_rr=2.1,
    )
    assert sig is not None
    assert sig["direction"] == "LONG"
    assert sig["trailing_enabled"] is True
    assert sig["three_stage_exit"] is True
    assert sig["take_profit"] > sig["entry_price"] > sig["stop_loss"]
    assert "Spot-Led LONG" in sig["reason"]


def test_spot_led_perp_fomo_trap_short_triggers_on_high_basis_and_spot_selling():
    base_t = 1700000000
    fut = _wave_candles(60, start=100.0, up_step=0.0036, down_step=-0.0018, base_time=base_t, vol=1000.0, amp=0.004)
    spot = []
    for i, fc in enumerate(fut):
        if i >= 54:
            s_mult = 0.9988  # Fut > Spot by +0.12% (overheated Perp premium)
            bdom = 0.34
        else:
            s_mult = 1.0000
            bdom = 0.54
        spot.append(_mk_candle(fc.time, fc.open * s_mult, fc.high * s_mult, fc.low * s_mult, fc.close * s_mult, 1200.0, bdom))

    c_prev = fut[-2]
    fut[-1] = _mk_candle(fut[-1].time, c_prev.close * 1.012, c_prev.close * 1.016, c_prev.close * 1.004, c_prev.close * 1.007, 1500.0, 0.44)
    spot[-1] = _mk_candle(spot[-1].time, fut[-1].open * 0.9988, fut[-1].high * 0.9988, fut[-1].low * 0.9988, fut[-1].close * 0.9988, 1700.0, 0.32)

    sig = evaluate_spot_led_alpha(
        symbol="ETHUSDT",
        fut_candles=fut,
        spot_candles=spot,
        htf_1h_candles=None,
        live_price=fut[-1].close,
        funding_info={"funding_rate_pct": 0.025},
        min_rr=2.1,
    )
    assert sig is not None
    assert sig["direction"] == "SHORT"
    assert sig["stop_loss"] > sig["entry_price"] > sig["take_profit"]
    assert "Perp-FOMO Trap SHORT" in sig["reason"]


# =====================================================================
# 2. LEADER-LAGGARD ROTATOR TESTS (Bot #33)
# =====================================================================
def test_leader_laggard_selects_top_leaders_in_btc_bull_regime():
    btc_1h = _wave_candles(70, start=80000.0, up_step=0.0038, down_step=-0.0022, interval_sec=3600)
    btc_15m = _wave_candles(60, start=90000.0, up_step=0.0020, down_step=-0.0014, interval_sec=900)

    # SOL clearly outperforms BTC with healthy RSI (~60-68), ADA lags behind
    sol_15m = _wave_candles(60, start=150.0, up_step=0.0055, down_step=-0.0035, interval_sec=900, vol=1000.0)
    sol_15m[-1] = _mk_candle(
        sol_15m[-1].time,
        sol_15m[-2].close,
        sol_15m[-2].close * 1.0085,
        sol_15m[-2].close * 0.9980,
        sol_15m[-2].close * 1.0065,
        1650.0,
        0.64,
    )
    ada_15m = _wave_candles(60, start=0.80, up_step=0.0010, down_step=-0.0030, interval_sec=900, vol=1000.0)

    picks = evaluate_leader_laggard_batch(
        btc_15m_candles=btc_15m,
        btc_1h_candles=btc_1h,
        candles_15m_map={"SOLUSDT": sol_15m, "ADAUSDT": ada_15m},
        prices_map={"SOLUSDT": sol_15m[-1].close, "ADAUSDT": ada_15m[-1].close},
        funding_map={"SOLUSDT": {"funding_rate_pct": 0.01}, "ADAUSDT": {"funding_rate_pct": 0.01}},
        top_k=2,
    )
    assert len(picks) == 1
    sym, _, sig = picks[0]
    assert sym == "SOLUSDT"
    assert sig["direction"] == "LONG"
    assert "RS Leader LONG" in sig["reason"]


def test_leader_laggard_selects_weakest_laggard_in_btc_bear_regime():
    btc_1h = _wave_candles(70, start=95000.0, up_step=-0.0038, down_step=0.0022, interval_sec=3600)
    btc_15m = _wave_candles(60, start=88000.0, up_step=-0.0020, down_step=0.0014, interval_sec=900)

    # DOGE collapses much harder than BTC; ETH holds relative strength
    doge_15m = _wave_candles(60, start=0.30, up_step=-0.0055, down_step=0.0035, interval_sec=900, vol=1000.0)
    doge_15m[-1] = _mk_candle(
        doge_15m[-1].time,
        doge_15m[-2].close,
        doge_15m[-2].close * 1.0020,
        doge_15m[-2].close * 0.9915,
        doge_15m[-2].close * 0.9935,
        1700.0,
        0.36,
    )
    eth_15m = _wave_candles(60, start=3000.0, up_step=0.0018, down_step=-0.0012, interval_sec=900, vol=1000.0)

    picks = evaluate_leader_laggard_batch(
        btc_15m_candles=btc_15m,
        btc_1h_candles=btc_1h,
        candles_15m_map={"DOGEUSDT": doge_15m, "ETHUSDT": eth_15m},
        prices_map={"DOGEUSDT": doge_15m[-1].close, "ETHUSDT": eth_15m[-1].close},
        funding_map={"DOGEUSDT": {"funding_rate_pct": -0.01}},
        top_k=2,
    )
    assert len(picks) == 1
    sym, _, sig = picks[0]
    assert sym == "DOGEUSDT"
    assert sig["direction"] == "SHORT"
    assert "RS Laggard SHORT" in sig["reason"]


def test_leader_laggard_stands_flat_in_btc_chop():
    btc_1h = _wave_candles(70, start=80000.0, up_step=0.0038, down_step=-0.0022, interval_sec=3600)
    btc_15m = _wave_candles(60, start=90000.0, up_step=-0.0022, down_step=0.0014, interval_sec=900)
    sol_15m = _wave_candles(60, start=150.0, up_step=0.0055, down_step=-0.0035, interval_sec=900)

    picks = evaluate_leader_laggard_batch(
        btc_15m_candles=btc_15m,
        btc_1h_candles=btc_1h,
        candles_15m_map={"SOLUSDT": sol_15m},
        prices_map={"SOLUSDT": sol_15m[-1].close},
    )
    assert picks == []


# =====================================================================
# 3. APEX REGIME RIDER TESTS (Bot #34)
# =====================================================================
def test_apex_regime_rider_squeeze_release_long_with_runner_exit():
    htf_1h = _wave_candles(70, start=80.0, up_step=0.0040, down_step=-0.0022, interval_sec=3600)
    c15 = []
    price = 100.0
    base_t = 1700000000
    for i in range(75):
        if i < 58:
            # Healthy wavy uptrend establishing Cardwell bull range (RSI ~50-65) with wide BB earlier
            step = -0.0055 if (i % 3 == 1) else 0.0060
            amp = 0.005
            vol = 1000.0
            bdom = 0.58 if step > 0 else 0.44
        elif i < 74:
            # Tight BB volatility compression holding above EMA20/EMA50 with RSI cooling to ~55
            step = -0.0012 if (i % 2 == 1) else 0.0013
            amp = 0.0018
            vol = 750.0
            bdom = 0.52
        else:
            # Squeeze release breakout bar!
            step = 0.0105
            amp = 0.003
            vol = 1950.0
            bdom = 0.68
        o = price
        c = price * (1.0 + step)
        hi = max(o, c) * (1.0 + amp)
        lo = min(o, c) * (1.0 - amp)
        c15.append(_mk_candle(base_t + i * 900, o, hi, lo, c, vol, bdom))
        price = c

    sig = evaluate_apex_regime_rider(
        symbol="SUIUSDT",
        candles_15m=c15,
        htf_1h_candles=htf_1h,
        live_price=c15[-1].close,
        min_rr=2.5,
    )
    assert sig is not None
    assert sig["direction"] == "LONG"
    assert sig["trailing_enabled"] is True
    assert sig["three_stage_exit"] is True
    rr_approx = (sig["take_profit"] - sig["entry_price"]) / sig["net_sl_dist"]
    assert rr_approx >= 4.0


# =====================================================================
# 4. ARENA REGISTRATION & COMPATIBILITY TEST
# =====================================================================
def test_all_three_new_bots_registered_in_arena():
    for bot_id in ("spot_led_alpha", "leader_laggard", "apex_regime_rider"):
        assert bot_id in BOT_TEMPLATES
        tpl = BOT_TEMPLATES[bot_id]
        assert tpl["accent"] in ("emerald", "amber", "cyan", "rose", "violet")
        assert tpl["default_config"]["timeframe"] == "15m"

    svc = BotArenaService()
    assert len(svc.bots) >= 34
    for bot_id in ("spot_led_alpha", "leader_laggard", "apex_regime_rider"):
        assert bot_id in svc.bots
        _, label = svc._compute_effective_risk_pct(svc.bots[bot_id])
        assert label != "Turbo Fixed"
