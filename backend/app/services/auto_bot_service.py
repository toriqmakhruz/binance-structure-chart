import asyncio
import json
import logging
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from ..config import settings
from .binance_service import binance_service
from .market_xray_service import market_xray_service
from .news_service import news_service
from .telegram_service import telegram_service
from .trade_service import trade_service

logger = logging.getLogger("auto_bot_service")


DEFAULT_BOT_CONFIG: Dict[str, Any] = {
    "enabled": False,
    "mode": "demo",  # "demo" | "live"
    "execution_style": "semi_auto",  # "semi_auto" | "full_auto"
    "setup_mode": "pro_shield",  # "pro_shield" | "smart_risk" | "apex_quant" | "craig_10x" | "standard"
    "market": "futures",
    "timeframe": "15m",
    "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT"],
    "risk_per_trade_pct": 1.0,
    "leverage": 10,
    "max_concurrent_positions": 2,
    "daily_loss_limit_pct": 4.0,
    "min_confluence_score": 70.0,
    "min_rr": 1.8,
    "btc_anchor_guard": True,
    "orderflow_guard": True,
    "news_blackout_guard": True,
    "auto_breakeven_enabled": True,
    "auto_breakeven_roe_pct": 15.0,
    "cooldown_minutes": 45,
    "order_type": "MARKET",  # "MARKET" | "LIMIT"
}


class AutoBotService:
    """
    Confluence Sniper Auto-Trading Bot Service:
    - Reuses SMC/Pro-Shield setup scanner (_scan_symbol_valid_setup)
    - Enforces BTC Anchor Guard, High-Impact Macro News Blackout, Cooldown, and Daily Loss Circuit Breaker
    - Supports Semi-Auto (Telegram Inline Approval) and Full-Auto (24/7)
    - Runs Auto-Breakeven (SL+) Guardian on open positions
    """

    def __init__(self) -> None:
        self._storage_dir = Path("data")
        self._state_path = self._storage_dir / "auto_bot_state.json"
        self.config: Dict[str, Any] = dict(DEFAULT_BOT_CONFIG)
        self.logs: List[Dict[str, Any]] = []
        self.bot_journal: List[Dict[str, Any]] = []
        self.daily_stats: Dict[str, Any] = {
            "date": time.strftime("%Y-%m-%d"),
            "start_equity": 0.0,
            "realized_pnl": 0.0,
            "trades_executed": 0,
            "circuit_breaker_tripped": False,
            "circuit_breaker_reason": "",
        }
        self._cooldowns: Dict[str, float] = {}  # symbol -> until_ts
        self._seen_setup_ids: Dict[str, float] = {}
        self._pending_approvals: Dict[str, Dict[str, Any]] = {}
        self._be_moved_keys: set[str] = set()
        self._tg_update_offset: int = 0
        self._last_scan_ts: float = 0.0
        self._last_be_check_ts: float = 0.0
        self._last_tg_poll_ts: float = 0.0
        self._is_running: bool = False
        self._task: Optional[asyncio.Task] = None
        self._load_state()

    def _load_state(self) -> None:
        try:
            if self._state_path.exists():
                with open(self._state_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data.get("config"), dict):
                    self.config.update(data["config"])
                if isinstance(data.get("logs"), list):
                    self.logs = data["logs"][:80]
                if isinstance(data.get("bot_journal"), list):
                    self.bot_journal = data["bot_journal"][:200]
                if isinstance(data.get("daily_stats"), dict):
                    self.daily_stats.update(data["daily_stats"])
                self._reset_daily_if_needed()
        except Exception as e:
            logger.warning(f"Failed loading auto_bot_state.json: {e}")

    def _save_state(self) -> None:
        try:
            self._storage_dir.mkdir(parents=True, exist_ok=True)
            with open(self._state_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "config": self.config,
                        "logs": self.logs[:80],
                        "bot_journal": self.bot_journal[:200],
                        "daily_stats": self.daily_stats,
                    },
                    f,
                    indent=2,
                )
        except Exception as e:
            logger.warning(f"Failed saving auto_bot_state.json: {e}")

    def _reset_daily_if_needed(self) -> None:
        today = time.strftime("%Y-%m-%d", time.gmtime())
        if self.daily_stats.get("date") != today:
            was_tripped = bool(self.daily_stats.get("circuit_breaker_tripped"))
            self.daily_stats = {
                "date": today,
                "start_equity": 0.0,
                "realized_pnl": 0.0,
                "trades_executed": 0,
                "circuit_breaker_tripped": False,
                "circuit_breaker_reason": "",
            }
            if was_tripped:
                self.add_log("SUCCESS", f"🌅 Hari baru ({today} UTC)! Daily Circuit Breaker otomatis direset — Bot kembali aktif.")
            self._save_state()

    def add_log(self, level: str, message: str, symbol: Optional[str] = None) -> None:
        entry = {
            "id": str(uuid.uuid4())[:8],
            "time": int(time.time()),
            "time_str": time.strftime("%H:%M:%S"),
            "level": level,  # "INFO" | "SUCCESS" | "WARN" | "ERROR"
            "symbol": symbol or "",
            "message": message,
        }
        self.logs.insert(0, entry)
        self.logs = self.logs[:80]
        self._save_state()

    def get_status(self) -> Dict[str, Any]:
        self._reset_daily_if_needed()
        now = time.time()
        pending_list = [
            {
                "id": k,
                "symbol": v["setup"].get("symbol"),
                "direction": v["setup"].get("direction"),
                "entry_price": v["setup"].get("entry_price"),
                "stop_loss": v["setup"].get("stop_loss") or v["setup"].get("invalidation_price"),
                "take_profit": v["setup"].get("take_profit") or v["setup"].get("target_price"),
                "risk_reward_ratio": v["setup"].get("risk_reward_ratio"),
                "confluence_score": v["setup"].get("confluence_score"),
                "qty": v["qty"],
                "created_at": v["created_at"],
            }
            for k, v in self._pending_approvals.items()
            if now - v["created_at"] < 900
        ]
        return {
            "config": self.config,
            "daily_stats": self.daily_stats,
            "pending_approvals": pending_list,
            "logs": self.logs[:40],
            "is_worker_running": self._is_running,
        }

    async def get_status_with_positions(self) -> Dict[str, Any]:
        base = self.get_status()
        try:
            equity, positions, _, _ = await self._get_account_equity_and_positions()
            base["account_equity"] = equity
            base["active_positions"] = positions
        except Exception:
            base["account_equity"] = 0.0
            base["active_positions"] = []
        return base

    def update_config(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        for k, v in updates.items():
            if k in DEFAULT_BOT_CONFIG:
                if k == "watchlist" and isinstance(v, list):
                    self.config[k] = [str(s).upper().strip() for s in v if str(s).strip()][:12]
                else:
                    self.config[k] = v

        # Reset circuit breaker manually if user re-enables bot
        if updates.get("enabled") is True and self.daily_stats.get("circuit_breaker_tripped"):
            self.daily_stats["circuit_breaker_tripped"] = False
            self.daily_stats["circuit_breaker_reason"] = ""
            self.daily_stats["start_equity"] = 0.0

        self._save_state()
        status_label = "AKTIF" if self.config.get("enabled") else "NONAKTIF"
        self.add_log(
            "INFO",
            f"Konfigurasi bot diperbarui ({status_label} | {self.config['mode'].upper()} | {self.config['execution_style']}).",
        )
        return self.get_status()

    async def kill_switch(self) -> Dict[str, Any]:
        """Emergency stop: disable bot, clear pending approvals, and log."""
        self.config["enabled"] = False
        self._pending_approvals.clear()
        self._save_state()
        self.add_log("WARN", "🚨 EMERGENCY KILL SWITCH: Bot dimatikan & semua antrean persetujuan dibersihkan.")
        if telegram_service.settings.get("bot_token") and telegram_service.settings.get("chat_id"):
            await telegram_service.send_message(
                "🚨 <b>KILL SWITCH AKTIF</b>\nAuto-Bot telah dimatikan seketika dan semua sinyal tertunda dibatalkan."
            )
        return self.get_status()

    async def _check_btc_anchor_allows(self, symbol: str, direction: str, market: str) -> tuple[bool, str]:
        if not self.config.get("btc_anchor_guard", True):
            return True, "OK"
        if symbol.upper() == "BTCUSDT":
            return True, "OK"
        try:
            xray = await market_xray_service.get_market_xray("BTCUSDT", market)
            oi_reg = (xray.get("oi_regime") or {}).get("regime", "NEUTRAL")
            cvd_reg = (xray.get("spot_vs_futures") or {}).get("regime", "NEUTRAL")

            if direction == "LONG":
                if oi_reg == "LONG_LIQUIDATION_FLUSH" or cvd_reg in ("ALIGNED_BEARISH", "SPOT_DISTRIBUTION_BEARISH"):
                    return False, f"BTC Anchor menolak LONG ({oi_reg} / {cvd_reg})"
            else:
                if oi_reg == "SHORT_COVERING_SQUEEZE" or cvd_reg in ("ALIGNED_BULLISH", "SPOT_ABSORPTION_BULLISH"):
                    return False, f"BTC Anchor menolak SHORT ({oi_reg} / {cvd_reg})"
            return True, "OK"
        except Exception:
            return True, "OK"

    async def _check_coin_orderflow_allows(self, symbol: str, direction: str, entry_p: float, market: str) -> tuple[bool, str]:
        if not self.config.get("orderflow_guard", True):
            return True, "OK"
        try:
            xray = await market_xray_service.get_market_xray(symbol, market)
            oi_reg = (xray.get("oi_regime") or {}).get("regime", "NEUTRAL")
            cvd_reg = (xray.get("spot_vs_futures") or {}).get("regime", "NEUTRAL")
            fortress = xray.get("whale_fortress") or {}

            if direction == "LONG":
                if cvd_reg == "SPOT_DISTRIBUTION_BEARISH" or oi_reg == "LONG_LIQUIDATION_FLUSH":
                    return False, f"Orderflow {symbol} melawan LONG ({cvd_reg} / {oi_reg})"
                for w in fortress.get("ask_walls") or []:
                    if w.get("wall_status") == "PERSISTENT" and w.get("price", 0) > entry_p:
                        dist_pct = ((w["price"] - entry_p) / max(1e-9, entry_p)) * 100.0
                        if dist_pct <= 0.45:
                            return False, f"Tembok Ask ASLI tepat di atas entry (${w['price']})"
            else:
                if cvd_reg == "SPOT_ABSORPTION_BULLISH" or oi_reg == "SHORT_COVERING_SQUEEZE":
                    return False, f"Orderflow {symbol} melawan SHORT ({cvd_reg} / {oi_reg})"
                for w in fortress.get("bid_walls") or []:
                    if w.get("wall_status") == "PERSISTENT" and 0 < w.get("price", 0) < entry_p:
                        dist_pct = ((entry_p - w["price"]) / max(1e-9, entry_p)) * 100.0
                        if dist_pct <= 0.45:
                            return False, f"Tembok Bid ASLI tepat di bawah entry (${w['price']})"
            return True, "OK"
        except Exception:
            return True, "OK"

    async def _check_news_blackout(self) -> tuple[bool, str]:
        if not self.config.get("news_blackout_guard", True):
            return False, ""
        try:
            hub = await news_service.get_news_hub(force_refresh=False)
            events = hub.get("macro_calendar") or []
            now = time.time()
            for ev in events:
                country = str(ev.get("country", "")).upper()
                impact = str(ev.get("impact", "")).upper()
                if country != "USD" or impact not in ("HIGH", "RED"):
                    continue
                ev_ts = float(ev.get("timestamp", 0) or 0)
                if ev_ts > 1e12:
                    ev_ts /= 1000.0
                if ev_ts > 0 and abs(ev_ts - now) <= 1800:  # 30 min window
                    return True, f"Blackout Berita Makro USD: {ev.get('title', 'High Impact USD')}"
        except Exception:
            pass
        return False, ""

    async def _get_account_equity_and_positions(self) -> tuple[float, List[Dict[str, Any]], str, str]:
        mode = self.config.get("mode", "demo")
        market = self.config.get("market", "futures")
        creds = trade_service.get_stored_credentials()
        api_key = creds.get("liveApiKey" if mode == "live" else "demoApiKey", "")
        api_secret = creds.get("liveApiSecret" if mode == "live" else "demoApiSecret", "")

        bal_res = await trade_service.get_balance(market=market, mode=mode, api_key=api_key, api_secret=api_secret)
        pos_res = await trade_service.get_positions(market=market, mode=mode, api_key=api_key, api_secret=api_secret)
        positions = pos_res.get("positions", []) if pos_res.get("success") else []
        total_unpnl = float(pos_res.get("total_unrealized_pnl", 0.0) or 0.0)

        # Read exact camelCase keys from trade_service.get_balance() + include unrealized PnL
        wallet_bal = float(
            bal_res.get("walletBalance")
            or bal_res.get("availableBalance")
            or bal_res.get("total_equity")
            or 0.0
        )
        unpnl_bal = float(bal_res.get("unrealizedPnl", 0.0) or 0.0)
        equity = wallet_bal + (total_unpnl if unpnl_bal == 0 else unpnl_bal)
        return max(0.0, round(equity, 2)), positions, api_key, api_secret

    async def _check_circuit_breaker(self, equity: float) -> bool:
        self._reset_daily_if_needed()
        if self.daily_stats.get("circuit_breaker_tripped"):
            return True

        if equity > 0 and self.daily_stats.get("start_equity", 0.0) <= 0:
            self.daily_stats["start_equity"] = equity
            self._save_state()

        start_eq = float(self.daily_stats.get("start_equity", 0.0) or 0.0)
        max_loss_pct = float(self.config.get("daily_loss_limit_pct", 4.0))
        if start_eq > 0 and equity > 0:
            drawdown_pct = ((start_eq - equity) / start_eq) * 100.0
            if drawdown_pct >= max_loss_pct:
                reason = f"Daily Loss Limit tercapai (-{drawdown_pct:.2f}% >= -{max_loss_pct}%)."
                self.daily_stats["circuit_breaker_tripped"] = True
                self.daily_stats["circuit_breaker_reason"] = reason
                # Keep config['enabled']=True so Main Bot auto-resumes automatically at 00:00 UTC next day
                self._save_state()
                self.add_log("ERROR", f"🛑 CIRCUIT BREAKER: {reason} Entry dijeda hari ini & otomatis aktif lagi saat ganti hari (00:00 UTC).")
                if telegram_service.settings.get("bot_token") and telegram_service.settings.get("chat_id"):
                    await telegram_service.send_message(f"🛑 <b>DAILY CIRCUIT BREAKER</b>\n{reason}\nEntry dijeda hari ini & bot akan otomatis aktif kembali besok (00:00 UTC).")
                return True
        return False

    async def _run_auto_breakeven_guardian(self) -> None:
        if not self.config.get("auto_breakeven_enabled", True):
            return
        try:
            _, positions, api_key, api_secret = await self._get_account_equity_and_positions()
            mode = self.config.get("mode", "demo")
            market = self.config.get("market", "futures")
            target_roe = float(self.config.get("auto_breakeven_roe_pct", 15.0))

            for p in positions:
                sym = p.get("symbol", "")
                roe = float(p.get("roePct", 0.0) or 0.0)
                entry_p = float(p.get("entryPrice", 0.0) or 0.0)
                side = p.get("side", "LONG")
                cur_sl = p.get("stopLoss")
                if not sym or entry_p <= 0 or roe < target_roe:
                    continue

                is_long = side == "LONG"
                # +0.16% buffer guarantees net positive PnL after 0.10% round-trip taker fees (fixes -$0.02 BE loss)
                be_price = entry_p * 1.0016 if is_long else entry_p * 0.9984
                already_safe = (
                    (is_long and cur_sl is not None and float(cur_sl) >= be_price * 0.9995)
                    or (not is_long and cur_sl is not None and float(cur_sl) <= be_price * 1.0005)
                )
                be_key = f"{mode}_{sym}_{side}_{round(entry_p, 4)}"
                if already_safe or be_key in self._be_moved_keys:
                    continue

                prec = 2 if be_price >= 100 else (4 if be_price >= 1 else 5)
                clean_be = round(be_price, prec)
                res = await trade_service.set_position_brackets(
                    symbol=sym,
                    stop_loss=clean_be,
                    take_profit=float(p["takeProfit"]) if p.get("takeProfit") else None,
                    market=market,
                    mode=mode,
                    api_key=api_key,
                    api_secret=api_secret,
                )
                if res.get("success"):
                    self._be_moved_keys.add(be_key)
                    for j in self.bot_journal:
                        if j.get("symbol") == sym and j.get("status") == "OPEN" and j.get("mode") == mode:
                            j["be_moved"] = True
                            j["stop_loss"] = clean_be
                    self._save_state()
                    self.add_log("SUCCESS", f"🛡️ Auto-Breakeven SL+ dipasang di ${clean_be} (ROE +{roe:.1f}%).", sym)
                    if telegram_service.settings.get("bot_token") and telegram_service.settings.get("chat_id"):
                        await telegram_service.send_message(
                            f"🛡️ <b>AUTO-BREAKEVEN (SL+)</b>\nPair: <code>{sym}</code> ({side})\n"
                            f"ROE saat ini: <b>+{roe:.1f}%</b>\nSL digeser aman ke: <code>${clean_be}</code>"
                        )
        except Exception as e:
            logger.debug(f"Auto-breakeven guardian error: {e}")

    async def execute_setup_order(self, setup: Dict[str, Any], qty: float) -> Dict[str, Any]:
        mode = self.config.get("mode", "demo")
        market = self.config.get("market", "futures")
        leverage = int(self.config.get("leverage", 10))
        order_type = self.config.get("order_type", "MARKET")
        creds = trade_service.get_stored_credentials()
        api_key = creds.get("liveApiKey" if mode == "live" else "demoApiKey", "")
        api_secret = creds.get("liveApiSecret" if mode == "live" else "demoApiSecret", "")

        sym = str(setup.get("symbol", "")).upper()
        direction = str(setup.get("direction", "LONG")).upper()
        side = "BUY" if direction == "LONG" else "SELL"
        entry_p = float(setup.get("entry_price", 0.0) or 0.0)
        sl = float(setup.get("stop_loss") or setup.get("invalidation_price") or 0.0) or None
        tp = float(setup.get("take_profit") or setup.get("target_price") or 0.0) or None

        res = await trade_service.execute_order(
            symbol=sym,
            market=market,
            mode=mode,
            api_key=api_key,
            api_secret=api_secret,
            side=side,
            order_type=order_type,
            quantity=qty,
            price=entry_p,
            leverage=leverage,
            stop_loss=sl,
            take_profit=tp,
            source="auto_bot",
        )

        if res.get("success"):
            cooldown_sec = int(self.config.get("cooldown_minutes", 45)) * 60
            self._cooldowns[sym] = time.time() + cooldown_sec
            self.daily_stats["trades_executed"] = int(self.daily_stats.get("trades_executed", 0)) + 1

            exec_p = float(res.get("avg_price", entry_p) or entry_p)
            exec_qty = float(res.get("executed_qty", qty) or qty)
            self.bot_journal.insert(
                0,
                {
                    "id": str(res.get("order_id") or uuid.uuid4().hex[:10]),
                    "symbol": sym,
                    "direction": direction,
                    "mode": mode,
                    "execution_style": self.config.get("execution_style", "semi_auto"),
                    "timeframe": self.config.get("timeframe", "15m"),
                    "entry_price": exec_p,
                    "stop_loss": sl,
                    "take_profit": tp,
                    "qty": exec_qty,
                    "leverage": leverage,
                    "confluence_score": float(setup.get("confluence_score", 0.0) or 0.0),
                    "risk_reward_ratio": float(setup.get("risk_reward_ratio", 0.0) or 0.0),
                    "opened_at": int(time.time()),
                    "opened_at_str": time.strftime("%Y-%m-%d %H:%M"),
                    "status": "OPEN",
                    "be_moved": False,
                    "close_price": None,
                    "closed_at": None,
                    "realized_pnl": 0.0,
                    "roe_pct": 0.0,
                    "outcome": "RUNNING",
                    "close_reason": "",
                },
            )
            self.bot_journal = self.bot_journal[:200]
            self._save_state()
            self.add_log(
                "SUCCESS",
                f"🚀 Eksekusi {mode.upper()} {direction} {exec_qty} {sym} @ ${exec_p} | SL ${sl} | TP ${tp}",
                sym,
            )
            if telegram_service.settings.get("bot_token") and telegram_service.settings.get("chat_id"):
                await telegram_service.send_message(
                    f"🚀 <b>AUTO-BOT EXECUTED ({mode.upper()})</b>\n\n"
                    f"💎 <b>Pair:</b> <code>{sym}</code> ({direction} {leverage}x)\n"
                    f"📦 <b>Qty:</b> <code>{exec_qty}</code>\n"
                    f"💵 <b>Entry:</b> <code>${exec_p}</code>\n"
                    f"🛡️ <b>SL:</b> <code>${sl}</code> | 🏁 <b>TP:</b> <code>${tp}</code>"
                )
        else:
            self.add_log("ERROR", f"Gagal eksekusi {sym}: {res.get('message', 'Unknown error')}", sym)

        return res

    async def approve_pending(self, pending_id: str) -> Dict[str, Any]:
        item = self._pending_approvals.pop(pending_id, None)
        if not item:
            return {"success": False, "message": "Sinyal sudah kadaluarsa atau dibatalkan."}

        # Validate live price hasn't already breached SL or hit TP while waiting for approval
        setup = item["setup"]
        sym = str(setup.get("symbol", "")).upper()
        direction = str(setup.get("direction", "LONG")).upper()
        sl = float(setup.get("stop_loss") or setup.get("invalidation_price") or 0.0)
        tp = float(setup.get("take_profit") or setup.get("target_price") or 0.0)
        try:
            tickers = await binance_service.get_live_ticker_batch(market=self.config.get("market", "futures"))
            live_p = next((float(t["c"]) for t in tickers if t.get("s") == sym), None)
            if live_p and live_p > 0 and sl > 0 and tp > 0:
                if direction == "LONG" and (live_p <= sl or live_p >= tp):
                    msg = f"Sinyal {sym} LONG dibatalkan: harga live (${live_p}) sudah melewati SL/TP."
                    self.add_log("WARN", f"⛔ {msg}", sym)
                    return {"success": False, "message": msg}
                if direction == "SHORT" and (live_p >= sl or live_p <= tp):
                    msg = f"Sinyal {sym} SHORT dibatalkan: harga live (${live_p}) sudah melewati SL/TP."
                    self.add_log("WARN", f"⛔ {msg}", sym)
                    return {"success": False, "message": msg}
        except Exception:
            pass

        return await self.execute_setup_order(setup, item["qty"])

    def skip_pending(self, pending_id: str) -> Dict[str, Any]:
        item = self._pending_approvals.pop(pending_id, None)
        if not item:
            return {"success": False, "message": "Sinyal tidak ditemukan."}
        sym = item["setup"].get("symbol", "")
        self.add_log("INFO", f"⏭️ Sinyal {sym} dilewati (Skip manual).", sym)
        return {"success": True, "message": f"Sinyal {sym} dilewati."}

    async def _send_telegram_approval_prompt(self, pending_id: str, setup: Dict[str, Any], qty: float) -> None:
        token = telegram_service.settings.get("bot_token", "").strip()
        chat_id = telegram_service.settings.get("chat_id", "").strip()
        if not token or not chat_id:
            return

        sym = setup.get("symbol")
        direction = setup.get("direction")
        entry_p = setup.get("entry_price")
        sl = setup.get("stop_loss") or setup.get("invalidation_price")
        tp = setup.get("take_profit") or setup.get("target_price")
        rr = float(setup.get("risk_reward_ratio", 0.0))
        score = float(setup.get("confluence_score", 0.0))
        mode = self.config.get("mode", "demo").upper()

        text = (
            f"🤖 <b>SEMI-AUTO BOT SIGNAL ({mode})</b>\n\n"
            f"💎 <b>Pair:</b> <code>{sym}</code> | <b>{direction}</b>\n"
            f"📦 <b>Qty Otomatis:</b> <code>{qty}</code> (Risk {self.config.get('risk_per_trade_pct')}%)\n"
            f"💵 <b>Entry:</b> <code>${entry_p}</code>\n"
            f"🛡️ <b>SL:</b> <code>${sl}</code> | 🏁 <b>TP:</b> <code>${tp}</code>\n"
            f"⚖️ <b>R:R:</b> <code>1:{rr:.2f}</code> | ⚡ <b>Score:</b> <code>{score:.0f}%</code>\n\n"
            f"<i>Klik tombol di bawah untuk mengeksekusi atau melewati:</i>"
        )
        payload = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "reply_markup": {
                "inline_keyboard": [
                    [
                        {"text": f"✅ Eksekusi ({mode})", "callback_data": f"bot_exec:{pending_id}"},
                        {"text": "❌ Skip", "callback_data": f"bot_skip:{pending_id}"},
                    ]
                ]
            },
        }
        try:
            async with httpx.AsyncClient(timeout=8.0, verify=settings.TLS_VERIFY) as client:
                await client.post(f"https://api.telegram.org/bot{token}/sendMessage", json=payload)
        except Exception as e:
            logger.debug(f"Failed sending Telegram approval prompt: {e}")

    async def _poll_telegram_commands(self) -> None:
        token = telegram_service.settings.get("bot_token", "").strip()
        allowed_chat = str(telegram_service.settings.get("chat_id", "")).strip()
        if not token or not allowed_chat:
            return
        try:
            async with httpx.AsyncClient(timeout=6.0, verify=settings.TLS_VERIFY) as client:
                resp = await client.get(
                    f"https://api.telegram.org/bot{token}/getUpdates",
                    params={"offset": self._tg_update_offset, "timeout": 1, "limit": 10},
                )
                if resp.status_code != 200:
                    return
                updates = resp.json().get("result", [])
                for upd in updates:
                    self._tg_update_offset = max(self._tg_update_offset, int(upd["update_id"]) + 1)

                    # Handle inline button callback
                    cb = upd.get("callback_query")
                    if cb:
                        cb_chat = str((cb.get("message") or {}).get("chat", {}).get("id", ""))
                        if cb_chat != allowed_chat:
                            continue
                        data = str(cb.get("data", ""))
                        cb_id = cb.get("id")
                        if data.startswith("bot_exec:"):
                            pid = data.split(":", 1)[1]
                            res = await self.approve_pending(pid)
                            ans_txt = res.get("message", "Selesai")[:180]
                            await client.post(
                                f"https://api.telegram.org/bot{token}/answerCallbackQuery",
                                json={"callback_query_id": cb_id, "text": ans_txt},
                            )
                        elif data.startswith("bot_skip:"):
                            pid = data.split(":", 1)[1]
                            res = self.skip_pending(pid)
                            await client.post(
                                f"https://api.telegram.org/bot{token}/answerCallbackQuery",
                                json={"callback_query_id": cb_id, "text": res.get("message", "Skipped")},
                            )
                        continue

                    # Handle /stopbot text command
                    msg = upd.get("message") or {}
                    msg_chat = str((msg.get("chat") or {}).get("id", ""))
                    if msg_chat == allowed_chat:
                        txt = str(msg.get("text", "")).strip().lower()
                        if txt == "/stopbot":
                            await self.kill_switch()
        except Exception:
            pass

    async def scan_once(self) -> int:
        """Scan configured watchlist once and act on qualifying setups."""
        if not self.config.get("enabled"):
            return 0

        equity, positions, _, _ = await self._get_account_equity_and_positions()
        if await self._check_circuit_breaker(equity):
            return 0

        max_pos = int(self.config.get("max_concurrent_positions", 2))
        if len(positions) >= max_pos:
            return 0

        in_blackout, blackout_reason = await self._check_news_blackout()
        if in_blackout:
            self.add_log("WARN", f"⏸️ {blackout_reason}. Bot menunda entry baru.")
            return 0

        from ..api.routes import _scan_symbol_valid_setup

        market = self.config.get("market", "futures")
        tf = self.config.get("timeframe", "15m")
        setup_mode = self.config.get("setup_mode", "pro_shield")
        min_score = float(self.config.get("min_confluence_score", 70.0))
        min_rr = float(self.config.get("min_rr", 1.8))
        risk_pct = float(self.config.get("risk_per_trade_pct", 1.0))
        watchlist = self.config.get("watchlist", ["BTCUSDT", "ETHUSDT", "SOLUSDT"])

        all_syms = await binance_service.get_symbols(market=market, demo_mode=False)
        sym_map = {s["symbol"].upper(): s for s in all_syms if "symbol" in s}
        candidates = [sym_map[s] for s in watchlist if s in sym_map]
        if not candidates:
            return 0

        sem = asyncio.Semaphore(3)
        results = await asyncio.gather(
            *[
                _scan_symbol_valid_setup(
                    sem=sem,
                    sym_info=s_info,
                    market=market,
                    timeframe=tf,
                    swing_length=5,
                    fvg_min_pct=0.05,
                    forecast_horizon=20,
                    setup_mode=setup_mode,
                )
                for s_info in candidates
            ],
            return_exceptions=True,
        )

        open_syms = {p.get("symbol", "").upper() for p in positions}
        now = time.time()
        acted = 0

        for r in results:
            if isinstance(r, Exception) or not isinstance(r, dict):
                continue

            sym = str(r.get("symbol", "")).upper()
            direction = str(r.get("direction", "")).upper()
            raw_score = float(r.get("confluence_score", 50.0) or 50.0)
            # movement_res.confluence_score is 0..100 bullishness (0=Strong Bearish, 100=Strong Bullish)
            # Convert to directional conviction score so SHORT setups (raw_score 5..30 => 70..95% conviction) pass!
            dir_score = raw_score if direction == "LONG" else (100.0 - raw_score)
            rr = float(r.get("risk_reward_ratio", 0.0) or 0.0)
            entry_p = float(r.get("entry_price", 0.0) or 0.0)
            live_p = float(r.get("current_price") or entry_p or 0.0)
            sl = float(r.get("stop_loss") or r.get("invalidation_price") or 0.0)
            tp = float(r.get("take_profit") or r.get("target_price") or 0.0)

            # Normalize keys onto setup dict
            r["stop_loss"] = sl
            r["take_profit"] = tp
            r["confluence_score"] = round(dir_score, 1)

            if dir_score < min_score or rr < min_rr or entry_p <= 0 or live_p <= 0 or sl <= 0 or tp <= 0:
                continue
            if sym in open_syms:
                continue
            if self._cooldowns.get(sym, 0.0) > now:
                continue

            setup_key = f"{sym}_{tf}_{setup_mode}_{direction}_{entry_p}_{r.get('entry_time')}"
            if setup_key in self._seen_setup_ids:
                continue

            # Anti-Chase, Tight-SL Fee Guard & Fee-Adjusted Net R:R Validation
            order_type = str(self.config.get("order_type", "MARKET")).upper()
            rt_fee_rate = 0.0010 if order_type == "MARKET" else 0.0007  # 0.10% taker+taker or 0.07% maker+taker

            if order_type == "MARKET":
                effective_entry = live_p
                effective_sl_dist = (live_p - sl) if direction == "LONG" else (sl - live_p)
                effective_tp_dist = (tp - live_p) if direction == "LONG" else (live_p - tp)
            else:
                effective_entry = entry_p
                effective_sl_dist = (entry_p - sl) if direction == "LONG" else (sl - entry_p)
                effective_tp_dist = (tp - entry_p) if direction == "LONG" else (entry_p - tp)

            if effective_sl_dist <= 0 or effective_tp_dist <= 0:
                continue

            fee_per_unit = effective_entry * rt_fee_rate
            fee_to_risk_ratio = fee_per_unit / effective_sl_dist
            sl_pct = (effective_sl_dist / effective_entry) * 100.0

            # Guard 1: Reject overly tight SL where round-trip fees consume > 12% of risk budget
            if fee_to_risk_ratio > 0.12:
                self._seen_setup_ids[setup_key] = now
                self.add_log(
                    "WARN",
                    f"⏭️ {sym} {direction} dilewati (SL terlalu sempit): jarak SL {sl_pct:.2f}%, fee makan {fee_to_risk_ratio*100:.1f}% risiko (> 12%).",
                    sym,
                )
                continue

            # Guard 2: Enforce Net R:R AFTER round-trip fees >= min_rr (prevents late MARKET chasing & fee drag)
            net_sl_dist = effective_sl_dist + fee_per_unit
            net_tp_dist = effective_tp_dist - fee_per_unit
            if net_tp_dist <= 0:
                continue
            net_rr = net_tp_dist / net_sl_dist
            if net_rr < min_rr:
                self._seen_setup_ids[setup_key] = now
                label = "Anti-Chase Live Net R:R" if order_type == "MARKET" else "Net R:R setelah Fee"
                self.add_log(
                    "WARN",
                    f"⏭️ {sym} {direction} dilewati ({label}): harga ${effective_entry}, Net R:R tinggal 1:{net_rr:.2f} (< 1:{min_rr:.1f}).",
                    sym,
                )
                continue

            r["risk_reward_ratio"] = round(net_rr, 2)
            rr = round(net_rr, 2)

            btc_ok, btc_reason = await self._check_btc_anchor_allows(sym, direction, market)
            if not btc_ok:
                self._seen_setup_ids[setup_key] = now
                self.add_log("WARN", f"⛔ {sym} {direction} ditahan: {btc_reason}", sym)
                continue

            of_ok, of_reason = await self._check_coin_orderflow_allows(sym, direction, effective_entry, market)
            if not of_ok:
                self._seen_setup_ids[setup_key] = now
                self.add_log("WARN", f"⛔ {sym} {direction} ditahan: {of_reason}", sym)
                continue

            # Fee-Adjusted Position Sizing: total loss at SL (price distance + round-trip fees) == risk_pct
            if net_sl_dist <= 0 or equity <= 0:
                continue
            risk_usd = equity * (risk_pct / 100.0)
            qty = risk_usd / net_sl_dist
            # Cap notional per trade to safe margin ceiling
            leverage = int(self.config.get("leverage", 10))
            max_notional = equity * leverage * 0.45
            if qty * effective_entry > max_notional:
                qty = max_notional / effective_entry

            self._seen_setup_ids[setup_key] = now
            acted += 1

            if self.config.get("execution_style") == "full_auto":
                await self.execute_setup_order(r, qty)
                open_syms.add(sym)
                if len(open_syms) >= max_pos:
                    break
            else:
                pid = str(uuid.uuid4())[:8]
                self._pending_approvals[pid] = {
                    "setup": r,
                    "qty": round(qty, 4),
                    "created_at": now,
                }
                self.add_log(
                    "INFO",
                    f"📩 Sinyal {sym} {direction} (Keyakinan {dir_score:.0f}%, Live R:R 1:{rr:.2f}) menunggu konfirmasi.",
                    sym,
                )
                await self._send_telegram_approval_prompt(pid, r, round(qty, 4))

        # Prune expired seen setup ids & pending approvals
        self._seen_setup_ids = {k: ts for k, ts in self._seen_setup_ids.items() if now - ts < 14400}
        self._pending_approvals = {k: v for k, v in self._pending_approvals.items() if now - v["created_at"] < 900}
        return acted

    async def sync_bot_journal_outcomes(self) -> None:
        """Sync open bot_journal records with closed trade history (paper or live)."""
        open_entries = [j for j in self.bot_journal if j.get("status") == "OPEN"]
        if not open_entries:
            return
        try:
            _, positions, api_key, api_secret = await self._get_account_equity_and_positions()
            active_syms = {p.get("symbol", "").upper() for p in positions}
            mode = self.config.get("mode", "demo")
            market = self.config.get("market", "futures")

            # Also treat symbols with resting LIMIT entry orders as still active/open
            ord_res = await trade_service.get_open_orders(
                market=market, mode=mode, api_key=api_key, api_secret=api_secret
            )
            if isinstance(ord_res, dict) and ord_res.get("success"):
                for o in ord_res.get("orders", []):
                    if str(o.get("type", "")).upper() == "LIMIT":
                        active_syms.add(str(o.get("symbol", "")).upper())

            hist_res = await trade_service.get_trade_history(
                market=market,
                mode=mode,
                api_key=api_key,
                api_secret=api_secret,
                limit=50,
                include_bot=True,
            )
            hist_trades = hist_res.get("trades", []) if isinstance(hist_res, dict) else []

            changed = False
            for j in open_entries:
                sym = str(j.get("symbol", "")).upper()
                if sym in active_syms:
                    continue
                opened_ms = int(j.get("opened_at", 0)) * 1000
                # Find matching closed trade after open time
                matched = next(
                    (
                        t
                        for t in hist_trades
                        if str(t.get("symbol", "")).upper() == sym
                        and int(t.get("time", 0) or 0) >= opened_ms - 60000
                    ),
                    None,
                )
                if matched:
                    pnl = float(matched.get("realizedPnl", matched.get("netPnl", 0.0)) or 0.0)
                    j["status"] = "CLOSED"
                    j["close_price"] = matched.get("closePrice")
                    j["closed_at"] = int((matched.get("time") or time.time() * 1000) / 1000)
                    j["realized_pnl"] = round(pnl, 2)
                    j["roe_pct"] = round(float(matched.get("roePct", 0.0) or 0.0), 2)
                    j["outcome"] = "WIN" if pnl > 0 else ("LOSS" if pnl < 0 else "BE")
                    j["close_reason"] = str(matched.get("reason", "Closed"))
                    changed = True

            if changed:
                self._save_state()
        except Exception as e:
            logger.debug(f"Bot journal sync error: {e}")

    async def get_bot_journal(self) -> Dict[str, Any]:
        await self.sync_bot_journal_outcomes()
        closed = [j for j in self.bot_journal if j.get("status") == "CLOSED"]
        wins = [j for j in closed if float(j.get("realized_pnl", 0)) > 0]
        losses = [j for j in closed if float(j.get("realized_pnl", 0)) < 0]
        gross_win = sum(float(j.get("realized_pnl", 0)) for j in wins)
        gross_loss = abs(sum(float(j.get("realized_pnl", 0)) for j in losses))
        net_pnl = round(sum(float(j.get("realized_pnl", 0)) for j in closed), 2)
        win_rate = round((len(wins) / len(closed)) * 100.0, 1) if closed else 0.0
        profit_factor = round(gross_win / gross_loss, 2) if gross_loss > 0 else (99.0 if gross_win > 0 else 0.0)

        return {
            "records": self.bot_journal,
            "kpi": {
                "total_trades": len(self.bot_journal),
                "open_trades": len([j for j in self.bot_journal if j.get("status") == "OPEN"]),
                "closed_trades": len(closed),
                "wins": len(wins),
                "losses": len(losses),
                "win_rate_pct": win_rate,
                "net_pnl": net_pnl,
                "profit_factor": profit_factor,
            },
        }

    def clear_bot_journal(self) -> Dict[str, Any]:
        self.bot_journal = []
        self._save_state()
        return {"success": True, "message": "Jurnal Auto-Bot berhasil dibersihkan."}

    def reset_daily_baseline(self, balance_usdt: float) -> None:
        """Sync daily circuit-breaker baseline when paper wallet is reset so drawdown isn't falsely tripped."""
        clean_bal = round(float(balance_usdt), 2)
        self.daily_stats = {
            "date": time.strftime("%Y-%m-%d"),
            "start_equity": clean_bal,
            "realized_pnl": 0.0,
            "trades_executed": 0,
            "circuit_breaker_tripped": False,
            "circuit_breaker_reason": "",
        }
        self._cooldowns.clear()
        self._seen_setup_ids.clear()
        self._pending_approvals.clear()
        self._be_moved_keys.clear()
        self._save_state()
        self.add_log("INFO", f"🔄 Saldo & baseline harian bot direset ke ${clean_bal:,.2f} USDT.")

    async def start_background_bot(self) -> None:
        self._is_running = True
        logger.info("Auto-Bot background service started.")
        await asyncio.sleep(12.0)

        while self._is_running:
            try:
                now = time.time()
                if self.config.get("enabled"):
                    if now - self._last_tg_poll_ts >= 5.0:
                        self._last_tg_poll_ts = now
                        await self._poll_telegram_commands()

                    if now - self._last_be_check_ts >= 15.0:
                        self._last_be_check_ts = now
                        await self._run_auto_breakeven_guardian()
                        await self.sync_bot_journal_outcomes()

                    if now - self._last_scan_ts >= 60.0:
                        self._last_scan_ts = now
                        await self.scan_once()

                await asyncio.sleep(4.0)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.debug(f"Auto-bot loop error: {e}")
                await asyncio.sleep(10.0)

        self._is_running = False

    def stop_background_bot(self) -> None:
        self._is_running = False
        if self._task and not self._task.done():
            self._task.cancel()


auto_bot_service = AutoBotService()
