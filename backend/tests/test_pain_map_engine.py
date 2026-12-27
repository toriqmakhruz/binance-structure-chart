import copy
import json
import random
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.analysis.pain_map_engine import (
    align_oi,
    build_ledger,
    evaluate_pain_map,
    pain_snapshot,
    _consume,
)

FIX = json.loads((Path(__file__).parent / "fixtures_pain_map.json").read_text(encoding="utf-8"))


def _c(row, closed=True):
    t, o, h, l, c, v, tb = row
    return SimpleNamespace(time=int(t), open=o, high=h, low=l, close=c, volume=v, taker_buy_volume=tb, is_closed=closed)


def _window(case, shift=0, open_close=None):
    candles = [_c(r) for r in case["candles"]]
    for c in candles:
        c.time += shift
    last = candles[-1]
    px = open_close if open_close is not None else last.close
    candles.append(SimpleNamespace(time=last.time + 900, open=px, high=px, low=px, close=px, volume=0.0, taker_buy_volume=0.0, is_closed=False))
    oi = [(int(t) + shift, c) for t, c in case["oi"]]
    btc = [_c(r) for r in case["btc"]]
    for c in btc:
        c.time += shift
    btc.append(SimpleNamespace(time=btc[-1].time + 900, open=btc[-1].close, high=btc[-1].close, low=btc[-1].close, close=btc[-1].close, volume=0.0, taker_buy_volume=0.0, is_closed=False))
    return candles, oi, btc


@pytest.mark.parametrize("case", FIX, ids=[f"{c['symbol']}-{c['expect']}" for c in FIX])
def test_real_data_signal_fires_with_valid_geometry(case):
    candles, oi, btc = _window(case)
    px = case["live_price"]
    sig = evaluate_pain_map(case["symbol"], candles, oi, px, min_rr=1.8, btc_candles=btc)
    assert sig is not None
    assert sig["direction"] == case["expect"]
    assert sig["pain_setup"] == 3
    assert sig["net_sl_dist"] > sig["sl_dist"] > 0
    if sig["direction"] == "LONG":
        assert sig["stop_loss"] < px < sig["take_profit"]
    else:
        assert sig["take_profit"] < px < sig["stop_loss"]
    assert sig["net_rr"] >= 1.8
    assert 40 <= sig["confidence_score"] <= 97
    assert sig["trailing_enabled"] is True and sig["time_stop_seconds"] > 0


def test_open_candle_is_ignored_no_lookahead():
    case = FIX[0]
    b_c, b_oi, b_btc = _window(case)
    base = evaluate_pain_map(case["symbol"], b_c, b_oi, case["live_price"], btc_candles=b_btc)
    wild_c, wild_oi, wild_btc = _window(case, open_close=case["live_price"] * 1.2)
    wild = evaluate_pain_map(case["symbol"], wild_c, wild_oi, case["live_price"], btc_candles=wild_btc)
    assert base is not None and wild is not None
    assert base["candle_time"] == wild["candle_time"]
    assert base["direction"] == wild["direction"]


def test_truncating_future_bars_does_not_change_past_signal():
    """Menambah bar baru tidak boleh mengubah keputusan pada bar yang sudah closed (non-repainting)."""
    case = FIX[1]
    candles, oi, btc = _window(case)
    sig_full = evaluate_pain_map(case["symbol"], candles, oi, case["live_price"], btc_candles=btc)
    assert sig_full is not None
    # data OI yang lebih panjang (bar masa depan) tidak boleh mengubah hasil bar yang sama
    oi_short = [x for x in oi if x[0] <= candles[-2].time + 900]
    sig_short = evaluate_pain_map(case["symbol"], candles, oi_short, case["live_price"], btc_candles=btc)
    assert sig_short is not None and sig_short["candle_time"] == sig_full["candle_time"]


def test_no_signal_on_random_flat_market():
    random.seed(1)
    px, rows, oi = 100.0, [], []
    t0 = 1_800_000_000 - (1_800_000_000 % 900)
    o = 1_000_000.0
    for i in range(210):
        n = px * (1 + random.gauss(0, 0.0015))
        rows.append(_c([t0 + i * 900, px, max(px, n) * 1.0003, min(px, n) * 0.9997, n, 1000 + random.random() * 100, 500 + random.random() * 50]))
        o *= 1 + random.gauss(0, 0.0004)
        oi.append((t0 + i * 900 + 900, o))
        px = n
    rows.append(SimpleNamespace(time=t0 + 210 * 900, open=px, high=px, low=px, close=px, volume=0.0, taker_buy_volume=0.0, is_closed=False))
    assert evaluate_pain_map("TESTUSDT", rows, oi, px) is None


def test_align_oi_uses_period_end_stamp_and_trims_gaps():
    t0 = 1_800_000_000 - (1_800_000_000 % 900)
    candles = [_c([t0 + i * 900, 1, 1, 1, 1, 1, 1]) for i in range(10)]
    oi = [(t0 + i * 900 + 900, 100.0 + i) for i in range(10) if i != 4]  # lubang di bar 4
    cs, vals = align_oi(candles, oi)
    assert [c.time for c in cs] == [t0 + i * 900 for i in range(5, 10)]
    assert vals == [105.0, 106.0, 107.0, 108.0, 109.0]
    assert align_oi(candles, []) == ([], [])
    assert align_oi(candles[:2], oi) == ([], [])


def test_consume_closes_most_underwater_first():
    longs = [[100.0, 5.0, 1.0], [110.0, 5.0, 2.0], [105.0, 5.0, 3.0]]
    _consume(longs, 7.0, True)  # LONG: harga entry tertinggi dulu
    assert sorted(l[0] for l in longs) == [100.0, 105.0] and sum(l[1] for l in longs) == pytest.approx(8.0)
    shorts = [[100.0, 5.0, 1.0], [90.0, 5.0, 2.0]]
    _consume(shorts, 5.0, False)  # SHORT: harga entry terendah dulu
    assert shorts == [[100.0, 5.0, 1.0]]


def test_ledger_and_pain_snapshot_direction():
    t0 = 1_800_000_000
    # harga turun terus sambil OI naik -> posisi SHORT baru dominan, harga lalu naik -> short terjebak (entry < price)
    rows, oi, px = [], [], 100.0
    for i in range(30):
        n = px * (0.997 if i < 20 else 1.01)
        rows.append(_c([t0 + i * 900, px, max(px, n), min(px, n), n, 1000, 300 if i < 20 else 700]))
        oi.append(1000.0 + i * 20)
        px = n
    longs, shorts = build_ledger(rows, oi, atr_abs=0.5)
    snap = pain_snapshot(longs, shorts, rows[-1].close, 0.5, len(rows) - 1, oi[-1], 48.0)
    assert snap["pain_short"] > snap["pain_long"] >= 0.0
    assert snap["cent_short"] < rows[-1].close
