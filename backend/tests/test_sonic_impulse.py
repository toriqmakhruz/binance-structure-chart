"""Unit & integration tests for Bot #11: SONIC IMPULSE 5m (Triple-Blind 3Y Verified 5m Engine)."""

from app.models.schemas import Candle
from app.analysis.sonic_impulse_engine import evaluate_sonic_impulse_5m
from app.services.bot_arena_service import BOT_TEMPLATES, BotArenaService


def _mk_trend(n: int, start: float, step: float, interval: int, amp: float = 0.005):
    out = []
    p = start
    t0 = 1700000000
    for i in range(n):
        o = p
        c = p * (1.0 + step)
        hi = max(o, c) * (1.0 + amp)
        lo = min(o, c) * (1.0 - amp)
        out.append(
            Candle(
                time=t0 + i * interval,
                open=o,
                high=hi,
                low=lo,
                close=c,
                volume=1000.0,
                taker_buy_volume=520.0,
                is_closed=True,
            )
        )
        p = c
    return out


def _mk_5m_impulse(direction: str = "LONG", strong_vol: bool = True, strong_delta: bool = True):
    candles = []
    p = 100.0
    t0 = 1700000000
    # 45 calm 5m bars with small ATR (~0.25)
    for i in range(45):
        o = p
        c = p + (0.04 if (i % 2 == 0) else -0.04)
        candles.append(
            Candle(
                time=t0 + i * 300,
                open=o,
                high=max(o, c) + 0.10,
                low=min(o, c) - 0.10,
                close=c,
                volume=1000.0,
                taker_buy_volume=500.0,
                is_closed=True,
            )
        )
        p = c

    # 3-bar institutional impulse thrust (clearly > 3.2x ATR5m)
    sgn = 1.0 if direction == "LONG" else -1.0
    for k in range(3):
        o = p
        step = sgn * (0.65 if k < 2 else 1.35)
        c = p + step
        hi = max(o, c) + 0.08
        lo = min(o, c) - 0.08
        vol = (6000.0 if strong_vol else 1200.0) if k == 2 else 1200.0
        bdom = (0.72 if direction == "LONG" else 0.28) if strong_delta else 0.50
        candles.append(
            Candle(
                time=t0 + (45 + k) * 300,
                open=o,
                high=hi,
                low=lo,
                close=c,
                volume=vol,
                taker_buy_volume=vol * bdom,
                is_closed=True,
            )
        )
        p = c
    return candles


def test_sonic_impulse_5m_long_and_short_signals():
    c4_l = _mk_trend(65, 80.0, 0.005, 14400)
    c1_l = _mk_trend(65, 90.0, 0.002, 3600, amp=0.006)
    c5_l = _mk_5m_impulse("LONG")
    sig_l = evaluate_sonic_impulse_5m("SOLUSDT", c5_l, c1_l, c4_l, live_price=c5_l[-1].close)
    assert sig_l is not None
    assert sig_l["direction"] == "LONG"
    assert sig_l["entry_price"] < c5_l[-1].close  # Shallow Maker LIMIT pullback (0.08*SL)
    assert sig_l["partial_tp_frac"] == 0.60
    assert sig_l["post_partial_sl_r"] == -0.40
    assert sig_l["limit_ttl_seconds"] == 1800

    c4_s = _mk_trend(65, 120.0, -0.005, 14400)
    c1_s = _mk_trend(65, 110.0, -0.002, 3600, amp=0.006)
    c5_s = _mk_5m_impulse("SHORT")
    sig_s = evaluate_sonic_impulse_5m("SOLUSDT", c5_s, c1_s, c4_s, live_price=c5_s[-1].close)
    assert sig_s is not None
    assert sig_s["direction"] == "SHORT"
    assert sig_s["entry_price"] > c5_s[-1].close


def test_sonic_impulse_5m_rejects_weak_volume_delta_and_counter_htf():
    c4_l = _mk_trend(65, 80.0, 0.005, 14400)
    c1_l = _mk_trend(65, 90.0, 0.002, 3600, amp=0.006)
    c4_s = _mk_trend(65, 120.0, -0.005, 14400)

    # Weak volume rejected
    assert evaluate_sonic_impulse_5m("SOLUSDT", _mk_5m_impulse("LONG", strong_vol=False), c1_l, c4_l) is None
    # Weak taker delta rejected
    assert evaluate_sonic_impulse_5m("SOLUSDT", _mk_5m_impulse("LONG", strong_delta=False), c1_l, c4_l) is None
    # Counter-4H trend rejected
    assert evaluate_sonic_impulse_5m("SOLUSDT", _mk_5m_impulse("LONG"), c1_l, c4_s) is None


def test_sonic_impulse_5m_registered_in_arena():
    assert "sonic_impulse_5m" in BOT_TEMPLATES
    cfg = BOT_TEMPLATES["sonic_impulse_5m"]["default_config"]
    assert cfg["timeframe"] == "5m"
    assert cfg["risk_per_trade_pct"] == 1.0
    assert cfg["order_type"] == "LIMIT"
    assert cfg["partial_tp_r"] == 0.55
    svc = BotArenaService()
    assert len(svc.bots) == len(BOT_TEMPLATES) == 11
    assert "sonic_impulse_5m" in svc.bots
    _, lbl = svc._compute_effective_risk_pct(svc.bots["sonic_impulse_5m"])
    assert lbl == "Sonic 5m Impulse"
