from typing import Any, Dict, List, Optional
from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..services.bot_arena_service import bot_arena_service

arena_router = APIRouter(prefix="/api/arena", tags=["bot-arena"])


class ArenaBotConfigUpdate(BaseModel):
    enabled: Optional[bool] = None
    timeframe: Optional[str] = Field(None, pattern="^(1m|3m|5m|15m|1h|4h)$")
    watchlist: Optional[List[str]] = None
    risk_per_trade_pct: Optional[float] = Field(None, ge=0.2, le=25.0)
    leverage: Optional[int] = Field(None, ge=1, le=50)
    max_concurrent_positions: Optional[int] = Field(None, ge=1, le=8)
    min_rr: Optional[float] = Field(None, ge=1.0, le=10.0)
    daily_loss_limit_pct: Optional[float] = Field(None, ge=1.0, le=50.0)
    cooldown_minutes: Optional[int] = Field(None, ge=1, le=240)
    order_type: Optional[str] = Field(None, pattern="^(MARKET|LIMIT)$")
    auto_be_enabled: Optional[bool] = None
    auto_be_r_trigger: Optional[float] = Field(None, ge=0.3, le=3.5)
    partial_tp_enabled: Optional[bool] = None
    partial_tp_r: Optional[float] = Field(None, ge=0.6, le=3.0)
    multiplier: Optional[float] = Field(None, ge=1.0, le=3.0)
    max_steps: Optional[int] = Field(None, ge=1, le=6)


class ArenaBotResetRequest(BaseModel):
    balance_usdt: float = Field(500.0, ge=10.0, le=1000000.0)


@arena_router.get("/overview")
async def get_arena_overview() -> Dict[str, Any]:
    return await bot_arena_service.get_overview()


@arena_router.post("/bot/{bot_id}/config")
async def update_arena_bot_config(bot_id: str, req: ArenaBotConfigUpdate) -> Dict[str, Any]:
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    res = bot_arena_service.update_bot_config(bot_id, updates)
    overview = await bot_arena_service.get_overview()
    return {**res, "overview": overview}


@arena_router.post("/bot/{bot_id}/scan")
async def scan_arena_bot(bot_id: str) -> Dict[str, Any]:
    acted = await bot_arena_service.scan_bot(bot_id)
    overview = await bot_arena_service.get_overview()
    return {"success": True, "signals_acted": acted, "overview": overview}


@arena_router.post("/scan-all")
async def scan_all_arena_bots() -> Dict[str, Any]:
    res = await bot_arena_service.scan_all_bots()
    overview = await bot_arena_service.get_overview()
    return {"success": True, "signals_acted": res, "overview": overview}


@arena_router.post("/bot/{bot_id}/reset")
async def reset_arena_bot(bot_id: str, req: ArenaBotResetRequest) -> Dict[str, Any]:
    res = bot_arena_service.reset_bot(bot_id, req.balance_usdt)
    overview = await bot_arena_service.get_overview()
    return {**res, "overview": overview}


@arena_router.delete("/bot/{bot_id}/journal")
async def clear_arena_bot_journal(bot_id: str) -> Dict[str, Any]:
    res = bot_arena_service.clear_bot_journal(bot_id)
    overview = await bot_arena_service.get_overview()
    return {**res, "overview": overview}


@arena_router.post("/bot/{bot_id}/close/{position_id}")
async def close_arena_position(bot_id: str, position_id: str) -> Dict[str, Any]:
    res = await bot_arena_service.close_bot_position(bot_id, position_id)
    overview = await bot_arena_service.get_overview()
    return {**res, "overview": overview}


@arena_router.post("/bot/{bot_id}/close-all")
async def close_all_arena_positions(bot_id: str) -> Dict[str, Any]:
    res = await bot_arena_service.close_all_bot_positions(bot_id)
    overview = await bot_arena_service.get_overview()
    return {**res, "overview": overview}
