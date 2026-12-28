"""Regression & behavior tests for surgical refinements to pair_catchup & ensemble_committee."""

from types import SimpleNamespace
from app.services.bot_arena_service import BOT_TEMPLATES, BotArenaService


def _mk(t, o, h, l, c, v=1000.0, bdom=0.50, closed=True):
    return SimpleNamespace(
        time=t,
        open=o,
        high=h,
        low=l,
        close=c,
        volume=v,
        taker_buy_volume=v * bdom,
        is_closed=closed,
    )


def _series(n, start, step, interval=900, base_t=1700000000, amp=0.004, vol=1000.0, bdom=0.55):
    out = []
    p = start
    for i in range(n):
        o = p
        c = p * (1.0 + step)
        out.append(_mk(base_t + i * interval, o, max(o, c) * (1.0 + amp), min(o, c) * (1.0 - amp), c, vol, bdom))
        p = c
    return out


def test_default_configs_updated_only_for_target_bots():
    # Refined bots
    pc = BOT_TEMPLATES["pair_catchup"]["default_config"]
    assert "DOGEUSDT" not in pc["watchlist"]
    assert pc["watchlist"] == ["ETHUSDT", "SOLUSDT", "SUIUSDT"]

    ec = BOT_TEMPLATES["ensemble_committee"]["default_config"]
    assert ec["risk_per_trade_pct"] == 1.5
    assert ec["daily_loss_limit_pct"] == 6.0
    assert ec["cooldown_minutes"] == 40
    assert "DOGEUSDT" not in ec["watchlist"]

    # Untouched & Fase-2 upgraded pod configs verified
    assert BOT_TEMPLATES["rsi_master"]["default_config"]["risk_per_trade_pct"] == 2.0
    assert BOT_TEMPLATES["rsi_range_shift"]["default_config"]["risk_per_trade_pct"] == 1.0
    assert BOT_TEMPLATES["rsi_range_shift"]["default_config"]["order_type"] == "LIMIT"
    assert BOT_TEMPLATES["macro_turtle"]["default_config"]["risk_per_trade_pct"] == 1.2
    assert BOT_TEMPLATES["omega_quant"]["default_config"]["risk_per_trade_pct"] == 1.8


def test_pair_catchup_short_blocked_when_btc_1h_is_bullish_and_allowed_when_bearish():
    svc = BotArenaService()
    bot = svc.bots["pair_catchup"]

    # Build 40 bars of BTC and ALT moving together, then BTC drops -1.0% over last 6 bars while ALT spikes up (Z > +2)
    btc_15 = _series(40, start=90000.0, step=0.0002, bdom=0.50)
    alt_15 = _series(40, start=100.0, step=0.0002, bdom=0.50)
    for i in range(34, 40):
        prev_b = btc_15[i - 1].close
        nb = prev_b * 0.9980  # ~-1.2% over 6 bars
        btc_15[i] = _mk(btc_15[i].time, prev_b, prev_b * 1.001, nb * 0.999, nb, 1000.0, 0.42)
    # Alt stayed elevated vs BTC (high ratio Z-score), then prints bearish final bar below EMA9
    prev_a = alt_15[-2].close
    alt_15[-2] = _mk(alt_15[-2].time, prev_a, prev_a * 1.03, prev_a * 0.998, prev_a * 1.022, 1200.0, 0.62)
    # Final bar still elevated vs BTC so ratio Z > 1.85, yet bearish close < ema9
    # Actually keep ratio high while close < open and close < ema9 by dropping BTC sharply on final bar
    btc_15[-1] = _mk(btc_15[-1].time, btc_15[-2].close, btc_15[-2].close * 1.001, btc_15[-2].close * 0.96, btc_15[-2].close * 0.965, 2000.0, 0.35)
    alt_15[-1] = _mk(alt_15[-1].time, alt_15[-2].close, alt_15[-2].close * 1.001, alt_15[-2].close * 0.978, alt_15[-2].close * 0.980, 1500.0, 0.38)

    # Case A: BTC 1h is BULLISH -> SHORT MUST BE BLOCKED!
    btc_1h_bull = _series(65, start=80000.0, step=0.0025, interval=3600, bdom=0.58)
    sig_blocked = svc._evaluate_signal(
        "pair_catchup",
        bot,
        "SOLUSDT",
        alt_15,
        alt_15[-1].close,
        btc_candles=btc_15,
        btc_1h_candles=btc_1h_bull,
    )
    assert sig_blocked is None

    # Case B: BTC 1h is BEARISH -> SHORT ALLOWED!
    btc_1h_bear = _series(65, start=95000.0, step=-0.0025, interval=3600, bdom=0.42)
    sig_ok = svc._evaluate_signal(
        "pair_catchup",
        bot,
        "SOLUSDT",
        alt_15,
        alt_15[-1].close,
        btc_candles=btc_15,
        btc_1h_candles=btc_1h_bear,
    )
    assert sig_ok is not None
    assert sig_ok["direction"] == "SHORT"
    assert "BTC 1h Bear" in sig_ok["reason"]


def test_ensemble_committee_drawdown_brake_and_antispike():
    svc = BotArenaService()
    bot = svc.bots["ensemble_committee"]
    bot["config"]["risk_per_trade_pct"] = 1.5

    # Normal risk before losses
    bot["strategy_state"]["consecutive_losses"] = 0
    r0, lbl0 = svc._compute_effective_risk_pct(bot)
    assert r0 == 1.5
    assert "Vote" in lbl0

    # After 2 consecutive losses -> brake 0.6x = 0.9%
    bot["strategy_state"]["consecutive_losses"] = 2
    r2, lbl2 = svc._compute_effective_risk_pct(bot)
    assert r2 == 0.9
    assert "0.6x" in lbl2

    # Anti-Spike guard: blowoff candle > 2.5x ATR must be rejected even with 5/5 alignment
    c15 = _series(60, start=100.0, step=0.001, amp=0.003, vol=1000.0, bdom=0.58)
    # Huge spike bar (> 4x ATR)
    last = c15[-1]
    c15[-1] = _mk(last.time, last.open, last.open * 1.06, last.open * 0.995, last.open * 1.055, 2500.0, 0.70)
    h1 = _series(65, start=90.0, step=0.002, interval=3600, bdom=0.60)
    btc = _series(40, start=90000.0, step=0.0015, bdom=0.60)
    sig_spike = svc._evaluate_signal(
        "ensemble_committee",
        bot,
        "ETHUSDT",
        c15,
        c15[-1].close,
        btc_candles=btc,
        htf_candles=h1,
        xray={"spot_vs_futures": {"regime": "ALIGNED_BULLISH"}},
    )
    assert sig_spike is None
