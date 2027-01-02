"""
Historical Walk-Forward Backtest Engine for Multi-Bot Arena (30 / 90 / 180 / 365 Days).

Design principles:
  - Uses the EXACT strategy evaluation logic of each Arena bot (zero lookahead: strictly closed bars).
  - Paginates Binance Futures (and Spot when needed) historical klines with persistent disk + memory cache.
  - Simulates realistic execution: Taker/Maker fees, slippage, Auto-BE (+0.16%/+0.18% buffer),
    Partial TP 50% (and 3-stage partial/trailing for runner bots), Time-Stop, Cooldown,
    Max Concurrent Positions, Same-Direction Cap (ensemble_committee), & Daily Loss Limit.
  - Produces honest diagnostics: KPIs, LONG vs SHORT, Monthly breakdown, Symbol breakdown,
    Exit breakdown, Equity/Drawdown curve, and replayable trade records.
"""

import asyncio
import bisect
import math
import pickle
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..models.schemas import Candle
from ..services.binance_service import binance_service
from .alpha_suite_engines import (
    evaluate_apex_regime_rider,
    evaluate_leader_laggard_batch,
    evaluate_spot_led_alpha,
)
from .macro_regime_compass import classify_macro_regime, evaluate_macro_gate
from .omega_quant_engine import evaluate_omega_quant
from .titan_sovereign_engine import evaluate_titan_sovereign
from .aegis_sovereign_engine import evaluate_aegis_sovereign
from .hyper_aegis_engine import evaluate_hyper_aegis
from .vortex_squeeze_engine import evaluate_vortex_squeeze
from .sonic_impulse_engine import evaluate_sonic_impulse_5m

MACRO_STRICT_STYPES: Tuple[str, ...] = ()
MACRO_PULLBACK_STYPES: Tuple[str, ...] = ()

INTERVAL_SECONDS: Dict[str, int] = {
    "1m": 60,
    "3m": 180,
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "4h": 14400,
}

# In-memory + persistent disk historical klines cache: (symbol, interval, market) -> (fetched_ts, candles)
_HIST_CACHE: Dict[Tuple[str, str, str], Tuple[float, List[Candle]]] = {}
_HIST_CACHE_TTL = 1800.0  # 30 minutes fresh window before incremental top-up
_MAX_BARS_CAP = 36500  # ~380 days on 15m, ~126 days on 5m, ~76 days on 3m
_DISK_CACHE_DIR = Path(__file__).resolve().parents[2] / "data" / "hist_cache"


def _round_price(price: float) -> float:
    if price >= 1000:
        return round(price, 2)
    if price >= 10:
        return round(price, 3)
    if price >= 1:
        return round(price, 4)
    return round(price, 5)


def _round_qty(qty: float, price: float) -> float:
    if price >= 10000:
        return round(qty, 4)
    if price >= 500:
        return round(qty, 3)
    if price >= 10:
        return round(qty, 2)
    if price >= 0.5:
        return round(qty, 1)
    return round(qty, 0)


def _disk_cache_path(sym: str, tf: str, mkt: str) -> Path:
    return _DISK_CACHE_DIR / f"{sym}_{tf}_{mkt}.pkl"


def _load_disk_cache(sym: str, tf: str, mkt: str) -> Optional[Tuple[float, List[Candle]]]:
    p = _disk_cache_path(sym, tf, mkt)
    if not p.exists():
        return None
    try:
        with p.open("rb") as f:
            data = pickle.load(f)
        if isinstance(data, tuple) and len(data) == 2 and isinstance(data[1], list) and data[1]:
            return float(data[0]), data[1]
    except Exception:
        return None
    return None


def _save_disk_cache(sym: str, tf: str, mkt: str, fetched_ts: float, candles: List[Candle]) -> None:
    try:
        _DISK_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        p = _disk_cache_path(sym, tf, mkt)
        tmp = p.with_suffix(".pkl.tmp")
        with tmp.open("wb") as f:
            pickle.dump((fetched_ts, candles), f, protocol=pickle.HIGHEST_PROTOCOL)
        tmp.replace(p)
    except Exception:
        pass


async def fetch_historical_candles(
    symbol: str,
    interval: str,
    days: int,
    market: str = "futures",
    warmup_bars: int = 100,
) -> List[Candle]:
    """Paginate backwards from now to collect `days` days + `warmup_bars` of closed historical candles.
    Uses in-memory + persistent disk cache with incremental top-up and backward backfill.
    """
    sym = symbol.upper().strip()
    tf = interval.strip()
    mkt = market.lower().strip()
    bar_sec = INTERVAL_SECONDS.get(tf, 900)
    target_bars = min(_MAX_BARS_CAP, int((days * 86400) // bar_sec) + warmup_bars)

    cache_key = (sym, tf, mkt)
    now = time.time()
    cached = _HIST_CACHE.get(cache_key)
    if cached is None:
        disk_cached = _load_disk_cache(sym, tf, mkt)
        if disk_cached is not None:
            _HIST_CACHE[cache_key] = disk_cached
            cached = disk_cached

    if cached and (now - cached[0]) < _HIST_CACHE_TTL and len(cached[1]) >= min(target_bars - 20, 120):
        return cached[1][-target_bars:]

    collected: Dict[int, Candle] = {}
    existing_oldest_sec: Optional[int] = None
    existing_newest_sec: Optional[int] = None
    if cached and cached[1]:
        for c in cached[1]:
            collected[int(c.time)] = c
        existing_oldest_sec = int(cached[1][0].time)
        existing_newest_sec = int(cached[1][-1].time)

    # 1. Incremental top-up for any bars newer than existing cache
    if existing_newest_sec is not None and (now - cached[0]) >= _HIST_CACHE_TTL:
        end_time_ms: Optional[int] = None
        for _ in range(12):
            raw, _ = await binance_service._fetch_raw_batch(
                symbol=sym, interval=tf, limit=1000, market=mkt, end_time=end_time_ms
            )
            if not raw:
                break
            batch = binance_service.validate_and_clean_candles(raw, interval=tf)
            if not batch:
                break
            for c in batch:
                if c.is_closed:
                    collected[int(c.time)] = c
            oldest_sec = int(batch[0].time)
            if oldest_sec <= existing_newest_sec or len(raw) < 950:
                break
            end_time_ms = oldest_sec * 1000 - 1
            await asyncio.sleep(0.01)

    # 2. Backfill backwards if we still need older bars (or no cache existed yet)
    if len(collected) < target_bars:
        end_time_ms = (existing_oldest_sec * 1000 - 1) if existing_oldest_sec is not None else None
        remaining_needed = max(0, target_bars - len(collected))
        max_requests = min(40, max(2, math.ceil(remaining_needed / 990) + 2))
        for _ in range(max_requests):
            raw, _ = await binance_service._fetch_raw_batch(
                symbol=sym,
                interval=tf,
                limit=1000,
                market=mkt,
                end_time=end_time_ms,
            )
            if not raw:
                break
            batch = binance_service.validate_and_clean_candles(raw, interval=tf)
            if not batch:
                break
            oldest_ms = int(batch[0].time) * 1000
            for c in batch:
                if c.is_closed:
                    collected[int(c.time)] = c
            if len(collected) >= target_bars or len(raw) < 950:
                break
            end_time_ms = oldest_ms - 1
            await asyncio.sleep(0.01)

    ordered = [collected[t] for t in sorted(collected.keys())]
    if len(ordered) > _MAX_BARS_CAP:
        ordered = ordered[-_MAX_BARS_CAP:]

    if ordered:
        _HIST_CACHE[cache_key] = (now, ordered)
        _save_disk_cache(sym, tf, mkt, now, ordered)
    return ordered[-target_bars:] if len(ordered) > target_bars else ordered


async def fetch_trade_window_candles(
    symbol: str,
    interval: str,
    opened_at: int,
    closed_at: Optional[int] = None,
    bars_before: int = 45,
    bars_after: int = 35,
) -> List[Dict[str, Any]]:
    """Fetch isolated candlesticks covering a single bot trade's Entry -> Exit window for chart replay."""
    sym = symbol.upper().strip()
    tf = interval if interval in INTERVAL_SECONDS else "15m"
    bar_sec = INTERVAL_SECONDS[tf]
    now_sec = int(time.time())

    start_sec = max(0, int(opened_at) - bars_before * bar_sec)
    end_ref = int(closed_at) if (closed_at and int(closed_at) > int(opened_at)) else now_sec
    end_sec = min(now_sec + bar_sec, end_ref + bars_after * bar_sec)
    total_bars = max(80, min(1000, int((end_sec - start_sec) // bar_sec) + 8))

    collected: Dict[int, Candle] = {}
    cursor_ms: Optional[int] = end_sec * 1000
    for _ in range(3):
        raw, _ = await binance_service._fetch_raw_batch(
            symbol=sym,
            interval=tf,
            limit=min(1000, total_bars),
            market="futures",
            end_time=cursor_ms,
        )
        if not raw:
            break
        batch = binance_service.validate_and_clean_candles(raw, interval=tf)
        if not batch:
            break
        for c in batch:
            collected[int(c.time)] = c
        oldest_sec = int(batch[0].time)
        if oldest_sec <= start_sec or len(raw) < 900:
            break
        cursor_ms = oldest_sec * 1000 - 1
        await asyncio.sleep(0.02)

    ordered = [
        {
            "time": int(c.time),
            "open": float(c.open),
            "high": float(c.high),
            "low": float(c.low),
            "close": float(c.close),
            "volume": float(c.volume),
        }
        for t, c in sorted(collected.items())
        if start_sec - bar_sec <= t <= end_sec + bar_sec
    ]
    return ordered


def _slice_up_to(candles: List[Candle], times: List[int], ts: int, max_len: int = 120) -> List[Candle]:
    idx = bisect.bisect_right(times, ts)
    if idx <= 0:
        return []
    start = max(0, idx - max_len)
    return candles[start:idx]


def _proxy_xray_from_window(window: List[Candle]) -> Dict[str, Any]:
    """Synthesize a lightweight historical CVD proxy from closed candle taker_buy_volume (zero lookahead)."""
    seg = window[-6:] if len(window) >= 6 else window
    tot_v = sum(float(c.volume) for c in seg)
    if tot_v <= 1e-12:
        regime = "NEUTRAL"
    else:
        tbv = sum(float(c.taker_buy_volume) for c in seg)
        ratio = tbv / tot_v
        if ratio >= 0.56:
            regime = "ALIGNED_BULLISH"
        elif ratio <= 0.44:
            regime = "ALIGNED_BEARISH"
        else:
            regime = "NEUTRAL"
    return {
        "spot_vs_futures": {"regime": regime},
        "telemetry": {"whale_long_pct": 50.0, "retail_long_pct": 50.0},
        "whale_walls": {"support": [], "resistance": []},
    }


def _simulate_position_on_bar(
    pos: Dict[str, Any],
    bar: Candle,
    cfg: Dict[str, Any],
    order_type: str,
) -> Optional[Dict[str, Any]]:
    """
    Updates an open backtest position against one closed bar (high, low, close).
    Conservative intrabar fill order: Stop Loss checked before Take Profit if both hit inside same bar.
    Returns a closed trade record dict if closed, otherwise None.
    """
    is_long = pos["side"] == "LONG"
    entry = float(pos["entry_price"])
    sl = float(pos["stop_loss"])
    tp = float(pos["take_profit"])
    hi = float(bar.high)
    lo = float(bar.low)
    cl = float(bar.close)
    bar_ts = int(bar.time)

    entry_fee_rate = 0.0002 if order_type == "LIMIT" else 0.0005

    def _finalize(exit_price: float, reason: str) -> Dict[str, Any]:
        # Take Profit is a resting LIMIT Maker order (0.02%, zero adverse slippage);
        # Stop Loss / BE / Trailing / Time-Stop is a Taker Stop-Market order (0.05% + small slippage).
        is_tp_maker = "Take Profit" in reason
        exit_fee_rate = 0.0002 if is_tp_maker else 0.0005
        slip = 0.0 if is_tp_maker else 0.00015
        eff_exit = exit_price * (1.0 - slip) if is_long else exit_price * (1.0 + slip)
        eff_exit = _round_price(eff_exit)

        qty = float(pos["qty"])
        gross = (eff_exit - entry) * qty if is_long else (entry - eff_exit) * qty
        fee_rem = (entry * qty * entry_fee_rate) + (eff_exit * qty * exit_fee_rate)
        net_rem = gross - fee_rem
        total_net = round(net_rem + float(pos.get("partial_realized_pnl", 0.0)), 2)
        total_fee = round(fee_rem + float(pos.get("partial_fee", 0.0)), 2)
        orig_margin = max(0.01, float(pos.get("orig_margin", pos["margin"])))
        roe_pct = round((total_net / orig_margin) * 100.0, 2)

        final_reason = reason
        if pos.get("partial_tp_done"):
            final_reason = f"{reason} (+Partial 50%)"

        return {
            "id": pos["id"],
            "symbol": pos["symbol"],
            "side": pos["side"],
            "timeframe": pos["timeframe"],
            "entry_price": entry,
            "exit_price": eff_exit,
            "stop_loss": sl,
            "take_profit": tp,
            "qty": float(pos.get("orig_qty", qty)),
            "margin": orig_margin,
            "leverage": int(pos["leverage"]),
            "realized_pnl": total_net,
            "gross_pnl": round(total_net + total_fee, 2),
            "fee": total_fee,
            "roe_pct": roe_pct,
            "close_reason": final_reason,
            "reason": pos.get("reason", ""),
            "step_label": pos.get("step_label", ""),
            "partial_tp_done": bool(pos.get("partial_tp_done", False)),
            "opened_at": int(pos["opened_at"]),
            "closed_at": bar_ts,
            "opened_at_str": datetime.fromtimestamp(int(pos["opened_at"]), tz=timezone.utc).strftime("%Y-%m-%d %H:%M"),
            "closed_at_str": datetime.fromtimestamp(bar_ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M"),
        }

    # 1. Pending LIMIT fill or expiry (default 45m TTL; configurable per-bot e.g. 2h for 1H Sniper)
    if pos["status"] == "NEW":
        ttl_s = int(pos.get("limit_ttl_seconds", 2700) or 2700)
        if (is_long and lo <= entry) or (not is_long and hi >= entry):
            pos["status"] = "FILLED"
            pos["opened_at"] = bar_ts
        elif (bar_ts - int(pos["opened_at"])) >= ttl_s or (is_long and hi >= tp) or (not is_long and lo <= tp):
            return {"_cancelled": True, "margin": float(pos["margin"])}
        else:
            return None

    # 2. Conservative SL check FIRST (intrabar worst-case)
    sl_hit = (is_long and lo <= sl) or (not is_long and hi >= sl)
    if sl_hit:
        r_lbl = (
            "Trailing Stop Hit"
            if pos.get("trailing_active")
            else ("Breakeven SL+ Hit" if pos.get("be_moved") else "Stop Loss Hit")
        )
        return _finalize(sl, r_lbl)

    # 3. Full TP check
    tp_hit = (is_long and hi >= tp) or (not is_long and lo <= tp)
    if tp_hit:
        return _finalize(tp, "Take Profit Hit")

    # 4. Partial TP & Auto-BE & Trailing progression (evaluated on bar favorable extreme & close)
    init_risk = float(pos.get("init_sl_dist", 0.0) or 0.0)
    best_p = hi if is_long else lo
    prog_best = (best_p - entry) if is_long else (entry - best_p)
    prog_close = (cl - entry) if is_long else (entry - cl)

    if init_risk > 0:
        partial_r = float(cfg.get("partial_tp_r", 1.2) or 1.2)
        if cfg.get("partial_tp_enabled", False) and not pos.get("partial_tp_done") and prog_best >= init_risk * partial_r:
            frac = float(pos.get("partial_tp_frac", 0.50) or 0.50)
            part_qty = _round_qty(float(pos["qty"]) * frac, best_p)
            rem_qty = _round_qty(float(pos["qty"]) - part_qty, best_p)
            if part_qty > 0 and rem_qty > 0:
                ptp_price = _round_price(entry + init_risk * partial_r) if is_long else _round_price(entry - init_risk * partial_r)
                gross_p = (ptp_price - entry) * part_qty if is_long else (entry - ptp_price) * part_qty
                # Partial TP is a resting LIMIT reduceOnly order (Maker 0.02%)
                fee_p = (entry * part_qty * entry_fee_rate) + (ptp_price * part_qty * 0.0002)
                net_p = gross_p - fee_p
                released_margin = round(float(pos["margin"]) * frac, 2)
                pos["qty"] = rem_qty
                pos["margin"] = round(max(0.0, float(pos["margin"]) - released_margin), 2)
                pos["partial_tp_done"] = True
                pos["partial_realized_pnl"] = round(float(pos.get("partial_realized_pnl", 0.0)) + net_p, 2)
                pos["partial_fee"] = round(float(pos.get("partial_fee", 0.0)) + fee_p, 2)
                pos["_released_cash_delta"] = round(float(pos.get("_released_cash_delta", 0.0)) + released_margin + net_p, 2)
                # Move SL to Breathing-Lock override OR classic BE+
                post_sl_r = pos.get("post_partial_sl_r")
                if post_sl_r is not None:
                    new_be = _round_price(entry + init_risk * float(post_sl_r)) if is_long else _round_price(entry - init_risk * float(post_sl_r))
                else:
                    be_buf = 1.0018 if pos.get("three_stage_exit") else 1.0016
                    new_be = _round_price(entry * be_buf) if is_long else _round_price(entry / be_buf)
                if (is_long and new_be > pos["stop_loss"]) or (not is_long and new_be < pos["stop_loss"]):
                    pos["stop_loss"] = new_be
                    pos["be_moved"] = True

        # Time-Stop (Anti-Stagnant Exit — 1:1 with live monitor_positions: only if flat & TP1 not hit)
        ts_limit = int(pos.get("time_stop_seconds", 0) or 0)
        if ts_limit > 0 and not pos.get("partial_tp_done") and (bar_ts - int(pos["opened_at"])) >= ts_limit:
            prog_r = prog_close / init_risk
            if -0.25 <= prog_r <= 0.35:
                return _finalize(cl, "Time-Stop Stagnant")

        # Auto-BE without partial
        be_r = float(cfg.get("auto_be_r_trigger", 1.35) or 1.35)
        if cfg.get("auto_be_enabled", True) and not pos.get("be_moved") and prog_close >= init_risk * be_r:
            be_buf = 1.0016
            new_be = _round_price(entry * be_buf) if is_long else _round_price(entry / be_buf)
            if (is_long and new_be > pos["stop_loss"]) or (not is_long and new_be < pos["stop_loss"]):
                pos["stop_loss"] = new_be
                pos["be_moved"] = True

        # Trailing Stop for Runner bots (1:1 improvement threshold 0.15% with live monitor_positions)
        t_start_r = float(pos.get("trail_start_r", 1.6) or 1.6)
        if pos.get("trailing_enabled") and prog_close >= init_risk * t_start_r:
            default_mult = 1.0 if pos.get("three_stage_exit") else 1.25
            trail_mult = float(pos.get("trail_mult", default_mult) or default_mult)
            new_trail = _round_price(cl - init_risk * trail_mult) if is_long else _round_price(cl + init_risk * trail_mult)
            improved = (
                (is_long and new_trail > float(pos["stop_loss"]) * 1.0015)
                or (not is_long and new_trail < float(pos["stop_loss"]) * 0.9985)
            )
            if improved:
                pos["stop_loss"] = new_trail
                pos["trailing_active"] = True
                pos["be_moved"] = True

    return None


async def run_arena_bot_backtest(
    arena_service: Any,
    bot_id: str,
    days: int = 90,
    initial_balance: float = 500.0,
    symbol: Optional[str] = None,
) -> Dict[str, Any]:
    """Run a realistic historical walk-forward backtest for any Arena bot over 30/90/180/365 days."""
    bot = arena_service.bots.get(bot_id)
    if not bot:
        return {"success": False, "message": f"Bot '{bot_id}' tidak ditemukan."}

    t0 = time.time()
    cfg = dict(bot["config"])
    stype = str(bot["strategy_type"])
    tf = str(cfg.get("timeframe", "15m"))
    if tf not in INTERVAL_SECONDS:
        tf = "15m"
    bar_sec = INTERVAL_SECONDS[tf]
    days_clean = max(7, min(365, int(days)))

    # Select symbols to backtest (cap to 5 symbols for standard bots; 7 ultra-liquid coins for Hyper Aegis)
    raw_wl = [str(s).upper().strip() for s in (cfg.get("watchlist") or ["BTCUSDT", "ETHUSDT", "SOLUSDT"]) if s]
    if symbol and symbol.upper() != "ALL":
        symbols = [symbol.upper().strip()]
    else:
        max_wl = 7 if stype == "hyper_aegis_triple" else 5
        symbols = raw_wl[:max_wl]

    needs_btc = stype in (
        "pair_btc_catchup",
        "ensemble_committee",
        "apex_quantum_sniper",
        "omega_self_learning",
        "directional_rs_rotator",
        "market_neutral_basket",
        "titan_sovereign_dual",
        "aegis_breathing_1h",
        "hyper_aegis_triple",
        "vortex_squeeze_chop",
    )
    needs_htf_1h = stype in (
        "mtf_pullback_sniper",
        "ensemble_committee",
        "sr_master_combined",
        "sr_zone_bounce",
        "sr_flip_retest",
        "rsi_quant_master",
        "rsi_divergence_only",
        "rsi_range_shift_only",
        "apex_quantum_sniper",
        "smc_institutional_master",
        "smc_sweep_choch",
        "smc_bos_ote",
        "omega_self_learning",
        "spot_led_basis_flow",
        "directional_rs_rotator",
        "apex_regime_runner",
        "pair_btc_catchup",
        "titan_sovereign_dual",
        "aegis_breathing_1h",
        "hyper_aegis_triple",
        "vortex_squeeze_chop",
        "sonic_impulse_5m",
    )
    needs_btc_4h = stype in MACRO_STRICT_STYPES or stype in MACRO_PULLBACK_STYPES or stype in ("titan_sovereign_dual", "aegis_breathing_1h", "hyper_aegis_triple", "vortex_squeeze_chop")
    needs_htf_4h = stype in ("apex_quantum_sniper", "macro_swing_turtle", "omega_self_learning", "vortex_squeeze_chop", "sonic_impulse_5m")
    needs_spot = stype == "spot_led_basis_flow"
    needs_proxy_xray = stype in (
        "ensemble_committee",
        "sr_master_combined",
        "sr_zone_bounce",
        "sr_flip_retest",
        "apex_quantum_sniper",
        "smc_institutional_master",
        "smc_sweep_choch",
        "smc_bos_ote",
        "omega_self_learning",
    )

    sim_notes: List[str] = []
    if stype in ("wall_bounce_limit", "whale_contrarian", "extreme_funding_harvester", "darwin_meta_allocator", "pain_map_trapped"):
        sim_notes.append(
            f"Strategi '{bot['name']}' mengandalkan data live orderbook/OI/funding/meta yang tidak tersedia penuh di arsip klines 3-6 bulan Binance; simulasi ini menggunakan proxy klines/taker-flow sehingga hasil live bisa berbeda."
        )
    elif needs_proxy_xray:
        sim_notes.append("Sinyal Spot/Futures CVD diproksi secara historis dari rasio Taker Buy Volume candle (zero lookahead).")

    # Parallel historical fetch with semaphore to keep Binance weight smooth
    sem = asyncio.Semaphore(5)
    fut_map: Dict[str, List[Candle]] = {}
    spot_map: Dict[str, List[Candle]] = {}
    htf_1h_map: Dict[str, List[Candle]] = {}
    htf_4h_map: Dict[str, List[Candle]] = {}

    async def _fetch_one(s: str, interval: str, mkt: str, target_dict: Dict[str, List[Candle]]):
        async with sem:
            try:
                c = await fetch_historical_candles(s, interval, days_clean, market=mkt)
                if c:
                    target_dict[s] = c
            except Exception:
                pass

    fetch_tasks = []
    all_syms_for_ltf = list(dict.fromkeys(symbols + (["BTCUSDT"] if needs_btc else [])))
    for s in all_syms_for_ltf:
        fetch_tasks.append(_fetch_one(s, tf, "futures", fut_map))
        if needs_spot and s in symbols:
            fetch_tasks.append(_fetch_one(s, tf, "spot", spot_map))
        if needs_htf_1h and (s in symbols or (needs_btc and s == "BTCUSDT")):
            fetch_tasks.append(_fetch_one(s, "1h", "futures", htf_1h_map))
        if needs_htf_4h and s in symbols:
            fetch_tasks.append(_fetch_one(s, "4h", "futures", htf_4h_map))
    if needs_btc_4h and not (needs_htf_4h and "BTCUSDT" in symbols):
        fetch_tasks.append(_fetch_one("BTCUSDT", "4h", "futures", htf_4h_map))

    await asyncio.gather(*fetch_tasks)

    active_syms = [s for s in symbols if len(fut_map.get(s, [])) >= 110]
    if not active_syms:
        return {"success": False, "message": "Data historis Binance tidak mencukupi untuk menjalankan backtest."}

    # Pre-index timestamps for O(log N) slicing (zero lookahead)
    fut_times = {s: [int(c.time) for c in cs] for s, cs in fut_map.items()}
    spot_times = {s: [int(c.time) for c in cs] for s, cs in spot_map.items()}
    h1_times = {s: [int(c.time) for c in cs] for s, cs in htf_1h_map.items()}
    h4_times = {s: [int(c.time) for c in cs] for s, cs in htf_4h_map.items()}
    fut_by_ts = {s: {int(c.time): c for c in cs} for s, cs in fut_map.items()}

    # Build unified simulation timeline (start after warmup index 90)
    all_ts_set = set()
    min_start_ts = 0
    for s in active_syms:
        ts_list = fut_times[s]
        if len(ts_list) > 95:
            min_start_ts = max(min_start_ts, ts_list[90])
            all_ts_set.update(ts_list[90:])

    timeline = sorted(t for t in all_ts_set if t >= min_start_ts)
    if len(timeline) < 30:
        return {"success": False, "message": "Rentang waktu historis terlalu pendek untuk simulasi."}

    actual_days = round((timeline[-1] - timeline[0]) / 86400.0, 1)
    if actual_days < days_clean * 0.85:
        sim_notes.append(
            f"Timeframe {tf} dibatasi maks {_MAX_BARS_CAP:,} bar (~{actual_days} hari aktual) agar proses tetap cepat."
        )

    order_type = str(cfg.get("order_type", "MARKET")).upper()
    rt_fee_rate = 0.0010 if order_type == "MARKET" else 0.0007
    leverage = max(1, int(cfg.get("leverage", 12)))
    max_pos = max(1, int(cfg.get("max_concurrent_positions", 3)))
    cooldown_sec = int(cfg.get("cooldown_minutes", 25)) * 60
    dll_pct = float(cfg.get("daily_loss_limit_pct", 8.0) or 8.0)

    # Run CPU-intensive walk-forward bar loop in a background thread so FastAPI event loop stays 100% responsive
    def _run_simulation_sync() -> Tuple[float, float, List[Dict[str, Any]], List[Dict[str, Any]]]:
        w_bal = float(initial_balance)
        pk_eq = w_bal
        m_dd = 0.0
        o_pos: List[Dict[str, Any]] = []
        c_trades: List[Dict[str, Any]] = []
        c_downs: Dict[str, int] = {}
        eq_cv: List[Dict[str, Any]] = [
            {
                "idx": 0,
                "time_str": datetime.fromtimestamp(timeline[0], tz=timezone.utc).strftime("%Y-%m-%d"),
                "symbol": "START",
                "side": "INIT",
                "pnl": 0.0,
                "equity": round(w_bal, 2),
                "drawdown_pct": 0.0,
            }
        ]
        s_bot = {
            "id": bot["id"],
            "name": bot["name"],
            "strategy_type": stype,
            "config": cfg,
            "strategy_state": {
                "current_step": 1,
                "current_streak": 0,
                "best_streak": 0,
                "consecutive_losses": 0,
                "jackpots_hit": 0,
                "hard_resets": 0,
            },
            "positions": o_pos,
            "journal": c_trades,
        }
        c_day = ""
        d_start_eq = w_bal
        d_tripped = False

        # 100% 1:1 Precision Mode: evaluate EVERY single closed bar (zero bar skipping!)
        eval_stride = 1

        # Monotonic O(1) cursors per series
        fut_ptr = {s: 0 for s in fut_map}
        spot_ptr = {s: 0 for s in spot_map}
        h1_ptr = {s: 0 for s in htf_1h_map}
        h4_ptr = {s: 0 for s in htf_4h_map}
        macro_4h_cache: Dict[int, Dict[str, Any]] = {}
        last_1h_seen: Dict[str, int] = {}

        def _adv_slice(candles_list: List[Candle], times_list: List[int], ptr_map: Dict[str, int], key: str, cur_ts: int, max_len: int) -> List[Candle]:
            idx = ptr_map[key]
            n_len = len(times_list)
            while idx < n_len and times_list[idx] <= cur_ts:
                idx += 1
            ptr_map[key] = idx
            if idx <= 0:
                return []
            return candles_list[max(0, idx - max_len) : idx]

        for bar_idx, ts in enumerate(timeline):
            # 1. Monitor exits on EVERY bar (100% precision)
            still_open: List[Dict[str, Any]] = []
            for pos in o_pos:
                bar = fut_by_ts.get(pos["symbol"], {}).get(ts)
                if bar is None:
                    still_open.append(pos)
                    continue
                prev_rel = float(pos.get("_released_cash_delta", 0.0))
                res = _simulate_position_on_bar(pos, bar, cfg, order_type)
                new_rel = float(pos.get("_released_cash_delta", 0.0))
                if new_rel != prev_rel:
                    w_bal = round(w_bal + (new_rel - prev_rel), 2)

                if res is None:
                    still_open.append(pos)
                elif res.get("_cancelled"):
                    w_bal = round(w_bal + float(res["margin"]), 2)
                else:
                    rem_net = res["realized_pnl"] - float(pos.get("partial_realized_pnl", 0.0))
                    w_bal = round(max(0.0, w_bal + float(pos["margin"]) + rem_net), 2)
                    c_trades.append(res)

                    st = s_bot["strategy_state"]
                    pnl_val = float(res["realized_pnl"])
                    if pnl_val > 0:
                        st["consecutive_losses"] = 0
                        st["current_streak"] = int(st.get("current_streak", 0)) + 1
                        if stype == "snowball_anti_martingale":
                            st["current_step"] = min(int(cfg.get("max_steps", 3)), int(st["current_step"]) + 1)
                        elif stype == "martingale_recovery":
                            st["current_step"] = 1
                    elif pnl_val < 0:
                        st["consecutive_losses"] = int(st.get("consecutive_losses", 0)) + 1
                        st["current_streak"] = 0
                        if stype == "snowball_anti_martingale":
                            st["current_step"] = 1
                        elif stype == "martingale_recovery":
                            st["current_step"] = min(int(cfg.get("max_steps", 3)), int(st["current_step"]) + 1)

                    mtm_eq = w_bal + sum(float(p["margin"]) for p in still_open)
                    if mtm_eq > pk_eq:
                        pk_eq = mtm_eq
                    dd_now = ((pk_eq - mtm_eq) / pk_eq) * 100.0 if pk_eq > 0 else 0.0
                    if dd_now > m_dd:
                        m_dd = dd_now
                    eq_cv.append(
                        {
                            "idx": len(c_trades),
                            "time_str": res["closed_at_str"][:10],
                            "symbol": res["symbol"],
                            "side": res["side"],
                            "pnl": res["realized_pnl"],
                            "equity": round(mtm_eq, 2),
                            "drawdown_pct": round(dd_now, 2),
                        }
                    )

            o_pos = still_open
            s_bot["positions"] = o_pos

            day_str = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
            mtm_now = w_bal + sum(float(p["margin"]) for p in o_pos)
            if day_str != c_day:
                c_day = day_str
                d_start_eq = mtm_now
                d_tripped = False
            if d_start_eq > 0 and ((mtm_now - d_start_eq) / d_start_eq) * 100.0 <= -dll_pct:
                d_tripped = True

            if d_tripped or mtm_now < 10.0 or len(o_pos) >= max_pos:
                continue
            if eval_stride > 1 and (bar_idx % eval_stride != 0):
                continue

            open_syms = {p["symbol"] for p in o_pos}
            candidates: List[Tuple[str, float, Dict[str, Any]]] = []

            # Strictly closed HTF cutoffs (Binance `c.time` is candle OPEN time!):
            # At wall-clock close of LTF bar (`ts + bar_sec`), a 1h bar opened at `t1` is closed iff `t1 + 3600 <= ts + bar_sec`,
            # and a 4h bar opened at `t4` is closed iff `t4 + 14400 <= ts + bar_sec` (0.0s lookahead!).
            h1_cutoff = ts + bar_sec - 3600
            h4_cutoff = ts + bar_sec - 14400

            btc_ltf = _adv_slice(fut_map["BTCUSDT"], fut_times["BTCUSDT"], fut_ptr, "BTCUSDT", ts, 120) if ("BTCUSDT" in fut_map and needs_btc) else None
            btc_1h = _adv_slice(htf_1h_map["BTCUSDT"], h1_times["BTCUSDT"], h1_ptr, "BTCUSDT", h1_cutoff, 120) if ("BTCUSDT" in htf_1h_map and needs_htf_1h) else None
            btc_4h = _adv_slice(htf_4h_map["BTCUSDT"], h4_times["BTCUSDT"], h4_ptr, "BTCUSDT", h4_cutoff, 120) if ("BTCUSDT" in htf_4h_map and needs_btc_4h) else None

            # Fast zero-parity-loss pre-skip: if BTC 4h macro compass is MACRO_CHOP, strict-macro bots never enter;
            # conversely, vortex_squeeze_chop ONLY enters when BTC 4h is MACRO_CHOP or ADX < 20.0!
            m_info = None
            if btc_4h and (stype in MACRO_STRICT_STYPES or stype in ("titan_sovereign_dual", "aegis_breathing_1h", "hyper_aegis_triple", "vortex_squeeze_chop")):
                m_key = int(btc_4h[-1].time)
                m_info = macro_4h_cache.get(m_key)
                if m_info is None:
                    m_info = classify_macro_regime(btc_4h)
                    macro_4h_cache[m_key] = m_info
                if stype == "vortex_squeeze_chop":
                    if m_info.get("regime") != "MACRO_CHOP" and float(m_info.get("adx", 0.0) or 0.0) >= 20.0:
                        continue
                else:
                    if m_info.get("regime") == "MACRO_CHOP":
                        continue
                    if stype == "aegis_breathing_1h" and float(m_info.get("adx", 0.0) or 0.0) < 22.0:
                        continue
                    if stype == "hyper_aegis_triple" and float(m_info.get("adx", 0.0) or 0.0) < 20.0:
                        continue

            # Extra zero-parity-loss speedup for 14-coin hyper_aegis_triple:
            # Skip bar immediately if neither a fresh 1H bar closed nor BTC moved >= 0.70% in last 45m!
            btc_15_impulse_ok = True
            if stype == "hyper_aegis_triple":
                btc_15_impulse_ok = False
                if btc_ltf and len(btc_ltf) >= 4:
                    bc3 = float(btc_ltf[-4].close)
                    if bc3 > 0 and abs((float(btc_ltf[-1].close) - bc3) / bc3 * 100.0) >= 0.70:
                        btc_15_impulse_ok = True
                fresh_btc_1h = bool(btc_1h and last_1h_seen.get("_BTC_H1") != int(btc_1h[-1].time))
                if not fresh_btc_1h and not btc_15_impulse_ok:
                    continue
                if btc_1h:
                    last_1h_seen["_BTC_H1"] = int(btc_1h[-1].time)

            if stype == "directional_rs_rotator":
                cmap = {}
                pmap = {}
                for s in active_syms:
                    if s == "BTCUSDT" or s in open_syms or c_downs.get(s, 0) > ts:
                        continue
                    b = fut_by_ts[s].get(ts)
                    if b is None:
                        continue
                    w = _adv_slice(fut_map[s], fut_times[s], fut_ptr, s, ts, 120)
                    if len(w) >= 40:
                        cmap[s] = w
                        pmap[s] = float(b.close)
                if cmap:
                    candidates = evaluate_leader_laggard_batch(
                        btc_15m_candles=btc_ltf,
                        btc_1h_candles=btc_1h,
                        candles_15m_map=cmap,
                        prices_map=pmap,
                        min_rr=float(cfg.get("min_rr", 2.2)),
                        rt_fee_rate=rt_fee_rate,
                        top_k=max(1, max_pos - len(o_pos)),
                    )
            else:
                for s in active_syms:
                    if s in open_syms or c_downs.get(s, 0) > ts:
                        continue
                    bar = fut_by_ts[s].get(ts)
                    if bar is None:
                        continue
                    live_p = float(bar.close)
                    c_ltf = _adv_slice(fut_map[s], fut_times[s], fut_ptr, s, ts, 120)
                    if len(c_ltf) < 65:
                        continue
                    c_1h = _adv_slice(htf_1h_map[s], h1_times[s], h1_ptr, s, h1_cutoff, 120) if (needs_htf_1h and s in htf_1h_map) else None
                    c_4h = _adv_slice(htf_4h_map[s], h4_times[s], h4_ptr, s, h4_cutoff, 120) if (needs_htf_4h and s in htf_4h_map) else None
                    xr = _proxy_xray_from_window(c_ltf) if needs_proxy_xray else None

                    sig = None
                    if stype == "spot_led_basis_flow":
                        c_sp = _adv_slice(spot_map[s], spot_times[s], spot_ptr, s, ts, 90) if s in spot_map else []
                        if len(c_sp) >= 40:
                            sig = evaluate_spot_led_alpha(
                                symbol=s,
                                fut_candles=c_ltf,
                                spot_candles=c_sp,
                                htf_1h_candles=c_1h,
                                live_price=live_p,
                                min_rr=float(cfg.get("min_rr", 2.1)),
                                rt_fee_rate=rt_fee_rate,
                            )
                    elif stype == "apex_regime_runner":
                        sig = evaluate_apex_regime_rider(
                            symbol=s,
                            candles_15m=c_ltf,
                            htf_1h_candles=c_1h,
                            live_price=live_p,
                            min_rr=float(cfg.get("min_rr", 2.5)),
                            rt_fee_rate=rt_fee_rate,
                        )
                    elif stype == "titan_sovereign_dual":
                        sig = evaluate_titan_sovereign(
                            symbol=s,
                            candles_15m=c_ltf,
                            htf_1h_candles=c_1h,
                            btc_15m_candles=btc_ltf,
                            btc_4h_candles=btc_4h,
                            live_price=live_p,
                            min_rr=float(cfg.get("min_rr", 3.2)),
                            rt_fee_rate=0.0004 if order_type == "LIMIT" else 0.0007,
                        )
                    elif stype == "aegis_breathing_1h":
                        if c_1h and len(c_1h) >= 55:
                            h1_t = int(c_1h[-1].time)
                            if last_1h_seen.get(s) != h1_t:
                                last_1h_seen[s] = h1_t
                                sig = evaluate_aegis_sovereign(
                                    symbol=s,
                                    htf_1h_candles=c_1h,
                                    btc_4h_candles=btc_4h,
                                    btc_1h_candles=btc_1h,
                                    live_price=live_p,
                                    min_rr=float(cfg.get("min_rr", 3.5)),
                                    rt_fee_rate=0.0004 if order_type == "LIMIT" else 0.0007,
                                )
                    elif stype == "hyper_aegis_triple":
                        if c_1h and len(c_1h) >= 55:
                            h1_t = int(c_1h[-1].time)
                            is_fresh_1h = last_1h_seen.get(s) != h1_t
                            if is_fresh_1h:
                                last_1h_seen[s] = h1_t
                            if is_fresh_1h or btc_15_impulse_ok:
                                sig = evaluate_hyper_aegis(
                                    symbol=s,
                                    candles_15m=c_ltf,
                                    htf_1h_candles=c_1h,
                                    btc_15m_candles=btc_ltf,
                                    btc_4h_candles=btc_4h,
                                    btc_1h_candles=btc_1h,
                                    live_price=live_p,
                                    min_rr=float(cfg.get("min_rr", 3.5)),
                                    eval_1h_alphas=is_fresh_1h,
                                    macro_info=m_info,
                                )
                    elif stype == "vortex_squeeze_chop":
                        if c_1h and len(c_1h) >= 75 and c_4h and len(c_4h) >= 55:
                            h1_t = int(c_1h[-1].time)
                            if last_1h_seen.get(s) != h1_t:
                                last_1h_seen[s] = h1_t
                                sig = evaluate_vortex_squeeze(
                                    symbol=s,
                                    htf_1h_candles=c_1h,
                                    htf_4h_candles=c_4h,
                                    btc_4h_candles=btc_4h,
                                    btc_1h_candles=btc_1h,
                                    live_price=live_p,
                                    min_rr=float(cfg.get("min_rr", 3.5)),
                                    rt_fee_rate=0.0004 if order_type == "LIMIT" else 0.0007,
                                    macro_info=m_info,
                                )
                    elif stype == "sonic_impulse_5m":
                        # Zero-parity-loss micro-bar pre-filter: skip quiet 5m bars in O(1)
                        b_rng = float(bar.high) - float(bar.low)
                        b_vol = float(bar.volume)
                        if b_rng > 1e-12 and b_vol > 1e-12 and (abs(float(bar.close) - float(bar.open)) / b_rng) >= 0.45:
                            b_dom = float(getattr(bar, "taker_buy_volume", 0.0) or 0.0) / b_vol
                            if (float(bar.close) > float(bar.open) and b_dom >= 0.60) or (float(bar.close) < float(bar.open) and b_dom <= 0.40):
                                if c_1h and len(c_1h) >= 55 and c_4h and len(c_4h) >= 55:
                                    sig = evaluate_sonic_impulse_5m(
                                        symbol=s,
                                        candles_5m=c_ltf,
                                        htf_1h_candles=c_1h,
                                        htf_4h_candles=c_4h,
                                        btc_1h_candles=btc_1h,
                                        live_price=live_p,
                                        min_rr=float(cfg.get("min_rr", 3.5)),
                                        rt_fee_rate=0.0004 if order_type == "LIMIT" else 0.0007,
                                    )
                    elif stype == "omega_self_learning":
                        sig = evaluate_omega_quant(
                            symbol=s,
                            ltf_candles=c_ltf,
                            htf_1h_candles=c_1h,
                            htf_4h_candles=c_4h,
                            btc_ltf_candles=btc_ltf,
                            live_price=live_p,
                            equity=mtm_now,
                            peak_equity=pk_eq,
                            active_positions=o_pos,
                            open_pos_candles={},
                            xray=xr,
                            min_rr=float(cfg.get("min_rr", 2.2)),
                            rt_fee_rate=rt_fee_rate,
                        )
                    else:
                        sig = arena_service._evaluate_signal(
                            bot_id,
                            s_bot,
                            s,
                            c_ltf,
                            live_p,
                            btc_candles=btc_ltf,
                            htf_candles=c_1h,
                            xray=xr,
                            funding_info=None,
                            htf_4h_candles=c_4h,
                            btc_1h_candles=btc_1h,
                        )
                    if sig:
                        candidates.append((s, live_p, sig))

            if len(candidates) > 1:
                candidates.sort(key=lambda item: float(item[2].get("confidence_score", 0)), reverse=True)

            for s, live_p, sig in candidates:
                if len(o_pos) >= max_pos:
                    break
                if s in open_syms:
                    continue
                if stype in ("ensemble_committee", "aegis_breathing_1h", "hyper_aegis_triple", "vortex_squeeze_chop", "sonic_impulse_5m"):
                    cap_n = 3 if stype == "hyper_aegis_triple" else 2
                    same_dir = sum(1 for p in o_pos if p["side"] == sig["direction"])
                    if same_dir >= cap_n:
                        continue

                # Global Macro Regime & Anti-Chop Compass Gate (BTC 4h) — 1:1 with live scan_bot
                macro_risk_mult = 1.0
                if stype in MACRO_STRICT_STYPES or stype in MACRO_PULLBACK_STYPES:
                    m_mode = "strict_trend" if stype in MACRO_STRICT_STYPES else "pullback_guard"
                    m_ok, macro_risk_mult, m_tag = evaluate_macro_gate(sig["direction"], btc_4h, mode=m_mode)
                    if not m_ok:
                        continue
                    sig["reason"] = f"{sig.get('reason', '')} | [{m_tag}]"

                eff_risk, step_label = arena_service._compute_effective_risk_pct(s_bot)
                if sig.get("omega_risk_pct_override"):
                    eff_risk = float(sig["omega_risk_pct_override"])
                elif sig.get("risk_tier_multiplier"):
                    eff_risk = round(min(5.0, eff_risk * float(sig["risk_tier_multiplier"])), 2)
                if macro_risk_mult < 0.99:
                    eff_risk = round(max(0.35, eff_risk * macro_risk_mult), 2)
                if sig.get("custom_step_label"):
                    step_label = str(sig["custom_step_label"])

                net_sl_dist = float(sig.get("net_sl_dist", 0.0) or 0.0)
                if net_sl_dist <= 0:
                    continue

                is_long = sig["direction"] == "LONG"
                sig_entry = float(sig["entry_price"])
                is_limit = order_type == "LIMIT" and (
                    (is_long and sig_entry < live_p * 0.9995) or (not is_long and sig_entry > live_p * 1.0005)
                )
                exec_p = _round_price(sig_entry) if is_limit else _round_price(live_p * (1.00015 if is_long else 0.99985))
                risk_usd = mtm_now * (eff_risk / 100.0)
                qty = risk_usd / net_sl_dist
                max_notional = min(mtm_now * leverage * 0.65, w_bal * leverage * 0.88)
                if qty * exec_p > max_notional:
                    qty = max_notional / exec_p
                qty = _round_qty(qty, exec_p)
                notional = qty * exec_p
                if qty <= 0 or notional < 5.0:
                    continue
                req_margin = round(notional / leverage, 2)
                if req_margin > w_bal:
                    continue

                w_bal = round(w_bal - req_margin, 2)
                o_pos.append(
                    {
                        "id": f"bt_{bot_id}_{len(c_trades)}_{len(o_pos)}_{ts}",
                        "symbol": s,
                        "side": sig["direction"],
                        "timeframe": tf,
                        "status": "NEW" if is_limit else "FILLED",
                        "entry_price": exec_p,
                        "stop_loss": float(sig["stop_loss"]),
                        "take_profit": float(sig["take_profit"]),
                        "init_sl_dist": float(sig["sl_dist"]),
                        "qty": qty,
                        "orig_qty": qty,
                        "margin": req_margin,
                        "orig_margin": req_margin,
                        "leverage": leverage,
                        "step_label": step_label,
                        "be_moved": False,
                        "partial_tp_done": False,
                        "partial_tp2_done": False,
                        "partial_realized_pnl": 0.0,
                        "partial_fee": 0.0,
                        "trailing_enabled": bool(sig.get("trailing_enabled", False)),
                        "trailing_active": False,
                        "trail_start_r": float(sig.get("trail_start_r", 1.6) or 1.6),
                        "trail_mult": float(sig.get("trail_mult", 1.0 if sig.get("three_stage_exit") else 1.25)),
                        "partial_tp_frac": float(sig.get("partial_tp_frac", 0.50) or 0.50),
                        "post_partial_sl_r": sig.get("post_partial_sl_r"),
                        "limit_ttl_seconds": int(sig.get("limit_ttl_seconds", 2700) or 2700),
                        "three_stage_exit": bool(sig.get("three_stage_exit", False)),
                        "time_stop_seconds": int(sig.get("time_stop_seconds", 0) or 0),
                        "reason": str(sig.get("reason", "")),
                        "opened_at": ts,
                    }
                )
                open_syms.add(s)
                c_downs[s] = ts + cooldown_sec

        # Close remaining open positions at final bar close (MTM)
        last_ts = timeline[-1]
        for pos in o_pos:
            if pos["status"] == "NEW":
                w_bal = round(w_bal + float(pos["margin"]), 2)
                continue
            bar = fut_by_ts.get(pos["symbol"], {}).get(last_ts) or fut_map[pos["symbol"]][-1]
            is_long = pos["side"] == "LONG"
            cl = float(bar.close)
            entry = float(pos["entry_price"])
            qty = float(pos["qty"])
            gross = (cl - entry) * qty if is_long else (entry - cl) * qty
            fee_rem = (entry * qty * 0.0005) + (cl * qty * 0.0005)
            net_rem = gross - fee_rem
            total_net = round(net_rem + float(pos.get("partial_realized_pnl", 0.0)), 2)
            total_fee = round(fee_rem + float(pos.get("partial_fee", 0.0)), 2)
            w_bal = round(max(0.0, w_bal + float(pos["margin"]) + net_rem), 2)
            orig_margin = max(0.01, float(pos.get("orig_margin", pos["margin"])))
            c_trades.append(
                {
                    "id": pos["id"],
                    "symbol": pos["symbol"],
                    "side": pos["side"],
                    "timeframe": pos["timeframe"],
                    "entry_price": entry,
                    "exit_price": _round_price(cl),
                    "stop_loss": float(pos["stop_loss"]),
                    "take_profit": float(pos["take_profit"]),
                    "qty": float(pos.get("orig_qty", qty)),
                    "margin": orig_margin,
                    "leverage": int(pos["leverage"]),
                    "realized_pnl": total_net,
                    "gross_pnl": round(total_net + total_fee, 2),
                    "fee": total_fee,
                    "roe_pct": round((total_net / orig_margin) * 100.0, 2),
                    "close_reason": "End of Backtest MTM",
                    "reason": pos.get("reason", ""),
                    "step_label": pos.get("step_label", ""),
                    "partial_tp_done": bool(pos.get("partial_tp_done", False)),
                    "opened_at": int(pos["opened_at"]),
                    "closed_at": last_ts,
                    "opened_at_str": datetime.fromtimestamp(int(pos["opened_at"]), tz=timezone.utc).strftime("%Y-%m-%d %H:%M"),
                    "closed_at_str": datetime.fromtimestamp(last_ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M"),
                }
            )
        return w_bal, m_dd, c_trades, eq_cv

    wallet, max_dd_pct, closed_trades, equity_curve = await asyncio.to_thread(_run_simulation_sync)

    # Aggregate Analytics
    wins = [t for t in closed_trades if t["realized_pnl"] > 0]
    losses = [t for t in closed_trades if t["realized_pnl"] < 0]
    sum_win = sum(t["realized_pnl"] for t in wins)
    sum_loss = abs(sum(t["realized_pnl"] for t in losses))
    net_pnl = round(sum(t["realized_pnl"] for t in closed_trades), 2)
    total_fees = round(sum(t["fee"] for t in closed_trades), 2)
    n_trades = len(closed_trades)
    wr = round((len(wins) / n_trades) * 100.0, 1) if n_trades else 0.0
    pf = round(sum_win / sum_loss, 2) if sum_loss > 0 else (99.0 if sum_win > 0 else 0.0)
    avg_w = round(sum_win / len(wins), 2) if wins else 0.0
    avg_l = round(sum_loss / len(losses), 2) if losses else 0.0
    realized_rr = round(avg_w / avg_l, 2) if avg_l > 0 else 0.0
    expectancy = round(net_pnl / n_trades, 2) if n_trades else 0.0
    final_equity = round(wallet, 2)
    roi_pct = round(((final_equity - initial_balance) / initial_balance) * 100.0, 2) if initial_balance > 0 else 0.0

    # Sharpe, streaks, hold mins, monthly, symbol, direction, exits
    returns_pct = []
    eq_r = initial_balance
    cur_s = 0
    max_ws = 0
    max_ls = 0
    hold_mins = []
    dir_acc = {
        "LONG": {"trades": 0, "wins": 0, "net_pnl": 0.0, "gross_win": 0.0, "gross_loss": 0.0},
        "SHORT": {"trades": 0, "wins": 0, "net_pnl": 0.0, "gross_win": 0.0, "gross_loss": 0.0},
    }
    monthly_acc: Dict[str, Dict[str, Any]] = {}
    sym_acc: Dict[str, Dict[str, Any]] = {}
    exit_acc: Dict[str, Dict[str, Any]] = {}

    for t in closed_trades:
        pnl = t["realized_pnl"]
        if eq_r > 0:
            returns_pct.append((pnl / eq_r) * 100.0)
        eq_r = max(1.0, eq_r + pnl)
        if pnl > 0:
            cur_s = cur_s + 1 if cur_s > 0 else 1
            max_ws = max(max_ws, cur_s)
        elif pnl < 0:
            cur_s = cur_s - 1 if cur_s < 0 else -1
            max_ls = max(max_ls, abs(cur_s))
        hold_mins.append(max(0.0, (t["closed_at"] - t["opened_at"]) / 60.0))

        d = dir_acc[t["side"]]
        d["trades"] += 1
        d["net_pnl"] += pnl
        if pnl > 0:
            d["wins"] += 1
            d["gross_win"] += pnl
        elif pnl < 0:
            d["gross_loss"] += abs(pnl)

        ym = t["closed_at_str"][:7]
        mr = monthly_acc.setdefault(ym, {"month": ym, "trades": 0, "wins": 0, "net_pnl": 0.0})
        mr["trades"] += 1
        mr["net_pnl"] += pnl
        if pnl > 0:
            mr["wins"] += 1

        sr = sym_acc.setdefault(t["symbol"], {"symbol": t["symbol"], "trades": 0, "wins": 0, "net_pnl": 0.0})
        sr["trades"] += 1
        sr["net_pnl"] += pnl
        if pnl > 0:
            sr["wins"] += 1

        cat = arena_service._categorize_exit_reason(t["close_reason"])
        er = exit_acc.setdefault(cat, {"reason": cat, "count": 0, "wins": 0, "net_pnl": 0.0})
        er["count"] += 1
        er["net_pnl"] += pnl
        if pnl > 0:
            er["wins"] += 1

    sharpe = 0.0
    if len(returns_pct) >= 2:
        mean_r = sum(returns_pct) / len(returns_pct)
        var_r = sum((r - mean_r) ** 2 for r in returns_pct) / max(1, len(returns_pct) - 1)
        std_r = math.sqrt(var_r)
        if std_r > 1e-9:
            sharpe = round((mean_r / std_r) * math.sqrt(len(returns_pct)), 2)

    if len(equity_curve) > 150:
        step = max(1, len(equity_curve) // 130)
        equity_curve = [equity_curve[0]] + equity_curve[1:-1:step] + [equity_curve[-1]]

    direction_stats = {}
    for side, d in dir_acc.items():
        tr = d["trades"]
        direction_stats[side] = {
            "trades": tr,
            "wins": d["wins"],
            "win_rate_pct": round((d["wins"] / tr) * 100.0, 1) if tr else 0.0,
            "net_pnl": round(d["net_pnl"], 2),
            "profit_factor": round(d["gross_win"] / d["gross_loss"], 2) if d["gross_loss"] > 0 else (99.0 if d["gross_win"] > 0 else 0.0),
        }

    monthly_breakdown = [
        {
            "month": m["month"],
            "trades": m["trades"],
            "win_rate_pct": round((m["wins"] / m["trades"]) * 100.0, 1) if m["trades"] else 0.0,
            "net_pnl": round(m["net_pnl"], 2),
        }
        for m in sorted(monthly_acc.values(), key=lambda x: x["month"])
    ]
    symbol_breakdown = [
        {
            "symbol": s["symbol"],
            "trades": s["trades"],
            "win_rate_pct": round((s["wins"] / s["trades"]) * 100.0, 1) if s["trades"] else 0.0,
            "net_pnl": round(s["net_pnl"], 2),
        }
        for s in sorted(sym_acc.values(), key=lambda x: x["net_pnl"], reverse=True)
    ]
    exit_breakdown = [
        {"reason": e["reason"], "count": e["count"], "net_pnl": round(e["net_pnl"], 2)}
        for e in sorted(exit_acc.values(), key=lambda x: x["count"], reverse=True)
    ]

    return {
        "success": True,
        "bot_id": bot_id,
        "bot_name": bot["name"],
        "timeframe": tf,
        "symbols_tested": active_syms,
        "requested_days": days_clean,
        "actual_days_tested": actual_days,
        "start_date": datetime.fromtimestamp(timeline[0], tz=timezone.utc).strftime("%Y-%m-%d"),
        "end_date": datetime.fromtimestamp(timeline[-1], tz=timezone.utc).strftime("%Y-%m-%d"),
        "bars_evaluated": len(timeline),
        "elapsed_sec": round(time.time() - t0, 2),
        "simulation_notes": sim_notes,
        "summary": {
            "initial_balance": round(initial_balance, 2),
            "final_equity": final_equity,
            "roi_pct": roi_pct,
            "net_pnl": net_pnl,
            "total_trades": n_trades,
            "wins": len(wins),
            "losses": len(losses),
            "win_rate_pct": wr,
            "profit_factor": pf,
            "avg_win": avg_w,
            "avg_loss": avg_l,
            "realized_rr": realized_rr,
            "expectancy": expectancy,
            "max_drawdown_pct": round(max_dd_pct, 2),
            "sharpe_ratio": sharpe,
            "total_fees": total_fees,
            "avg_hold_min": round(sum(hold_mins) / len(hold_mins), 1) if hold_mins else 0.0,
            "max_win_streak": max_ws,
            "max_loss_streak": max_ls,
        },
        "direction_stats": direction_stats,
        "monthly_breakdown": monthly_breakdown,
        "symbol_breakdown": symbol_breakdown,
        "exit_breakdown": exit_breakdown,
        "equity_curve": equity_curve,
        "trades": list(reversed(closed_trades[-120:])),
    }
