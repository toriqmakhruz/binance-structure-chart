"""Unit tests for Calibrated Triple-Barrier Quant Forecast Engine & Macro Event Calendar."""

from app.models.schemas import Candle
from app.analysis.forecast_engine import ForecastEngine
from app.analysis.macro_event_calendar import (
    get_scheduled_macro_events,
    merge_upcoming_events,
    summarize_live_news_sentiment,
)
from app.analysis.quant_forecast_engine import compute_live_quant_forecast


def _mk_series(n: int, start: float, step: float, interval: int, bdom: float = 0.56):
    out = []
    p = start
    t0 = 1767225600  # 2026-01-01 00:00 UTC
    for i in range(n):
        o = p
        c = p * (1.0 + step)
        hi = max(o, c) * 1.004
        lo = min(o, c) * 0.996
        out.append(
            Candle(
                time=t0 + i * interval,
                open=o,
                high=hi,
                low=lo,
                close=c,
                volume=1000.0,
                taker_buy_volume=1000.0 * bdom,
                is_closed=True,
            )
        )
        p = c
    return out


def test_scheduled_macro_calendar_contains_fomc_cpi_nfp():
    evs = get_scheduled_macro_events(2026, 2026)
    labels = {e["short_label"] for e in evs}
    assert "FOMC" in labels
    assert "US CPI" in labels
    assert "US NFP" in labels
    assert len(evs) == 8 + 12 + 12  # 8 FOMC + 12 CPI + 12 NFP


def test_quant_forecast_calibrated_bullish_and_event_variance_expansion():
    c1h = _mk_series(120, 100.0, 0.0025, 3600, bdom=0.60)
    c4_own = _mk_series(80, 70.0, 0.006, 14400, bdom=0.60)
    c4_btc = _mk_series(80, 80000.0, 0.006, 14400, bdom=0.60)

    # Without upcoming event
    res_plain = compute_live_quant_forecast(c1h, c4_btc, c4_own, c1h, horizon=12, upcoming_events=[])
    assert res_plain is not None
    assert res_plain["predicted_trend"] == "BULLISH"
    assert res_plain["conviction_tier"] in ("HIGH", "MODERATE")
    assert res_plain["forecast_probability"] > 55.0
    assert len(res_plain["cone_points"]) == 12
    assert all(not pt.event_expanded for pt in res_plain["cone_points"])

    # With imminent HIGH-impact US CPI event in 2 hours -> cone MUST expand & confidence haircut MUST activate!
    last_ts = int(c1h[-1].time)
    ev = [{
        "timestamp": last_ts + 2 * 3600,
        "title": "US CPI Inflation Release",
        "short_label": "US CPI",
        "country": "USD",
        "impact": "HIGH",
        "hours_away": 2.0,
        "in_horizon": True,
    }]
    res_ev = compute_live_quant_forecast(c1h, c4_btc, c4_own, c1h, horizon=12, upcoming_events=ev)
    assert res_ev is not None
    assert res_ev["quant_diagnostics"]["event_variance_expanded"] is True
    assert res_ev["quant_diagnostics"]["pre_event_haircut_active"] is True
    # Confidence reduced by pre-event haircut
    assert res_ev["forecast_probability"] < res_plain["forecast_probability"]
    # Cone width after event bar MUST be wider than plain cone!
    w_plain = res_plain["cone_points"][-1].upper_bound_80 - res_plain["cone_points"][-1].lower_bound_80
    w_ev = res_ev["cone_points"][-1].upper_bound_80 - res_ev["cone_points"][-1].lower_bound_80
    assert w_ev > w_plain * 1.15
    assert res_ev["cone_points"][-1].event_expanded is True


def test_forecast_engine_activates_calibrated_mode_with_mtf_and_preserves_legacy():
    c1h = _mk_series(100, 100.0, -0.0025, 3600, bdom=0.40)
    c4_own = _mk_series(80, 140.0, -0.006, 14400, bdom=0.40)
    c4_btc = _mk_series(80, 95000.0, -0.006, 14400, bdom=0.40)

    engine = ForecastEngine(default_horizon=12)
    # Calibrated mode
    res = engine.analyze(c1h, horizon=12, btc_4h_candles=c4_btc, htf_4h_candles=c4_own, htf_1h_candles=c1h)
    assert res.model_calibration_status == "CALIBRATED_TRIPLE_BARRIER_QUANT"
    assert res.predicted_trend == "BEARISH"
    assert res.forecast_probability is not None and res.forecast_probability > 55.0

    # News sentiment summarizer bounded tilt check
    news_sum = summarize_live_news_sentiment(
        "BTCUSDT",
        live_articles=[{"title": "BTC ETF record inflow", "source": "CoinDesk", "source_tier": "TIER_1", "impact": "HIGH", "sentiment": "BULLISH", "coins": ["BTC"], "category": "CRYPTO", "published_at": int(c1h[-1].time) - 600}],
        now_ts=int(c1h[-1].time),
    )
    assert news_sum["bias"] == "BULLISH"
    assert -0.03 <= news_sum["live_prob_tilt"] <= 0.03
