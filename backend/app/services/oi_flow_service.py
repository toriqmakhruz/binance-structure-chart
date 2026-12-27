"""
OI Flow Service — pemasok data untuk bot PAIN MAP.

Terisolasi dari binance_service: memakai cache sendiri (candle 200 bar + Open Interest historis 15m),
sehingga tidak mengubah isi cache candle yang dipakai bot lain. Hanya GET data publik Binance Futures.
Semua kegagalan jaringan -> mengembalikan cache lama atau list kosong (bot cukup melewati sinyal,
TIDAK pernah memakai data sintetis).
"""
import asyncio
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx

from ..models.schemas import Candle

logger = logging.getLogger("oi_flow_service")

FAPI = "https://fapi.binance.com"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}


class OiFlowService:
    def __init__(self) -> None:
        self._k_cache: Dict[Tuple[str, str], Tuple[float, List[Candle]]] = {}
        self._oi_cache: Dict[Tuple[str, str], Tuple[float, List[Tuple[int, float]]]] = {}
        self._sem = asyncio.Semaphore(2)
        self._backoff_until: float = 0.0

    async def _get_json(self, url: str, params: Dict[str, Any]) -> Optional[Any]:
        if time.time() < self._backoff_until:
            return None
        async with self._sem:
            try:
                async with httpx.AsyncClient(headers=HEADERS, timeout=10.0) as client:
                    resp = await client.get(url, params=params)
                if resp.status_code in (418, 429):
                    self._backoff_until = time.time() + 120.0
                    logger.warning(f"OI flow rate-limited ({resp.status_code}); pause 120s")
                    return None
                if resp.status_code != 200:
                    return None
                return resp.json()
            except Exception as e:
                logger.debug(f"OI flow fetch failed {url}: {e}")
                return None

    async def get_klines(self, symbol: str, interval: str = "15m", limit: int = 200, ttl: float = 25.0) -> List[Candle]:
        key = (symbol.upper(), interval)
        now = time.time()
        cached = self._k_cache.get(key)
        if cached and now - cached[0] < ttl:
            return cached[1]
        data = await self._get_json(f"{FAPI}/fapi/v1/klines", {"symbol": key[0], "interval": interval, "limit": limit})
        if not isinstance(data, list) or len(data) < 20:
            return cached[1] if cached else []
        out: List[Candle] = []
        now_ms = int(now * 1000)
        for it in data:
            try:
                close_ms = int(it[6])
                out.append(
                    Candle(
                        time=int(it[0]) // 1000,
                        open=float(it[1]),
                        high=float(it[2]),
                        low=float(it[3]),
                        close=float(it[4]),
                        volume=float(it[5]),
                        taker_buy_volume=float(it[9]),
                        is_closed=close_ms < now_ms,
                    )
                )
            except Exception:
                continue
        if len(out) < 20:
            return cached[1] if cached else []
        out.sort(key=lambda c: c.time)
        self._k_cache[key] = (now, out)
        return out

    async def get_oi_series(self, symbol: str, period: str = "15m", limit: int = 200, ttl: float = 60.0) -> List[Tuple[int, float]]:
        """List (timestamp_detik, sumOpenInterest dalam contracts) ascending."""
        key = (symbol.upper(), period)
        now = time.time()
        cached = self._oi_cache.get(key)
        if cached and now - cached[0] < ttl:
            return cached[1]
        data = await self._get_json(
            f"{FAPI}/futures/data/openInterestHist", {"symbol": key[0], "period": period, "limit": min(limit, 500)}
        )
        if not isinstance(data, list) or not data:
            return cached[1] if cached else []
        series: List[Tuple[int, float]] = []
        for x in data:
            try:
                series.append((int(x["timestamp"]) // 1000, float(x["sumOpenInterest"])))
            except Exception:
                continue
        series.sort(key=lambda t: t[0])
        if not series:
            return cached[1] if cached else []
        self._oi_cache[key] = (now, series)
        return series


oi_flow_service = OiFlowService()
