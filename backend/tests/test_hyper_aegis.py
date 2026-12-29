from app.models.schemas import Candle
from app.analysis.hyper_aegis_engine import evaluate_hyper_aegis
from tests.test_aegis_sovereign import _make_btc_4h, _make_1h_pullback_rebound


def _make_15m_lag_pair(direction: str = "LONG"):
    """BTC makes a >=1.0% 3-bar impulse while altcoin lags by >=0.65% and prints directional candle."""
    btc, alt = [], []
    bp, ap = 90000.0, 100.0
    t = 1700000000
    for i in range(25):
        if i < 21:
            b_step = 40.0 if i % 2 == 0 else -30.0
            a_step = 0.25 if i % 2 == 0 else -0.20
        else:
            # Last 4 bars: BTC accelerates strongly, alt moves much slower (lags)
            b_step = 350.0 if direction == "LONG" else -350.0
            a_step = 0.08 if direction == "LONG" else -0.08
        bo, bc = bp, bp + b_step
        ao, ac = ap, ap + a_step
        btc.append(Candle(time=t + i * 900, open=bo, high=max(bo, bc) + 80.0, low=min(bo, bc) - 80.0, close=bc, volume=1000.0, taker_buy_volume=550.0, is_closed=True))
        alt.append(Candle(time=t + i * 900, open=ao, high=max(ao, ac) + 0.35, low=min(ao, ac) - 0.35, close=ac, volume=1000.0, taker_buy_volume=550.0, is_closed=True))
        bp, ap = bc, ac
    return btc, alt


def test_hyper_aegis_1h_and_15m_btclag_signals():
    # 1. Alpha 1 (1H-AEGIS) fires cleanly on LONG & SHORT
    btc_bull = _make_btc_4h("BULL")
    c1h_l = _make_1h_pullback_rebound("LONG", absorb_close=True)
    sig_l = evaluate_hyper_aegis("SOLUSDT", None, c1h_l, None, btc_bull, live_price=c1h_l[-1].close, eval_1h_alphas=True)
    assert sig_l is not None
    assert sig_l["direction"] == "LONG"
    assert "[1H-AEGIS]" in sig_l["reason"]
    assert sig_l["partial_tp_frac"] == 0.60
    assert sig_l["post_partial_sl_r"] == -0.40

    btc_bear = _make_btc_4h("BEAR")
    c1h_s = _make_1h_pullback_rebound("SHORT", absorb_close=True)
    sig_s = evaluate_hyper_aegis("SOLUSDT", None, c1h_s, None, btc_bear, live_price=c1h_s[-1].close, eval_1h_alphas=True)
    assert sig_s is not None
    assert sig_s["direction"] == "SHORT"
    assert "[1H-AEGIS]" in sig_s["reason"]

    # 2. Alpha 3 (15m-BTCLAG) fires even when eval_1h_alphas=False!
    btc15_l, alt15_l = _make_15m_lag_pair("LONG")
    sig_lag = evaluate_hyper_aegis(
        "SOLUSDT", alt15_l, c1h_l, btc15_l, btc_bull, live_price=alt15_l[-1].close, eval_1h_alphas=False
    )
    assert sig_lag is not None
    assert sig_lag["direction"] == "LONG"
    assert "[15m-BTCLAG]" in sig_lag["reason"]


def test_hyper_aegis_rejects_chop():
    btc_chop = _make_btc_4h("CHOP")
    c1h_l = _make_1h_pullback_rebound("LONG", absorb_close=True)
    btc15_l, alt15_l = _make_15m_lag_pair("LONG")
    assert evaluate_hyper_aegis("SOLUSDT", alt15_l, c1h_l, btc15_l, btc_chop, eval_1h_alphas=True) is None
