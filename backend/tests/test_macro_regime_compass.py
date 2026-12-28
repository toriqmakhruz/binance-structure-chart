"""Unit tests for Global Macro Regime & Anti-Chop Compass (BTC 4h)."""

from types import SimpleNamespace
from app.analysis.macro_regime_compass import classify_macro_regime, evaluate_macro_gate


def _bars(n, start, step, amp=0.006):
    out = []
    p = start
    for i in range(n):
        o = p
        c = p * (1.0 + step)
        out.append(SimpleNamespace(time=1700000000 + i * 14400, open=o, high=max(o, c) * (1 + amp), low=min(o, c) * (1 - amp), close=c, volume=1000.0, is_closed=True))
        p = c
    return out


def test_macro_compass_identifies_bull_bear_and_chop():
    bull_4h = _bars(70, 70000.0, 0.005)
    assert classify_macro_regime(bull_4h)["regime"] == "MACRO_BULL"
    ok_l, rm_l, _ = evaluate_macro_gate("LONG", bull_4h, mode="strict_trend")
    ok_s, rm_s, _ = evaluate_macro_gate("SHORT", bull_4h, mode="strict_trend")
    assert ok_l is True and rm_l == 1.0
    assert ok_s is False and rm_s == 0.0

    bear_4h = _bars(70, 95000.0, -0.005)
    assert classify_macro_regime(bear_4h)["regime"] == "MACRO_BEAR"
    ok_s2, rm_s2, _ = evaluate_macro_gate("SHORT", bear_4h, mode="strict_trend")
    ok_l2, rm_l2, _ = evaluate_macro_gate("LONG", bear_4h, mode="strict_trend")
    assert ok_s2 is True and rm_s2 == 1.0
    assert ok_l2 is False and rm_l2 == 0.0

    # Choppy sideways market
    chop_4h = []
    p = 85000.0
    for i in range(70):
        step = 0.002 if i % 2 == 0 else -0.002
        o = p
        c = p * (1.0 + step)
        chop_4h.append(SimpleNamespace(time=1700000000 + i * 14400, open=o, high=max(o, c) * 1.003, low=min(o, c) * 0.997, close=c, volume=1000.0, is_closed=True))
        p = c
    assert classify_macro_regime(chop_4h)["regime"] == "MACRO_CHOP"
    ok_strict, _, _ = evaluate_macro_gate("LONG", chop_4h, mode="strict_trend")
    ok_pb, rm_pb, _ = evaluate_macro_gate("LONG", chop_4h, mode="pullback_guard")
    assert ok_strict is False
    assert ok_pb is True and rm_pb == 0.60
