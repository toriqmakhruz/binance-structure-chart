from typing import Any, Dict, List, Optional
from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..services.auto_bot_service import auto_bot_service
from ..services.trade_service import trade_service

bot_router = APIRouter(prefix="/api/bot", tags=["auto-bot"])


class BotConfigUpdateRequest(BaseModel):
    enabled: Optional[bool] = None
    mode: Optional[str] = Field(None, pattern="^(demo|live)$")
    execution_style: Optional[str] = Field(None, pattern="^(semi_auto|full_auto)$")
    setup_mode: Optional[str] = Field(None, pattern="^(standard|pro_shield|craig_10x|apex_quant|smart_risk)$")
    market: Optional[str] = Field(None, pattern="^(spot|futures)$")
    timeframe: Optional[str] = None
    watchlist: Optional[List[str]] = None
    risk_per_trade_pct: Optional[float] = Field(None, ge=0.1, le=10.0)
    leverage: Optional[int] = Field(None, ge=1, le=50)
    max_concurrent_positions: Optional[int] = Field(None, ge=1, le=10)
    daily_loss_limit_pct: Optional[float] = Field(None, ge=0.5, le=25.0)
    min_confluence_score: Optional[float] = Field(None, ge=40.0, le=99.0)
    min_rr: Optional[float] = Field(None, ge=1.0, le=10.0)
    btc_anchor_guard: Optional[bool] = None
    orderflow_guard: Optional[bool] = None
    news_blackout_guard: Optional[bool] = None
    auto_breakeven_enabled: Optional[bool] = None
    auto_breakeven_roe_pct: Optional[float] = Field(None, ge=5.0, le=100.0)
    cooldown_minutes: Optional[int] = Field(None, ge=5, le=240)
    order_type: Optional[str] = Field(None, pattern="^(MARKET|LIMIT)$")


class PaperResetRequest(BaseModel):
    balance_usdt: float = Field(1000.0, ge=10.0, le=1000000.0)


@bot_router.get("/status")
async def get_bot_status() -> Dict[str, Any]:
    return await auto_bot_service.get_status_with_positions()


@bot_router.post("/config")
async def update_bot_config(req: BotConfigUpdateRequest) -> Dict[str, Any]:
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    return auto_bot_service.update_config(updates)


@bot_router.post("/scan-now")
async def scan_bot_now() -> Dict[str, Any]:
    acted = await auto_bot_service.scan_once()
    return {"success": True, "signals_acted": acted, **auto_bot_service.get_status()}


@bot_router.post("/approve/{pending_id}")
async def approve_pending_signal(pending_id: str) -> Dict[str, Any]:
    res = await auto_bot_service.approve_pending(pending_id)
    return {**res, "status_data": auto_bot_service.get_status()}


@bot_router.post("/skip/{pending_id}")
async def skip_pending_signal(pending_id: str) -> Dict[str, Any]:
    res = auto_bot_service.skip_pending(pending_id)
    return {**res, "status_data": auto_bot_service.get_status()}


@bot_router.post("/kill-switch")
async def trigger_kill_switch() -> Dict[str, Any]:
    status_data = await auto_bot_service.kill_switch()
    return {"success": True, **status_data}


@bot_router.post("/paper-reset")
async def reset_paper_wallet(req: PaperResetRequest) -> Dict[str, Any]:
    res = trade_service.reset_paper_wallet(req.balance_usdt)
    auto_bot_service.reset_daily_baseline(req.balance_usdt)
    return res


@bot_router.get("/journal")
async def get_bot_journal() -> Dict[str, Any]:
    return await auto_bot_service.get_bot_journal()


@bot_router.delete("/journal")
async def clear_bot_journal() -> Dict[str, Any]:
    return auto_bot_service.clear_bot_journal()
