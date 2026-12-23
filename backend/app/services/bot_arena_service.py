import asyncio
import json
import logging
import math
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .binance_service import binance_service
from .auto_bot_service import auto_bot_service

logger = logging.getLogger("bot_arena_service")


BOT_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "turbo_scalp": {
        "id": "turbo_scalp",
        "name": "Turbo Momentum Scalper",
        "badge": "TURBO 3m",
        "accent": "amber",
        "description": "Entry cepat saat lonjakan Volume Spike (>1.6x) + Candle Delta Dominance + Breakout mikro di TF 3m.",
        "strategy_type": "turbo_momentum",
        "default_config": {
            "enabled": True,
            "timeframe": "3m",
            "watchlist": ["SOLUSDT", "DOGEUSDT", "SUIUSDT", "ETHUSDT", "BTCUSDT"],
            "risk_per_trade_pct": 3.0,
            "leverage": 15,
            "max_concurrent_positions": 3,
            "min_rr": 1.6,
            "daily_loss_limit_pct": 12.0,
            "cooldown_minutes": 10,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 0.75,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "snowball": {
        "id": "snowball",
        "name": "Snowball Anti-Martingale",
        "badge": "SNOWBALL 5m",
        "accent": "cyan",
        "description": "Gaya 'Akun Bakar' terkontrol: lipat gandakan taruhan HANYA saat MENANG untuk incar 3 Win beruntun (Jackpot), reset saat kalah.",
        "strategy_type": "snowball_anti_martingale",
        "default_config": {
            "enabled": True,
            "timeframe": "5m",
            "watchlist": ["SOLUSDT", "DOGEUSDT", "SUIUSDT", "ETHUSDT", "BTCUSDT"],
            "risk_per_trade_pct": 2.5,
            "leverage": 20,
            "max_concurrent_positions": 1,
            "min_rr": 1.8,
            "daily_loss_limit_pct": 15.0,
            "cooldown_minutes": 10,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 0.85,
            "multiplier": 1.8,
            "max_steps": 3,
        },
    },
    "martingale": {
        "id": "martingale",
        "name": "Martingale Recovery Scalper",
        "badge": "MARTINGALE 5m",
        "accent": "rose",
        "description": "Mean-reversion bounce (RSI + Bollinger + Wick Rejection) dengan pengganda lot terkontrol saat loss (Hard-Cap Max 4 Step).",
        "strategy_type": "martingale_recovery",
        "default_config": {
            "enabled": True,
            "timeframe": "5m",
            "watchlist": ["SOLUSDT", "DOGEUSDT", "SUIUSDT", "ETHUSDT", "BTCUSDT"],
            "risk_per_trade_pct": 1.0,
            "leverage": 15,
            "max_concurrent_positions": 1,
            "min_rr": 1.35,
            "daily_loss_limit_pct": 20.0,
            "cooldown_minutes": 8,
            "order_type": "MARKET",
            "auto_be_enabled": False,
            "auto_be_r_trigger": 1.0,
            "multiplier": 1.8,
            "max_steps": 4,
        },
    },
}


def _ema(values: List[float], period: int) -> List[float]:
    if not values:
        return []
    k = 2.0 / (period + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1.0 - k))
    return out


def _rsi(closes: List[float], period: int = 14) -> float:
    if len(closes) < period + 2:
        return 50.0
    gains = []
    losses = []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss <= 1e-12:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def _atr(highs: List[float], lows: List[float], closes: List[float], period: int = 14) -> float:
    if len(closes) < period + 2:
        return 0.0
    trs = []
    for i in range(1, len(closes)):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
        trs.append(tr)
    if len(trs) < period:
        return sum(trs) / max(1, len(trs))
    atr_val = sum(trs[:period]) / period
    for tr in trs[period:]:
        atr_val = (atr_val * (period - 1) + tr) / period
    return atr_val


def _bollinger(closes: List[float], period: int = 20, mult: float = 2.0) -> Tuple[float, float, float]:
    if len(closes) < period:
        p = closes[-1] if closes else 0.0
        return p, p, p
    window = closes[-period:]
    mean = sum(window) / period
    var = sum((x - mean) ** 2 for x in window) / period
    std = math.sqrt(max(0.0, var))
    return mean + mult * std, mean, mean - mult * std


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
    if price >= 100:
        return round(qty, 3)
    if price >= 1:
        return round(qty, 2)
    return round(qty, 0)


class BotArenaService:
    """
    Isolated Multi-Bot Scalping Arena Engine:
    - Runs 3 distinct short-TF bots (Turbo 3m, Snowball 5m, Martingale 5m) concurrently in paper mode
    - Each bot owns its own virtual $500 wallet, positions, journal, KPIs, and settings
    - Shares lightweight Binance ticker & kline fetches across bots to stay gentle on 1 vCPU VPS
    """

    def __init__(self) -> None:
        self._storage_dir = Path("data")
        self._state_path = self._storage_dir / "bot_arena_state.json"
        self.bots: Dict[str, Dict[str, Any]] = {}
        self._cooldowns: Dict[str, Dict[str, float]] = {}  # bot_id -> {symbol: until_ts}
        self._last_candle_acted: Dict[str, Dict[str, int]] = {}  # bot_id -> {symbol: candle_time}
        self._price_cache: Dict[str, float] = {}
        self._price_cache_ts: float = 0.0
        self._is_running: bool = False
        self._task: Optional[asyncio.Task] = None
        self._last_monitor_ts: float = 0.0
        self._last_scan_ts: float = 0.0
        self._init_or_load_state()

    def _create_default_bot_state(self, bot_id: str, initial_balance: float = 500.0) -> Dict[str, Any]:
        tpl = BOT_TEMPLATES[bot_id]
        clean_bal = round(float(initial_balance), 2)
        return {
            "id": bot_id,
            "name": tpl["name"],
            "badge": tpl["badge"],
            "accent": tpl["accent"],
            "description": tpl["description"],
            "strategy_type": tpl["strategy_type"],
            "config": dict(tpl["default_config"]),
            "initial_balance": clean_bal,
            "wallet_usdt": clean_bal,
            "peak_equity": clean_bal,
            "max_drawdown_pct": 0.0,
            "positions": [],
            "journal": [],
            "logs": [
                {
                    "id": str(uuid.uuid4())[:8],
                    "time": int(time.time()),
                    "time_str": time.strftime("%H:%M:%S"),
                    "level": "INFO",
                    "symbol": "",
                    "message": f"Arena bot {tpl['name']} siap bertanding dengan modal ${clean_bal:,.2f} USDT.",
                }
            ],
            "daily_stats": {
                "date": time.strftime("%Y-%m-%d"),
                "start_equity": clean_bal,
                "realized_pnl": 0.0,
                "trades_executed": 0,
                "circuit_breaker_tripped": False,
                "circuit_breaker_reason": "",
            },
            "strategy_state": {
                "current_step": 1,
                "current_streak": 0,
                "best_streak": 0,
                "jackpots_hit": 0,
                "hard_resets": 0,
            },
        }

    def _init_or_load_state(self) -> None:
        loaded: Dict[str, Any] = {}
        try:
            if self._state_path.exists():
                with open(self._state_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f) or {}
        except Exception as e:
            logger.warning(f"Failed loading bot_arena_state.json: {e}")

        saved_bots = loaded.get("bots") if isinstance(loaded.get("bots"), dict) else {}
        for bot_id, tpl in BOT_TEMPLATES.items():
            if bot_id in saved_bots and isinstance(saved_bots[bot_id], dict):
                base = self._create_default_bot_state(bot_id)
                sb = saved_bots[bot_id]
                # Merge config defaults + saved overrides
                cfg = dict(tpl["default_config"])
                if isinstance(sb.get("config"), dict):
                    cfg.update(sb["config"])
                base["config"] = cfg
                for k in ("initial_balance", "wallet_usdt", "peak_equity", "max_drawdown_pct"):
                    if k in sb:
                        base[k] = float(sb[k])
                if isinstance(sb.get("positions"), list):
                    base["positions"] = sb["positions"]
                if isinstance(sb.get("journal"), list):
                    base["journal"] = sb["journal"][:250]
                if isinstance(sb.get("logs"), list):
                    base["logs"] = sb["logs"][:80]
                if isinstance(sb.get("daily_stats"), dict):
                    base["daily_stats"].update(sb["daily_stats"])
                if isinstance(sb.get("strategy_state"), dict):
                    base["strategy_state"].update(sb["strategy_state"])
                self.bots[bot_id] = base
            else:
                self.bots[bot_id] = self._create_default_bot_state(bot_id, 500.0)

            self._cooldowns.setdefault(bot_id, {})
            self._last_candle_acted.setdefault(bot_id, {})

        self._save_state()

    def _save_state(self) -> None:
        try:
            self._storage_dir.mkdir(parents=True, exist_ok=True)
            with open(self._state_path, "w", encoding="utf-8") as f:
                json.dump({"bots": self.bots}, f, indent=2)
        except Exception as e:
            logger.warning(f"Failed saving bot_arena_state.json: {e}")

    def _add_log(self, bot_id: str, level: str, message: str, symbol: str = "") -> None:
        bot = self.bots.get(bot_id)
        if not bot:
            return
        bot["logs"].insert(
            0,
            {
                "id": str(uuid.uuid4())[:8],
                "time": int(time.time()),
                "time_str": time.strftime("%H:%M:%S"),
                "level": level,
                "symbol": symbol,
                "message": message,
            },
        )
        bot["logs"] = bot["logs"][:80]

    async def _get_live_prices(self, force: bool = False) -> Dict[str, float]:
        now = time.time()
        if not force and self._price_cache and (now - self._price_cache_ts) < 6.0:
            return self._price_cache
        try:
            tickers = await binance_service.get_live_ticker_batch(market="futures")
            if tickers:
                self._price_cache = {t["s"]: float(t["c"]) for t in tickers if "s" in t and "c" in t}
                self._price_cache_ts = now
        except Exception as e:
            logger.debug(f"Arena ticker fetch error: {e}")
        return self._price_cache

    def _compute_bot_equity(self, bot: Dict[str, Any], prices: Dict[str, float]) -> Tuple[float, float, float]:
        free = float(bot.get("wallet_usdt", 0.0))
        locked = 0.0
        unpnl = 0.0
        for p in bot.get("positions", []):
            if p.get("status") not in ("FILLED", "NEW"):
                continue
            margin = float(p.get("margin", 0.0))
            locked += margin
            if p.get("status") == "FILLED":
                sym = p.get("symbol", "")
                ep = float(p.get("entry_price", 0.0))
                qty = float(p.get("qty", 0.0))
                mp = prices.get(sym, ep)
                diff = (mp - ep) if p.get("side") == "LONG" else (ep - mp)
                unpnl += diff * qty
        equity = round(free + locked + unpnl, 2)
        return equity, round(locked, 2), round(unpnl, 2)

    def _update_drawdown(self, bot: Dict[str, Any], equity: float) -> None:
        if equity > float(bot.get("peak_equity", 0.0)):
            bot["peak_equity"] = equity
        peak = float(bot.get("peak_equity", 0.0))
        if peak > 0:
            dd = ((peak - equity) / peak) * 100.0
            if dd > float(bot.get("max_drawdown_pct", 0.0)):
                bot["max_drawdown_pct"] = round(dd, 2)

    def _reset_daily_if_needed(self, bot: Dict[str, Any], equity: float) -> None:
        today = time.strftime("%Y-%m-%d")
        ds = bot["daily_stats"]
        if ds.get("date") != today:
            bot["daily_stats"] = {
                "date": today,
                "start_equity": equity,
                "realized_pnl": 0.0,
                "trades_executed": 0,
                "circuit_breaker_tripped": False,
                "circuit_breaker_reason": "",
            }

    def _check_circuit_breaker(self, bot: Dict[str, Any], equity: float) -> bool:
        self._reset_daily_if_needed(bot, equity)
        ds = bot["daily_stats"]
        if ds.get("circuit_breaker_tripped"):
            return True
        start_eq = float(ds.get("start_equity", 0.0))
        max_loss_pct = float(bot["config"].get("daily_loss_limit_pct", 15.0))
        if start_eq > 0 and equity > 0:
            dd = ((start_eq - equity) / start_eq) * 100.0
            if dd >= max_loss_pct:
                reason = f"Daily Loss Limit tercapai (-{dd:.1f}% >= -{max_loss_pct}%)."
                ds["circuit_breaker_tripped"] = True
                ds["circuit_breaker_reason"] = reason
                bot["config"]["enabled"] = False
                self._add_log(bot["id"], "ERROR", f"🛑 CIRCUIT BREAKER: {reason} Bot dijeda otomatis.")
                return True
        return False

    def _close_position(
        self,
        bot: Dict[str, Any],
        pos: Dict[str, Any],
        close_price: float,
        reason: str,
    ) -> float:
        ep = float(pos["entry_price"])
        qty = float(pos["qty"])
        margin = float(pos["margin"])
        is_long = pos["side"] == "LONG"
        order_type = str(pos.get("order_type", "MARKET")).upper()

        diff = (close_price - ep) if is_long else (ep - close_price)
        gross_pnl = round(diff * qty, 4)
        entry_fee_rate = 0.0002 if order_type == "LIMIT" else 0.0005
        fee = round(ep * qty * entry_fee_rate + close_price * qty * 0.0005, 4)
        net_pnl = round(gross_pnl - fee, 2)
        roe_pct = round((net_pnl / margin) * 100.0, 2) if margin > 0 else 0.0

        # Refund margin + net PnL (clamp wallet at 0)
        bot["wallet_usdt"] = round(max(0.0, float(bot["wallet_usdt"]) + margin + net_pnl), 2)
        bot["daily_stats"]["realized_pnl"] = round(float(bot["daily_stats"].get("realized_pnl", 0.0)) + net_pnl, 2)

        outcome = "WIN" if net_pnl > 0 else ("LOSS" if net_pnl < 0 else "BE")
        record = {
            "id": pos["id"],
            "symbol": pos["symbol"],
            "side": pos["side"],
            "timeframe": pos.get("timeframe", bot["config"].get("timeframe")),
            "entry_price": ep,
            "close_price": _round_price(close_price),
            "stop_loss": pos.get("stop_loss"),
            "take_profit": pos.get("take_profit"),
            "qty": qty,
            "margin": round(margin, 2),
            "leverage": pos.get("leverage", 15),
            "gross_pnl": round(gross_pnl, 2),
            "fee": round(fee, 2),
            "realized_pnl": net_pnl,
            "roe_pct": roe_pct,
            "outcome": outcome,
            "close_reason": reason,
            "be_moved": bool(pos.get("be_moved", False)),
            "step_label": pos.get("step_label", "Step 1"),
            "opened_at": pos.get("opened_at"),
            "opened_at_str": pos.get("opened_at_str"),
            "closed_at": int(time.time()),
            "closed_at_str": time.strftime("%Y-%m-%d %H:%M"),
        }
        bot["journal"].insert(0, record)
        bot["journal"] = bot["journal"][:250]

        # Update strategy state (Snowball streak / Martingale step)
        st = bot["strategy_state"]
        cfg = bot["config"]
        stype = bot["strategy_type"]

        if stype == "snowball_anti_martingale":
            target_streak = int(cfg.get("max_steps", 3))
            if outcome == "WIN":
                st["current_streak"] = int(st.get("current_streak", 0)) + 1
                st["best_streak"] = max(int(st.get("best_streak", 0)), st["current_streak"])
                if st["current_streak"] >= target_streak:
                    st["jackpots_hit"] = int(st.get("jackpots_hit", 0)) + 1
                    st["current_streak"] = 0
                    st["current_step"] = 1
                    self._add_log(
                        bot["id"],
                        "SUCCESS",
                        f"🎉 JACKPOT SNOWBALL ({target_streak}/{target_streak} Win)! Profit +${net_pnl:.2f} dikunci, taruhan reset ke Step 1.",
                        pos["symbol"],
                    )
                else:
                    st["current_step"] = st["current_streak"] + 1
                    self._add_log(
                        bot["id"],
                        "SUCCESS",
                        f"❄️ WIN {pos['symbol']} (+${net_pnl:.2f})! Snowball lanjut ke Step {st['current_step']}/{target_streak}.",
                        pos["symbol"],
                    )
            else:
                st["current_streak"] = 0
                st["current_step"] = 1
                self._add_log(
                    bot["id"],
                    "WARN",
                    f"❄️ {reason} {pos['symbol']} (${net_pnl:+.2f}). Snowball reset aman ke Step 1.",
                    pos["symbol"],
                )
        elif stype == "martingale_recovery":
            max_steps = int(cfg.get("max_steps", 4))
            if outcome == "WIN":
                prev_step = int(st.get("current_step", 1))
                st["current_step"] = 1
                st["current_streak"] = int(st.get("current_streak", 0)) + 1
                st["best_streak"] = max(int(st.get("best_streak", 0)), st["current_streak"])
                self._add_log(
                    bot["id"],
                    "SUCCESS",
                    f"🎲 RECOVERY WIN {pos['symbol']} di Step {prev_step} (+${net_pnl:.2f})! Reset ke Step 1.",
                    pos["symbol"],
                )
            elif outcome == "LOSS":
                st["current_streak"] = 0
                cur_step = int(st.get("current_step", 1))
                if cur_step >= max_steps:
                    st["current_step"] = 1
                    st["hard_resets"] = int(st.get("hard_resets", 0)) + 1
                    self._add_log(
                        bot["id"],
                        "ERROR",
                        f"🛑 Martingale Hard-Cap Step {max_steps}/{max_steps} kena SL (${net_pnl:.2f}). Reset aman ke Step 1.",
                        pos["symbol"],
                    )
                else:
                    st["current_step"] = cur_step + 1
                    self._add_log(
                        bot["id"],
                        "WARN",
                        f"🎲 SL {pos['symbol']} (${net_pnl:.2f}). Martingale naik ke Step {st['current_step']}/{max_steps} ({cfg.get('multiplier', 1.8)}x).",
                        pos["symbol"],
                    )
        else:
            if outcome == "WIN":
                st["current_streak"] = int(st.get("current_streak", 0)) + 1
                st["best_streak"] = max(int(st.get("best_streak", 0)), st["current_streak"])
                self._add_log(
                    bot["id"],
                    "SUCCESS",
                    f"⚡ {reason} {pos['symbol']} {pos['side']} (+${net_pnl:.2f} | ROE {roe_pct:+.1f}%).",
                    pos["symbol"],
                )
            else:
                st["current_streak"] = 0
                self._add_log(
                    bot["id"],
                    "WARN",
                    f"⚡ {reason} {pos['symbol']} {pos['side']} (${net_pnl:+.2f} | ROE {roe_pct:+.1f}%).",
                    pos["symbol"],
                )

        # Remove position from active list
        bot["positions"] = [p for p in bot["positions"] if p["id"] != pos["id"]]
        return net_pnl

    async def monitor_positions(self) -> int:
        """Check all open Arena positions for TP, SL, Liquidation, and Auto-BE+."""
        has_open = any(bool(b.get("positions")) for b in self.bots.values())
        if not has_open:
            return 0

        prices = await self._get_live_prices(force=True)
        if not prices:
            return 0

        closed_total = 0
        changed = False

        for bot_id, bot in self.bots.items():
            cfg = bot["config"]
            for pos in list(bot.get("positions", [])):
                sym = pos["symbol"]
                cur_p = prices.get(sym)
                if not cur_p or cur_p <= 0:
                    continue

                ep = float(pos["entry_price"])
                sl = float(pos["stop_loss"])
                tp = float(pos["take_profit"])
                qty = float(pos["qty"])
                margin = float(pos["margin"])
                is_long = pos["side"] == "LONG"

                # 1. Check pending LIMIT fills
                if pos.get("status") == "NEW":
                    if (is_long and cur_p <= ep) or (not is_long and cur_p >= ep):
                        pos["status"] = "FILLED"
                        pos["opened_at"] = int(time.time())
                        changed = True
                        self._add_log(bot_id, "INFO", f"✅ LIMIT {pos['side']} {sym} terisi @ ${ep}.", sym)
                    continue

                # 2. Check realistic liquidation (-95% margin)
                unreal = ((cur_p - ep) if is_long else (ep - cur_p)) * qty
                if margin > 0 and unreal <= -0.95 * margin:
                    self._close_position(bot, pos, cur_p, "Liquidated")
                    closed_total += 1
                    changed = True
                    continue

                # 3. Check TP / SL triggers
                if is_long:
                    if cur_p >= tp:
                        self._close_position(bot, pos, tp, "Take Profit Hit")
                        closed_total += 1
                        changed = True
                        continue
                    if cur_p <= sl:
                        reason = "Breakeven SL+ Hit" if pos.get("be_moved") else "Stop Loss Hit"
                        self._close_position(bot, pos, sl, reason)
                        closed_total += 1
                        changed = True
                        continue
                else:
                    if cur_p <= tp:
                        self._close_position(bot, pos, tp, "Take Profit Hit")
                        closed_total += 1
                        changed = True
                        continue
                    if cur_p >= sl:
                        reason = "Breakeven SL+ Hit" if pos.get("be_moved") else "Stop Loss Hit"
                        self._close_position(bot, pos, sl, reason)
                        closed_total += 1
                        changed = True
                        continue

                # 4. Auto-Breakeven SL+ (+0.16% net-positive after fees)
                if cfg.get("auto_be_enabled") and not pos.get("be_moved"):
                    init_risk_dist = float(pos.get("init_sl_dist", abs(ep - sl)))
                    r_trigger = float(cfg.get("auto_be_r_trigger", 0.8))
                    if init_risk_dist > 0:
                        prog = (cur_p - ep) if is_long else (ep - cur_p)
                        if prog >= init_risk_dist * r_trigger:
                            be_p = _round_price(ep * 1.0016 if is_long else ep * 0.9984)
                            pos["stop_loss"] = be_p
                            pos["be_moved"] = True
                            changed = True
                            self._add_log(
                                bot_id,
                                "SUCCESS",
                                f"🛡️ Auto-BE SL+ {sym} digeser aman ke ${be_p} (profit >= {r_trigger:.2f}R).",
                                sym,
                            )

            equity, _, _ = self._compute_bot_equity(bot, prices)
            self._update_drawdown(bot, equity)

        if changed:
            self._save_state()
        return closed_total

    def _evaluate_signal(
        self,
        bot_id: str,
        bot: Dict[str, Any],
        symbol: str,
        candles: List[Any],
        live_price: float,
    ) -> Optional[Dict[str, Any]]:
        """Lightweight, zero-bloat short-TF strategy evaluators using OHLCV + Taker Buy Volume."""
        if len(candles) < 35 or live_price <= 0:
            return None

        # Use closed candles up to c[-2] to prevent intra-candle repainting!
        closed = candles[:-1] if not getattr(candles[-1], "is_closed", False) else candles
        if len(closed) < 30:
            return None

        c_last = closed[-1]
        closes = [float(c.close) for c in closed]
        highs = [float(c.high) for c in closed]
        lows = [float(c.low) for c in closed]
        opens = [float(c.open) for c in closed]
        vols = [float(c.volume) for c in closed]

        vol_sma20 = sum(vols[-21:-1]) / 20.0 if len(vols) >= 21 else (sum(vols) / max(1, len(vols)))
        vol_ratio = (vols[-1] / vol_sma20) if vol_sma20 > 0 else 1.0
        tbv = float(getattr(c_last, "taker_buy_volume", 0.0) or 0.0)
        buy_dom = (tbv / vols[-1]) if (vols[-1] > 0 and tbv > 0) else 0.50

        ema9 = _ema(closes, 9)
        ema21 = _ema(closes, 21)
        ema50 = _ema(closes, 50)
        rsi14 = _rsi(closes, 14)
        atr14 = _atr(highs, lows, closes, 14)

        rng = max(1e-9, highs[-1] - lows[-1])
        body = abs(closes[-1] - opens[-1])
        body_ratio = body / rng
        upper_wick = highs[-1] - max(opens[-1], closes[-1])
        lower_wick = min(opens[-1], closes[-1]) - lows[-1]
        is_bull = closes[-1] > opens[-1]
        is_bear = closes[-1] < opens[-1]

        stype = bot["strategy_type"]
        cfg = bot["config"]
        min_rr = float(cfg.get("min_rr", 1.6))
        order_type = str(cfg.get("order_type", "MARKET")).upper()
        rt_fee_rate = 0.0010 if order_type == "MARKET" else 0.0007
        direction: Optional[str] = None
        reason = ""
        min_sl_pct = 0.0070  # >= 0.70% SL floor so 0.10% fee stays <= 14% of risk!

        if stype == "turbo_momentum":
            prev5_high = max(highs[-6:-1])
            prev5_low = min(lows[-6:-1])
            min_sl_pct = 0.0068
            if (
                ema9[-1] > ema21[-1]
                and is_bull
                and body_ratio >= 0.45
                and vol_ratio >= 1.55
                and buy_dom >= 0.57
                and closes[-1] > prev5_high
            ):
                direction = "LONG"
                reason = f"Vol {vol_ratio:.1f}x + BuyDom {buy_dom*100:.0f}% + Breakout"
            elif (
                ema9[-1] < ema21[-1]
                and is_bear
                and body_ratio >= 0.45
                and vol_ratio >= 1.55
                and buy_dom <= 0.43
                and closes[-1] < prev5_low
            ):
                direction = "SHORT"
                reason = f"Vol {vol_ratio:.1f}x + SellDom {(1-buy_dom)*100:.0f}% + Breakdown"
            sl_dist = max(1.45 * atr14, live_price * min_sl_pct)

        elif stype == "snowball_anti_martingale":
            min_sl_pct = 0.0075
            if (
                ema9[-1] > ema21[-1] > ema50[-1]
                and 52.0 <= rsi14 <= 72.0
                and is_bull
                and body_ratio >= 0.40
                and vol_ratio >= 1.25
                and buy_dom >= 0.54
            ):
                direction = "LONG"
                reason = f"Trend EMA9>21>50 + RSI {rsi14:.0f} + Vol {vol_ratio:.1f}x"
            elif (
                ema9[-1] < ema21[-1] < ema50[-1]
                and 28.0 <= rsi14 <= 48.0
                and is_bear
                and body_ratio >= 0.40
                and vol_ratio >= 1.25
                and buy_dom <= 0.46
            ):
                direction = "SHORT"
                reason = f"Trend EMA9<21<50 + RSI {rsi14:.0f} + Vol {vol_ratio:.1f}x"
            sl_dist = max(1.6 * atr14, live_price * min_sl_pct)

        elif stype == "martingale_recovery":
            bb_up, bb_mid, bb_lo = _bollinger(closes, 20, 2.0)
            min_sl_pct = 0.0070
            bull_reject = (lows[-1] <= bb_lo or rsi14 <= 33.0) and (
                is_bull or (lower_wick / rng) >= 0.42 or buy_dom >= 0.54
            )
            bear_reject = (highs[-1] >= bb_up or rsi14 >= 67.0) and (
                is_bear or (upper_wick / rng) >= 0.42 or buy_dom <= 0.46
            )
            if bull_reject:
                direction = "LONG"
                reason = f"Oversold Bounce (RSI {rsi14:.0f}, BB Lower)"
            elif bear_reject:
                direction = "SHORT"
                reason = f"Overbought Reject (RSI {rsi14:.0f}, BB Upper)"
            sl_dist = max(1.5 * atr14, live_price * min_sl_pct)
        else:
            return None

        if not direction:
            return None

        # Ensure candle hasn't already been traded by this bot
        c_time = int(getattr(c_last, "time", 0))
        if self._last_candle_acted.get(bot_id, {}).get(symbol) == c_time:
            return None

        # Compute Fee-Adjusted TP distance so Net R:R after fees >= min_rr
        fee_unit = live_price * rt_fee_rate
        net_sl_dist = sl_dist + fee_unit
        tp_dist = (net_sl_dist * min_rr) + fee_unit

        if direction == "LONG":
            sl_price = _round_price(live_price - sl_dist)
            tp_price = _round_price(live_price + tp_dist)
        else:
            sl_price = _round_price(live_price + sl_dist)
            tp_price = _round_price(live_price - tp_dist)

        return {
            "symbol": symbol,
            "direction": direction,
            "entry_price": live_price,
            "stop_loss": sl_price,
            "take_profit": tp_price,
            "sl_dist": sl_dist,
            "net_sl_dist": net_sl_dist,
            "net_rr": round(min_rr, 2),
            "candle_time": c_time,
            "reason": reason,
        }

    def _compute_effective_risk_pct(self, bot: Dict[str, Any]) -> Tuple[float, str]:
        cfg = bot["config"]
        st = bot["strategy_state"]
        base_risk = float(cfg.get("risk_per_trade_pct", 2.0))
        mult = float(cfg.get("multiplier", 1.0))
        max_steps = int(cfg.get("max_steps", 1))
        cur_step = max(1, min(int(st.get("current_step", 1)), max(1, max_steps)))

        if bot["strategy_type"] == "snowball_anti_martingale":
            eff = min(25.0, base_risk * (mult ** (cur_step - 1)))
            return round(eff, 2), f"Snowball {cur_step}/{max_steps}"
        if bot["strategy_type"] == "martingale_recovery":
            eff = min(20.0, base_risk * (mult ** (cur_step - 1)))
            return round(eff, 2), f"Martingale {cur_step}/{max_steps}"
        return round(base_risk, 2), "Turbo Fixed"

    async def scan_bot(self, bot_id: str, shared_klines: Optional[Dict[Tuple[str, str], List[Any]]] = None) -> int:
        bot = self.bots.get(bot_id)
        if not bot or not bot["config"].get("enabled"):
            return 0

        prices = await self._get_live_prices()
        equity, _, _ = self._compute_bot_equity(bot, prices)
        if equity < 10.0 or self._check_circuit_breaker(bot, equity):
            return 0

        cfg = bot["config"]
        max_pos = int(cfg.get("max_concurrent_positions", 1))
        if len(bot["positions"]) >= max_pos:
            return 0

        tf = str(cfg.get("timeframe", "5m"))
        watchlist = cfg.get("watchlist", ["SOLUSDT", "DOGEUSDT", "SUIUSDT", "ETHUSDT", "BTCUSDT"])
        open_syms = {p["symbol"] for p in bot["positions"]}
        now = time.time()
        acted = 0

        for sym in watchlist:
            if len(bot["positions"]) >= max_pos:
                break
            sym = str(sym).upper().strip()
            if not sym or sym in open_syms:
                continue
            if self._cooldowns.get(bot_id, {}).get(sym, 0.0) > now:
                continue

            live_p = prices.get(sym, 0.0)
            if live_p <= 0:
                continue

            cache_key = (sym, tf)
            candles = None
            if shared_klines is not None and cache_key in shared_klines:
                candles = shared_klines[cache_key]
            else:
                try:
                    candles, _ = await binance_service.get_klines(symbol=sym, interval=tf, limit=70, market="futures")
                    if shared_klines is not None:
                        shared_klines[cache_key] = candles
                except Exception as e:
                    logger.debug(f"Arena kline fetch failed for {sym} {tf}: {e}")
                    continue

            sig = self._evaluate_signal(bot_id, bot, sym, candles, live_p)
            if not sig:
                continue

            eff_risk_pct, step_label = self._compute_effective_risk_pct(bot)
            risk_usd = equity * (eff_risk_pct / 100.0)
            net_sl_dist = float(sig["net_sl_dist"])
            if net_sl_dist <= 0:
                continue

            order_type = str(cfg.get("order_type", "MARKET")).upper()
            leverage = max(1, int(cfg.get("leverage", 15)))
            is_long = sig["direction"] == "LONG"

            # Realistic MARKET fill slippage (+0.015%)
            exec_p = _round_price(live_p * (1.00015 if is_long else 0.99985)) if order_type == "MARKET" else _round_price(live_p)
            qty = risk_usd / net_sl_dist

            # Cap notional to safe available margin (leave 15% buffer)
            free_cash = float(bot["wallet_usdt"])
            max_notional = min(equity * leverage * 0.65, free_cash * leverage * 0.88)
            if qty * exec_p > max_notional:
                qty = max_notional / exec_p

            qty = _round_qty(qty, exec_p)
            notional = qty * exec_p
            if qty <= 0 or notional < 5.0:
                continue

            req_margin = round(notional / leverage, 2)
            if req_margin > free_cash:
                continue

            bot["wallet_usdt"] = round(free_cash - req_margin, 2)
            bot["daily_stats"]["trades_executed"] = int(bot["daily_stats"].get("trades_executed", 0)) + 1

            pos = {
                "id": f"{bot_id}_{int(time.time()*1000)}_{uuid.uuid4().hex[:4]}",
                "symbol": sym,
                "side": sig["direction"],
                "timeframe": tf,
                "order_type": order_type,
                "status": "FILLED",
                "entry_price": exec_p,
                "stop_loss": sig["stop_loss"],
                "take_profit": sig["take_profit"],
                "init_sl_dist": sig["sl_dist"],
                "qty": qty,
                "margin": req_margin,
                "leverage": leverage,
                "risk_pct": eff_risk_pct,
                "step_label": step_label,
                "be_moved": False,
                "reason": sig["reason"],
                "opened_at": int(time.time()),
                "opened_at_str": time.strftime("%Y-%m-%d %H:%M"),
            }
            bot["positions"].append(pos)
            open_syms.add(sym)
            self._cooldowns.setdefault(bot_id, {})[sym] = now + int(cfg.get("cooldown_minutes", 10)) * 60
            self._last_candle_acted.setdefault(bot_id, {})[sym] = int(sig["candle_time"])
            acted += 1

            self._add_log(
                bot_id,
                "SUCCESS",
                f"🚀 [{step_label}] {sig['direction']} {qty} {sym} @ ${exec_p} (Risk {eff_risk_pct}% | SL ${sig['stop_loss']} | TP ${sig['take_profit']}) — {sig['reason']}",
                sym,
            )

        if acted > 0:
            self._save_state()
        return acted

    async def scan_all_bots(self) -> Dict[str, int]:
        shared_klines: Dict[Tuple[str, str], List[Any]] = {}
        results: Dict[str, int] = {}
        for bot_id in self.bots:
            results[bot_id] = await self.scan_bot(bot_id, shared_klines=shared_klines)
        return results

    def _compute_kpi(self, bot: Dict[str, Any], equity: float) -> Dict[str, Any]:
        journal = bot.get("journal", [])
        wins = [j for j in journal if float(j.get("realized_pnl", 0)) > 0]
        losses = [j for j in journal if float(j.get("realized_pnl", 0)) < 0]
        sum_win = sum(float(j.get("realized_pnl", 0)) for j in wins)
        sum_loss = abs(sum(float(j.get("realized_pnl", 0)) for j in losses))
        total_fees = round(sum(float(j.get("fee", 0)) for j in journal), 2)
        net_pnl = round(sum(float(j.get("realized_pnl", 0)) for j in journal), 2)
        avg_win = round(sum_win / len(wins), 2) if wins else 0.0
        avg_loss = round(sum_loss / len(losses), 2) if losses else 0.0
        realized_rr = round(avg_win / avg_loss, 2) if avg_loss > 0 else 0.0
        win_rate = round((len(wins) / len(journal)) * 100.0, 1) if journal else 0.0
        pf = round(sum_win / sum_loss, 2) if sum_loss > 0 else (99.0 if sum_win > 0 else 0.0)
        init_bal = float(bot.get("initial_balance", 500.0)) or 500.0
        roi_pct = round(((equity - init_bal) / init_bal) * 100.0, 2)

        return {
            "total_trades": len(journal),
            "open_trades": len(bot.get("positions", [])),
            "wins": len(wins),
            "losses": len(losses),
            "win_rate_pct": win_rate,
            "net_pnl": net_pnl,
            "roi_pct": roi_pct,
            "profit_factor": pf,
            "avg_win": avg_win,
            "avg_loss": avg_loss,
            "realized_rr": realized_rr,
            "total_fees": total_fees,
            "max_drawdown_pct": round(float(bot.get("max_drawdown_pct", 0.0)), 2),
        }

    def _enrich_positions(self, bot: Dict[str, Any], prices: Dict[str, float]) -> List[Dict[str, Any]]:
        out = []
        for p in bot.get("positions", []):
            ep = float(p.get("entry_price", 0.0))
            qty = float(p.get("qty", 0.0))
            margin = float(p.get("margin", 0.0))
            mp = prices.get(p["symbol"], ep)
            diff = (mp - ep) if p["side"] == "LONG" else (ep - mp)
            unpnl = round(diff * qty, 2)
            roe = round((unpnl / margin) * 100.0, 2) if margin > 0 else 0.0
            out.append({**p, "mark_price": mp, "unrealized_pnl": unpnl, "roe_pct": roe})
        return out

    async def get_overview(self) -> Dict[str, Any]:
        """Return full Arena state + Head-to-Head Leaderboard including Main Bot (Pro-Shield 15m)."""
        await self.monitor_positions()
        prices = await self._get_live_prices()

        bots_payload: Dict[str, Any] = {}
        leaderboard: List[Dict[str, Any]] = []

        # 1. Include Main Bot (Pro-Shield 15m) from auto_bot_service for direct comparison
        try:
            main_status = await auto_bot_service.get_status_with_positions()
            main_journal = await auto_bot_service.get_bot_journal()
            m_kpi = main_journal.get("kpi", {})
            m_eq = float(main_status.get("account_equity", 500.0) or 500.0)
            m_start = float((main_status.get("daily_stats") or {}).get("start_equity", 500.0) or 500.0)
            m_init = 500.0 if m_start <= 0 else m_start
            m_net = float(m_kpi.get("net_pnl", 0.0) or 0.0)
            m_roi = round(((m_eq - m_init) / m_init) * 100.0, 2) if m_init > 0 else 0.0
            leaderboard.append(
                {
                    "id": "pro_shield_15m",
                    "name": "Pro-Shield SMC (Bot Utama)",
                    "badge": f"UTAMA {main_status['config'].get('timeframe', '15m')}",
                    "accent": "emerald",
                    "is_main_bot": True,
                    "enabled": bool(main_status["config"].get("enabled")),
                    "timeframe": main_status["config"].get("timeframe", "15m"),
                    "equity": round(m_eq, 2),
                    "initial_balance": round(m_init, 2),
                    "roi_pct": m_roi,
                    "net_pnl": round(m_net, 2),
                    "win_rate_pct": float(m_kpi.get("win_rate_pct", 0.0) or 0.0),
                    "profit_factor": float(m_kpi.get("profit_factor", 0.0) or 0.0),
                    "total_trades": int(m_kpi.get("closed_trades", 0) or 0),
                    "open_trades": int(m_kpi.get("open_trades", 0) or 0),
                    "max_drawdown_pct": 0.0,
                    "step_info": f"Risk {main_status['config'].get('risk_per_trade_pct', 1.0)}%",
                }
            )
        except Exception as e:
            logger.debug(f"Failed adding main bot to leaderboard: {e}")

        # 2. Add the 3 Arena Bots
        for bot_id, bot in self.bots.items():
            equity, locked, unpnl = self._compute_bot_equity(bot, prices)
            self._update_drawdown(bot, equity)
            kpi = self._compute_kpi(bot, equity)
            eff_risk, step_label = self._compute_effective_risk_pct(bot)

            bots_payload[bot_id] = {
                "id": bot["id"],
                "name": bot["name"],
                "badge": bot["badge"],
                "accent": bot["accent"],
                "description": bot["description"],
                "strategy_type": bot["strategy_type"],
                "config": bot["config"],
                "initial_balance": bot["initial_balance"],
                "wallet_usdt": bot["wallet_usdt"],
                "locked_margin": locked,
                "unrealized_pnl": unpnl,
                "equity": equity,
                "daily_stats": bot["daily_stats"],
                "strategy_state": bot["strategy_state"],
                "effective_risk_pct": eff_risk,
                "step_label": step_label,
                "kpi": kpi,
                "positions": self._enrich_positions(bot, prices),
                "journal": bot["journal"][:80],
                "logs": bot["logs"][:40],
            }

            leaderboard.append(
                {
                    "id": bot["id"],
                    "name": bot["name"],
                    "badge": f"{bot['badge'].split()[0]} {bot['config'].get('timeframe', '5m')}",
                    "accent": bot["accent"],
                    "is_main_bot": False,
                    "enabled": bool(bot["config"].get("enabled")),
                    "timeframe": bot["config"].get("timeframe", "5m"),
                    "equity": equity,
                    "initial_balance": bot["initial_balance"],
                    "roi_pct": kpi["roi_pct"],
                    "net_pnl": kpi["net_pnl"],
                    "win_rate_pct": kpi["win_rate_pct"],
                    "profit_factor": kpi["profit_factor"],
                    "total_trades": kpi["total_trades"],
                    "open_trades": kpi["open_trades"],
                    "max_drawdown_pct": kpi["max_drawdown_pct"],
                    "step_info": f"{step_label} ({eff_risk}%)",
                }
            )

        # Rank leaderboard by ROI % descending, then Net PnL
        leaderboard.sort(key=lambda x: (x["roi_pct"], x["net_pnl"], x["win_rate_pct"]), reverse=True)
        for idx, row in enumerate(leaderboard):
            row["rank"] = idx + 1

        return {
            "is_worker_running": self._is_running,
            "leaderboard": leaderboard,
            "bots": bots_payload,
        }

    def update_bot_config(self, bot_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        bot = self.bots.get(bot_id)
        if not bot:
            return {"success": False, "message": f"Bot '{bot_id}' tidak ditemukan."}

        allowed = set(BOT_TEMPLATES[bot_id]["default_config"].keys())
        for k, v in updates.items():
            if k in allowed and v is not None:
                if k == "watchlist" and isinstance(v, list):
                    bot["config"][k] = [str(s).upper().strip() for s in v if str(s).strip()][:10]
                else:
                    bot["config"][k] = v

        if updates.get("enabled") is True and bot["daily_stats"].get("circuit_breaker_tripped"):
            bot["daily_stats"]["circuit_breaker_tripped"] = False
            bot["daily_stats"]["circuit_breaker_reason"] = ""

        status_txt = "AKTIF" if bot["config"].get("enabled") else "STANDBY"
        self._add_log(
            bot_id,
            "INFO",
            f"Konfigurasi diperbarui ({status_txt} | TF {bot['config']['timeframe']} | Risk {bot['config']['risk_per_trade_pct']}% | {bot['config']['leverage']}x).",
        )
        self._save_state()
        return {"success": True, "bot": bot}

    def reset_bot(self, bot_id: str, balance_usdt: float = 500.0) -> Dict[str, Any]:
        if bot_id not in self.bots:
            return {"success": False, "message": f"Bot '{bot_id}' tidak ditemukan."}
        old_cfg = dict(self.bots[bot_id]["config"])
        self.bots[bot_id] = self._create_default_bot_state(bot_id, balance_usdt)
        self.bots[bot_id]["config"] = old_cfg
        self._cooldowns[bot_id] = {}
        self._last_candle_acted[bot_id] = {}
        self._save_state()
        return {"success": True, "message": f"Bot {self.bots[bot_id]['name']} direset ke modal ${balance_usdt:,.2f} USDT."}

    def clear_bot_journal(self, bot_id: str) -> Dict[str, Any]:
        bot = self.bots.get(bot_id)
        if not bot:
            return {"success": False, "message": f"Bot '{bot_id}' tidak ditemukan."}
        bot["journal"] = []
        self._add_log(bot_id, "INFO", "🗑️ Jurnal trade bot dibersihkan.")
        self._save_state()
        return {"success": True, "message": f"Jurnal {bot['name']} berhasil dibersihkan."}

    async def close_bot_position(self, bot_id: str, position_id: str) -> Dict[str, Any]:
        bot = self.bots.get(bot_id)
        if not bot:
            return {"success": False, "message": f"Bot '{bot_id}' tidak ditemukan."}
        pos = next((p for p in bot["positions"] if p["id"] == position_id), None)
        if not pos:
            return {"success": False, "message": "Posisi tidak ditemukan."}
        prices = await self._get_live_prices(force=True)
        close_p = prices.get(pos["symbol"], float(pos["entry_price"]))
        pnl = self._close_position(bot, pos, close_p, "Manual Close")
        self._save_state()
        return {"success": True, "realized_pnl": pnl, "message": f"Posisi {pos['symbol']} ditutup (${pnl:+.2f})."}

    async def close_all_bot_positions(self, bot_id: str) -> Dict[str, Any]:
        bot = self.bots.get(bot_id)
        if not bot:
            return {"success": False, "message": f"Bot '{bot_id}' tidak ditemukan."}
        prices = await self._get_live_prices(force=True)
        count = 0
        for pos in list(bot["positions"]):
            close_p = prices.get(pos["symbol"], float(pos["entry_price"]))
            self._close_position(bot, pos, close_p, "Close All")
            count += 1
        self._save_state()
        return {"success": True, "closed": count, "message": f"{count} posisi aktif ditutup."}

    async def start_background_arena(self) -> None:
        self._is_running = True
        logger.info("Multi-Bot Scalping Arena background loop started.")
        await asyncio.sleep(16.0)

        while self._is_running:
            try:
                now = time.time()
                # Every 10s: monitor TP/SL/BE+ across all Arena bots with 1 shared ticker request
                if now - self._last_monitor_ts >= 10.0:
                    self._last_monitor_ts = now
                    await self.monitor_positions()

                # Every 35s: scan enabled Arena bots with shared kline cache
                if now - self._last_scan_ts >= 35.0:
                    self._last_scan_ts = now
                    if any(b["config"].get("enabled") for b in self.bots.values()):
                        await self.scan_all_bots()

                await asyncio.sleep(4.0)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.debug(f"Arena loop error: {e}")
                await asyncio.sleep(10.0)

        self._is_running = False

    def stop_background_arena(self) -> None:
        self._is_running = False
        if self._task and not self._task.done():
            self._task.cancel()


bot_arena_service = BotArenaService()
