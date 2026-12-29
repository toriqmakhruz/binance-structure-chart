import asyncio
import json
import logging
import math
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx

from ..config import settings
from .binance_service import binance_service
from .market_xray_service import market_xray_service
from .news_service import news_service
from ..analysis.sr_zone_engine import evaluate_sr_signal
from ..analysis.rsi_quant_engine import evaluate_rsi_signal
from ..analysis.apex_quantum_engine import evaluate_apex_quantum_signal, check_macro_news_kill_switch
from ..analysis.smc_bot_engine import evaluate_smc_signal
from ..analysis.hedge_quant_engines import (
    evaluate_macro_turtle,
    evaluate_vpvr_auction,
    evaluate_market_neutral_basket,
    evaluate_darwin_meta,
)
from ..analysis.omega_quant_engine import (
    evaluate_omega_quant,
    omega_brain,
)
from ..analysis.pain_map_engine import evaluate_pain_map
from .oi_flow_service import oi_flow_service
from ..analysis.alpha_suite_engines import (
    evaluate_spot_led_alpha,
    evaluate_leader_laggard_batch,
    evaluate_apex_regime_rider,
)
from ..analysis.macro_regime_compass import evaluate_macro_gate
from ..analysis.titan_sovereign_engine import evaluate_titan_sovereign
from ..analysis.aegis_sovereign_engine import evaluate_aegis_sovereign
from ..analysis.hyper_aegis_engine import evaluate_hyper_aegis

MACRO_STRICT_STYPES = ("macro_swing_turtle", "directional_rs_rotator", "apex_regime_runner", "rsi_range_shift_only")
MACRO_PULLBACK_STYPES = ("smc_institutional_master",)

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
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.15,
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
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": False,
            "partial_tp_r": 1.2,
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
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": False,
            "partial_tp_r": 1.2,
            "multiplier": 1.8,
            "max_steps": 4,
        },
    },
    "sweep_sniper": {
        "id": "sweep_sniper",
        "name": "Stop-Hunt Liquidity Sniper",
        "badge": "SWEEP 5m",
        "accent": "violet",
        "description": "Kebalikan breakout: menunggu harga menyapu Swing High/Low (makan SL ritel), lalu entry balik arah + Partial TP 50%.",
        "strategy_type": "liquidity_sweep",
        "default_config": {
            "enabled": True,
            "timeframe": "5m",
            "watchlist": ["SOLUSDT", "DOGEUSDT", "SUIUSDT", "ETHUSDT", "BTCUSDT"],
            "risk_per_trade_pct": 1.5,
            "leverage": 15,
            "max_concurrent_positions": 3,
            "min_rr": 2.2,
            "daily_loss_limit_pct": 10.0,
            "cooldown_minutes": 15,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.2,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "whale_contrarian": {
        "id": "whale_contrarian",
        "name": "Whale Contrarian & Squeeze",
        "badge": "WHALE 15m",
        "accent": "indigo",
        "description": "Membaca jebakan posisi trader Futures: Whale vs Retail Ratio + Spot/Futures CVD + OI Regime + Partial TP 50%.",
        "strategy_type": "whale_contrarian",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 2.0,
            "leverage": 10,
            "max_concurrent_positions": 3,
            "min_rr": 2.2,
            "daily_loss_limit_pct": 10.0,
            "cooldown_minutes": 30,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.2,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "wall_bounce": {
        "id": "wall_bounce",
        "name": "Persistent Wall Bounce",
        "badge": "WALL LIMIT",
        "accent": "teal",
        "description": "Memasang order LIMIT Maker (fee 0.02% irit!) tepat di depan Tembok Bid/Ask Paus ASLI (anti-spoof) + Partial TP 50%.",
        "strategy_type": "wall_bounce_limit",
        "default_config": {
            "enabled": True,
            "timeframe": "5m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 1.5,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 2.4,
            "daily_loss_limit_pct": 10.0,
            "cooldown_minutes": 20,
            "order_type": "LIMIT",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.25,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "grid_harvester": {
        "id": "grid_harvester",
        "name": "Grid Sideways Harvester",
        "badge": "GRID 5m",
        "accent": "sky",
        "description": "Jagoan market datar (ADX < 26): panen bolak-balik beli di 30% bawah & jual di 30% atas kotak range + Breakout Cut-Loss.",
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
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": False,
            "partial_tp_r": 1.2,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "vol_squeeze": {
        "id": "vol_squeeze",
        "name": "Volatility Squeeze Runner",
        "badge": "SQUEEZE 15m",
        "accent": "orange",
        "description": "Menunggu kompresi Bollinger-inside-Keltner, masuk saat meledak + Partial TP 50% & Dynamic Trailing Stop mengejar tren 1:4.5.",
        "strategy_type": "volatility_squeeze_trailing",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 2.0,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 4.5,
            "daily_loss_limit_pct": 10.0,
            "cooldown_minutes": 30,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.3,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "pair_catchup": {
        "id": "pair_catchup",
        "name": "BTC vs Altcoin Catch-Up",
        "badge": "PAIR 15m",
        "accent": "lime",
        "description": "Gaya Hedge Fund Statistical Arbitrage: hitung Z-Score rasio ALT/BTC — masuk ke Altcoin tertinggal saat BTC bergerak duluan (refined: tanpa DOGE + filter 1h bearish ketat untuk SHORT).",
        "strategy_type": "pair_btc_catchup",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["ETHUSDT", "SOLUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 2.0,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 2.0,
            "daily_loss_limit_pct": 10.0,
            "cooldown_minutes": 25,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.2,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    # ==========================================================
    # 5 NEW GENERATION QUANT & SESSION BOT ENGINES
    # ==========================================================
    "mtf_pullback": {
        "id": "mtf_pullback",
        "name": "Multi-TF Pullback Sniper",
        "badge": "MTF 1h+5m",
        "accent": "fuchsia",
        "description": "Wajib ikuti tren besar 1h (EMA20/50), lalu turun ke 5m HANYA untuk beli/jual saat pullback ke EMA21/VWAP + Partial TP 50%.",
        "strategy_type": "mtf_pullback_sniper",
        "default_config": {
            "enabled": True,
            "timeframe": "5m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 2.0,
            "leverage": 15,
            "max_concurrent_positions": 3,
            "min_rr": 2.5,
            "daily_loss_limit_pct": 10.0,
            "cooldown_minutes": 20,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.25,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "session_killzone": {
        "id": "session_killzone",
        "name": "Session Killzone Breakout",
        "badge": "KILLZONE",
        "accent": "yellow",
        "description": "Khusus jam institusi London (14–18 WIB) & New York (20–00:30 WIB): ukur kotak Opening Range, tangkap breakout + Partial TP 50%.",
        "strategy_type": "session_killzone_breakout",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 2.0,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 2.4,
            "daily_loss_limit_pct": 10.0,
            "cooldown_minutes": 45,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.25,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "regime_switcher": {
        "id": "regime_switcher",
        "name": "Adaptive Regime Bunglon",
        "badge": "BUNGLON",
        "accent": "purple",
        "description": "Otomatis ganti otak sesuai kondisi market: Trend Follower saat ADX>=25, Mean-Reversion saat Sideways ADX<22, tiarap saat Chaos.",
        "strategy_type": "adaptive_regime_switcher",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 2.0,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 2.0,
            "daily_loss_limit_pct": 10.0,
            "cooldown_minutes": 25,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.2,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "ensemble_committee": {
        "id": "ensemble_committee",
        "name": "Ensemble AI Committee",
        "badge": "ENSEMBLE",
        "accent": "blue",
        "description": "Komite voting 5 faktor independen (Tren 1h + Momentum 15m + Delta + Spot CVD + BTC Anchor). Masuk HANYA jika >= 4/5 sepakat + Veto Anti-1h + Max 2 searah + Rem Drawdown 0.6x.",
        "strategy_type": "ensemble_committee",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 1.5,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 2.5,
            "daily_loss_limit_pct": 6.0,
            "cooldown_minutes": 40,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.3,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "funding_harvester": {
        "id": "funding_harvester",
        "name": "Extreme Funding Harvester",
        "badge": "FUNDING",
        "accent": "pink",
        "description": "Memantau Funding Rate & Basis (Futures vs Spot) live Binance: masuk di sisi yang dibayar funding saat pasar terlalu ekstrem.",
        "strategy_type": "extreme_funding_harvester",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT", "XRPUSDT", "AVAXUSDT"],
            "risk_per_trade_pct": 2.0,
            "leverage": 10,
            "max_concurrent_positions": 3,
            "min_rr": 2.0,
            "daily_loss_limit_pct": 10.0,
            "cooldown_minutes": 40,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.2,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    # ==========================================================
    # 3 INSTITUTIONAL SUPPORT & RESISTANCE BOTS (1 GABUNGAN + 2 TERPISAH)
    # ==========================================================
    "sr_master": {
        "id": "sr_master",
        "name": "S/R Master (Bounce + Flip)",
        "badge": "SR MASTER",
        "accent": "sr_green",
        "description": "Mesin S/R Gabungan (1h+15m): memetakan Zona S/R Skor >=65 + Anti-Pisau Jatuh, menguasai Pantulan Zona Segar & S/R Flip (Break-Retest) + Partial TP 50%.",
        "strategy_type": "sr_master_combined",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 2.0,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 1.85,
            "daily_loss_limit_pct": 10.0,
            "cooldown_minutes": 25,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.25,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "sr_bounce": {
        "id": "sr_bounce",
        "name": "S/R Zone Bounce Only",
        "badge": "SR BOUNCE",
        "accent": "sr_mint",
        "description": "Khusus Pantulan Zona S/R Segar (1h+15m, sentuhan <= 3x): filter Anti-Pisau Jatuh + Wick/Engulfing + Delta berbalik + SL Anti-Wick di luar zona.",
        "strategy_type": "sr_zone_bounce",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 2.0,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 1.85,
            "daily_loss_limit_pct": 10.0,
            "cooldown_minutes": 25,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.25,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "sr_flip": {
        "id": "sr_flip",
        "name": "S/R Flip Retest Only",
        "badge": "SR FLIP",
        "accent": "sr_gold",
        "description": "Khusus Breakout -> Retest (Resistance jadi Support & sebaliknya) di zona 1h+15m: tidak FOMO breakout, hanya masuk saat pullback retest mengonfirmasi.",
        "strategy_type": "sr_flip_retest",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 2.0,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 1.85,
            "daily_loss_limit_pct": 10.0,
            "cooldown_minutes": 25,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.25,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    # ==========================================================
    # 4 PROFESSIONAL RSI QUANT BOTS (1 GABUNGAN + 3 TERPISAH)
    # ==========================================================
    "rsi_master": {
        "id": "rsi_master",
        "name": "RSI Quant Master (All-in-One)",
        "badge": "RSI MASTER",
        "accent": "rsi_blue",
        "description": "Mesin RSI Gabungan (1h+15m): prioritas Regular/Hidden Divergence -> Cardwell Range-Shift 40/50 -> Extreme Hook + Partial TP 50%.",
        "strategy_type": "rsi_quant_master",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 2.0,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 2.1,
            "daily_loss_limit_pct": 10.0,
            "cooldown_minutes": 25,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.25,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "rsi_divergence": {
        "id": "rsi_divergence",
        "name": "RSI Divergence Sniper",
        "badge": "RSI DIV",
        "accent": "rsi_violet",
        "description": "Khusus Regular Divergence (pembalikan) & Hidden Divergence (lanjut tren 1h): bandingkan 2 Swing Harga vs 2 Swing RSI(14) + Delta.",
        "strategy_type": "rsi_divergence_only",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 2.0,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 2.4,
            "daily_loss_limit_pct": 10.0,
            "cooldown_minutes": 30,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.25,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "rsi_range_shift": {
        "id": "rsi_range_shift",
        "name": "RSI Range-Shift Cardwell",
        "badge": "RSI 40/50",
        "accent": "rsi_cyan",
        "description": "Anti-melawan tren (BTC 4h Macro Compass + 1h + 15m): Smart Pullback LIMIT Maker (0.02%) di zona RSI 40-50/52-60 + Asymmetric Trailing Runner 3.2R.",
        "strategy_type": "rsi_range_shift_only",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 1.0,
            "leverage": 12,
            "max_concurrent_positions": 2,
            "min_rr": 3.2,
            "daily_loss_limit_pct": 6.0,
            "cooldown_minutes": 75,
            "order_type": "LIMIT",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.25,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "rsi_failure_swing": {
        "id": "rsi_failure_swing",
        "name": "RSI Extreme Failure-Swing",
        "badge": "RSI HOOK",
        "accent": "rsi_amber",
        "description": "Versi pro <30/>70 di TF 5m (ADX < 28.5): wajib tembus ekstrem (<27.5 / >72.5) + BB lalu tunggu RSI Hook berbalik keluar + Delta.",
        "strategy_type": "rsi_failure_swing_only",
        "default_config": {
            "enabled": True,
            "timeframe": "5m",
            "watchlist": ["SOLUSDT", "DOGEUSDT", "SUIUSDT", "ETHUSDT", "BTCUSDT"],
            "risk_per_trade_pct": 2.0,
            "leverage": 15,
            "max_concurrent_positions": 3,
            "min_rr": 1.75,
            "daily_loss_limit_pct": 10.0,
            "cooldown_minutes": 15,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.15,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "apex_quantum": {
        "id": "apex_quantum",
        "name": "APEX Quantum Sniper (6-Layer)",
        "badge": "QUANTUM 5m",
        "accent": "quantum_gold",
        "description": "Bot Quant 6-Lapis: Macro News Kill-Switch + 3-TF Trend (4h+1h+5m) + Pullback Value Zone + Spot/Futures CVD + Dynamic Confidence Sizing (Score >=75) + 3-Stage Exit & Time-Stop.",
        "strategy_type": "apex_quantum_sniper",
        "default_config": {
            "enabled": True,
            "timeframe": "5m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT", "XRPUSDT", "BNBUSDT"],
            "risk_per_trade_pct": 1.25,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 2.8,
            "daily_loss_limit_pct": 8.0,
            "cooldown_minutes": 15,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.1,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.1,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "smc_master": {
        "id": "smc_master",
        "name": "SMC Institutional Master (5-Layer)",
        "badge": "SMC MASTER",
        "accent": "smc_emerald",
        "description": "Smart Money Concept Top-Down 5-Layer + BTC 4h Macro Compass + Smart Pullback LIMIT Maker (0.02%): Premium/Discount + Liquidity Sweep + Fresh OB/FVG + Chandelier Runner.",
        "strategy_type": "smc_institutional_master",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT", "XRPUSDT", "BNBUSDT"],
            "risk_per_trade_pct": 1.25,
            "leverage": 12,
            "max_concurrent_positions": 2,
            "min_rr": 2.4,
            "daily_loss_limit_pct": 6.0,
            "cooldown_minutes": 45,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.2,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.2,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "smc_sweep_choch": {
        "id": "smc_sweep_choch",
        "name": "SMC Sweep + CHoCH Sniper",
        "badge": "SMC SWEEP",
        "accent": "smc_violet",
        "description": "Sniper Reversal SMC di TF 5m: wajib tunggu Liquidity Sweep (EQH/EQL atau Swing Wick) diikuti CHoCH / Displacement + Orderflow untuk tangkap pembalikan R:R tinggi.",
        "strategy_type": "smc_sweep_choch",
        "default_config": {
            "enabled": True,
            "timeframe": "5m",
            "watchlist": ["SOLUSDT", "DOGEUSDT", "SUIUSDT", "ETHUSDT", "BTCUSDT", "XRPUSDT"],
            "risk_per_trade_pct": 1.5,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 2.5,
            "daily_loss_limit_pct": 9.0,
            "cooldown_minutes": 15,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.25,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.25,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "smc_bos_ote": {
        "id": "smc_bos_ote",
        "name": "SMC BOS + OTE Continuation",
        "badge": "SMC OTE",
        "accent": "smc_cyan",
        "description": "Trend-Following SMC (LIMIT Maker) di TF 15m + Bias 1H: tunggu BOS searah tren lalu pasang LIMIT order di zona Discount/Premium Fresh OB + FVG / OTE (0.618-0.786).",
        "strategy_type": "smc_bos_ote",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT", "BNBUSDT"],
            "risk_per_trade_pct": 1.5,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 2.4,
            "daily_loss_limit_pct": 8.0,
            "cooldown_minutes": 20,
            "order_type": "LIMIT",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.2,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.2,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    # ==========================================================
    # 4 HEDGE-FUND QUANT BOTS (DARWIN META, TURTLE 1H/4H, MARKET-NEUTRAL, VPVR AMT)
    # ==========================================================
    "darwin_meta": {
        "id": "darwin_meta",
        "name": "Darwinian Meta-Allocator",
        "badge": "DARWIN META",
        "accent": "meta_gold",
        "description": "Manajer Hedge Fund (Multi-Manager Pod): memantau live Leaderboard semua bot & otomatis menyalin konsensus Top-5 Bot terpanas dengan 3-Stage Exit.",
        "strategy_type": "darwin_meta_allocator",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT", "XRPUSDT", "AVAXUSDT", "BNBUSDT"],
            "risk_per_trade_pct": 2.0,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 1.65,
            "daily_loss_limit_pct": 9.0,
            "cooldown_minutes": 25,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.2,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.15,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "macro_turtle": {
        "id": "macro_turtle",
        "name": "Macro Swing Turtle (1h+4h)",
        "badge": "TURTLE 1h",
        "accent": "turtle_emerald",
        "description": "CTA Trend Follower (super irit fee!): Breakout Donchian 20-bar di 1h + BTC 4h Macro & Anti-Chop ADX Shield + Chandelier Trailing Runner 1:5.",
        "strategy_type": "macro_swing_turtle",
        "default_config": {
            "enabled": True,
            "timeframe": "1h",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT", "XRPUSDT", "AVAXUSDT"],
            "risk_per_trade_pct": 1.2,
            "leverage": 8,
            "max_concurrent_positions": 2,
            "min_rr": 5.0,
            "daily_loss_limit_pct": 6.0,
            "cooldown_minutes": 120,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.25,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.2,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "market_neutral": {
        "id": "market_neutral",
        "name": "Market-Neutral L/S Basket",
        "badge": "NEUTRAL L/S",
        "accent": "neutral_slate",
        "description": "Hedge Fund Beta-Neutral: peringkat 8 koin berdasarkan momentum relatif, lalu buka LONG koin terkuat + SHORT koin terlemah serentak (nilai USD sama)!",
        "strategy_type": "market_neutral_basket",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT", "XRPUSDT", "AVAXUSDT", "BNBUSDT"],
            "risk_per_trade_pct": 1.5,
            "leverage": 8,
            "max_concurrent_positions": 2,
            "min_rr": 2.0,
            "daily_loss_limit_pct": 10.0,
            "cooldown_minutes": 45,
            "order_type": "MARKET",
            "auto_be_enabled": False,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": False,
            "partial_tp_r": 1.2,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    "vpvr_auction": {
        "id": "vpvr_auction",
        "name": "VPVR Auction Market (AMT)",
        "badge": "VPVR AMT",
        "accent": "vpvr_teal",
        "description": "Volume Profile 36-bin (POC/VAH/VAL/LVN): jalankan 80% Value Area Rotation Rule & LVN Vacuum Breakout di TF 15m + Partial TP 50%.",
        "strategy_type": "vpvr_auction_market",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT"],
            "risk_per_trade_pct": 2.0,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 1.85,
            "daily_loss_limit_pct": 10.0,
            "cooldown_minutes": 25,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.25,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    # ==========================================================
    # BOT #30 FLAGSHIP: OMEGA SELF-LEARNING QUANT (ONLINE-ML + KELLY + CORRELATION GUARD)
    # ==========================================================
    "omega_quant": {
        "id": "omega_quant",
        "name": "OMEGA Self-Learning Quant AI",
        "badge": "OMEGA AI",
        "accent": "omega_neon",
        "description": "Flagship Online-ML Quant (hasil forensik 553 trade): 5 Alpha adaptif yang belajar mandiri tiap trade + Auto-Throttle koin boncos + Simulasi EV>0 + Pearson Correlation Guard + Quarter-Kelly + Partial TP 50%.",
        "strategy_type": "omega_self_learning",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "SUIUSDT", "XRPUSDT", "AVAXUSDT", "DOGEUSDT"],
            "risk_per_trade_pct": 1.8,
            "leverage": 12,
            "max_concurrent_positions": 3,
            "min_rr": 2.2,
            "daily_loss_limit_pct": 8.0,
            "cooldown_minutes": 25,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.25,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    # ==========================================================
    # BOT #31: PAIN MAP — TRAPPED-POSITIONING (OI COST-BASIS LEDGER)
    # ==========================================================
    "pain_map": {
        "id": "pain_map",
        "name": "PAIN MAP Trapped-Positioning",
        "badge": "PAIN MAP",
        "accent": "amber",
        "description": "Membaca SIAPA yang terjebak, bukan pola harga: rekonstruksi peta biaya posisi LONG/SHORT dari Open Interest per bar, lalu ikuti squeeze saat sisi terjebak dipaksa keluar (break swing + OI turun = covering). Ablasi backtest: tanpa filter pain breakout rugi (PF 0.90), dengan pain PF 2.3.",
        "strategy_type": "pain_map_trapped",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT", "XRPUSDT", "AVAXUSDT", "BNBUSDT", "LINKUSDT", "ADAUSDT"],
            "risk_per_trade_pct": 1.5,
            "leverage": 10,
            "max_concurrent_positions": 3,
            "min_rr": 1.8,
            "daily_loss_limit_pct": 6.0,
            "cooldown_minutes": 60,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": False,
            "partial_tp_r": 1.2,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    # ==========================================================
    # BOT #32: SPOT-LED ALPHA (SPOT VS FUTURES BASIS & FLOW)
    # ==========================================================
    "spot_led_alpha": {
        "id": "spot_led_alpha",
        "name": "SPOT-LED ALPHA Basis & Flow",
        "badge": "SPOT ALPHA",
        "accent": "cyan",
        "description": "Membandingkan Binance Spot vs Futures real-time (Basis, Funding & Spot Taker CVD): ikut breakout yang dipimpin uang asli Spot saat Perp masih dingin, dan hajar balik Perp-FOMO Trap ketika Futures panas tapi Spot jualan.",
        "strategy_type": "spot_led_basis_flow",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT", "XRPUSDT", "AVAXUSDT", "BNBUSDT", "LINKUSDT", "ADAUSDT"],
            "risk_per_trade_pct": 1.5,
            "leverage": 10,
            "max_concurrent_positions": 3,
            "min_rr": 2.1,
            "daily_loss_limit_pct": 6.0,
            "cooldown_minutes": 45,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.2,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.2,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    # ==========================================================
    # BOT #33: LEADER-LAGGARD ROTATOR (DIRECTIONAL RS MOMENTUM)
    # ==========================================================
    "leader_laggard": {
        "id": "leader_laggard",
        "name": "LEADER-LAGGARD RS Rotator",
        "badge": "RS ROTATOR",
        "accent": "emerald",
        "description": "Cross-Sectional Momentum Factor searah BTC 4h Macro & Anti-Chop Compass: otomatis tidur saat BTC choppy, hanya LONG Top-2 Leader saat Macro Bull & SHORT Bottom-2 Laggard saat Macro Bear.",
        "strategy_type": "directional_rs_rotator",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT", "XRPUSDT", "AVAXUSDT", "BNBUSDT", "LINKUSDT", "ADAUSDT"],
            "risk_per_trade_pct": 1.2,
            "leverage": 10,
            "max_concurrent_positions": 2,
            "min_rr": 2.4,
            "daily_loss_limit_pct": 6.0,
            "cooldown_minutes": 60,
            "order_type": "MARKET",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.2,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.2,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    # ==========================================================
    # BOT #34: APEX REGIME RIDER (CARDWELL RSI + SQUEEZE RUNNER)
    # ==========================================================
    "apex_regime_rider": {
        "id": "apex_regime_rider",
        "name": "APEX REGIME RIDER Runner",
        "badge": "REGIME RIDER",
        "accent": "violet",
        "description": "Evolusi juara Arena + BTC 4h Macro Compass + Smart Pullback LIMIT Maker (0.02%): Cardwell RSI Regime 15m + tren 1h + Squeeze Release & Chandelier Runner 4.2R.",
        "strategy_type": "apex_regime_runner",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT", "XRPUSDT", "AVAXUSDT", "BNBUSDT", "LINKUSDT", "ADAUSDT"],
            "risk_per_trade_pct": 1.0,
            "leverage": 10,
            "max_concurrent_positions": 2,
            "min_rr": 2.5,
            "daily_loss_limit_pct": 6.0,
            "cooldown_minutes": 60,
            "order_type": "LIMIT",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.2,
            "partial_tp_enabled": True,
            "partial_tp_r": 1.2,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    # ==========================================================
    # BOT #35: TITAN SOVEREIGN — HIGH-WIN-RATE DUAL-ALPHA (6-LAYER)
    # ==========================================================
    "titan_sovereign": {
        "id": "titan_sovereign",
        "name": "TITAN SOVEREIGN High-WR",
        "badge": "TITAN 60%",
        "accent": "emerald",
        "description": "Mesin High-Win-Rate (60%+ terverifikasi 180 hari di 10 koin): BTC 4h Macro & Anti-Chop Compass + 1h Structural Trend + Dual-Alpha (Cardwell Re-Ignition & RS Leader/Laggard Pullback) + Smart Pullback LIMIT Maker (0.02%) + Partial 50% @0.85R + Chandelier Runner 3.2R.",
        "strategy_type": "titan_sovereign_dual",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT", "XRPUSDT", "AVAXUSDT", "BNBUSDT", "LINKUSDT", "ADAUSDT"],
            "risk_per_trade_pct": 1.2,
            "leverage": 12,
            "max_concurrent_positions": 2,
            "min_rr": 3.2,
            "daily_loss_limit_pct": 6.0,
            "cooldown_minutes": 75,
            "order_type": "LIMIT",
            "auto_be_enabled": True,
            "auto_be_r_trigger": 1.35,
            "partial_tp_enabled": True,
            "partial_tp_r": 0.85,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    # ==========================================================
    # BOT #36: AEGIS SOVEREIGN 70% — 1H HIGH-WR BREATHING-LOCK
    # ==========================================================
    "aegis_sovereign": {
        "id": "aegis_sovereign",
        "name": "AEGIS SOVEREIGN 70% WR",
        "badge": "AEGIS 70%",
        "accent": "cyan",
        "description": "Mesin Institutional High-WR (72-74% terverifikasi 365 hari penuh 0.0s zero-lookahead di 10 koin): BTC 4H High-Conviction Compass (ADX>=22) + 1H Deep RSI(7) Pullback & Absorption Reversal + Smart LIMIT Maker (0.18*SL, TTL 2h) + Breathing-Lock Partial 60% @0.55R (SL -0.40R anti stop-hunt, tetap guaranteed net win) + Chandelier Runner 3.5R.",
        "strategy_type": "aegis_breathing_1h",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": ["ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT", "XRPUSDT", "LINKUSDT", "ADAUSDT", "AVAXUSDT", "BTCUSDT"],
            "risk_per_trade_pct": 1.35,
            "leverage": 10,
            "max_concurrent_positions": 3,
            "min_rr": 3.5,
            "daily_loss_limit_pct": 5.0,
            "cooldown_minutes": 120,
            "order_type": "LIMIT",
            "auto_be_enabled": False,
            "auto_be_r_trigger": 1.5,
            "partial_tp_enabled": True,
            "partial_tp_r": 0.55,
            "multiplier": 1.0,
            "max_steps": 1,
        },
    },
    # ==========================================================
    # BOT #37: HYPER AEGIS 70% — HIGH-FREQ TRIPLE-ALPHA (14 COINS)
    # ==========================================================
    "hyper_aegis": {
        "id": "hyper_aegis",
        "name": "HYPER AEGIS 70% Triple-Alpha",
        "badge": "HYPER 70%",
        "accent": "amber",
        "description": "Mesin High-Frequency + High-WR (71.3% WR, ~41 trade/bln, +110%/thn terverifikasi 365 hari 0.0s zero-lookahead di 14 koin): Triple-Alpha (1H AEGIS Deep RSI7 + 1H Cardwell RSI14 + 15m BTC Impulse Lag-Catchup) + BTC 4H ADX Compass + Maker LIMIT (0.02%) + Breathing-Lock 60% @0.55R (SL -0.40R) + Runner 3.5R.",
        "strategy_type": "hyper_aegis_triple",
        "default_config": {
            "enabled": True,
            "timeframe": "15m",
            "watchlist": [
                "ETHUSDT", "SOLUSDT", "DOGEUSDT", "SUIUSDT", "XRPUSDT", "LINKUSDT", "ADAUSDT",
                "AVAXUSDT", "NEARUSDT", "APTUSDT", "ARBUSDT", "OPUSDT", "AAVEUSDT", "UNIUSDT",
            ],
            "risk_per_trade_pct": 2.0,
            "leverage": 15,
            "max_concurrent_positions": 5,
            "min_rr": 3.5,
            "daily_loss_limit_pct": 12.0,
            "cooldown_minutes": 60,
            "order_type": "LIMIT",
            "auto_be_enabled": False,
            "auto_be_r_trigger": 1.5,
            "partial_tp_enabled": True,
            "partial_tp_r": 0.55,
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


def _rolling_vwap(highs: List[float], lows: List[float], closes: List[float], vols: List[float], lookback: int = 24) -> float:
    n = min(lookback, len(closes))
    if n <= 0:
        return closes[-1] if closes else 0.0
    num = 0.0
    den = 0.0
    for i in range(-n, 0):
        tp = (highs[i] + lows[i] + closes[i]) / 3.0
        v = max(0.0, vols[i])
        num += tp * v
        den += v
    return (num / den) if den > 0 else closes[-1]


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
    Isolated Multi-Bot Arena Engine (14 Arena Bots + 1 Main Bot = 15-Bot Leaderboard):
    - Every Arena bot owns its own virtual $500 wallet, positions, journal, KPIs, and settings
    - Features Partial Take Profit 50%, calibrated Auto-BE (1.35R), Dynamic Trailing Stop, and LIMIT Maker fills
    - Shares lightweight Binance ticker, kline, Market X-Ray, and Funding/Basis caches to stay gentle on 1 vCPU VPS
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
        self._funding_cache: Dict[str, Dict[str, float]] = {}
        self._funding_cache_ts: float = 0.0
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
            "started_at": int(time.time()),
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
        migrated_be = bool(loaded.get("be_partial_v2_migrated", False))

        for bot_id, tpl in BOT_TEMPLATES.items():
            if bot_id in saved_bots and isinstance(saved_bots[bot_id], dict):
                base = self._create_default_bot_state(bot_id)
                sb = saved_bots[bot_id]
                cfg = dict(tpl["default_config"])
                if isinstance(sb.get("config"), dict):
                    cfg.update(sb["config"])
                # One-time upgrade: fix premature Auto-BE (<=1.0R -> 1.35R) & enable Partial TP on high-R:R bots
                if not migrated_be:
                    if float(cfg.get("auto_be_r_trigger", 1.35)) <= 1.05:
                        cfg["auto_be_r_trigger"] = 1.35
                    if "partial_tp_enabled" not in (sb.get("config") or {}):
                        cfg["partial_tp_enabled"] = tpl["default_config"]["partial_tp_enabled"]
                        cfg["partial_tp_r"] = tpl["default_config"]["partial_tp_r"]
                    # Re-enable bots paused by yesterday's circuit breaker now that premature BE is fixed
                    ds = sb.get("daily_stats") or {}
                    if ds.get("circuit_breaker_tripped"):
                        cfg["enabled"] = True
                        ds["circuit_breaker_tripped"] = False
                        ds["circuit_breaker_reason"] = ""
                        ds["date"] = time.strftime("%Y-%m-%d")
                        ds["start_equity"] = float(sb.get("wallet_usdt", 500.0))
                # Recover bots previously disabled by old circuit breaker logic on an earlier date
                today_utc = time.strftime("%Y-%m-%d", time.gmtime())
                ds_saved = sb.get("daily_stats") or {}
                if ds_saved.get("circuit_breaker_tripped") and ds_saved.get("date") != today_utc:
                    cfg["enabled"] = True
                    ds_saved["circuit_breaker_tripped"] = False
                    ds_saved["circuit_breaker_reason"] = ""
                    ds_saved["date"] = today_utc
                    ds_saved["start_equity"] = float(sb.get("wallet_usdt", 500.0))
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
                # Preserve or backfill bot started_at from earliest trade/log timestamp so existing bots keep accurate age
                if isinstance(sb.get("started_at"), (int, float)) and int(sb["started_at"]) > 0:
                    base["started_at"] = int(sb["started_at"])
                else:
                    ts_candidates: List[int] = []
                    for j in base.get("journal", []):
                        for tk in ("opened_at", "closed_at"):
                            tv = int(j.get(tk, 0) or 0)
                            if tv > 1600000000:
                                ts_candidates.append(tv)
                    for p in base.get("positions", []):
                        tv = int(p.get("opened_at", 0) or 0)
                        if tv > 1600000000:
                            ts_candidates.append(tv)
                    for lg in base.get("logs", []):
                        tv = int(lg.get("time", 0) or 0)
                        if tv > 1600000000:
                            ts_candidates.append(tv)
                    base["started_at"] = min(ts_candidates) if ts_candidates else int(time.time())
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
                json.dump({"be_partial_v2_migrated": True, "bots": self.bots}, f, indent=2)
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

    async def _get_funding_batch(self) -> Dict[str, Dict[str, float]]:
        """Single lightweight batch call to Binance /fapi/v1/premiumIndex (120s TTL)."""
        now = time.time()
        if self._funding_cache and (now - self._funding_cache_ts) < 120.0:
            return self._funding_cache
        try:
            async with httpx.AsyncClient(timeout=8.0, verify=settings.TLS_VERIFY) as client:
                resp = await client.get("https://fapi.binance.com/fapi/v1/premiumIndex")
                if resp.status_code == 200:
                    arr = resp.json()
                    if isinstance(arr, list):
                        parsed: Dict[str, Dict[str, float]] = {}
                        for item in arr:
                            sym = str(item.get("symbol", "")).upper()
                            if not sym.endswith("USDT"):
                                continue
                            mark = float(item.get("markPrice", 0) or 0)
                            idx = float(item.get("indexPrice", 0) or 0)
                            fr = float(item.get("lastFundingRate", 0) or 0)
                            basis_pct = ((mark - idx) / idx * 100.0) if idx > 0 else 0.0
                            parsed[sym] = {
                                "funding_rate": fr,
                                "mark_price": mark,
                                "index_price": idx,
                                "basis_pct": basis_pct,
                            }
                        if parsed:
                            self._funding_cache = parsed
                            self._funding_cache_ts = now
        except Exception as e:
            logger.debug(f"Arena funding batch fetch failed: {e}")
        return self._funding_cache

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
        today = time.strftime("%Y-%m-%d", time.gmtime())
        ds = bot["daily_stats"]
        if ds.get("date") != today:
            was_tripped = bool(ds.get("circuit_breaker_tripped"))
            bot["daily_stats"] = {
                "date": today,
                "start_equity": equity,
                "realized_pnl": 0.0,
                "trades_executed": 0,
                "circuit_breaker_tripped": False,
                "circuit_breaker_reason": "",
            }
            if was_tripped:
                self._add_log(
                    bot["id"],
                    "SUCCESS",
                    f"🌅 Hari baru ({today} UTC)! Daily Loss Limit otomatis direset — Bot kembali aktif memindai pasar.",
                )
            self._save_state()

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
                # Keep config['enabled']=True so the bot auto-resumes automatically on the next UTC day (00:00 UTC / 07:00 WIB)
                self._add_log(
                    bot["id"],
                    "ERROR",
                    f"🛑 CIRCUIT BREAKER: {reason} Entry dijeda hari ini & otomatis aktif lagi saat ganti hari (00:00 UTC).",
                )
                self._save_state()
                return True
        return False

    def _cancel_pending_limit(self, bot: Dict[str, Any], pos: Dict[str, Any], reason: str) -> None:
        margin = float(pos.get("margin", 0.0))
        bot["wallet_usdt"] = round(float(bot["wallet_usdt"]) + margin, 2)
        bot["positions"] = [p for p in bot["positions"] if p["id"] != pos["id"]]
        self._add_log(bot["id"], "INFO", f"🧹 LIMIT {pos['side']} {pos['symbol']} dibatalkan ({reason}). Margin ${margin:.2f} dikembalikan.", pos["symbol"])

    def _execute_partial_tp(
        self,
        bot: Dict[str, Any],
        pos: Dict[str, Any],
        cur_p: float,
        r_level: float,
        close_fraction: float = 0.5,
        stage_label: str = "Partial TP 50%",
        new_sl_override: Optional[float] = None,
        mark_stage2: bool = False,
    ) -> float:
        """Close a fraction of active position at partial TP, bank real profit + fees, and move remaining SL."""
        ep = float(pos["entry_price"])
        qty = float(pos["qty"])
        margin = float(pos["margin"])
        is_long = pos["side"] == "LONG"
        order_type = str(pos.get("order_type", "MARKET")).upper()

        frac = max(0.1, min(0.85, float(close_fraction)))
        close_qty = qty * frac
        rem_qty = qty - close_qty
        close_margin = margin * frac
        rem_margin = round(margin - close_margin, 2)

        diff = (cur_p - ep) if is_long else (ep - cur_p)
        gross = diff * close_qty
        entry_fee_rate = 0.0002 if order_type == "LIMIT" else 0.0005
        # Partial TP is a resting LIMIT reduceOnly order on Binance Futures (Maker fee 0.02%)
        fee = round(ep * close_qty * entry_fee_rate + cur_p * close_qty * 0.0002, 4)
        net_part = round(gross - fee, 2)

        bot["wallet_usdt"] = round(max(0.0, float(bot["wallet_usdt"]) + close_margin + net_part), 2)
        bot["daily_stats"]["realized_pnl"] = round(float(bot["daily_stats"].get("realized_pnl", 0.0)) + net_part, 2)

        pos["qty"] = _round_qty(rem_qty, ep) if _round_qty(rem_qty, ep) > 0 else round(rem_qty, 6)
        pos["margin"] = rem_margin
        if mark_stage2:
            pos["partial_tp2_done"] = True
        else:
            pos["partial_tp_done"] = True
        pos["partial_realized_pnl"] = round(float(pos.get("partial_realized_pnl", 0.0)) + net_part, 2)
        pos["partial_fee"] = round(float(pos.get("partial_fee", 0.0)) + fee, 4)

        if new_sl_override is not None:
            new_sl = _round_price(new_sl_override)
            if (is_long and new_sl > float(pos["stop_loss"])) or (not is_long and new_sl < float(pos["stop_loss"])):
                pos["stop_loss"] = new_sl
        else:
            be_buf = 1.0018 if pos.get("three_stage_exit") else 1.0016
            be_p = _round_price(ep * be_buf if is_long else ep * (2.0 - be_buf))
            pos["stop_loss"] = be_p
        pos["be_moved"] = True

        self._add_log(
            bot["id"],
            "SUCCESS",
            f"💰 {stage_label} {pos['symbol']} @ ${cur_p} (+{r_level:.2f}R) -> Amankan +${net_part:.2f}! Sisa SL di ${pos['stop_loss']}.",
            pos["symbol"],
        )
        return net_part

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
        gross_rem = round(diff * qty, 4)
        entry_fee_rate = 0.0002 if order_type == "LIMIT" else 0.0005
        # Take Profit is a resting LIMIT order (Maker 0.02%); SL / BE / Trailing / Market close is Taker (0.05%)
        exit_fee_rate = 0.0002 if "Take Profit" in reason else 0.0005
        fee_rem = round(ep * qty * entry_fee_rate + close_price * qty * exit_fee_rate, 4)
        net_rem = round(gross_rem - fee_rem, 2)

        bot["wallet_usdt"] = round(max(0.0, float(bot["wallet_usdt"]) + margin + net_rem), 2)
        bot["daily_stats"]["realized_pnl"] = round(float(bot["daily_stats"].get("realized_pnl", 0.0)) + net_rem, 2)

        # Combine any earlier Partial TP profit & fee so journal reflects true total trade result!
        prior_partial_pnl = float(pos.get("partial_realized_pnl", 0.0) or 0.0)
        prior_partial_fee = float(pos.get("partial_fee", 0.0) or 0.0)
        total_net_pnl = round(net_rem + prior_partial_pnl, 2)
        total_fee = round(fee_rem + prior_partial_fee, 2)
        orig_margin = float(pos.get("orig_margin", margin) or margin)
        roe_pct = round((total_net_pnl / orig_margin) * 100.0, 2) if orig_margin > 0 else 0.0

        if pos.get("partial_tp_done"):
            final_reason = f"{reason} (+Partial 50%)"
        else:
            final_reason = reason
        outcome = "WIN" if total_net_pnl > 0 else ("LOSS" if total_net_pnl < 0 else "BE")

        record = {
            "id": pos["id"],
            "symbol": pos["symbol"],
            "side": pos["side"],
            "timeframe": pos.get("timeframe", bot["config"].get("timeframe")),
            "entry_price": ep,
            "close_price": _round_price(close_price),
            "stop_loss": pos.get("stop_loss"),
            "take_profit": pos.get("take_profit"),
            "qty": float(pos.get("orig_qty", qty) or qty),
            "margin": round(orig_margin, 2),
            "leverage": pos.get("leverage", 15),
            "gross_pnl": round(total_net_pnl + total_fee, 2),
            "fee": total_fee,
            "realized_pnl": total_net_pnl,
            "roe_pct": roe_pct,
            "outcome": outcome,
            "close_reason": final_reason,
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
                        f"🎉 JACKPOT SNOWBALL ({target_streak}/{target_streak} Win)! Profit +${total_net_pnl:.2f} dikunci, taruhan reset ke Step 1.",
                        pos["symbol"],
                    )
                else:
                    st["current_step"] = st["current_streak"] + 1
                    self._add_log(
                        bot["id"],
                        "SUCCESS",
                        f"❄️ WIN {pos['symbol']} (+${total_net_pnl:.2f})! Snowball lanjut ke Step {st['current_step']}/{target_streak}.",
                        pos["symbol"],
                    )
            else:
                st["current_streak"] = 0
                st["current_step"] = 1
                self._add_log(
                    bot["id"],
                    "WARN",
                    f"❄️ {final_reason} {pos['symbol']} (${total_net_pnl:+.2f}). Snowball reset aman ke Step 1.",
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
                    f"🎲 RECOVERY WIN {pos['symbol']} di Step {prev_step} (+${total_net_pnl:.2f})! Reset ke Step 1.",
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
                        f"🛑 Martingale Hard-Cap Step {max_steps}/{max_steps} kena SL (${total_net_pnl:.2f}). Reset aman ke Step 1.",
                        pos["symbol"],
                    )
                else:
                    st["current_step"] = cur_step + 1
                    self._add_log(
                        bot["id"],
                        "WARN",
                        f"🎲 SL {pos['symbol']} (${total_net_pnl:.2f}). Martingale naik ke Step {st['current_step']}/{max_steps} ({cfg.get('multiplier', 1.8)}x).",
                        pos["symbol"],
                    )
        elif stype in ("apex_quantum_sniper", "ensemble_committee", "aegis_breathing_1h", "hyper_aegis_triple"):
            brake_txt = "0.5x" if stype == "apex_quantum_sniper" else "0.6x"
            if outcome == "WIN":
                st["current_streak"] = int(st.get("current_streak", 0)) + 1
                st["best_streak"] = max(int(st.get("best_streak", 0)), st["current_streak"])
                was_throttled = int(st.get("consecutive_losses", 0)) >= 2
                st["consecutive_losses"] = 0
                extra = " (Rem Drawdown dilepas -> Risk normal 1.0x)" if was_throttled else ""
                self._add_log(
                    bot["id"],
                    "SUCCESS",
                    f"✅ {final_reason} {pos['symbol']} {pos['side']} (+${total_net_pnl:.2f} | ROE {roe_pct:+.1f}%){extra}.",
                    pos["symbol"],
                )
            elif outcome == "LOSS":
                st["current_streak"] = 0
                st["consecutive_losses"] = int(st.get("consecutive_losses", 0)) + 1
                throttle_note = f" — 🛡️ Rem Drawdown AKTIF (Risk {brake_txt})" if st["consecutive_losses"] >= 2 else ""
                self._add_log(
                    bot["id"],
                    "WARN",
                    f"⚠️ {final_reason} {pos['symbol']} {pos['side']} (${total_net_pnl:+.2f} | ROE {roe_pct:+.1f}%){throttle_note}.",
                    pos["symbol"],
                )
            else:
                self._add_log(
                    bot["id"],
                    "INFO",
                    f"⚖️ {final_reason} {pos['symbol']} {pos['side']} (${total_net_pnl:+.2f}).",
                    pos["symbol"],
                )
        else:
            if outcome == "WIN":
                st["current_streak"] = int(st.get("current_streak", 0)) + 1
                st["best_streak"] = max(int(st.get("best_streak", 0)), st["current_streak"])
                self._add_log(
                    bot["id"],
                    "SUCCESS",
                    f"✅ {final_reason} {pos['symbol']} {pos['side']} (+${total_net_pnl:.2f} | ROE {roe_pct:+.1f}%).",
                    pos["symbol"],
                )
            else:
                st["current_streak"] = 0
                self._add_log(
                    bot["id"],
                    "WARN",
                    f"⚠️ {final_reason} {pos['symbol']} {pos['side']} (${total_net_pnl:+.2f} | ROE {roe_pct:+.1f}%).",
                    pos["symbol"],
                )

        # Online Self-Learning Update for OMEGA Quant AI after every closed trade!
        if stype == "omega_self_learning":
            est_risk_usd = max(2.0, float(pos.get("init_sl_dist", 0.0) or 0.0) * float(pos.get("orig_qty", qty) or qty))
            alphas_used = list(pos.get("omega_alphas") or [])
            learn_note = omega_brain.learn_from_trade(
                symbol=pos["symbol"],
                side=pos["side"],
                net_pnl=total_net_pnl,
                risk_usd=est_risk_usd,
                contributing_alphas=alphas_used,
            )
            self._add_log(bot["id"], "INFO", learn_note, pos["symbol"])

        bot["positions"] = [p for p in bot["positions"] if p["id"] != pos["id"]]
        return total_net_pnl

    async def monitor_positions(self) -> int:
        """Check all open Arena positions for LIMIT fills/expiry, Partial TP 50%, TP, SL, Liquidation, Auto-BE+, and Trailing Stop."""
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

                # 1. Pending LIMIT order fill or expiry (default 45m TTL; configurable per-bot e.g. 2h for 1H Sniper)
                if pos.get("status") == "NEW":
                    age_s = now - float(pos.get("opened_at", now))
                    ttl_s = int(pos.get("limit_ttl_seconds", 2700) or 2700)
                    if (is_long and cur_p <= ep) or (not is_long and cur_p >= ep):
                        pos["status"] = "FILLED"
                        pos["opened_at"] = int(now)
                        pos["opened_at_str"] = time.strftime("%Y-%m-%d %H:%M")
                        changed = True
                        self._add_log(bot_id, "SUCCESS", f"🧱 LIMIT {pos['side']} {sym} TERISI di tembok ${ep} (Maker fee 0.02%)!", sym)
                    elif age_s >= ttl_s or (is_long and cur_p >= tp) or (not is_long and cur_p <= tp):
                        self._cancel_pending_limit(bot, pos, f"kadaluarsa {ttl_s//60}m / harga sudah lari")
                        changed = True
                    continue

                # 2. Realistic liquidation check (-95% margin)
                unreal = ((cur_p - ep) if is_long else (ep - cur_p)) * qty
                if margin > 0 and unreal <= -0.95 * margin:
                    self._close_position(bot, pos, cur_p, "Liquidated")
                    closed_total += 1
                    changed = True
                    continue

                # 3. Full TP / SL triggers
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

                init_risk_dist = float(pos.get("init_sl_dist", abs(ep - sl)))
                prog = (cur_p - ep) if is_long else (ep - cur_p)

                # 4. Partial Take Profit (Supports standard 50% BE+ AND Breathing-Lock custom frac/SL)
                if cfg.get("partial_tp_enabled") and not pos.get("partial_tp_done") and init_risk_dist > 0:
                    p_r = float(cfg.get("partial_tp_r", 1.2))
                    if prog >= init_risk_dist * p_r:
                        p_frac = float(pos.get("partial_tp_frac", 0.50) or 0.50)
                        post_sl_r = pos.get("post_partial_sl_r")
                        sl_ov = None
                        stage_lbl = "Partial TP 50%"
                        if post_sl_r is not None:
                            sl_ov = (ep + init_risk_dist * float(post_sl_r)) if is_long else (ep - init_risk_dist * float(post_sl_r))
                            stage_lbl = f"Breathing-Lock {int(p_frac*100)}%"
                        self._execute_partial_tp(
                            bot,
                            pos,
                            cur_p,
                            p_r,
                            close_fraction=p_frac,
                            new_sl_override=sl_ov,
                            stage_label=stage_lbl,
                        )
                        changed = True
                        continue

                # 4B. Time-Stop (Anti-Stagnant Exit for flat positions after N candles without hitting TP1)
                ts_sec = int(pos.get("time_stop_seconds", 0) or 0)
                if ts_sec > 0 and not pos.get("partial_tp_done") and init_risk_dist > 0:
                    elapsed_sec = int(time.time()) - int(pos.get("opened_at", 0) or 0)
                    prog_r = prog / init_risk_dist
                    if elapsed_sec >= ts_sec and -0.25 <= prog_r <= 0.35:
                        self._close_position(bot, pos, cur_p, "Time-Stop Stagnant")
                        closed_total += 1
                        changed = True
                        continue

                # 5. Auto-Breakeven SL+ (only triggers at calibrated >=1.35R if Partial TP didn't already move SL)
                if cfg.get("auto_be_enabled") and not pos.get("be_moved") and init_risk_dist > 0:
                    r_trigger = float(cfg.get("auto_be_r_trigger", 1.35))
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

                # 6. Dynamic Trailing Stop Runner (Volatility Squeeze, APEX, TITAN & AEGIS Runner)
                t_start_r = float(pos.get("trail_start_r", 1.6) or 1.6)
                if pos.get("trailing_enabled") and init_risk_dist > 0 and prog >= init_risk_dist * t_start_r:
                    default_mult = 1.0 if pos.get("three_stage_exit") else 1.25
                    trail_mult = float(pos.get("trail_mult", default_mult) or default_mult)
                    trail_dist = init_risk_dist * trail_mult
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
        htf_candles: Optional[List[Any]] = None,
        xray: Optional[Dict[str, Any]] = None,
        funding_info: Optional[Dict[str, float]] = None,
        htf_4h_candles: Optional[List[Any]] = None,
        btc_1h_candles: Optional[List[Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Dispatch signal evaluation across all 14 distinct trading models."""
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
        custom_step_label: Optional[str] = None
        effective_min_rr = min_rr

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
            if (
                lows[-1] < prev20_low
                and closes[-1] > prev20_low
                and (lower_wick / rng) >= 0.35
                and (is_bull or buy_dom >= 0.52)
            ):
                direction = "LONG"
                reason = f"Sell-Side Sweep < ${prev20_low:.4g} + Reclaim (Wick {(lower_wick/rng)*100:.0f}%)"
                sl_dist = max((live_price - lows[-1]) + 0.35 * atr14, live_price * 0.0068)
            elif (
                highs[-1] > prev20_high
                and closes[-1] < prev20_high
                and (upper_wick / rng) >= 0.35
                and (is_bear or buy_dom <= 0.48)
            ):
                direction = "SHORT"
                reason = f"Buy-Side Sweep > ${prev20_high:.4g} + Reject (Wick {(upper_wick/rng)*100:.0f}%)"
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
                reason = f"Squeeze ({intent} | RetailL {retail_long:.0f}% vs Whale {whale_bias:.0f}% | {cvd_reg})"
            elif long_flush_setup and not short_squeeze_setup and (is_bear or buy_dom <= 0.49):
                direction = "SHORT"
                reason = f"Flush ({intent} | RetailL {retail_long:.0f}% vs Whale {whale_bias:.0f}% | {cvd_reg})"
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
                return None
            win = min(48, len(highs))
            box_hi = max(highs[-win:])
            box_lo = min(lows[-win:])
            box_w = box_hi - box_lo
            if box_lo <= 0 or (box_w / box_lo) < 0.016:
                return None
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
            squeezed_bars = 0
            for offset in range(2, 6):
                sub_c = closes[:-offset]
                sub_h = highs[:-offset]
                sub_l = lows[:-offset]
                if len(sub_c) < 22:
                    continue
                bb_u, bb_m, bb_d = _bollinger(sub_c, 20, 2.0)
                sub_atr = _atr(sub_h, sub_l, sub_c, 14)
                if bb_u <= (bb_m + 1.5 * sub_atr) and bb_d >= (bb_m - 1.5 * sub_atr):
                    squeezed_bars += 1
            bb_u_now, _, bb_d_now = _bollinger(closes, 20, 2.0)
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
            elif btc_ret6 <= -0.60 and zscore >= 1.85 and is_bear and buy_dom <= 0.46 and closes[-1] < ema9[-1]:
                # Strict HTF 1h BTC Bearish Confirmation so we never short strong alts on tiny dips in a BTC uptrend
                btc_1h_bear_ok = False
                if btc_1h_candles and len(btc_1h_candles) >= 52:
                    b1h_closed = btc_1h_candles[:-1] if not getattr(btc_1h_candles[-1], "is_closed", False) else btc_1h_candles
                    b1h_closes = [float(c.close) for c in b1h_closed]
                    b1h_e20, b1h_e50 = _ema(b1h_closes, 20), _ema(b1h_closes, 50)
                    btc_1h_bear_ok = b1h_closes[-1] < b1h_e20[-1] and b1h_e20[-1] <= b1h_e50[-1] * 1.002
                if btc_1h_bear_ok:
                    direction = "SHORT"
                    reason = f"Alt Overextended vs BTC {btc_ret6:.2f}% + BTC 1h Bear (Z-Score +{zscore:.2f} -> Catch-Down SHORT)"
            sl_dist = max(1.6 * atr14, live_price * 0.0080)

        # -----------------------------------------------------
        # MODEL 10: Multi-TF Pullback Sniper (1h Trend + 5m EMA21/VWAP Pullback)
        # -----------------------------------------------------
        elif stype == "mtf_pullback_sniper":
            if not htf_candles or len(htf_candles) < 52:
                return None
            h_closed = htf_candles[:-1] if not getattr(htf_candles[-1], "is_closed", False) else htf_candles
            h_closes = [float(c.close) for c in h_closed]
            h_ema20 = _ema(h_closes, 20)
            h_ema50 = _ema(h_closes, 50)
            htf_bull = h_ema20[-1] > h_ema50[-1] and h_closes[-1] > h_ema50[-1] and h_ema20[-1] >= h_ema20[-3]
            htf_bear = h_ema20[-1] < h_ema50[-1] and h_closes[-1] < h_ema50[-1] and h_ema20[-1] <= h_ema20[-3]

            vwap24 = _rolling_vwap(highs, lows, closes, vols, 24)
            zone_ref_bull = min(ema21[-1], vwap24)
            zone_ref_bear = max(ema21[-1], vwap24)

            if (
                htf_bull
                and lows[-1] <= max(ema21[-1], vwap24) * 1.0015
                and closes[-1] > zone_ref_bull
                and is_bull
                and 42.0 <= rsi14 <= 64.0
                and buy_dom >= 0.53
            ):
                direction = "LONG"
                reason = f"1h Uptrend + 5m Pullback Bounce di EMA21/VWAP (RSI {rsi14:.0f}, BuyDom {buy_dom*100:.0f}%)"
                sl_dist = max((live_price - min(lows[-3:])) + 0.4 * atr14, live_price * 0.0072)
            elif (
                htf_bear
                and highs[-1] >= min(ema21[-1], vwap24) * 0.9985
                and closes[-1] < zone_ref_bear
                and is_bear
                and 36.0 <= rsi14 <= 58.0
                and buy_dom <= 0.47
            ):
                direction = "SHORT"
                reason = f"1h Downtrend + 5m Pullback Reject di EMA21/VWAP (RSI {rsi14:.0f}, SellDom {(1-buy_dom)*100:.0f}%)"
                sl_dist = max((max(highs[-3:]) - live_price) + 0.4 * atr14, live_price * 0.0072)

        # -----------------------------------------------------
        # MODEL 11: Session Killzone Breakout (London & NY Opening Range)
        # -----------------------------------------------------
        elif stype == "session_killzone_breakout":
            # Use closed candle UTC timestamp so Live & Historical Backtest behave 100% identically
            bar_dt = datetime.fromtimestamp(c_time, tz=timezone.utc) if c_time > 0 else datetime.now(timezone.utc)
            utc_hour = bar_dt.hour + bar_dt.minute / 60.0
            in_london = 7.0 <= utc_hour <= 11.0     # 14:00 - 18:00 WIB
            in_ny = 13.0 <= utc_hour <= 17.5        # 20:00 - 00:30 WIB
            if not (in_london or in_ny):
                return None  # Sleep during low-liquidity Asian chop!

            sess_name = "London Killzone" if in_london else "NY Killzone"
            # Opening Range from prior 6 bars before latest closed candle
            or_high = max(highs[-7:-1])
            or_low = min(lows[-7:-1])
            or_width = (or_high - or_low) / max(1e-9, or_low)
            if or_width < 0.004 or or_width > 0.035:
                return None

            if closes[-1] > or_high and is_bull and vol_ratio >= 1.25 and buy_dom >= 0.54:
                direction = "LONG"
                custom_step_label = sess_name
                reason = f"{sess_name} Breakout UP > ${or_high:.4g} (Vol {vol_ratio:.1f}x, BuyDom {buy_dom*100:.0f}%)"
                sl_dist = max((live_price - (or_high + or_low) * 0.5), live_price * 0.0075)
            elif closes[-1] < or_low and is_bear and vol_ratio >= 1.25 and buy_dom <= 0.46:
                direction = "SHORT"
                custom_step_label = sess_name
                reason = f"{sess_name} Breakdown < ${or_low:.4g} (Vol {vol_ratio:.1f}x, SellDom {(1-buy_dom)*100:.0f}%)"
                sl_dist = max(((or_high + or_low) * 0.5 - live_price), live_price * 0.0075)

        # -----------------------------------------------------
        # MODEL 12: Adaptive Regime Switcher ("Bot Bunglon")
        # -----------------------------------------------------
        elif stype == "adaptive_regime_switcher":
            adx14 = _adx(highs, lows, closes, 14)
            # Chaos guard: skip if latest candle range > 2.6x ATR
            if atr14 > 0 and rng > 2.6 * atr14:
                return None

            if adx14 >= 25.0:
                # TRENDING BRAIN: Trend Continuation
                custom_step_label = f"TREND (ADX {adx14:.0f})"
                if ema9[-1] > ema21[-1] > ema50[-1] and is_bull and 48.0 <= rsi14 <= 68.0 and vol_ratio >= 1.15 and buy_dom >= 0.53:
                    direction = "LONG"
                    effective_min_rr = max(min_rr, 2.2)
                    reason = f"[TREND Mode ADX {adx14:.0f}] EMA Aligned + Vol {vol_ratio:.1f}x"
                elif ema9[-1] < ema21[-1] < ema50[-1] and is_bear and 32.0 <= rsi14 <= 52.0 and vol_ratio >= 1.15 and buy_dom <= 0.47:
                    direction = "SHORT"
                    effective_min_rr = max(min_rr, 2.2)
                    reason = f"[TREND Mode ADX {adx14:.0f}] EMA Aligned + Vol {vol_ratio:.1f}x"
                sl_dist = max(1.6 * atr14, live_price * 0.0080)
            elif adx14 < 22.0:
                # SIDEWAYS BRAIN: Mean-Reversion Range Bounce
                custom_step_label = f"SIDEWAYS (ADX {adx14:.0f})"
                bb_up, _, bb_lo = _bollinger(closes, 20, 2.0)
                if (lows[-1] <= bb_lo or rsi14 <= 34.0) and (is_bull or (lower_wick / rng) >= 0.40):
                    direction = "LONG"
                    effective_min_rr = 1.5
                    reason = f"[SIDEWAYS Mode ADX {adx14:.0f}] BB Lower / RSI {rsi14:.0f} Bounce"
                elif (highs[-1] >= bb_up or rsi14 >= 66.0) and (is_bear or (upper_wick / rng) >= 0.40):
                    direction = "SHORT"
                    effective_min_rr = 1.5
                    reason = f"[SIDEWAYS Mode ADX {adx14:.0f}] BB Upper / RSI {rsi14:.0f} Reject"
                sl_dist = max(1.5 * atr14, live_price * 0.0075)
            else:
                return None

        # -----------------------------------------------------
        # MODEL 13: Ensemble AI Committee (4/5 Multi-Factor Voting + 1h Veto + Anti-Spike)
        # -----------------------------------------------------
        elif stype == "ensemble_committee":
            if not htf_candles or len(htf_candles) < 52 or not btc_candles or len(btc_candles) < 25:
                return None
            # Anti-Spike Chaos Guard: never chase blowoff/whipsaw trigger bars (> 2.5x ATR)
            if atr14 > 0 and rng > 2.5 * atr14:
                return None
            votes = 0
            htf_vote = 0
            reasons_bull, reasons_bear = [], []

            # Vote 1: HTF 1h Trend (also acts as directional veto against opposing 1h trend)
            h_closed = htf_candles[:-1] if not getattr(htf_candles[-1], "is_closed", False) else htf_candles
            h_closes = [float(c.close) for c in h_closed]
            h_e20, h_e50 = _ema(h_closes, 20), _ema(h_closes, 50)
            if h_e20[-1] > h_e50[-1] and h_closes[-1] > h_e20[-1]:
                votes += 1
                htf_vote = 1
                reasons_bull.append("1hTrend")
            elif h_e20[-1] < h_e50[-1] and h_closes[-1] < h_e20[-1]:
                votes -= 1
                htf_vote = -1
                reasons_bear.append("1hTrend")

            # Vote 2: LTF 15m Momentum Structure
            if ema9[-1] > ema21[-1] and 48.0 <= rsi14 <= 68.0 and is_bull:
                votes += 1
                reasons_bull.append("15mMom")
            elif ema9[-1] < ema21[-1] and 32.0 <= rsi14 <= 52.0 and is_bear:
                votes -= 1
                reasons_bear.append("15mMom")

            # Vote 3: Candle Delta & Volume Dominance
            if buy_dom >= 0.55 and vol_ratio >= 1.10:
                votes += 1
                reasons_bull.append("Delta+")
            elif buy_dom <= 0.45 and vol_ratio >= 1.10:
                votes -= 1
                reasons_bear.append("Delta-")

            # Vote 4: Spot vs Futures CVD / Whale X-Ray
            if xray:
                cvd_reg = str((xray.get("spot_vs_futures") or {}).get("regime", "NEUTRAL"))
                if cvd_reg in ("SPOT_ABSORPTION_BULLISH", "ALIGNED_BULLISH"):
                    votes += 1
                    reasons_bull.append("SpotCVD+")
                elif cvd_reg in ("SPOT_DISTRIBUTION_BEARISH", "ALIGNED_BEARISH"):
                    votes -= 1
                    reasons_bear.append("SpotCVD-")

            # Vote 5: BTC Anchor Alignment
            b_closed = btc_candles[:-1] if not getattr(btc_candles[-1], "is_closed", False) else btc_candles
            b_closes = [float(c.close) for c in b_closed]
            b_e9, b_e21 = _ema(b_closes, 9), _ema(b_closes, 21)
            if b_e9[-1] > b_e21[-1] and b_closes[-1] >= b_closes[-4]:
                votes += 1
                reasons_bull.append("BTC+")
            elif b_e9[-1] < b_e21[-1] and b_closes[-1] <= b_closes[-4]:
                votes -= 1
                reasons_bear.append("BTC-")

            if votes >= 4 and htf_vote >= 0:
                direction = "LONG"
                custom_step_label = f"Vote {votes}/5"
                reason = f"Komite Sepakat {votes}/5 BULL: {', '.join(reasons_bull)}"
            elif votes <= -4 and htf_vote <= 0:
                direction = "SHORT"
                custom_step_label = f"Vote {abs(votes)}/5"
                reason = f"Komite Sepakat {abs(votes)}/5 BEAR: {', '.join(reasons_bear)}"
            sl_dist = max(1.7 * atr14, live_price * 0.0085)

        # -----------------------------------------------------
        # MODEL 14: Extreme Funding & Basis Harvester
        # -----------------------------------------------------
        elif stype == "extreme_funding_harvester":
            if not funding_info:
                return None
            fr = float(funding_info.get("funding_rate", 0.0))
            basis_pct = float(funding_info.get("basis_pct", 0.0))
            fr_pct = fr * 100.0  # e.g. 0.01% = 0.0001

            # Crowded longs paying extreme positive funding OR overpriced futures premium
            if (fr >= 0.00018 or basis_pct >= 0.12) and rsi14 >= 58.0 and (is_bear or buy_dom <= 0.48):
                direction = "SHORT"
                custom_step_label = f"FR {fr_pct:+.3f}%"
                reason = f"Extreme Positive Funding ({fr_pct:+.3f}% | Basis {basis_pct:+.2f}%) -> Short Carry"
            # Crowded shorts paying negative funding OR deep futures discount
            elif (fr <= -0.00008 or basis_pct <= -0.10) and rsi14 <= 44.0 and (is_bull or buy_dom >= 0.52):
                direction = "LONG"
                custom_step_label = f"FR {fr_pct:+.3f}%"
                reason = f"Negative Funding Squeeze ({fr_pct:+.3f}% | Basis {basis_pct:+.2f}%) -> Long Carry"
            sl_dist = max(1.8 * atr14, live_price * 0.0090)

        # -----------------------------------------------------
        # MODEL 15-17: Institutional S/R Engines (Master / Bounce / Flip)
        # -----------------------------------------------------
        elif stype in ("sr_master_combined", "sr_zone_bounce", "sr_flip_retest"):
            sr_mode = "both" if stype == "sr_master_combined" else ("bounce" if stype == "sr_zone_bounce" else "flip")
            return evaluate_sr_signal(
                mode=sr_mode,
                symbol=symbol,
                htf_candles=htf_candles or [],
                ltf_candles=candles,
                live_price=live_price,
                min_rr=min_rr,
                rt_fee_rate=rt_fee_rate,
                xray=xray,
            )

        # -----------------------------------------------------
        # MODEL 18-21: Professional RSI Quant Engines (4 Models)
        # -----------------------------------------------------
        elif stype in ("rsi_quant_master", "rsi_divergence_only", "rsi_range_shift_only", "rsi_failure_swing_only"):
            rsi_mode_map = {
                "rsi_quant_master": "master",
                "rsi_divergence_only": "divergence",
                "rsi_range_shift_only": "range_shift",
                "rsi_failure_swing_only": "failure_swing",
            }
            res = evaluate_rsi_signal(
                mode=rsi_mode_map[stype],
                symbol=symbol,
                htf_candles=htf_candles or [],
                ltf_candles=candles,
                live_price=live_price,
                min_rr=min_rr,
                rt_fee_rate=rt_fee_rate,
            )
            if res and stype == "rsi_range_shift_only":
                res["trailing_enabled"] = True
            return res

        # -----------------------------------------------------
        # MODEL 22: APEX Quantum Sniper (6-Layer Institutional Quant Pipeline)
        # -----------------------------------------------------
        elif stype == "apex_quantum_sniper":
            return evaluate_apex_quantum_signal(
                symbol=symbol,
                ltf_candles=candles,
                htf_1h_candles=htf_candles or [],
                htf_4h_candles=htf_4h_candles,
                btc_ltf_candles=btc_candles,
                btc_1h_candles=btc_1h_candles,
                live_price=live_price,
                min_rr=min_rr,
                rt_fee_rate=rt_fee_rate,
                xray=xray,
                funding_info=funding_info,
                timeframe=str(cfg.get("timeframe", "5m")),
            )

        elif stype in ("smc_institutional_master", "smc_sweep_choch", "smc_bos_ote"):
            return evaluate_smc_signal(
                mode=stype,
                symbol=symbol,
                ltf_candles=candles,
                htf_candles=htf_candles,
                live_price=live_price,
                min_rr=min_rr,
                rt_fee_rate=rt_fee_rate,
                xray=xray,
                timeframe=str(cfg.get("timeframe", "15m")),
            )

        elif stype == "macro_swing_turtle":
            return evaluate_macro_turtle(
                symbol=symbol,
                candles_1h=candles,
                candles_4h=htf_4h_candles,
                live_price=live_price,
                min_rr=min_rr,
                rt_fee_rate=rt_fee_rate,
            )

        elif stype == "vpvr_auction_market":
            return evaluate_vpvr_auction(
                symbol=symbol,
                candles=candles,
                live_price=live_price,
                min_rr=min_rr,
                rt_fee_rate=rt_fee_rate,
            )

        else:
            return None

        if not direction:
            return None

        fee_unit = entry_target * rt_fee_rate
        net_sl_dist = sl_dist + fee_unit
        tp_dist = (net_sl_dist * effective_min_rr) + fee_unit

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
            "net_rr": round(effective_min_rr, 2),
            "candle_time": c_time,
            "reason": reason,
            "trailing_enabled": trailing_enabled,
            "custom_step_label": custom_step_label,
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
        if stype == "apex_quantum_sniper":
            consec_losses = int(st.get("consecutive_losses", 0))
            if consec_losses >= 2:
                return round(max(0.3, base_risk * 0.5), 2), f"Quantum Rem 0.5x ({consec_losses}L)"
            return round(base_risk, 2), "Quantum 6-Layer"
        if stype == "ensemble_committee":
            consec_losses = int(st.get("consecutive_losses", 0))
            if consec_losses >= 2:
                return round(max(0.4, base_risk * 0.6), 2), f"Vote Rem 0.6x ({consec_losses}L)"
            return round(base_risk, 2), "Vote 4/5 AI"
        if stype == "aegis_breathing_1h":
            consec_losses = int(st.get("consecutive_losses", 0))
            if consec_losses >= 2:
                return round(max(0.4, base_risk * 0.6), 2), f"Aegis Rem 0.6x ({consec_losses}L)"
            return round(base_risk, 2), "Aegis 70% 1H"
        if stype == "hyper_aegis_triple":
            consec_losses = int(st.get("consecutive_losses", 0))
            if consec_losses >= 2:
                return round(max(0.5, base_risk * 0.6), 2), f"Hyper Rem 0.6x ({consec_losses}L)"
            return round(base_risk, 2), "Hyper 70% 3xAlpha"
        label_map = {
            "volatility_squeeze_trailing": "Trailing+P50",
            "wall_bounce_limit": "LIMIT Maker",
            "grid_harvester": "Grid Range",
            "whale_contrarian": "Derivatives",
            "liquidity_sweep": "Stop-Hunt",
            "pair_btc_catchup": "Z-Score Pair",
            "mtf_pullback_sniper": "1h+5m Pullback",
            "session_killzone_breakout": "Killzone OR",
            "adaptive_regime_switcher": "Adaptive ADX",
            "ensemble_committee": "Vote 4/5 AI",
            "extreme_funding_harvester": "Funding Carry",
            "sr_master_combined": "S/R Bounce+Flip",
            "sr_zone_bounce": "S/R Fresh Bounce",
            "sr_flip_retest": "S/R Break-Retest",
            "rsi_quant_master": "RSI All-in-One",
            "rsi_divergence_only": "RSI Reg+Hid Div",
            "rsi_range_shift_only": "Cardwell 40/50",
            "rsi_failure_swing_only": "RSI Hook <27/72",
            "smc_institutional_master": "SMC 5-Layer",
            "smc_sweep_choch": "Sweep+CHoCH",
            "smc_bos_ote": "BOS+OTE LIMIT",
            "darwin_meta_allocator": "Copy Top-5",
            "macro_swing_turtle": "Turtle 1h+4h",
            "market_neutral_basket": "Hedge L/S Pair",
            "vpvr_auction_market": "VPVR POC/VA",
            "omega_self_learning": "Online-ML Kelly",
            "pain_map_trapped": "OI Pain Map",
            "spot_led_basis_flow": "Spot-Led Flow",
            "directional_rs_rotator": "RS Rotator",
            "apex_regime_runner": "Regime Runner",
            "titan_sovereign_dual": "Titan 60% WR",
            "aegis_breathing_1h": "Aegis 70% 1H",
            "hyper_aegis_triple": "Hyper 70% 3xAlpha",
        }
        return round(base_risk, 2), label_map.get(stype, "Turbo Fixed")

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

        async def _get_k(s: str, interval: str) -> Optional[List[Any]]:
            ck = (s, interval)
            if shared_klines is not None and ck in shared_klines:
                return shared_klines[ck]
            try:
                c, _ = await binance_service.get_klines(symbol=s, interval=interval, limit=120, market="futures")
                if shared_klines is not None:
                    shared_klines[ck] = c
                return c
            except Exception as e:
                logger.debug(f"Arena kline fetch failed for {s} {interval}: {e}")
                return None

        btc_candles = await _get_k("BTCUSDT", tf) if stype in ("pair_btc_catchup", "ensemble_committee", "apex_quantum_sniper") else None
        btc_1h_candles = await _get_k("BTCUSDT", "1h") if stype in ("apex_quantum_sniper", "pair_btc_catchup") else None
        btc_4h_candles = (
            await _get_k("BTCUSDT", "4h")
            if stype in MACRO_STRICT_STYPES or stype in MACRO_PULLBACK_STYPES
            else None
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
        )
        needs_htf_4h = stype in ("apex_quantum_sniper", "macro_swing_turtle")
        needs_xray = stype in (
            "whale_contrarian",
            "wall_bounce_limit",
            "ensemble_committee",
            "sr_master_combined",
            "sr_zone_bounce",
            "sr_flip_retest",
            "apex_quantum_sniper",
            "smc_institutional_master",
            "smc_sweep_choch",
            "smc_bos_ote",
        )
        funding_map = await self._get_funding_batch() if stype in ("extreme_funding_harvester", "apex_quantum_sniper") else {}

        # Layer 1 Macro News Kill-Switch for APEX Quantum & SMC Institutional Master
        if stype in ("apex_quantum_sniper", "smc_institutional_master"):
            try:
                news_hub = await news_service.get_news_hub(force_refresh=False)
                ks_reason = check_macro_news_kill_switch((news_hub or {}).get("macro_calendar"))
                if ks_reason:
                    last_ks_log = float(bot.get("strategy_state", {}).get("last_ks_log_ts", 0.0))
                    if now - last_ks_log >= 600:
                        bot["strategy_state"]["last_ks_log_ts"] = now
                        self._add_log(bot_id, "WARN", f"🛑 {ks_reason} — Scan dijeda sementara demi keamanan SL.", "MACRO")
                    return 0
            except Exception as ks_err:
                logger.debug(f"Macro news kill-switch check skipped: {ks_err}")

        # Special Engine A: Darwinian Meta-Allocator (copies Top-5 live Arena leaders)
        if stype == "darwin_meta_allocator":
            order_type = str(cfg.get("order_type", "MARKET")).upper()
            rt_fee_rate = 0.0010 if order_type == "MARKET" else 0.0007
            meta_sigs = evaluate_darwin_meta(
                all_bots=self.bots,
                prices=prices,
                open_syms=open_syms,
                min_rr=float(cfg.get("min_rr", 1.65)),
                rt_fee_rate=rt_fee_rate,
            )
            candidate_signals = [
                (ms["symbol"], prices.get(ms["symbol"], ms["entry_price"]), ms)
                for ms in meta_sigs
                if self._cooldowns.get(bot_id, {}).get(ms["symbol"], 0.0) <= now
            ]
        # Special Engine B: Market-Neutral L/S Basket (opens equal-notional LONG Strongest + SHORT Weakest simultaneously)
        elif stype == "market_neutral_basket":
            candidate_signals = []
            # Only open a fresh pair when bot currently has 0 open positions (keeps L/S dollar-balanced!)
            if len(bot["positions"]) == 0:
                candles_map: Dict[str, List[Any]] = {}
                for sym in watchlist:
                    s_clean = str(sym).upper().strip()
                    if not s_clean or self._cooldowns.get(bot_id, {}).get(s_clean, 0.0) > now:
                        continue
                    c_list = await _get_k(s_clean, tf)
                    if c_list:
                        candles_map[s_clean] = c_list
                pair = evaluate_market_neutral_basket(
                    candles_by_symbol=candles_map,
                    prices=prices,
                    min_rr=float(cfg.get("min_rr", 2.0)),
                    rt_fee_rate=0.0010,
                )
                if pair:
                    leg_long, leg_short = pair
                    # Synchronize both legs with equal USD notional (~35% equity * leverage each, capped safely)
                    leverage = max(1, int(cfg.get("leverage", 8)))
                    free_cash = float(bot["wallet_usdt"])
                    margin_per_leg = round(min(equity * 0.28, free_cash * 0.42), 2)
                    notional_per_leg = margin_per_leg * leverage
                    if margin_per_leg >= 10.0 and (margin_per_leg * 2.0) <= free_cash:
                        for leg in (leg_long, leg_short):
                            sym_l = leg["symbol"]
                            lp = prices.get(sym_l, float(leg["entry_price"]))
                            is_l = leg["direction"] == "LONG"
                            exec_p = _round_price(lp * (1.00015 if is_l else 0.99985))
                            qty_l = _round_qty(notional_per_leg / exec_p, exec_p)
                            if qty_l <= 0:
                                continue
                            req_m = round((qty_l * exec_p) / leverage, 2)
                            if req_m > float(bot["wallet_usdt"]):
                                continue
                            bot["wallet_usdt"] = round(float(bot["wallet_usdt"]) - req_m, 2)
                            bot["daily_stats"]["trades_executed"] = int(bot["daily_stats"].get("trades_executed", 0)) + 1
                            bot["positions"].append(
                                {
                                    "id": f"{bot_id}_{int(time.time()*1000)}_{uuid.uuid4().hex[:4]}",
                                    "symbol": sym_l,
                                    "side": leg["direction"],
                                    "timeframe": tf,
                                    "order_type": "MARKET",
                                    "status": "FILLED",
                                    "entry_price": exec_p,
                                    "stop_loss": leg["stop_loss"],
                                    "take_profit": leg["take_profit"],
                                    "init_sl_dist": leg["sl_dist"],
                                    "qty": qty_l,
                                    "orig_qty": qty_l,
                                    "margin": req_m,
                                    "orig_margin": req_m,
                                    "leverage": leverage,
                                    "risk_pct": float(cfg.get("risk_per_trade_pct", 1.5)),
                                    "step_label": leg["custom_step_label"],
                                    "be_moved": False,
                                    "partial_tp_done": False,
                                    "partial_tp2_done": False,
                                    "partial_realized_pnl": 0.0,
                                    "partial_fee": 0.0,
                                    "trailing_enabled": False,
                                    "trailing_active": False,
                                    "three_stage_exit": False,
                                    "time_stop_seconds": int(leg.get("time_stop_seconds", 21600)),
                                    "confidence_score": 0,
                                    "reason": leg["reason"],
                                    "opened_at": int(time.time()),
                                    "opened_at_str": time.strftime("%Y-%m-%d %H:%M"),
                                }
                            )
                            open_syms.add(sym_l)
                            self._cooldowns.setdefault(bot_id, {})[sym_l] = now + int(cfg.get("cooldown_minutes", 45)) * 60
                            acted += 1
                            self._add_log(
                                bot_id,
                                "SUCCESS",
                                f"⚖️ [{leg['custom_step_label']}] {leg['direction']} {qty_l} {sym_l} @ ${exec_p} (Notional ~${qty_l*exec_p:.0f} | SL ${leg['stop_loss']} | TP ${leg['take_profit']}) — {leg['reason']}",
                                sym_l,
                            )
                        if acted > 0:
                            self._save_state()
                return acted
        # Special Engine C: OMEGA Self-Learning Quant AI (Online-ML + Correlation Guard + Quarter-Kelly)
        elif stype == "omega_self_learning":
            btc_c = await _get_k("BTCUSDT", tf)
            open_pos_candles: Dict[str, List[Any]] = {}
            for p in bot.get("positions", []):
                osym = str(p.get("symbol", "")).upper()
                if osym:
                    oc = await _get_k(osym, tf)
                    if oc:
                        open_pos_candles[osym] = oc
            candidate_signals = []
            order_type = str(cfg.get("order_type", "MARKET")).upper()
            rt_fee_rate = 0.0010 if order_type == "MARKET" else 0.0007
            for sym in watchlist:
                s_clean = str(sym).upper().strip()
                if not s_clean or s_clean in open_syms:
                    continue
                if self._cooldowns.get(bot_id, {}).get(s_clean, 0.0) > now:
                    continue
                live_p = prices.get(s_clean, 0.0)
                if live_p <= 0:
                    continue
                c_ltf = await _get_k(s_clean, tf)
                if not c_ltf:
                    continue
                c_1h = await _get_k(s_clean, "1h")
                c_4h = await _get_k(s_clean, "4h")
                xr = await self._get_shared_xray(s_clean)
                sig = evaluate_omega_quant(
                    symbol=s_clean,
                    ltf_candles=c_ltf,
                    htf_1h_candles=c_1h,
                    htf_4h_candles=c_4h,
                    btc_ltf_candles=btc_c,
                    live_price=live_p,
                    equity=equity,
                    peak_equity=float(bot.get("peak_equity", equity) or equity),
                    active_positions=bot.get("positions", []),
                    open_pos_candles=open_pos_candles,
                    xray=xr,
                    min_rr=float(cfg.get("min_rr", 2.2)),
                    rt_fee_rate=rt_fee_rate,
                )
                if sig:
                    candidate_signals.append((s_clean, live_p, sig))
            if len(candidate_signals) > 1:
                candidate_signals.sort(key=lambda item: float(item[2].get("confidence_score", 0)), reverse=True)
        # Special Engine D: PAIN MAP (OI cost-basis ledger). Data terisolasi via oi_flow_service; dibungkus try/except
        # agar kegagalan bot ini TIDAK PERNAH menghentikan scan bot lain.
        elif stype == "pain_map_trapped":
            candidate_signals = []
            try:
                order_type = str(cfg.get("order_type", "MARKET")).upper()
                rt_fee_rate = 0.0010 if order_type == "MARKET" else 0.0007
                btc_pm = await oi_flow_service.get_klines("BTCUSDT", tf, 200)
                funding_pm = await self._get_funding_batch()
                for sym in watchlist:
                    s_clean = str(sym).upper().strip()
                    if not s_clean or s_clean in open_syms:
                        continue
                    if self._cooldowns.get(bot_id, {}).get(s_clean, 0.0) > now:
                        continue
                    live_p = prices.get(s_clean, 0.0)
                    if live_p <= 0:
                        continue
                    c_pm = await oi_flow_service.get_klines(s_clean, tf, 200)
                    if not c_pm or len(c_pm) < 3:
                        continue
                    oi_pm = await oi_flow_service.get_oi_series(s_clean, tf, 200)
                    if not oi_pm:
                        continue
                    sig = evaluate_pain_map(
                        symbol=s_clean,
                        candles=c_pm,
                        oi_series=oi_pm,
                        live_price=live_p,
                        min_rr=float(cfg.get("min_rr", 1.8)),
                        rt_fee_rate=rt_fee_rate,
                        btc_candles=btc_pm,
                        funding_info=(funding_pm or {}).get(s_clean),
                    )
                    if not sig:
                        continue
                    bar_sec = max(60, int(c_pm[-1].time) - int(c_pm[-2].time))
                    if now - (int(sig["candle_time"]) + bar_sec) > 240:
                        continue  # sinyal basi (bar sudah lewat >4 menit): jangan kejar harga
                    if self._last_candle_acted.get(bot_id, {}).get(s_clean) == int(sig["candle_time"]):
                        continue
                    candidate_signals.append((s_clean, live_p, sig))
                if len(candidate_signals) > 1:
                    candidate_signals.sort(key=lambda item: float(item[2].get("confidence_score", 0)), reverse=True)
            except Exception as pm_err:
                logger.warning(f"Pain Map scan skipped due to error: {pm_err}")
                candidate_signals = []
        # Special Engine E: SPOT-LED ALPHA (Spot vs Futures Basis & Taker Flow Divergence)
        elif stype == "spot_led_basis_flow":
            candidate_signals = []
            try:
                order_type = str(cfg.get("order_type", "MARKET")).upper()
                rt_fee_rate = 0.0010 if order_type == "MARKET" else 0.0007
                funding_sl = await self._get_funding_batch()
                for sym in watchlist:
                    s_clean = str(sym).upper().strip()
                    if not s_clean or s_clean in open_syms:
                        continue
                    if self._cooldowns.get(bot_id, {}).get(s_clean, 0.0) > now:
                        continue
                    live_p = prices.get(s_clean, 0.0)
                    if live_p <= 0:
                        continue
                    c_fut = await _get_k(s_clean, tf)
                    if not c_fut or len(c_fut) < 40:
                        continue
                    # Spot klines cached in shared_klines under isolated key (s_clean, f"spot_{tf}")
                    spot_ck = (s_clean, f"spot_{tf}")
                    if shared_klines is not None and spot_ck in shared_klines:
                        c_spot = shared_klines[spot_ck]
                    else:
                        try:
                            c_spot, _ = await binance_service.get_klines(symbol=s_clean, interval=tf, limit=120, market="spot")
                            if shared_klines is not None and c_spot:
                                shared_klines[spot_ck] = c_spot
                        except Exception as sp_err:
                            logger.debug(f"Spot kline fetch failed for {s_clean} {tf}: {sp_err}")
                            continue
                    if not c_spot or len(c_spot) < 40:
                        continue
                    c_1h = await _get_k(s_clean, "1h")
                    sig = evaluate_spot_led_alpha(
                        symbol=s_clean,
                        fut_candles=c_fut,
                        spot_candles=c_spot,
                        htf_1h_candles=c_1h,
                        live_price=live_p,
                        funding_info=(funding_sl or {}).get(s_clean),
                        min_rr=float(cfg.get("min_rr", 2.1)),
                        rt_fee_rate=rt_fee_rate,
                    )
                    if not sig:
                        continue
                    if self._last_candle_acted.get(bot_id, {}).get(s_clean) == int(sig["candle_time"]):
                        continue
                    candidate_signals.append((s_clean, live_p, sig))
                if len(candidate_signals) > 1:
                    candidate_signals.sort(key=lambda item: float(item[2].get("confidence_score", 0)), reverse=True)
            except Exception as sl_err:
                logger.warning(f"Spot-Led Alpha scan skipped due to error: {sl_err}")
                candidate_signals = []
        # Special Engine F: LEADER-LAGGARD ROTATOR (BTC-Regime Directional Cross-Sectional RS Momentum)
        elif stype == "directional_rs_rotator":
            candidate_signals = []
            try:
                order_type = str(cfg.get("order_type", "MARKET")).upper()
                rt_fee_rate = 0.0010 if order_type == "MARKET" else 0.0007
                btc_15 = await _get_k("BTCUSDT", tf)
                btc_1h = await _get_k("BTCUSDT", "1h")
                funding_rs = await self._get_funding_batch()
                candles_map: Dict[str, List[Any]] = {}
                for sym in watchlist:
                    s_clean = str(sym).upper().strip()
                    if not s_clean or s_clean == "BTCUSDT" or s_clean in open_syms:
                        continue
                    if self._cooldowns.get(bot_id, {}).get(s_clean, 0.0) > now:
                        continue
                    c_s = await _get_k(s_clean, tf)
                    if c_s:
                        candles_map[s_clean] = c_s
                raw_picks = evaluate_leader_laggard_batch(
                    btc_15m_candles=btc_15,
                    btc_1h_candles=btc_1h,
                    candles_15m_map=candles_map,
                    prices_map=prices,
                    funding_map=funding_rs,
                    min_rr=float(cfg.get("min_rr", 2.2)),
                    rt_fee_rate=rt_fee_rate,
                    top_k=max(1, max_pos - len(bot["positions"])),
                )
                for s_clean, live_p, sig in raw_picks:
                    if self._last_candle_acted.get(bot_id, {}).get(s_clean) == int(sig["candle_time"]):
                        continue
                    candidate_signals.append((s_clean, live_p, sig))
            except Exception as rs_err:
                logger.warning(f"Leader-Laggard Rotator scan skipped due to error: {rs_err}")
                candidate_signals = []
        # Special Engine G: APEX REGIME RIDER (Cardwell RSI Regime + Volatility Squeeze + 4.2R Runner)
        elif stype == "apex_regime_runner":
            candidate_signals = []
            try:
                order_type = str(cfg.get("order_type", "MARKET")).upper()
                rt_fee_rate = 0.0010 if order_type == "MARKET" else 0.0007
                for sym in watchlist:
                    s_clean = str(sym).upper().strip()
                    if not s_clean or s_clean in open_syms:
                        continue
                    if self._cooldowns.get(bot_id, {}).get(s_clean, 0.0) > now:
                        continue
                    live_p = prices.get(s_clean, 0.0)
                    if live_p <= 0:
                        continue
                    c_15 = await _get_k(s_clean, tf)
                    if not c_15 or len(c_15) < 65:
                        continue
                    c_1h = await _get_k(s_clean, "1h")
                    sig = evaluate_apex_regime_rider(
                        symbol=s_clean,
                        candles_15m=c_15,
                        htf_1h_candles=c_1h,
                        live_price=live_p,
                        min_rr=float(cfg.get("min_rr", 2.5)),
                        rt_fee_rate=rt_fee_rate,
                    )
                    if not sig:
                        continue
                    if self._last_candle_acted.get(bot_id, {}).get(s_clean) == int(sig["candle_time"]):
                        continue
                    candidate_signals.append((s_clean, live_p, sig))
                if len(candidate_signals) > 1:
                    candidate_signals.sort(key=lambda item: float(item[2].get("confidence_score", 0)), reverse=True)
            except Exception as ar_err:
                logger.warning(f"Apex Regime Rider scan skipped due to error: {ar_err}")
                candidate_signals = []
        # Special Engine H: TITAN SOVEREIGN (High-WR 6-Layer Dual-Alpha + RS Ranking)
        elif stype == "titan_sovereign_dual":
            candidate_signals = []
            try:
                order_type = str(cfg.get("order_type", "LIMIT")).upper()
                rt_fee_rate = 0.0004 if order_type == "LIMIT" else 0.0007
                btc_15 = await _get_k("BTCUSDT", tf)
                btc_4h = await _get_k("BTCUSDT", "4h")
                for sym in watchlist:
                    s_clean = str(sym).upper().strip()
                    if not s_clean or s_clean in open_syms:
                        continue
                    if self._cooldowns.get(bot_id, {}).get(s_clean, 0.0) > now:
                        continue
                    live_p = prices.get(s_clean, 0.0)
                    if live_p <= 0:
                        continue
                    c_15 = await _get_k(s_clean, tf)
                    if not c_15 or len(c_15) < 65:
                        continue
                    c_1h = await _get_k(s_clean, "1h")
                    sig = evaluate_titan_sovereign(
                        symbol=s_clean,
                        candles_15m=c_15,
                        htf_1h_candles=c_1h,
                        btc_15m_candles=btc_15,
                        btc_4h_candles=btc_4h,
                        live_price=live_p,
                        min_rr=float(cfg.get("min_rr", 3.2)),
                        rt_fee_rate=rt_fee_rate,
                    )
                    if not sig:
                        continue
                    if self._last_candle_acted.get(bot_id, {}).get(s_clean) == int(sig["candle_time"]):
                        continue
                    candidate_signals.append((s_clean, live_p, sig))
                if len(candidate_signals) > 1:
                    candidate_signals.sort(key=lambda item: float(item[2].get("confidence_score", 0)), reverse=True)
            except Exception as ts_err:
                logger.warning(f"Titan Sovereign scan skipped due to error: {ts_err}")
                candidate_signals = []
        # Special Engine I: AEGIS SOVEREIGN 70% (1H High-WR Breathing-Lock + RS Ranking)
        elif stype == "aegis_breathing_1h":
            candidate_signals = []
            try:
                order_type = str(cfg.get("order_type", "LIMIT")).upper()
                rt_fee_rate = 0.0004 if order_type == "LIMIT" else 0.0007
                btc_4h = await _get_k("BTCUSDT", "4h")
                btc_1h = await _get_k("BTCUSDT", "1h")
                for sym in watchlist:
                    s_clean = str(sym).upper().strip()
                    if not s_clean or s_clean in open_syms:
                        continue
                    if self._cooldowns.get(bot_id, {}).get(s_clean, 0.0) > now:
                        continue
                    live_p = prices.get(s_clean, 0.0)
                    if live_p <= 0:
                        continue
                    c_1h = await _get_k(s_clean, "1h")
                    if not c_1h or len(c_1h) < 55:
                        continue
                    sig = evaluate_aegis_sovereign(
                        symbol=s_clean,
                        htf_1h_candles=c_1h,
                        btc_4h_candles=btc_4h,
                        btc_1h_candles=btc_1h,
                        live_price=live_p,
                        min_rr=float(cfg.get("min_rr", 3.5)),
                        rt_fee_rate=rt_fee_rate,
                    )
                    if not sig:
                        continue
                    if self._last_candle_acted.get(bot_id, {}).get(s_clean) == int(sig["candle_time"]):
                        continue
                    candidate_signals.append((s_clean, live_p, sig))
                if len(candidate_signals) > 1:
                    candidate_signals.sort(key=lambda item: float(item[2].get("confidence_score", 0)), reverse=True)
            except Exception as ag_err:
                logger.warning(f"Aegis Sovereign scan skipped due to error: {ag_err}")
                candidate_signals = []
        # Special Engine J: HYPER AEGIS 70% (High-Freq Triple-Alpha across 14 High-Beta Coins)
        elif stype == "hyper_aegis_triple":
            candidate_signals = []
            try:
                btc_4h = await _get_k("BTCUSDT", "4h")
                btc_1h = await _get_k("BTCUSDT", "1h")
                btc_15 = await _get_k("BTCUSDT", "15m")
                for sym in watchlist:
                    s_clean = str(sym).upper().strip()
                    if not s_clean or s_clean in open_syms:
                        continue
                    if self._cooldowns.get(bot_id, {}).get(s_clean, 0.0) > now:
                        continue
                    live_p = prices.get(s_clean, 0.0)
                    if live_p <= 0:
                        continue
                    c_1h = await _get_k(s_clean, "1h")
                    c_15 = await _get_k(s_clean, "15m")
                    if not c_1h or len(c_1h) < 55:
                        continue
                    last_h1_ts = int(c_1h[-2].time) if (len(c_1h) >= 2 and not getattr(c_1h[-1], "is_closed", True)) else int(c_1h[-1].time)
                    already_acted_1h = self._last_candle_acted.get(bot_id, {}).get(f"{s_clean}:1h") == last_h1_ts
                    sig = evaluate_hyper_aegis(
                        symbol=s_clean,
                        candles_15m=c_15,
                        htf_1h_candles=c_1h,
                        btc_15m_candles=btc_15,
                        btc_4h_candles=btc_4h,
                        btc_1h_candles=btc_1h,
                        live_price=live_p,
                        min_rr=float(cfg.get("min_rr", 3.5)),
                        eval_1h_alphas=not already_acted_1h,
                    )
                    if not sig:
                        continue
                    if self._last_candle_acted.get(bot_id, {}).get(s_clean) == int(sig["candle_time"]):
                        continue
                    candidate_signals.append((s_clean, live_p, sig))
                if len(candidate_signals) > 1:
                    candidate_signals.sort(key=lambda item: float(item[2].get("confidence_score", 0)), reverse=True)
            except Exception as ha_err:
                logger.warning(f"Hyper Aegis scan skipped due to error: {ha_err}")
                candidate_signals = []
        else:
            # Collect signals first for apex_quantum_sniper so we rank Leader Coins by confidence_score descending
            candidate_signals = []
            for sym in watchlist:
                if stype != "apex_quantum_sniper" and len(bot["positions"]) >= max_pos:
                    break
                sym = str(sym).upper().strip()
                if not sym or sym in open_syms:
                    continue
                if self._cooldowns.get(bot_id, {}).get(sym, 0.0) > now:
                    continue

                live_p = prices.get(sym, 0.0)
                if live_p <= 0:
                    continue

                candles = await _get_k(sym, tf)
                if not candles:
                    continue

                htf_candles = await _get_k(sym, "1h") if needs_htf_1h else None
                htf_4h_candles = await _get_k(sym, "4h") if needs_htf_4h else None
                xray = await self._get_shared_xray(sym) if needs_xray else None
                f_info = funding_map.get(sym) if funding_map else None

                sig = self._evaluate_signal(
                    bot_id,
                    bot,
                    sym,
                    candles,
                    live_p,
                    btc_candles=btc_candles,
                    htf_candles=htf_candles,
                    xray=xray,
                    funding_info=f_info,
                    htf_4h_candles=htf_4h_candles,
                    btc_1h_candles=btc_1h_candles,
                )
                if not sig:
                    continue
                candidate_signals.append((sym, live_p, sig))

        if stype == "apex_quantum_sniper" and len(candidate_signals) > 1:
            candidate_signals.sort(key=lambda item: float(item[2].get("confidence_score", 0)), reverse=True)

        for sym, live_p, sig in candidate_signals:
            if len(bot["positions"]) >= max_pos:
                break
            if sym in open_syms:
                continue
            # Same-Direction Correlation Cap (max 2 for ensemble/aegis, max 3 for 14-coin hyper_aegis)
            if stype in ("ensemble_committee", "aegis_breathing_1h", "hyper_aegis_triple"):
                cap_n = 3 if stype == "hyper_aegis_triple" else 2
                same_dir_cnt = sum(1 for p in bot["positions"] if p.get("side") == sig["direction"])
                if same_dir_cnt >= cap_n:
                    continue

            # Global Macro Regime & Anti-Chop Compass Gate (BTC 4h) for the 5 Fase-2 Core Pods
            macro_risk_mult = 1.0
            if stype in MACRO_STRICT_STYPES or stype in MACRO_PULLBACK_STYPES:
                m_mode = "strict_trend" if stype in MACRO_STRICT_STYPES else "pullback_guard"
                m_ok, macro_risk_mult, m_tag = evaluate_macro_gate(sig["direction"], btc_4h_candles, mode=m_mode)
                if not m_ok:
                    continue
                sig["reason"] = f"{sig.get('reason', '')} | [{m_tag}]"

            eff_risk_pct, step_label = self._compute_effective_risk_pct(bot)
            if sig.get("omega_risk_pct_override"):
                eff_risk_pct = float(sig["omega_risk_pct_override"])
            elif sig.get("risk_tier_multiplier"):
                eff_risk_pct = round(min(5.0, eff_risk_pct * float(sig["risk_tier_multiplier"])), 2)
            if macro_risk_mult < 0.99:
                eff_risk_pct = round(max(0.35, eff_risk_pct * macro_risk_mult), 2)
            if sig.get("custom_step_label"):
                step_label = str(sig["custom_step_label"])

            risk_usd = equity * (eff_risk_pct / 100.0)
            net_sl_dist = float(sig["net_sl_dist"])
            if net_sl_dist <= 0:
                continue

            order_type = str(cfg.get("order_type", "MARKET")).upper()
            leverage = max(1, int(cfg.get("leverage", 15)))
            is_long = sig["direction"] == "LONG"

            sig_entry = float(sig["entry_price"])
            # Smart Pullback Maker-Limit: if bot uses LIMIT and signal didn't set a pullback entry yet,
            # place resting limit at 0.14 * sl_dist retracement (0.02% Maker fee + improved entry price!)
            if order_type == "LIMIT" and abs(sig_entry - live_p) / max(1e-9, live_p) < 0.0005:
                pb_offset = float(sig["sl_dist"]) * 0.14
                sig_entry = _round_price(live_p - pb_offset) if is_long else _round_price(live_p + pb_offset)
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
                "orig_qty": qty,
                "margin": req_margin,
                "orig_margin": req_margin,
                "leverage": leverage,
                "risk_pct": eff_risk_pct,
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
                "confidence_score": int(sig.get("confidence_score", 0) or 0),
                "omega_alphas": list(sig.get("omega_alphas") or []),
                "reason": sig["reason"],
                "opened_at": int(time.time()),
                "opened_at_str": time.strftime("%Y-%m-%d %H:%M"),
            }
            bot["positions"].append(pos)
            open_syms.add(sym)
            self._cooldowns.setdefault(bot_id, {})[sym] = now + int(cfg.get("cooldown_minutes", 10)) * 60
            self._last_candle_acted.setdefault(bot_id, {})[sym] = int(sig["candle_time"])
            if stype == "hyper_aegis_triple" and "[1H-" in str(sig.get("reason", "")):
                self._last_candle_acted.setdefault(bot_id, {})[f"{sym}:1h"] = int(sig["candle_time"])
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

    def _categorize_exit_reason(self, reason: str) -> str:
        r = (reason or "").lower()
        if "take profit" in r or "tp3" in r or "tp " in r:
            return "Take Profit"
        if "trailing" in r:
            return "Trailing Stop"
        if "breakeven" in r or "sl+" in r:
            return "Breakeven SL+"
        if "time stop" in r or "timeout" in r or "expired" in r:
            return "Time Stop"
        if "manual" in r or "close all" in r:
            return "Manual Close"
        if "stop loss" in r or "sl " in r or "sl hit" in r:
            return "Stop Loss"
        return "Lainnya"

    def _compute_analytics(self, bot: Dict[str, Any], equity: float, kpi: Dict[str, Any]) -> Dict[str, Any]:
        """Compute deep per-bot quant analytics from full closed-trade journal."""
        journal = bot.get("journal", []) or []
        init_bal = float(bot.get("initial_balance", 500.0) or 500.0)

        # Sort chronologically (oldest -> newest) for accurate equity curve & streak reconstruction
        chronological = sorted(
            journal,
            key=lambda x: (int(x.get("closed_at", 0) or 0), str(x.get("closed_at_str", ""))),
        )

        # 1. Equity curve, drawdown series, streaks, holding duration, best/worst trade
        eq_running = init_bal
        peak_eq = init_bal
        max_dd_pct = 0.0
        max_dd_usd = 0.0

        equity_curve: List[Dict[str, Any]] = [
            {
                "idx": 0,
                "time_str": "Start",
                "symbol": "INIT",
                "side": "-",
                "pnl": 0.0,
                "equity": round(init_bal, 2),
                "drawdown_pct": 0.0,
            }
        ]

        returns_pct: List[float] = []
        hold_mins_all: List[float] = []
        hold_mins_win: List[float] = []
        hold_mins_loss: List[float] = []

        max_win_streak = 0
        max_loss_streak = 0
        cur_streak = 0

        best_trade = None
        worst_trade = None

        dir_acc: Dict[str, Dict[str, Any]] = {
            "LONG": {"trades": 0, "wins": 0, "losses": 0, "net_pnl": 0.0, "gross_win": 0.0, "gross_loss": 0.0, "fees": 0.0},
            "SHORT": {"trades": 0, "wins": 0, "losses": 0, "net_pnl": 0.0, "gross_win": 0.0, "gross_loss": 0.0, "fees": 0.0},
        }
        sym_acc: Dict[str, Dict[str, Any]] = {}
        exit_acc: Dict[str, Dict[str, Any]] = {}
        daily_acc: Dict[str, Dict[str, Any]] = {}
        session_acc: Dict[str, Dict[str, Any]] = {
            "Asia (07-15 WIB)": {"session": "Asia (07-15 WIB)", "utc_range": "00-08 UTC", "trades": 0, "wins": 0, "net_pnl": 0.0},
            "London (15-20 WIB)": {"session": "London (15-20 WIB)", "utc_range": "08-13 UTC", "trades": 0, "wins": 0, "net_pnl": 0.0},
            "New York (20-04 WIB)": {"session": "New York (20-04 WIB)", "utc_range": "13-21 UTC", "trades": 0, "wins": 0, "net_pnl": 0.0},
            "Late NY (04-07 WIB)": {"session": "Late NY (04-07 WIB)", "utc_range": "21-00 UTC", "trades": 0, "wins": 0, "net_pnl": 0.0},
        }

        gross_profit = 0.0
        gross_loss = 0.0
        total_gross_abs = 0.0

        for idx, j in enumerate(chronological, start=1):
            pnl = float(j.get("realized_pnl", 0.0) or 0.0)
            gross = float(j.get("gross_pnl", pnl) or 0.0)
            fee = float(j.get("fee", 0.0) or 0.0)
            roe = float(j.get("roe_pct", 0.0) or 0.0)
            side = str(j.get("side", "LONG")).upper()
            sym = str(j.get("symbol", "UNKNOWN")).upper()
            closed_str = str(j.get("closed_at_str", ""))

            prev_eq = eq_running if eq_running > 0 else init_bal
            ret_pct = (pnl / prev_eq) * 100.0 if prev_eq > 0 else 0.0
            returns_pct.append(ret_pct)

            eq_running = round(eq_running + pnl, 2)
            if eq_running > peak_eq:
                peak_eq = eq_running
            dd_usd = max(0.0, peak_eq - eq_running)
            dd_pct = (dd_usd / peak_eq) * 100.0 if peak_eq > 0 else 0.0
            if dd_pct > max_dd_pct:
                max_dd_pct = dd_pct
            if dd_usd > max_dd_usd:
                max_dd_usd = dd_usd

            equity_curve.append(
                {
                    "idx": idx,
                    "time_str": closed_str,
                    "symbol": sym,
                    "side": side,
                    "pnl": round(pnl, 2),
                    "equity": eq_running,
                    "drawdown_pct": round(dd_pct, 2),
                }
            )

            # Streaks & gross profit/loss
            is_win = pnl > 0
            is_loss = pnl < 0
            if is_win:
                gross_profit += pnl
                cur_streak = cur_streak + 1 if cur_streak > 0 else 1
                if cur_streak > max_win_streak:
                    max_win_streak = cur_streak
            elif is_loss:
                gross_loss += abs(pnl)
                cur_streak = cur_streak - 1 if cur_streak < 0 else -1
                if abs(cur_streak) > max_loss_streak:
                    max_loss_streak = abs(cur_streak)
            total_gross_abs += abs(gross)

            # Holding duration
            op_ts = int(j.get("opened_at", 0) or 0)
            cl_ts = int(j.get("closed_at", 0) or 0)
            if op_ts > 0 and cl_ts >= op_ts:
                dur_min = (cl_ts - op_ts) / 60.0
                hold_mins_all.append(dur_min)
                if is_win:
                    hold_mins_win.append(dur_min)
                elif is_loss:
                    hold_mins_loss.append(dur_min)

            # Best / Worst trade
            t_snap = {
                "symbol": sym,
                "side": side,
                "pnl": round(pnl, 2),
                "roe_pct": round(roe, 2),
                "closed_at_str": closed_str,
                "close_reason": str(j.get("close_reason", "")),
            }
            if best_trade is None or pnl > best_trade["pnl"]:
                best_trade = t_snap
            if worst_trade is None or pnl < worst_trade["pnl"]:
                worst_trade = t_snap

            # Direction accumulator
            d_row = dir_acc.get(side)
            if d_row is not None:
                d_row["trades"] += 1
                d_row["net_pnl"] += pnl
                d_row["fees"] += fee
                if is_win:
                    d_row["wins"] += 1
                    d_row["gross_win"] += pnl
                elif is_loss:
                    d_row["losses"] += 1
                    d_row["gross_loss"] += abs(pnl)

            # Symbol accumulator
            s_row = sym_acc.setdefault(
                sym,
                {
                    "symbol": sym,
                    "trades": 0,
                    "wins": 0,
                    "losses": 0,
                    "net_pnl": 0.0,
                    "gross_pnl": 0.0,
                    "fees": 0.0,
                    "gross_win": 0.0,
                    "gross_loss": 0.0,
                    "roe_sum": 0.0,
                },
            )
            s_row["trades"] += 1
            s_row["net_pnl"] += pnl
            s_row["gross_pnl"] += gross
            s_row["fees"] += fee
            s_row["roe_sum"] += roe
            if is_win:
                s_row["wins"] += 1
                s_row["gross_win"] += pnl
            elif is_loss:
                s_row["losses"] += 1
                s_row["gross_loss"] += abs(pnl)

            # Exit reason accumulator
            cat = self._categorize_exit_reason(str(j.get("close_reason", "")))
            e_row = exit_acc.setdefault(cat, {"reason": cat, "count": 0, "wins": 0, "net_pnl": 0.0})
            e_row["count"] += 1
            e_row["net_pnl"] += pnl
            if is_win:
                e_row["wins"] += 1

            # Daily PnL accumulator
            day_key = closed_str[:10] if len(closed_str) >= 10 else "Unknown"
            day_row = daily_acc.setdefault(day_key, {"date": day_key, "trades": 0, "wins": 0, "net_pnl": 0.0, "fees": 0.0})
            day_row["trades"] += 1
            day_row["net_pnl"] += pnl
            day_row["fees"] += fee
            if is_win:
                day_row["wins"] += 1

            # Session accumulator (UTC hour from opened_at or closed_at)
            ref_ts = op_ts if op_ts > 0 else cl_ts
            if ref_ts > 0:
                utc_hour = datetime.fromtimestamp(ref_ts, tz=timezone.utc).hour
                if 0 <= utc_hour < 8:
                    sess_key = "Asia (07-15 WIB)"
                elif 8 <= utc_hour < 13:
                    sess_key = "London (15-20 WIB)"
                elif 13 <= utc_hour < 21:
                    sess_key = "New York (20-04 WIB)"
                else:
                    sess_key = "Late NY (04-07 WIB)"
                sr = session_acc[sess_key]
                sr["trades"] += 1
                sr["net_pnl"] += pnl
                if is_win:
                    sr["wins"] += 1

        # Append live mark-to-market point if unrealized PnL differs from closed equity
        if abs(equity - eq_running) >= 0.05:
            live_peak = max(peak_eq, equity)
            live_dd = ((live_peak - equity) / live_peak) * 100.0 if live_peak > 0 else 0.0
            equity_curve.append(
                {
                    "idx": len(chronological) + 1,
                    "time_str": "Live Now",
                    "symbol": "LIVE",
                    "side": "OPEN",
                    "pnl": round(equity - eq_running, 2),
                    "equity": round(equity, 2),
                    "drawdown_pct": round(live_dd, 2),
                }
            )

        # Downsample equity curve gracefully if > 140 trades while keeping first, peak, trough, and last
        if len(equity_curve) > 140:
            step = max(1, len(equity_curve) // 120)
            sampled = [equity_curve[0]] + equity_curve[1:-1:step] + [equity_curve[-1]]
            equity_curve = sampled

        # Quant ratios
        n_trades = len(chronological)
        wr_dec = (kpi["wins"] / n_trades) if n_trades > 0 else 0.0
        expectancy = round((wr_dec * kpi["avg_win"]) - ((1.0 - wr_dec) * kpi["avg_loss"]), 2) if n_trades > 0 else 0.0

        sharpe = 0.0
        sortino = 0.0
        if len(returns_pct) >= 2:
            mean_r = sum(returns_pct) / len(returns_pct)
            var_r = sum((r - mean_r) ** 2 for r in returns_pct) / max(1, len(returns_pct) - 1)
            std_r = math.sqrt(var_r)
            if std_r > 1e-9:
                sharpe = round((mean_r / std_r) * math.sqrt(len(returns_pct)), 2)
            downside = [min(0.0, r) for r in returns_pct]
            down_var = sum(d * d for d in downside) / len(downside)
            down_std = math.sqrt(down_var)
            if down_std > 1e-9:
                sortino = round((mean_r / down_std) * math.sqrt(len(returns_pct)), 2)
            elif mean_r > 0:
                sortino = 9.99

        effective_dd_pct = max(max_dd_pct, float(kpi.get("max_drawdown_pct", 0.0) or 0.0))
        calmar = round(kpi["roi_pct"] / effective_dd_pct, 2) if effective_dd_pct > 0.1 else (round(kpi["roi_pct"], 2) if kpi["roi_pct"] > 0 else 0.0)
        recovery_factor = round(kpi["net_pnl"] / max_dd_usd, 2) if max_dd_usd > 0.5 else (9.99 if kpi["net_pnl"] > 0 else 0.0)
        fee_impact_pct = round((kpi["total_fees"] / gross_profit) * 100.0, 1) if gross_profit > 0 else (100.0 if kpi["total_fees"] > 0 else 0.0)
        fee_to_capital_pct = round((kpi["total_fees"] / init_bal) * 100.0, 2)

        avg_hold_min = round(sum(hold_mins_all) / len(hold_mins_all), 1) if hold_mins_all else 0.0
        avg_win_hold_min = round(sum(hold_mins_win) / len(hold_mins_win), 1) if hold_mins_win else 0.0
        avg_loss_hold_min = round(sum(hold_mins_loss) / len(hold_mins_loss), 1) if hold_mins_loss else 0.0

        # Finalize direction stats
        direction_stats = {}
        for side_k, d in dir_acc.items():
            t = d["trades"]
            d_pf = round(d["gross_win"] / d["gross_loss"], 2) if d["gross_loss"] > 0 else (99.0 if d["gross_win"] > 0 else 0.0)
            direction_stats[side_k] = {
                "trades": t,
                "wins": d["wins"],
                "losses": d["losses"],
                "win_rate_pct": round((d["wins"] / t) * 100.0, 1) if t > 0 else 0.0,
                "net_pnl": round(d["net_pnl"], 2),
                "avg_pnl": round(d["net_pnl"] / t, 2) if t > 0 else 0.0,
                "fees": round(d["fees"], 2),
                "profit_factor": d_pf,
            }

        # Finalize symbol stats (sorted by net_pnl desc)
        symbol_stats = []
        for s in sym_acc.values():
            t = s["trades"]
            s_pf = round(s["gross_win"] / s["gross_loss"], 2) if s["gross_loss"] > 0 else (99.0 if s["gross_win"] > 0 else 0.0)
            symbol_stats.append(
                {
                    "symbol": s["symbol"],
                    "trades": t,
                    "wins": s["wins"],
                    "losses": s["losses"],
                    "win_rate_pct": round((s["wins"] / t) * 100.0, 1) if t > 0 else 0.0,
                    "net_pnl": round(s["net_pnl"], 2),
                    "gross_pnl": round(s["gross_pnl"], 2),
                    "fees": round(s["fees"], 2),
                    "avg_roe_pct": round(s["roe_sum"] / t, 2) if t > 0 else 0.0,
                    "profit_factor": s_pf,
                }
            )
        symbol_stats.sort(key=lambda x: (x["net_pnl"], x["win_rate_pct"]), reverse=True)

        # Finalize exit reason stats
        exit_reason_stats = []
        for e in exit_acc.values():
            exit_reason_stats.append(
                {
                    "reason": e["reason"],
                    "count": e["count"],
                    "share_pct": round((e["count"] / n_trades) * 100.0, 1) if n_trades > 0 else 0.0,
                    "win_rate_pct": round((e["wins"] / e["count"]) * 100.0, 1) if e["count"] > 0 else 0.0,
                    "net_pnl": round(e["net_pnl"], 2),
                }
            )
        exit_reason_stats.sort(key=lambda x: x["count"], reverse=True)

        # Finalize session stats
        session_stats = []
        for sr in session_acc.values():
            t = sr["trades"]
            session_stats.append(
                {
                    "session": sr["session"],
                    "utc_range": sr["utc_range"],
                    "trades": t,
                    "wins": sr["wins"],
                    "win_rate_pct": round((sr["wins"] / t) * 100.0, 1) if t > 0 else 0.0,
                    "net_pnl": round(sr["net_pnl"], 2),
                }
            )

        # Finalize daily PnL (chronological)
        daily_pnl = sorted(
            [
                {
                    "date": d["date"],
                    "trades": d["trades"],
                    "wins": d["wins"],
                    "win_rate_pct": round((d["wins"] / d["trades"]) * 100.0, 1) if d["trades"] > 0 else 0.0,
                    "net_pnl": round(d["net_pnl"], 2),
                    "fees": round(d["fees"], 2),
                }
                for d in daily_acc.values()
            ],
            key=lambda x: x["date"],
        )

        # Composite Health Score (0-100) & Grade + Diagnostics
        if n_trades == 0:
            health_score = 50
            grade = "N/A"
            insights = ["Belum ada histori trade tertutup. Biarkan bot mengumpulkan minimal 10-20 trade untuk evaluasi statistik valid."]
        else:
            pf_score = min(30.0, max(0.0, (min(kpi["profit_factor"], 3.0) / 2.0) * 24.0))
            roi_score = min(25.0, max(0.0, 12.5 + kpi["roi_pct"] * 0.6))
            wr_score = min(20.0, max(0.0, (kpi["win_rate_pct"] / 65.0) * 20.0))
            dd_score = max(0.0, 15.0 - effective_dd_pct * 0.65)
            exp_score = 10.0 if expectancy > 0 else max(0.0, 5.0 + expectancy * 0.5)
            health_score = int(round(max(0.0, min(100.0, pf_score + roi_score + wr_score + dd_score + exp_score))))

            if health_score >= 85:
                grade = "S"
            elif health_score >= 74:
                grade = "A"
            elif health_score >= 62:
                grade = "B"
            elif health_score >= 48:
                grade = "C"
            elif health_score >= 34:
                grade = "D"
            else:
                grade = "F"

            insights: List[str] = []
            if kpi["profit_factor"] >= 1.5 and kpi["roi_pct"] > 0:
                insights.append(f"Edge statistik kuat: Profit Factor {kpi['profit_factor']:.2f} dengan expectancy +${expectancy:.2f}/trade.")
            elif kpi["profit_factor"] < 0.9:
                insights.append(f"Profit Factor rendah ({kpi['profit_factor']:.2f}) — evaluasi filter entry atau perbesar target R:R.")

            if fee_impact_pct > 35.0 and kpi["total_fees"] > 5.0:
                insights.append(f"Biaya fee Binance tinggi (${kpi['total_fees']:.2f} atau {fee_impact_pct:.0f}% dari gross profit) — pertimbangkan perlebar SL atau pakai order LIMIT.")

            l_st = direction_stats["LONG"]
            s_st = direction_stats["SHORT"]
            if l_st["trades"] >= 3 and s_st["trades"] >= 3:
                if l_st["net_pnl"] - s_st["net_pnl"] >= 15.0:
                    insights.append(f"Bias LONG unggul jauh (+${l_st['net_pnl']:.2f}, WR {l_st['win_rate_pct']:.0f}%) dibanding SHORT (${s_st['net_pnl']:+.2f}, WR {s_st['win_rate_pct']:.0f}%).")
                elif s_st["net_pnl"] - l_st["net_pnl"] >= 15.0:
                    insights.append(f"Bias SHORT unggul jauh (+${s_st['net_pnl']:.2f}, WR {s_st['win_rate_pct']:.0f}%) dibanding LONG (${l_st['net_pnl']:+.2f}, WR {l_st['win_rate_pct']:.0f}%).")

            if symbol_stats:
                top_sym = symbol_stats[0]
                bot_sym = symbol_stats[-1]
                if top_sym["net_pnl"] > 5.0:
                    insights.append(f"Pair paling profit: {top_sym['symbol']} (+${top_sym['net_pnl']:.2f} dari {top_sym['trades']} trade, WR {top_sym['win_rate_pct']:.0f}%).")
                if len(symbol_stats) > 1 and bot_sym["net_pnl"] < -10.0:
                    insights.append(f"Pair paling membebani: {bot_sym['symbol']} (${bot_sym['net_pnl']:+.2f}) — pertimbangkan keluarkan dari watchlist bot ini.")

            if effective_dd_pct >= 18.0:
                insights.append(f"Drawdown historis cukup dalam (-{effective_dd_pct:.1f}%) — turunkan Risk/Trade atau Leverage untuk menjaga kurva modal.")

            if not insights:
                insights.append("Performa masih dalam fase stabilisasi. Pantau konsistensi Win Rate dan rasio R:R hingga 20+ trade.")

        return {
            "health_score": health_score,
            "grade": grade,
            "expectancy": expectancy,
            "sharpe_ratio": sharpe,
            "sortino_ratio": sortino,
            "calmar_ratio": calmar,
            "recovery_factor": recovery_factor,
            "gross_profit": round(gross_profit, 2),
            "gross_loss": round(gross_loss, 2),
            "fee_impact_pct": fee_impact_pct,
            "fee_to_capital_pct": fee_to_capital_pct,
            "max_dd_usd": round(max_dd_usd, 2),
            "max_win_streak": max_win_streak,
            "max_loss_streak": max_loss_streak,
            "current_streak": cur_streak,
            "avg_hold_min": avg_hold_min,
            "avg_win_hold_min": avg_win_hold_min,
            "avg_loss_hold_min": avg_loss_hold_min,
            "best_trade": best_trade,
            "worst_trade": worst_trade,
            "equity_curve": equity_curve,
            "direction_stats": direction_stats,
            "symbol_stats": symbol_stats,
            "exit_reason_stats": exit_reason_stats,
            "session_stats": session_stats,
            "daily_pnl": daily_pnl,
            "insights": insights[:5],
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
        """Return full Arena state + Head-to-Head Leaderboard for all unified Arena Bots."""
        await self.monitor_positions()
        prices = await self._get_live_prices()

        bots_payload: Dict[str, Any] = {}
        leaderboard: List[Dict[str, Any]] = []

        # Build leaderboard strictly from unified Arena Bots
        for bot_id, bot in self.bots.items():
            equity, locked, unpnl = self._compute_bot_equity(bot, prices)
            self._update_drawdown(bot, equity)
            kpi = self._compute_kpi(bot, equity)
            analytics = self._compute_analytics(bot, equity, kpi)
            eff_risk, step_label = self._compute_effective_risk_pct(bot)

            if bot_id == "omega_quant":
                kelly_r, surv = omega_brain.compute_quarter_kelly_risk_pct(equity, float(bot.get("peak_equity", equity) or equity))
                eff_risk = kelly_r
                step_label = f"Ω Survival" if surv else f"Ω Kelly"

            started_at = int(bot.get("started_at") or int(time.time()))
            running_seconds = max(0, int(time.time()) - started_at)

            bots_payload[bot_id] = {
                "id": bot["id"],
                "name": bot["name"],
                "badge": bot["badge"],
                "accent": bot["accent"],
                "description": bot["description"],
                "strategy_type": bot["strategy_type"],
                "started_at": started_at,
                "running_seconds": running_seconds,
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
                "analytics": analytics,
                "omega_brain": (
                    omega_brain.get_dashboard_snapshot(equity, float(bot.get("peak_equity", equity) or equity), bot.get("positions", []))
                    if bot_id == "omega_quant"
                    else None
                ),
                "positions": self._enrich_positions(bot, prices),
                "journal": bot["journal"][:80],
                "logs": bot["logs"][:40],
            }

            leaderboard.append(
                {
                    "id": bot["id"],
                    "name": bot["name"],
                    "badge": bot["badge"],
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
                    "expectancy": analytics["expectancy"],
                    "sharpe_ratio": analytics["sharpe_ratio"],
                    "health_score": analytics["health_score"],
                    "grade": analytics["grade"],
                    "avg_hold_min": analytics["avg_hold_min"],
                    "total_fees": kpi["total_fees"],
                    "started_at": started_at,
                    "running_seconds": running_seconds,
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
            # Reset daily baseline to current wallet+margin so manual override doesn't immediately re-trip
            used_m = sum(float(p.get("margin", 0.0)) for p in bot.get("positions", []))
            bot["daily_stats"]["start_equity"] = round(float(bot.get("wallet_usdt", 500.0)) + used_m, 2)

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
        if bot_id == "omega_quant":
            omega_brain.reset()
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
        logger.info(f"Multi-Bot Arena ({len(self.bots)} bots) background loop started.")
        await asyncio.sleep(16.0)

        while self._is_running:
            try:
                now = time.time()
                # Every 10s: monitor Partial TP 50%, TP/SL/BE+/Trailing/LIMIT fills with 1 shared ticker call
                if now - self._last_monitor_ts >= 10.0:
                    self._last_monitor_ts = now
                    await self.monitor_positions()

                # Every 50s: scan enabled Arena bots with shared kline, X-Ray & funding caches
                if now - self._last_scan_ts >= 50.0:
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
