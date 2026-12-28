"""
Portfolio Correlation Matrix & Combined Equity Simulator for Multi-Bot Arena.

Uses the live Arena journals across selected bots to compute:
  1. Pairwise Pearson Return Correlation (-1..+1) on synchronized 2-hour PnL return buckets.
  2. Pairwise Signal Overlap % (how frequently two bots open the exact same symbol+direction within +-30 min).
  3. Combined Portfolio Equity Curve, Combined Max Drawdown vs Average Standalone Drawdown
     (Diversification Bonus), Optional Symbol-Lock collision simulation, and High-Overlap Alerts.
"""

import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple


def _pearson(xs: List[float], ys: List[float]) -> float:
    n = min(len(xs), len(ys))
    if n < 3:
        return 0.0
    mx = sum(xs[:n]) / n
    my = sum(ys[:n]) / n
    num = sum((xs[i] - mx) * (ys[i] - my) for i in range(n))
    dx = math.sqrt(sum((xs[i] - mx) ** 2 for i in range(n)))
    dy = math.sqrt(sum((ys[i] - my) ** 2 for i in range(n)))
    if dx <= 1e-12 or dy <= 1e-12:
        return 0.0
    return max(-1.0, min(1.0, num / (dx * dy)))


def _signal_overlap_pct(j1: List[Dict[str, Any]], j2: List[Dict[str, Any]], window_sec: int = 1800) -> float:
    """Fraction of trades in the smaller journal that match symbol+side within +-window_sec in the other."""
    if not j1 or not j2:
        return 0.0
    a, b = (j1, j2) if len(j1) <= len(j2) else (j2, j1)
    b_events = [
        (str(t.get("symbol", "")).upper(), str(t.get("side", "")).upper(), int(t.get("opened_at") or t.get("closed_at") or 0))
        for t in b
    ]
    matched = 0
    for t in a:
        sym = str(t.get("symbol", "")).upper()
        side = str(t.get("side", "")).upper()
        ts = int(t.get("opened_at") or t.get("closed_at") or 0)
        if ts <= 0:
            continue
        if any(bs == sym and bside == side and abs(bts - ts) <= window_sec for bs, bside, bts in b_events):
            matched += 1
    return round((matched / max(1, len(a))) * 100.0, 1)


def _compute_standalone_stats(bot: Dict[str, Any]) -> Dict[str, Any]:
    journal = list(reversed(bot.get("journal", [])))
    init_bal = float(bot.get("initial_balance", 500.0) or 500.0)
    eq = init_bal
    peak = init_bal
    max_dd = 0.0
    wins = 0
    gw = 0.0
    gl = 0.0
    for t in journal:
        p = float(t.get("realized_pnl", 0.0) or 0.0)
        eq += p
        if eq > peak:
            peak = eq
        if peak > 0:
            dd = ((peak - eq) / peak) * 100.0
            if dd > max_dd:
                max_dd = dd
        if p > 0:
            wins += 1
            gw += p
        elif p < 0:
            gl += abs(p)
    n = len(journal)
    return {
        "trades": n,
        "net_pnl": round(eq - init_bal, 2),
        "roi_pct": round(((eq - init_bal) / init_bal) * 100.0, 2) if init_bal > 0 else 0.0,
        "max_dd_pct": round(max_dd, 2),
        "win_rate_pct": round((wins / n) * 100.0, 1) if n else 0.0,
        "profit_factor": round(gw / gl, 2) if gl > 0 else (99.0 if gw > 0 else 0.0),
    }


def simulate_arena_portfolio(
    arena_service: Any,
    bot_ids: List[str],
    total_capital: float = 500.0,
    allocation_mode: str = "equal",
    prevent_symbol_collision: bool = False,
) -> Dict[str, Any]:
    """
    Simulate combining `bot_ids` into a single portfolio using their live Arena trade histories,
    plus compute pairwise correlation & overlap heatmap across selected bots.
    """
    valid_ids = [bid for bid in dict.fromkeys(bot_ids) if bid in arena_service.bots]
    if len(valid_ids) < 2:
        return {"success": False, "message": "Pilih minimal 2 bot untuk simulasi portofolio & korelasi."}

    total_cap = max(50.0, float(total_capital))
    mode = allocation_mode if allocation_mode in ("equal", "health_weighted") else "equal"

    # Gather standalone metrics & health weights
    standalone: Dict[str, Dict[str, Any]] = {}
    raw_weights: Dict[str, float] = {}
    for bid in valid_ids:
        bot = arena_service.bots[bid]
        st = _compute_standalone_stats(bot)
        standalone[bid] = st
        if mode == "health_weighted":
            # Weight by positive PF, WR, and inverse drawdown (never 0)
            pf_score = min(3.0, max(0.3, st["profit_factor"]))
            dd_pen = 1.0 / max(4.0, st["max_dd_pct"] + 4.0)
            raw_weights[bid] = max(0.15, pf_score * dd_pen * 10.0)
        else:
            raw_weights[bid] = 1.0

    w_sum = sum(raw_weights.values()) or 1.0
    allocations: Dict[str, float] = {bid: round(total_cap * (raw_weights[bid] / w_sum), 2) for bid in valid_ids}

    # Build synchronized 2-hour PnL return buckets across selected bots for Pearson correlation
    bucket_sec = 7200
    all_buckets = set()
    bot_bucket_ret: Dict[str, Dict[int, float]] = {}
    for bid in valid_ids:
        bot = arena_service.bots[bid]
        init_b = float(bot.get("initial_balance", 500.0) or 500.0)
        bmap: Dict[int, float] = {}
        for t in bot.get("journal", []):
            ts = int(t.get("closed_at") or t.get("opened_at") or 0)
            if ts <= 0:
                continue
            bk = ts // bucket_sec
            all_buckets.add(bk)
            bmap[bk] = bmap.get(bk, 0.0) + (float(t.get("realized_pnl", 0.0) or 0.0) / max(1.0, init_b))
        bot_bucket_ret[bid] = bmap

    sorted_buckets = sorted(all_buckets)
    matrix: List[Dict[str, Any]] = []
    overlap_warnings: List[Dict[str, Any]] = []

    for i, b1 in enumerate(valid_ids):
        row_cells = []
        j1 = arena_service.bots[b1].get("journal", [])
        vec1 = [bot_bucket_ret[b1].get(bk, 0.0) for bk in sorted_buckets]
        for j, b2 in enumerate(valid_ids):
            if b1 == b2:
                corr = 1.0
                ovlp = 100.0
            else:
                j2 = arena_service.bots[b2].get("journal", [])
                vec2 = [bot_bucket_ret[b2].get(bk, 0.0) for bk in sorted_buckets]
                corr = round(_pearson(vec1, vec2), 2)
                ovlp = _signal_overlap_pct(j1, j2)
                if j > i and (corr >= 0.60 or ovlp >= 45.0):
                    overlap_warnings.append(
                        {
                            "bot_a": b1,
                            "bot_a_name": arena_service.bots[b1]["name"],
                            "bot_b": b2,
                            "bot_b_name": arena_service.bots[b2]["name"],
                            "correlation": corr,
                            "overlap_pct": ovlp,
                            "message": f"{arena_service.bots[b1]['name']} & {arena_service.bots[b2]['name']} punya korelasi {corr:+.2f} dan overlap sinyal {ovlp:.0f}% — hindari alokasi penuh bersamaan!",
                        }
                    )
            row_cells.append({"bot_id": b2, "correlation": corr, "overlap_pct": ovlp})
        matrix.append(
            {
                "bot_id": b1,
                "name": arena_service.bots[b1]["name"],
                "badge": arena_service.bots[b1]["badge"],
                "cells": row_cells,
            }
        )

    # Chronological combined portfolio simulation
    all_events: List[Tuple[int, str, Dict[str, Any]]] = []
    for bid in valid_ids:
        bot = arena_service.bots[bid]
        for t in bot.get("journal", []):
            closed_ts = int(t.get("closed_at") or t.get("opened_at") or 0)
            all_events.append((closed_ts, bid, t))
    all_events.sort(key=lambda x: x[0])

    # Optional Symbol-Lock filter: if enabled, drop trades whose [opened_at, closed_at] overlaps an already-accepted trade on the same symbol
    accepted_intervals_by_sym: Dict[str, List[Tuple[int, int]]] = {}
    skipped_collisions = 0
    equity = total_cap
    peak = total_cap
    max_dd = 0.0
    wins = 0
    losses = 0
    gw = 0.0
    gl = 0.0
    total_fees = 0.0
    bot_contrib: Dict[str, float] = {bid: 0.0 for bid in valid_ids}
    bot_used_trades: Dict[str, int] = {bid: 0 for bid in valid_ids}
    returns_pct: List[float] = []

    equity_curve: List[Dict[str, Any]] = [
        {
            "idx": 0,
            "time_str": "Start",
            "symbol": "PORTFOLIO",
            "side": "INIT",
            "pnl": 0.0,
            "equity": round(total_cap, 2),
            "drawdown_pct": 0.0,
        }
    ]

    for closed_ts, bid, t in all_events:
        sym = str(t.get("symbol", "")).upper()
        op_ts = int(t.get("opened_at") or closed_ts)
        cl_ts = int(t.get("closed_at") or closed_ts)

        if prevent_symbol_collision and sym:
            existing = accepted_intervals_by_sym.get(sym, [])
            if any(op_ts < ex_cl and cl_ts > ex_op for ex_op, ex_cl in existing):
                skipped_collisions += 1
                continue
            accepted_intervals_by_sym.setdefault(sym, []).append((op_ts, cl_ts))

        bot = arena_service.bots[bid]
        bot_init = float(bot.get("initial_balance", 500.0) or 500.0)
        scale = allocations[bid] / max(1.0, bot_init)
        scaled_pnl = round(float(t.get("realized_pnl", 0.0) or 0.0) * scale, 2)
        scaled_fee = round(float(t.get("fee", 0.0) or 0.0) * scale, 2)

        if equity > 0:
            returns_pct.append((scaled_pnl / equity) * 100.0)

        equity = round(max(0.0, equity + scaled_pnl), 2)
        if equity > peak:
            peak = equity
        dd_now = ((peak - equity) / peak) * 100.0 if peak > 0 else 0.0
        if dd_now > max_dd:
            max_dd = dd_now

        bot_contrib[bid] = round(bot_contrib[bid] + scaled_pnl, 2)
        bot_used_trades[bid] += 1
        total_fees = round(total_fees + scaled_fee, 2)
        if scaled_pnl > 0:
            wins += 1
            gw += scaled_pnl
        elif scaled_pnl < 0:
            losses += 1
            gl += abs(scaled_pnl)

        t_str = datetime.fromtimestamp(cl_ts, tz=timezone.utc).strftime("%m-%d %H:%M") if cl_ts > 0 else ""
        equity_curve.append(
            {
                "idx": len(equity_curve),
                "time_str": t_str,
                "symbol": f"{sym} ({bot['badge']})",
                "side": str(t.get("side", "")),
                "pnl": scaled_pnl,
                "equity": equity,
                "drawdown_pct": round(dd_now, 2),
            }
        )

    if len(equity_curve) > 140:
        step = max(1, len(equity_curve) // 120)
        equity_curve = [equity_curve[0]] + equity_curve[1:-1:step] + [equity_curve[-1]]

    n_trades = wins + losses
    combined_roi = round(((equity - total_cap) / total_cap) * 100.0, 2)
    combined_wr = round((wins / n_trades) * 100.0, 1) if n_trades else 0.0
    combined_pf = round(gw / gl, 2) if gl > 0 else (99.0 if gw > 0 else 0.0)
    avg_ind_dd = round(sum(standalone[bid]["max_dd_pct"] for bid in valid_ids) / len(valid_ids), 2)
    dd_reduction = round(avg_ind_dd - max_dd, 2)

    sharpe = 0.0
    if len(returns_pct) >= 2:
        mr = sum(returns_pct) / len(returns_pct)
        vr = sum((r - mr) ** 2 for r in returns_pct) / max(1, len(returns_pct) - 1)
        sd = math.sqrt(vr)
        if sd > 1e-9:
            sharpe = round((mr / sd) * math.sqrt(len(returns_pct)), 2)

    # Average off-diagonal correlation
    off_corrs = [
        cell["correlation"]
        for row in matrix
        for cell in row["cells"]
        if cell["bot_id"] != row["bot_id"]
    ]
    avg_corr = round(sum(off_corrs) / len(off_corrs), 2) if off_corrs else 0.0

    alloc_rows = [
        {
            "bot_id": bid,
            "name": arena_service.bots[bid]["name"],
            "badge": arena_service.bots[bid]["badge"],
            "allocated_usd": allocations[bid],
            "weight_pct": round((allocations[bid] / total_cap) * 100.0, 1),
            "standalone_roi_pct": standalone[bid]["roi_pct"],
            "standalone_dd_pct": standalone[bid]["max_dd_pct"],
            "standalone_pf": standalone[bid]["profit_factor"],
            "trades_used": bot_used_trades[bid],
            "contribution_pnl": bot_contrib[bid],
        }
        for bid in valid_ids
    ]

    return {
        "success": True,
        "allocation_mode": mode,
        "prevent_symbol_collision": prevent_symbol_collision,
        "skipped_collisions": skipped_collisions,
        "summary": {
            "initial_capital": round(total_cap, 2),
            "final_equity": equity,
            "combined_net_pnl": round(equity - total_cap, 2),
            "combined_roi_pct": combined_roi,
            "combined_max_dd_pct": round(max_dd, 2),
            "avg_individual_dd_pct": avg_ind_dd,
            "dd_reduction_pct": dd_reduction,
            "combined_win_rate_pct": combined_wr,
            "combined_profit_factor": combined_pf,
            "combined_sharpe": sharpe,
            "total_trades": n_trades,
            "total_fees": total_fees,
            "avg_correlation": avg_corr,
        },
        "allocations": alloc_rows,
        "overlap_warnings": overlap_warnings,
        "correlation_matrix": matrix,
        "equity_curve": equity_curve,
    }
