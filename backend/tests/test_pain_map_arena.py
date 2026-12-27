"""Integrasi: bot pain_map di arena tidak boleh menyentuh bot lain & tidak boleh meledakkan scan loop."""
import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

FIX = json.loads((Path(__file__).parent / "fixtures_pain_map.json").read_text(encoding="utf-8"))


def _to_candles(rows, shift, closed=True):
    from app.models.schemas import Candle

    return [
        Candle(time=int(r[0]) + shift, open=r[1], high=r[2], low=r[3], close=r[4], volume=r[5], taker_buy_volume=r[6], is_closed=closed)
        for r in rows
    ]


def _install(monkeypatch, svc, case, shift):
    from app.models.schemas import Candle
    from app.services import bot_arena_service as mod

    candles = _to_candles(case["candles"], shift)
    last = candles[-1]
    candles.append(Candle(time=last.time + 900, open=last.close, high=last.close, low=last.close, close=last.close, volume=0, taker_buy_volume=0, is_closed=False))
    btc = _to_candles(case["btc"], shift)
    btc.append(Candle(time=btc[-1].time + 900, open=btc[-1].close, high=btc[-1].close, low=btc[-1].close, close=btc[-1].close, volume=0, taker_buy_volume=0, is_closed=False))
    oi = [(int(t) + shift, c) for t, c in case["oi"]]

    async def fake_klines(symbol, interval="15m", limit=200, ttl=25.0):
        return btc if symbol == "BTCUSDT" else (candles if symbol == case["symbol"] else [])

    async def fake_oi(symbol, period="15m", limit=200, ttl=60.0):
        return oi if symbol == case["symbol"] else []

    async def fake_prices(force=False):
        return {case["symbol"]: case["live_price"], "BTCUSDT": btc[-2].close}

    async def fake_funding():
        return {}

    monkeypatch.setattr(mod.oi_flow_service, "get_klines", fake_klines)
    monkeypatch.setattr(mod.oi_flow_service, "get_oi_series", fake_oi)
    monkeypatch.setattr(svc, "_get_live_prices", fake_prices)
    monkeypatch.setattr(svc, "_get_funding_batch", fake_funding)


@pytest.fixture
def arena(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # state bot ditulis ke ./data di tmp, bukan data asli
    from app.services.bot_arena_service import BotArenaService

    return BotArenaService()


async def test_pain_map_registered_and_old_bots_untouched(arena):
    from app.services.bot_arena_service import BOT_TEMPLATES

    assert "pain_map" in arena.bots and arena.bots["pain_map"]["strategy_type"] == "pain_map_trapped"
    assert len(arena.bots) == len(BOT_TEMPLATES) >= 31
    assert arena.bots["pain_map"]["wallet_usdt"] == 500.0


async def test_scan_opens_one_position_and_leaves_other_bots_identical(arena, monkeypatch):
    case = FIX[1]  # ETH LONG
    last_ts = case["candles"][-1][0]
    shift = int(time.time()) - (last_ts + 900) - 20  # bar baru saja close (20 detik lalu)
    _install(monkeypatch, arena, case, shift)
    before = {k: copy.deepcopy(v) for k, v in arena.bots.items() if k != "pain_map"}

    acted = await arena.scan_bot("pain_map")
    assert acted == 1
    pos = arena.bots["pain_map"]["positions"][0]
    assert pos["symbol"] == case["symbol"] and pos["side"] == case["expect"]
    assert pos["stop_loss"] < pos["entry_price"] < pos["take_profit"]
    assert pos["qty"] > 0 and pos["margin"] <= 500.0
    assert arena.bots["pain_map"]["wallet_usdt"] < 500.0

    # scan kedua pada bar yang sama: tidak boleh entry ganda
    assert await arena.scan_bot("pain_map") == 0
    assert len(arena.bots["pain_map"]["positions"]) == 1
    # bot lain 100% identik
    for k, v in before.items():
        assert arena.bots[k] == v, f"bot {k} berubah!"


async def test_stale_signal_is_ignored(arena, monkeypatch):
    case = FIX[1]
    last_ts = case["candles"][-1][0]
    shift = int(time.time()) - (last_ts + 900) - 900  # bar sudah lewat 15 menit
    _install(monkeypatch, arena, case, shift)
    assert await arena.scan_bot("pain_map") == 0


async def test_data_failure_does_not_raise(arena, monkeypatch):
    from app.services import bot_arena_service as mod

    async def boom(*a, **k):
        raise RuntimeError("network down")

    async def prices(force=False):
        return {"ETHUSDT": 3000.0}

    monkeypatch.setattr(mod.oi_flow_service, "get_klines", boom)
    monkeypatch.setattr(arena, "_get_live_prices", prices)
    assert await arena.scan_bot("pain_map") == 0  # tidak melempar exception
