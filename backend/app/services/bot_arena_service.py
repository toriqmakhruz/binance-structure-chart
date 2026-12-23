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
from .market_xray_service import market_xray_service

logger = logging.getLogger("bot_arena_service")


BOT_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "turbo_scalp": {
        "id": "turbo_scalp",
        "name": "Turbo Momentum Scalper",
        "badge": "TURBO 3m",
        "accent": "amber",
        "description": "Entry cepat saat lonjakan Volume Spike (>1.55x) + Candle Delta Dominance + Breakout mikro di TF 3m.",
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
    "sweep_sniper": {
        "id": "sweep_sniper",
        "name": "Stop-Hunt Liquidity Sniper",
        "badge": "SWEEP 5m",
        "accent": "violet",
        "description": "Kebalikan breakout: menunggu harga menyapu Swing High/Low (makan SL ritel), lalu entry balik arah saat wick & Delta menolak.",
        "strategy_type": "liquidity_sweep",
        "default_config": {
            "enabled": True,
            "timeframe": "5m",
            "watchlist": ["SOLUSDT", "DOGEUSDT", "SUIUSDT", "ETHUSDT", "BTCUSDT"],
            "risk_per_trade_pct": 1.5,
            "leverage": 15,
            "max_concurrent_positions": 3,
            "min_rr": 2.2,
            "daily_loss_limit_pct": 8.0,
            "cooldown_minutes": 15,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 0.9,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "whale_contrarian": {
        "id": "whale_contrarian",
        "name": "Whale Contrarian & Squeeze",
        "badge": "WHALE 15m",
        "accent": "indigo",
        "description": "Membaca jebakan posisi trader Futures: Whale vs Retail Ratio + Spot/Futures CVD + OI Regime untuk memburu Liquidation Flush / Squeeze.",
        "strategy_type": "whale_contrarian",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 2.0,
            "leverage": 10,
            "max_concurrent_positions": 3,
            "min_rr": 2.2,
            "daily_loss_limit_pct": 8.0,
            "cooldown_minutes": 30,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.0,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "wall_bounce": {
        "id": "wall_bounce",
        "name": "Persistent Wall Bounce",
        "badge": "WALL LIMIT",
        "accent": "teal",
        "description": "Memasang order LIMIT Maker (fee 0.02% irit!) tepat di depan Tembok Bid/Ask Paus ASLI (anti-spoof) dengan SL tipis di belakang tembok.",
        "strategy_type": "wall_bounce_limit",
        "default_config": {
            "enabled": True,
            "timeframe": "5m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 1.5,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 2.4,
            "daily_loss_limit_pct": 8.0,
            "cooldown_minutes": 20,
            "order_type": "LIMIT",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.0,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "grid_harvester": {
        "id": "grid_harvester",
        "name": "Grid Sideways Harvester",
        "badge": "GRID 5m",
        "accent": "sky",
        "description": "Jagoan market datar (ADX < 26): panen bolak-balik beli di 30% bawah & jual di 30% atas kotak range, lengkap dengan Breakout Cut-Loss.",
        "strategy_type": "grid_harvester",
        "default_config": {
            "enabled": True,
            "timeframe": "5m",
            "watchlist": ["SOLUSDT", "DOGEUSDT", "SUIUSDT", "ETHUSDT", "BTCUSDT"],
            "risk_per_trade_pct": 1.5,
            "leverage": 10,
            "max_concurrent_positions": 4,
            "min_rr": 1.4,
            "daily_loss_limit_pct": 10.0,
            "cooldown_minutes": 10,
            "order_type": "MARKET",
            "auto_be_enabled": False,
            "auto_be_r_trigger": 1.0,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "vol_squeeze": {
        "id": "vol_squeeze",
        "name": "Volatility Squeeze Runner",
        "badge": "SQUEEZE 15m",
        "accent": "orange",
        "description": "Menunggu kompresi sempit Bollinger-inside-Keltner, lalu masuk saat meledak disertai Dynamic Trailing Stop untuk menunggangi tren 1:3–1:5+.",
        "strategy_type": "volatility_squeeze_trailing",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 2.0,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 4.5,
            "daily_loss_limit_pct": 8.0,
            "cooldown_minutes": 30,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.0,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "pair_catchup": {
        "id": "pair_catchup",
        "name": "BTC vs Altcoin Catch-Up",
        "badge": "PAIR 15m",
        "accent": "lime",
        "description": "Gaya Hedge Fund Statistical Arbitrage: hitung Z-Score rasio ALT/BTC — masuk ke Altcoin yang tertinggal saat BTC sudah bergerak duluan.",
        "strategy_type": "pair_btc_catchup",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 2.0,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 2.0,
            "daily_loss_limit_pct": 8.0,
            "cooldown_minutes": 25,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 0.85,
            "multiplier": 1.0,
            "max_steps": 1,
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


def _adx(highs: List[float], lows: List[float], closes: List[float], period: int = 14) -> float:
    if len(closes) < period * 2 + 2:
        return 25.0
    trs, plus_dms, minus_dms = [], [], []
    for i in range(1, len(closes)):
        up_move = highs[i] - highs[i - 1]
        down_move = lows[i - 1] - lows[i]
        plus_dm = up_move if (up_move > down_move and up_move > 0) else 0.0
        minus_dm = down_move if (down_move > up_move and down_move > 0) else 0.0
        tr = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        trs.append(tr)
        plus_dms.append(plus_dm)
        minus_dms.append(minus_dm)
    if len(trs) < period * 2:
        return 25.0
    sm_tr = sum(trs[:period])
    sm_p = sum(plus_dms[:period])
    sm_m = sum(minus_dms[:period])
    dxs = []
    for i in range(period, len(trs)):
        sm_tr = sm_tr - (sm_tr / period) + trs[i]
        sm_p = sm_p - (sm_p / period) + plus_dms[i]
        sm_m = sm_m - (sm_m / period) + minus_dms[i]
        if sm_tr <= 1e-12:
            continue
        pdi = 100.0 * (sm_p / sm_tr)
        mdi = 100.0 * (sm_m / sm_tr)
        denom = pdi + mdi
        dxs.append(100.0 * abs(pdi - mdi) / denom if denom > 1e-12 else 0.0)
    if not dxs:
        return 25.0
    return sum(dxs[-period:]) / min(period, len(dxs))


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
    Isolated Multi-Bot Arena Engine (9 Arena Bots + 1 Main Bot = 10-Bot Leaderboard):
    - Every Arena bot owns its own virtual $500 wallet, positions, journal, KPIs, and settings
    - Shares lightweight Binance ticker, kline, and Market X-Ray caches across all bots to stay gentle on 1 vCPU VPS
    """

    def __init__(self) -> None:
        self._storage_dir = Path("data")
        self._state_path = self._storage_dir / "bot_arena_state.json"
        self.bots: Dict[str, Dict[str, Any]] = {}
        self._cooldowns: Dict[str, Dict[str, float]] = {}
        self._last_candle_acted: Dict[str, Dict[str, int]] = {}
        self._price_cache: Dict[str, float] = {}
        self._price_cache_ts: float = 0.0
        self._xray_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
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

    async def _get_shared_xray(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Shared X-Ray cache (60s TTL) for Whale Contrarian & Wall Bounce to keep VPS 1 vCPU light."""
        sym = symbol.upper().strip()
        now = time.time()
        cached = self._xray_cache.get(sym)
        if cached and (now - cached[0]) < 60.0:
            return cached[1]
        try:
            xray = await market_xray_service.get_market_xray(sym, "futures")
            if isinstance(xray, dict):
                self._xray_cache[sym] = (now, xray)
                return xray
        except Exception as e:
            logger.debug(f"Arena X-Ray fetch failed for {sym}: {e}")
        return cached[1] if cached else None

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

    def _cancel_pending_limit(self, bot: Dict[str, Any], pos: Dict[str, Any], reason: str) -> None:
        margin = float(pos.get("margin", 0.0))
        bot["wallet_usdt"] = round(float(bot["wallet_usdt"]) + margin, 2)
        bot["positions"] = [p for p in bot["positions"] if p["id"] != pos["id"]]
        self._add_log(bot["id"], "INFO", f"🧹 LIMIT {pos['side']} {pos['symbol']} dibatalkan ({reason}). Margin ${margin:.2f} dikembalikan.", pos["symbol"])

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
            "step_label": pos.get("step_label", "Fixed"),
            "opened_at": pos.get("opened_at"),
            "opened_at_str": pos.get("opened_at_str"),
            "closed_at": int(time.time()),
            "closed_at_str": time.strftime("%Y-%m-%d %H:%M"),
        }
        bot["journal"].insert(0, record)
        bot["journal"] = bot["journal"][:250]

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
                    f"✅ {reason} {pos['symbol']} {pos['side']} (+${net_pnl:.2f} | ROE {roe_pct:+.1f}%).",
                    pos["symbol"],
                )
            else:
                st["current_streak"] = 0
                self._add_log(
                    bot["id"],
                    "WARN",
                    f"⚠️ {reason} {pos['symbol']} {pos['side']} (${net_pnl:+.2f} | ROE {roe_pct:+.1f}%).",
                    pos["symbol"],
                )

        bot["positions"] = [p for p in bot["positions"] if p["id"] != pos["id"]]
        return net_pnl

    async def monitor_positions(self) -> int:
        """Check all open Arena positions for LIMIT fills/expiry, TP, SL, Liquidation, Auto-BE+, and Dynamic Trailing Stop."""
        has_open = any(bool(b.get("positions")) for b in self.bots.values())
        if not has_open:
            return 0

        prices = await self._get_live_prices(force=True)
        if not prices:
            return 0

        now = time.time()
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

                # 1. Pending LIMIT order fill or expiry (45m TTL / ran past TP)
                if pos.get("status") == "NEW":
                    age_s = now - float(pos.get("opened_at", now))
                    if (is_long and cur_p <= ep) or (not is_long and cur_p >= ep):
                        pos["status"] = "FILLED"
                        pos["opened_at"] = int(now)
                        pos["opened_at_str"] = time.strftime("%Y-%m-%d %H:%M")
                        changed = True
                        self._add_log(bot_id, "SUCCESS", f"🧱 LIMIT {pos['side']} {sym} TERISI di tembok ${ep} (Maker fee 0.02%)!", sym)
                    elif age_s >= 2700 or (is_long and cur_p >= tp) or (not is_long and cur_p <= tp):
                        self._cancel_pending_limit(bot, pos, "kadaluarsa 45m / harga sudah lari")
                        changed = True
                    continue

                # 2. Realistic liquidation check (-95% margin)
                unreal = ((cur_p - ep) if is_long else (ep - cur_p)) * qty
                if margin > 0 and unreal <= -0.95 * margin:
                    self._close_position(bot, pos, cur_p, "Liquidated")
                    closed_total += 1
                    changed = True
                    continue

                # 3. TP / SL triggers
                if is_long:
                    if cur_p >= tp:
                        self._close_position(bot, pos, tp, "Take Profit Hit")
                        closed_total += 1
                        changed = True
                        continue
                    if cur_p <= sl:
                        reason = "Trailing Stop Hit" if pos.get("trailing_active") else ("Breakeven SL+ Hit" if pos.get("be_moved") else "Stop Loss Hit")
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
                        reason = "Trailing Stop Hit" if pos.get("trailing_active") else ("Breakeven SL+ Hit" if pos.get("be_moved") else "Stop Loss Hit")
                        self._close_position(bot, pos, sl, reason)
                        closed_total += 1
                        changed = True
                        continue

                # 4. Auto-Breakeven SL+ (+0.16% net positive after fees)
                init_risk_dist = float(pos.get("init_sl_dist", abs(ep - sl)))
                prog = (cur_p - ep) if is_long else (ep - cur_p)

                if cfg.get("auto_be_enabled") and not pos.get("be_moved") and init_risk_dist > 0:
                    r_trigger = float(cfg.get("auto_be_r_trigger", 0.85))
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

                # 5. Dynamic Trailing Stop Runner (Volatility Squeeze Runner)
                if pos.get("trailing_enabled") and init_risk_dist > 0 and prog >= init_risk_dist * 1.4:
                    trail_dist = init_risk_dist * 1.2
                    cand_sl = _round_price((cur_p - trail_dist) if is_long else (cur_p + trail_dist))
                    improved = (
                        (is_long and cand_sl > float(pos["stop_loss"]) * 1.0015)
                        or (not is_long and cand_sl < float(pos["stop_loss"]) * 0.9985)
                    )
                    if improved:
                        pos["stop_loss"] = cand_sl
                        pos["be_moved"] = True
                        pos["trailing_active"] = True
                        changed = True
                        self._add_log(
                            bot_id,
                            "INFO",
                            f"📈 Trailing Stop {sym} naik mengunci profit di ${cand_sl} (progress +{prog/init_risk_dist:.1f}R).",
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
        btc_candles: Optional[List[Any]] = None,
        xray: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Dispatch signal evaluation across all 9 distinct trading models."""
        if len(candles) < 35 or live_price <= 0:
            return None

        closed = candles[:-1] if not getattr(candles[-1], "is_closed", False) else candles
        if len(closed) < 30:
            return None

        c_last = closed[-1]
        c_time = int(getattr(c_last, "time", 0))
        if self._last_candle_acted.get(bot_id, {}).get(symbol) == c_time:
            return None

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
        entry_target = live_price
        sl_dist = max(1.5 * atr14, live_price * 0.0070)
        trailing_enabled = False

        # -----------------------------------------------------
        # MODEL 1: Turbo Momentum Scalper (3m)
        # -----------------------------------------------------
        if stype == "turbo_momentum":
            prev5_high = max(highs[-6:-1])
            prev5_low = min(lows[-6:-1])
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
            sl_dist = max(1.45 * atr14, live_price * 0.0068)

        # -----------------------------------------------------
        # MODEL 2: Snowball Anti-Martingale (5m)
        # -----------------------------------------------------
        elif stype == "snowball_anti_martingale":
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
            sl_dist = max(1.6 * atr14, live_price * 0.0075)

        # -----------------------------------------------------
        # MODEL 3: Martingale Recovery Scalper (5m)
        # -----------------------------------------------------
        elif stype == "martingale_recovery":
            bb_up, _, bb_lo = _bollinger(closes, 20, 2.0)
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
            sl_dist = max(1.5 * atr14, live_price * 0.0070)

        # -----------------------------------------------------
        # MODEL 4: Stop-Hunt / Liquidity Sweep Sniper (5m)
        # -----------------------------------------------------
        elif stype == "liquidity_sweep":
            prev20_high = max(highs[-21:-1])
            prev20_low = min(lows[-21:-1])
            # Bear Trap: swept below 20-bar low then reclaimed inside with strong lower wick
            if (
                lows[-1] < prev20_low
                and closes[-1] > prev20_low
                and (lower_wick / rng) >= 0.35
                and (is_bull or buy_dom >= 0.52)
            ):
                direction = "LONG"
                reason = f"Sell-Side Sweep di bawah ${prev20_low:.4g} + Reclaim (Wick {(lower_wick/rng)*100:.0f}%)"
                sl_dist = max((live_price - lows[-1]) + 0.35 * atr14, live_price * 0.0068)
            # Bull Trap: swept above 20-bar high then slammed back inside with strong upper wick
            elif (
                highs[-1] > prev20_high
                and closes[-1] < prev20_high
                and (upper_wick / rng) >= 0.35
                and (is_bear or buy_dom <= 0.48)
            ):
                direction = "SHORT"
                reason = f"Buy-Side Sweep di atas ${prev20_high:.4g} + Reject (Wick {(upper_wick/rng)*100:.0f}%)"
                sl_dist = max((highs[-1] - live_price) + 0.35 * atr14, live_price * 0.0068)

        # -----------------------------------------------------
        # MODEL 5: Whale Contrarian & Funding Squeeze (15m)
        # -----------------------------------------------------
        elif stype == "whale_contrarian":
            if not xray:
                return None
            tel = xray.get("telemetry") or {}
            cvd_reg = str((xray.get("spot_vs_futures") or {}).get("regime", "NEUTRAL"))
            oi_reg = str((xray.get("oi_regime") or {}).get("regime", "NEUTRAL"))
            intent = str(tel.get("intent", "NEUTRAL"))
            retail_long = float(tel.get("retail_long_pct", 50.0) or 50.0)
            whale_bias = float(tel.get("whale_bias_pct", 50.0) or 50.0)

            short_squeeze_setup = (
                intent == "HUNTING_SHORT_SL"
                or oi_reg == "SHORT_COVERING_SQUEEZE"
                or (retail_long <= 45.0 and whale_bias >= 56.0)
                or (cvd_reg == "SPOT_ABSORPTION_BULLISH" and rsi14 <= 48.0)
            )
            long_flush_setup = (
                intent == "HUNTING_LONG_SL"
                or oi_reg == "LONG_LIQUIDATION_FLUSH"
                or (retail_long >= 62.0 and whale_bias <= 46.0)
                or (cvd_reg == "SPOT_DISTRIBUTION_BEARISH" and rsi14 >= 52.0)
            )
            if short_squeeze_setup and not long_flush_setup and (is_bull or buy_dom >= 0.51):
                direction = "LONG"
                reason = f"Squeeze Signal ({intent} | RetailL {retail_long:.0f}% vs Whale {whale_bias:.0f}% | {cvd_reg})"
            elif long_flush_setup and not short_squeeze_setup and (is_bear or buy_dom <= 0.49):
                direction = "SHORT"
                reason = f"Flush Signal ({intent} | RetailL {retail_long:.0f}% vs Whale {whale_bias:.0f}% | {cvd_reg})"
            sl_dist = max(1.8 * atr14, live_price * 0.0090)

        # -----------------------------------------------------
        # MODEL 6: Persistent Wall Bounce (LIMIT Maker)
        # -----------------------------------------------------
        elif stype == "wall_bounce_limit":
            if not xray:
                return None
            fortress = xray.get("whale_fortress") or {}
            bid_walls = fortress.get("bid_walls") or []
            ask_walls = fortress.get("ask_walls") or []
            min_usd = 150000.0 if symbol in ("BTCUSDT", "ETHUSDT") else 60000.0

            # Pick best non-SPOOF bid wall (prefer PERSISTENT) 0.15%..1.25% below live price
            valid_bids = [
                w for w in bid_walls
                if w.get("wall_status") != "SPOOF"
                and float(w.get("usd_value", 0)) >= min_usd
                and 0.0015 <= ((live_price - float(w.get("price", 0))) / live_price) <= 0.0125
            ]
            valid_bids.sort(key=lambda w: (1 if w.get("wall_status") == "PERSISTENT" else 0, float(w.get("usd_value", 0))), reverse=True)

            valid_asks = [
                w for w in ask_walls
                if w.get("wall_status") != "SPOOF"
                and float(w.get("usd_value", 0)) >= min_usd
                and 0.0015 <= ((float(w.get("price", 0)) - live_price) / live_price) <= 0.0125
            ]
            valid_asks.sort(key=lambda w: (1 if w.get("wall_status") == "PERSISTENT" else 0, float(w.get("usd_value", 0))), reverse=True)

            best_bid = valid_bids[0] if valid_bids else None
            best_ask = valid_asks[0] if valid_asks else None

            if best_bid and (not best_ask or float(best_bid["usd_value"]) >= float(best_ask["usd_value"])):
                wp = float(best_bid["price"])
                direction = "LONG"
                entry_target = _round_price(wp * 1.0005)
                sl_dist = max(entry_target * 0.0072, 1.3 * atr14)
                reason = f"Bid Wall ${wp} (${float(best_bid['usd_value'])/1000:.0f}k • {best_bid.get('wall_badge', 'WALL')})"
            elif best_ask:
                wp = float(best_ask["price"])
                direction = "SHORT"
                entry_target = _round_price(wp * 0.9995)
                sl_dist = max(entry_target * 0.0072, 1.3 * atr14)
                reason = f"Ask Wall ${wp} (${float(best_ask['usd_value'])/1000:.0f}k • {best_ask.get('wall_badge', 'WALL')})"

        # -----------------------------------------------------
        # MODEL 7: Grid / Sideways Harvester (5m)
        # -----------------------------------------------------
        elif stype == "grid_harvester":
            adx14 = _adx(highs, lows, closes, 14)
            if adx14 >= 26.5:
                return None  # Only harvest sideways / range-bound markets!
            win = min(48, len(highs))
            box_hi = max(highs[-win:])
            box_lo = min(lows[-win:])
            box_w = box_hi - box_lo
            if box_lo <= 0 or (box_w / box_lo) < 0.016:
                return None  # Range too narrow to beat fees
            pos_in_box = (live_price - box_lo) / max(1e-9, box_w)
            if pos_in_box <= 0.30 and (is_bull or buy_dom >= 0.51):
                direction = "LONG"
                sl_dist = max((live_price - box_lo) + 0.45 * atr14, live_price * 0.0070)
                reason = f"Grid Bawah {pos_in_box*100:.0f}% (ADX {adx14:.0f} Sideways, Box {(box_w/box_lo)*100:.1f}%)"
            elif pos_in_box >= 0.70 and (is_bear or buy_dom <= 0.49):
                direction = "SHORT"
                sl_dist = max((box_hi - live_price) + 0.45 * atr14, live_price * 0.0070)
                reason = f"Grid Atas {pos_in_box*100:.0f}% (ADX {adx14:.0f} Sideways, Box {(box_w/box_lo)*100:.1f}%)"

        # -----------------------------------------------------
        # MODEL 8: Volatility Squeeze + Trailing Runner (15m)
        # -----------------------------------------------------
        elif stype == "volatility_squeeze_trailing":
            if len(closes) < 30:
                return None
            # Check Bollinger-inside-Keltner squeeze on recent 2..5 bars before breakout
            squeezed_bars = 0
            for offset in range(2, 6):
                sub_c = closes[:-offset] if offset > 0 else closes
                sub_h = highs[:-offset] if offset > 0 else highs
                sub_l = lows[:-offset] if offset > 0 else lows
                if len(sub_c) < 22:
                    continue
                bb_u, bb_m, bb_d = _bollinger(sub_c, 20, 2.0)
                sub_atr = _atr(sub_h, sub_l, sub_c, 14)
                kc_u = bb_m + 1.5 * sub_atr
                kc_d = bb_m - 1.5 * sub_atr
                if bb_u <= kc_u and bb_d >= kc_d:
                    squeezed_bars += 1
            bb_u_now, bb_m_now, bb_d_now = _bollinger(closes, 20, 2.0)
            if squeezed_bars >= 2 and vol_ratio >= 1.30:
                if closes[-1] > bb_u_now and is_bull and buy_dom >= 0.54:
                    direction = "LONG"
                    reason = f"BB-KC Squeeze Fire UP ({squeezed_bars} bar kompresi, Vol {vol_ratio:.1f}x)"
                elif closes[-1] < bb_d_now and is_bear and buy_dom <= 0.46:
                    direction = "SHORT"
                    reason = f"BB-KC Squeeze Fire DOWN ({squeezed_bars} bar kompresi, Vol {vol_ratio:.1f}x)"
            sl_dist = max(1.6 * atr14, live_price * 0.0085)
            trailing_enabled = True

        # -----------------------------------------------------
        # MODEL 9: BTC vs Altcoin Catch-Up (Relative Strength Z-Score)
        # -----------------------------------------------------
        elif stype == "pair_btc_catchup":
            if symbol == "BTCUSDT" or not btc_candles or len(btc_candles) < 28:
                return None
            btc_closed = btc_candles[:-1] if not getattr(btc_candles[-1], "is_closed", False) else btc_candles
            if len(btc_closed) < 25:
                return None
            n = min(24, len(closes), len(btc_closed))
            alt_tail = closes[-n:]
            btc_tail = [float(c.close) for c in btc_closed[-n:]]
            ratios = [a / max(1e-9, b) for a, b in zip(alt_tail, btc_tail)]
            mean_r = sum(ratios[:-1]) / max(1, len(ratios) - 1)
            std_r = math.sqrt(sum((r - mean_r) ** 2 for r in ratios[:-1]) / max(1, len(ratios) - 1))
            if std_r <= 1e-12:
                return None
            zscore = (ratios[-1] - mean_r) / std_r
            btc_ret6 = ((btc_tail[-1] - btc_tail[-7]) / max(1e-9, btc_tail[-7])) * 100.0

            if btc_ret6 >= 0.40 and zscore <= -1.55 and (is_bull or buy_dom >= 0.51):
                direction = "LONG"
                reason = f"Alt Lagging BTC +{btc_ret6:.2f}% (Z-Score {zscore:.2f} -> Catch-Up LONG)"
            elif btc_ret6 <= -0.40 and zscore >= 1.55 and (is_bear or buy_dom <= 0.49):
                direction = "SHORT"
                reason = f"Alt Overextended vs BTC {btc_ret6:.2f}% (Z-Score +{zscore:.2f} -> Catch-Down SHORT)"
            sl_dist = max(1.6 * atr14, live_price * 0.0080)

        else:
            return None

        if not direction:
            return None

        fee_unit = entry_target * rt_fee_rate
        net_sl_dist = sl_dist + fee_unit
        tp_dist = (net_sl_dist * min_rr) + fee_unit

        if direction == "LONG":
            sl_price = _round_price(entry_target - sl_dist)
            tp_price = _round_price(entry_target + tp_dist)
        else:
            sl_price = _round_price(entry_target + sl_dist)
            tp_price = _round_price(entry_target - tp_dist)

        return {
            "symbol": symbol,
            "direction": direction,
            "entry_price": entry_target,
            "stop_loss": sl_price,
            "take_profit": tp_price,
            "sl_dist": sl_dist,
            "net_sl_dist": net_sl_dist,
            "net_rr": round(min_rr, 2),
            "candle_time": c_time,
            "reason": reason,
            "trailing_enabled": trailing_enabled,
        }

    def _compute_effective_risk_pct(self, bot: Dict[str, Any]) -> Tuple[float, str]:
        cfg = bot["config"]
        st = bot["strategy_state"]
        base_risk = float(cfg.get("risk_per_trade_pct", 2.0))
        mult = float(cfg.get("multiplier", 1.0))
        max_steps = int(cfg.get("max_steps", 1))
        cur_step = max(1, min(int(st.get("current_step", 1)), max(1, max_steps)))

        stype = bot["strategy_type"]
        if stype == "snowball_anti_martingale":
            eff = min(25.0, base_risk * (mult ** (cur_step - 1)))
            return round(eff, 2), f"Snowball {cur_step}/{max_steps}"
        if stype == "martingale_recovery":
            eff = min(20.0, base_risk * (mult ** (cur_step - 1)))
            return round(eff, 2), f"Martingale {cur_step}/{max_steps}"
        if stype == "volatility_squeeze_trailing":
            return round(base_risk, 2), "Trailing Runner"
        if stype == "wall_bounce_limit":
            return round(base_risk, 2), "LIMIT Maker"
        if stype == "grid_harvester":
            return round(base_risk, 2), "Grid Range"
        if stype == "whale_contrarian":
            return round(base_risk, 2), "Derivatives"
        if stype == "liquidity_sweep":
            return round(base_risk, 2), "Stop-Hunt"
        if stype == "pair_btc_catchup":
            return round(base_risk, 2), "Z-Score Pair"
        return round(base_risk, 2), "Turbo Fixed"

    async def scan_bot(
        self,
        bot_id: str,
        shared_klines: Optional[Dict[Tuple[str, str], List[Any]]] = None,
    ) -> int:
        bot = self.bots.get(bot_id)
        if not bot or not bot["config"].get("enabled"):
            return 0

        prices = await self._get_live_prices()
        equity, _, _ = self._compute_bot_equity(bot, prices)
        if equity < 10.0 or self._check_circuit_breaker(bot, equity):
            return 0

        cfg = bot["config"]
        stype = bot["strategy_type"]
        max_pos = int(cfg.get("max_concurrent_positions", 1))
        if len(bot["positions"]) >= max_pos:
            return 0

        tf = str(cfg.get("timeframe", "5m"))
        watchlist = cfg.get("watchlist", ["SOLUSDT", "DOGEUSDT", "SUIUSDT", "ETHUSDT", "BTCUSDT"])
        open_syms = {p["symbol"] for p in bot["positions"]}
        now = time.time()
        acted = 0

        # Pre-fetch BTC reference candles once for Pair Catch-Up bot
        btc_candles = None
        if stype == "pair_btc_catchup":
            btc_key = ("BTCUSDT", tf)
            if shared_klines is not None and btc_key in shared_klines:
                btc_candles = shared_klines[btc_key]
            else:
                try:
                    btc_candles, _ = await binance_service.get_klines(symbol="BTCUSDT", interval=tf, limit=70, market="futures")
                    if shared_klines is not None:
                        shared_klines[btc_key] = btc_candles
                except Exception:
                    btc_candles = None

        needs_xray = stype in ("whale_contrarian", "wall_bounce_limit")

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

            xray = await self._get_shared_xray(sym) if needs_xray else None
            sig = self._evaluate_signal(bot_id, bot, sym, candles, live_p, btc_candles=btc_candles, xray=xray)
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

            sig_entry = float(sig["entry_price"])
            is_pending_limit = (
                order_type == "LIMIT"
                and ((is_long and sig_entry < live_p * 0.9995) or (not is_long and sig_entry > live_p * 1.0005))
            )

            if is_pending_limit:
                exec_p = _round_price(sig_entry)
                pos_status = "NEW"
            else:
                exec_p = _round_price(live_p * (1.00015 if is_long else 0.99985))
                pos_status = "FILLED"

            qty = risk_usd / net_sl_dist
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
                "status": pos_status,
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
                "trailing_enabled": bool(sig.get("trailing_enabled", False)),
                "trailing_active": False,
                "reason": sig["reason"],
                "opened_at": int(time.time()),
                "opened_at_str": time.strftime("%Y-%m-%d %H:%M"),
            }
            bot["positions"].append(pos)
            open_syms.add(sym)
            self._cooldowns.setdefault(bot_id, {})[sym] = now + int(cfg.get("cooldown_minutes", 10)) * 60
            self._last_candle_acted.setdefault(bot_id, {})[sym] = int(sig["candle_time"])
            acted += 1

            verb = "📌 Pasang LIMIT" if pos_status == "NEW" else "🚀 Eksekusi"
            self._add_log(
                bot_id,
                "SUCCESS",
                f"{verb} [{step_label}] {sig['direction']} {qty} {sym} @ ${exec_p} (Risk {eff_risk_pct}% | SL ${sig['stop_loss']} | TP ${sig['take_profit']}) — {sig['reason']}",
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
            if p.get("status") == "FILLED":
                diff = (mp - ep) if p["side"] == "LONG" else (ep - mp)
                unpnl = round(diff * qty, 2)
                roe = round((unpnl / margin) * 100.0, 2) if margin > 0 else 0.0
            else:
                unpnl = 0.0
                roe = 0.0
            out.append({**p, "mark_price": mp, "unrealized_pnl": unpnl, "roe_pct": roe})
        return out

    async def get_overview(self) -> Dict[str, Any]:
        """Return full Arena state + 10-Bot Head-to-Head Leaderboard including Main Bot (Pro-Shield 15m)."""
        await self.monitor_positions()
        prices = await self._get_live_prices()

        bots_payload: Dict[str, Any] = {}
        leaderboard: List[Dict[str, Any]] = []

        # 1. Include Main Bot (Pro-Shield 15m)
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

        # 2. Add all 9 Arena Bots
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
        if pos.get("status") == "NEW":
            self._cancel_pending_limit(bot, pos, "dibatalkan manual")
            self._save_state()
            return {"success": True, "realized_pnl": 0.0, "message": f"Order LIMIT {pos['symbol']} dibatalkan."}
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
            if pos.get("status") == "NEW":
                self._cancel_pending_limit(bot, pos, "close-all")
            else:
                close_p = prices.get(pos["symbol"], float(pos["entry_price"]))
                self._close_position(bot, pos, close_p, "Close All")
            count += 1
        self._save_state()
        return {"success": True, "closed": count, "message": f"{count} posisi/order aktif ditutup."}

    async def start_background_arena(self) -> None:
        self._is_running = True
        logger.info("Multi-Bot Arena (9 bots) background loop started.")
        await asyncio.sleep(16.0)

        while self._is_running:
            try:
                now = time.time()
                # Every 10s: monitor TP/SL/BE+/Trailing/LIMIT fills across all 9 bots with 1 shared ticker call
                if now - self._last_monitor_ts >= 10.0:
                    self._last_monitor_ts = now
                    await self.monitor_positions()

                # Every 45s: scan enabled Arena bots with shared kline + X-Ray caches
                if now - self._last_scan_ts >= 45.0:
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
