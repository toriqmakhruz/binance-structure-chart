"""Tests for Arena 3-6 month Backtester, Portfolio Correlation Simulator & Arena Routes."""

from types import SimpleNamespace

from app.analysis.arena_backtest_engine import _simulate_position_on_bar
from app.analysis.arena_portfolio_engine import simulate_arena_portfolio
from app.api.arena_routes import arena_router
from app.services.bot_arena_service import BotArenaService


def _bar(t, o, h, l, c, v=1000.0):
    return SimpleNamespace(time=t, open=o, high=h, low=l, close=c, volume=v, taker_buy_volume=v * 0.5, is_closed=True)


def test_backtest_bar_sim_conservative_sl_and_partial_tp_be():
    cfg = {"auto_be_enabled": True, "auto_be_r_trigger": 1.35, "partial_tp_enabled": True, "partial_tp_r": 1.2}
    pos = {
        "id": "p1",
        "symbol": "SOLUSDT",
        "side": "LONG",
        "timeframe": "15m",
        "status": "FILLED",
        "entry_price": 100.0,
        "stop_loss": 98.0,
        "take_profit": 105.0,
        "init_sl_dist": 2.0,
        "qty": 10.0,
        "orig_qty": 10.0,
        "margin": 100.0,
        "orig_margin": 100.0,
        "leverage": 10,
        "be_moved": False,
        "partial_tp_done": False,
        "partial_tp2_done": False,
        "partial_realized_pnl": 0.0,
        "partial_fee": 0.0,
        "trailing_enabled": False,
        "trailing_active": False,
        "three_stage_exit": False,
        "time_stop_seconds": 0,
        "reason": "test",
        "step_label": "test",
        "opened_at": 1700000000,
    }
    # Bar 1 hits +1.2R (102.4) -> triggers Partial 50% + moves SL to BE+ (100.16)
    res1 = _simulate_position_on_bar(pos, _bar(1700000900, 100.5, 102.6, 100.2, 102.0), cfg, "MARKET")
    assert res1 is None
    assert pos["partial_tp_done"] is True
    assert pos["be_moved"] is True
    assert pos["stop_loss"] > 100.0
    assert pos["qty"] == 5.0

    # Bar 2 drops to 99.9 -> triggers Breakeven SL+ Hit (+Partial 50%) with positive net PnL!
    res2 = _simulate_position_on_bar(pos, _bar(1700001800, 101.5, 101.8, 99.9, 100.1), cfg, "MARKET")
    assert res2 is not None
    assert "Breakeven SL+ Hit" in res2["close_reason"]
    assert res2["realized_pnl"] > 0


def test_portfolio_simulator_detects_overlap_and_symbol_lock():
    svc = BotArenaService()
    b1 = svc.bots["rsi_master"]
    b2 = svc.bots["rsi_range_shift"]
    b3 = svc.bots["omega_quant"]

    # Inject overlapping twin trades into b1 & b2, and independent trades into b3
    base_t = 1790000000
    b1["journal"] = [
        {"symbol": "ETHUSDT", "side": "LONG", "opened_at": base_t, "closed_at": base_t + 3600, "realized_pnl": 20.0, "fee": 1.0},
        {"symbol": "SOLUSDT", "side": "LONG", "opened_at": base_t + 7200, "closed_at": base_t + 10800, "realized_pnl": -10.0, "fee": 1.0},
        {"symbol": "SUIUSDT", "side": "SHORT", "opened_at": base_t + 14400, "closed_at": base_t + 18000, "realized_pnl": 18.0, "fee": 1.0},
    ]
    b2["journal"] = [
        {"symbol": "ETHUSDT", "side": "LONG", "opened_at": base_t + 300, "closed_at": base_t + 3900, "realized_pnl": 19.0, "fee": 1.0},
        {"symbol": "SOLUSDT", "side": "LONG", "opened_at": base_t + 7500, "closed_at": base_t + 11100, "realized_pnl": -11.0, "fee": 1.0},
        {"symbol": "SUIUSDT", "side": "SHORT", "opened_at": base_t + 14600, "closed_at": base_t + 18200, "realized_pnl": 16.0, "fee": 1.0},
    ]
    b3["journal"] = [
        {"symbol": "BTCUSDT", "side": "SHORT", "opened_at": base_t + 21600, "closed_at": base_t + 25200, "realized_pnl": 15.0, "fee": 0.8},
        {"symbol": "DOGEUSDT", "side": "LONG", "opened_at": base_t + 28800, "closed_at": base_t + 32400, "realized_pnl": 12.0, "fee": 0.8},
    ]

    res = simulate_arena_portfolio(
        svc,
        bot_ids=["rsi_master", "rsi_range_shift", "omega_quant"],
        total_capital=600.0,
        allocation_mode="equal",
        prevent_symbol_collision=True,
    )
    assert res["success"] is True
    assert res["skipped_collisions"] == 3  # b2 overlapped all 3 symbols of b1
    assert len(res["overlap_warnings"]) >= 1
    assert res["summary"]["final_equity"] > 600.0
    assert len(res["correlation_matrix"]) == 3


def test_new_arena_routes_registered():
    paths = {r.path for r in arena_router.routes}
    assert "/api/arena/bot/{bot_id}/backtest" in paths
    assert "/api/arena/bot/{bot_id}/trade-candles" in paths
    assert "/api/arena/portfolio/simulate" in paths
