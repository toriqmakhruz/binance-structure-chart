"""
Scheduled Macro Economic Event Calendar & Live News Sentiment Merger
Used by both the Live Chart Forecast Engine and the 365-Day Zero-Lookahead Forecast Backtester.

- Publicly scheduled US Macro releases (FOMC, US CPI, US NFP) are known months in advance,
  so they can be evaluated in 1-year historical backtests with 0.0-second lookahead!
- Live upcoming ForexFactory macro events & Tier-1 RSS breaking headlines from `news_service`
  are merged seamlessly on top for real-time chart projections.
"""

import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple


def get_scheduled_macro_events(start_year: int = 2025, end_year: int = 2028) -> List[Dict[str, Any]]:
    """
    Returns deterministic UTC timestamps of major scheduled US Macro volatility catalysts
    (FOMC Rate Decisions, US CPI, US Non-Farm Payrolls) across [start_year .. end_year].
    Strictly public schedule — zero lookahead.
    """
    events: List[Dict[str, Any]] = []

    # Official / canonical 8 FOMC announcement Wednesdays per year (19:00 UTC winter / 18:00 UTC DST)
    fomc_dates: List[Tuple[int, int, int, int]] = [
        (2025, 1, 29, 19), (2025, 3, 19, 18), (2025, 5, 7, 18), (2025, 6, 18, 18),
        (2025, 7, 30, 18), (2025, 9, 17, 18), (2025, 10, 29, 18), (2025, 12, 10, 19),
        (2026, 1, 28, 19), (2026, 3, 18, 18), (2026, 4, 29, 18), (2026, 6, 17, 18),
        (2026, 7, 29, 18), (2026, 9, 16, 18), (2026, 10, 28, 18), (2026, 12, 9, 19),
        (2027, 1, 27, 19), (2027, 3, 17, 18), (2027, 4, 28, 18), (2027, 6, 16, 18),
        (2027, 7, 28, 18), (2027, 9, 15, 18), (2027, 10, 27, 18), (2027, 12, 8, 19),
        (2028, 1, 26, 19), (2028, 3, 15, 18), (2028, 5, 3, 18), (2028, 6, 14, 18),
        (2028, 7, 26, 18), (2028, 9, 20, 18), (2028, 11, 1, 18), (2028, 12, 13, 19),
    ]
    for y, m, d, hr in fomc_dates:
        if start_year <= y <= end_year:
            ts = int(datetime(y, m, d, hr, 0, tzinfo=timezone.utc).timestamp())
            events.append({
                "timestamp": ts,
                "title": "FOMC Rate Decision & Statement",
                "short_label": "FOMC",
                "country": "USD",
                "impact": "HIGH",
                "category": "MACRO",
                "source": "SCHEDULED_CALENDAR",
            })

    # Monthly US NFP (1st Friday) & US CPI (canonical 2nd Wednesday >= 10th)
    for y in range(start_year, end_year + 1):
        for m in range(1, 13):
            hr = 12 if 3 <= m <= 10 else 13  # US DST 12:30 UTC vs EST 13:30 UTC
            first_day = datetime(y, m, 1, tzinfo=timezone.utc)
            off_fri = (4 - first_day.weekday()) % 7
            nfp_day = 1 + off_fri
            nfp_ts = int(datetime(y, m, nfp_day, hr, 30, tzinfo=timezone.utc).timestamp())
            events.append({
                "timestamp": nfp_ts,
                "title": "US Non-Farm Payrolls (NFP)",
                "short_label": "US NFP",
                "country": "USD",
                "impact": "HIGH",
                "category": "MACRO",
                "source": "SCHEDULED_CALENDAR",
            })

            off_wed = (2 - first_day.weekday()) % 7
            cpi_day = 1 + off_wed + 7
            if cpi_day < 10:
                cpi_day += 7
            cpi_ts = int(datetime(y, m, cpi_day, hr, 30, tzinfo=timezone.utc).timestamp())
            events.append({
                "timestamp": cpi_ts,
                "title": "US CPI Inflation Release",
                "short_label": "US CPI",
                "country": "USD",
                "impact": "HIGH",
                "category": "MACRO",
                "source": "SCHEDULED_CALENDAR",
            })

    events.sort(key=lambda e: e["timestamp"])
    return events


_HIGH_MACRO_KEYWORDS = (
    "fomc", "federal funds", "powell", "cpi", "core cpi", "ppi", "pce",
    "non-farm", "nonfarm", "nfp", "payroll", "gdp", "unemployment", "interest rate",
)


def merge_upcoming_events(
    now_ts: int,
    horizon_end_ts: int,
    live_calendar: Optional[List[Dict[str, Any]]] = None,
    lookahead_extra_sec: int = 0,
) -> List[Dict[str, Any]]:
    """
    Merge live ForexFactory calendar events (from `news_service`) with the deterministic FOMC/CPI/NFP
    schedule, deduplicating events within 3 hours of each other, returning upcoming events inside
    (now_ts, horizon_end_ts + lookahead_extra_sec].
    """
    upper_ts = horizon_end_ts + max(0, lookahead_extra_sec)
    merged: List[Dict[str, Any]] = []

    if live_calendar:
        for ev in live_calendar:
            try:
                ts = int(ev.get("timestamp", 0) or 0)
            except Exception:
                continue
            if not (now_ts < ts <= upper_ts):
                continue
            impact = str(ev.get("impact", "MEDIUM")).upper()
            title = str(ev.get("title", "")).strip()
            country = str(ev.get("country", "USD")).upper()
            if impact not in ("HIGH", "MEDIUM"):
                continue
            if country != "USD" and impact != "HIGH":
                continue
            # Promote key USD catalysts cleanly
            tl = title.lower()
            short_lbl = title[:18]
            if "fomc" in tl or "federal funds" in tl:
                short_lbl = "FOMC"
            elif "cpi" in tl:
                short_lbl = "US CPI"
            elif "non-farm" in tl or "nonfarm" in tl or "payroll" in tl:
                short_lbl = "US NFP"
            elif "ppi" in tl:
                short_lbl = "US PPI"
            elif "pce" in tl:
                short_lbl = "US PCE"
            elif "gdp" in tl:
                short_lbl = "US GDP"
            elif "powell" in tl:
                short_lbl = "POWELL"

            merged.append({
                "timestamp": ts,
                "title": title,
                "short_label": short_lbl,
                "country": country,
                "impact": impact,
                "category": "MACRO",
                "forecast": str(ev.get("forecast", "-") or "-"),
                "previous": str(ev.get("previous", "-") or "-"),
                "hours_away": round((ts - now_ts) / 3600.0, 1),
                "in_horizon": ts <= horizon_end_ts,
                "source": "LIVE_CALENDAR",
            })

    # Add scheduled fallback events if not already covered within 3h
    dt_now = datetime.fromtimestamp(now_ts, tz=timezone.utc)
    sched = get_scheduled_macro_events(dt_now.year - 1, dt_now.year + 1)
    for sev in sched:
        ts = int(sev["timestamp"])
        if not (now_ts < ts <= upper_ts):
            continue
        dup = any(abs(m["timestamp"] - ts) <= 10800 and m["short_label"] == sev["short_label"] for m in merged)
        if not dup:
            merged.append({
                **sev,
                "forecast": "-",
                "previous": "-",
                "hours_away": round((ts - now_ts) / 3600.0, 1),
                "in_horizon": ts <= horizon_end_ts,
            })

    merged.sort(key=lambda e: (e["timestamp"], 0 if e["impact"] == "HIGH" else 1))
    # Cap to avoid cluttering chart
    return merged[:8]


def summarize_live_news_sentiment(
    symbol: str,
    live_articles: Optional[List[Dict[str, Any]]] = None,
    fear_greed: Optional[Dict[str, Any]] = None,
    now_ts: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Summarize breaking Tier-1 / high-impact news over the last 6 hours relevant to BTC/Macro/symbol.
    Returns a transparent, capped probability tilt (`[-0.03, +0.03]`) so live news enhances
    forecast context without overriding the 365-day calibrated mathematical core.
    """
    ref_ts = int(now_ts or time.time())
    base_coin = symbol.upper().replace("USDT", "").replace("BUSD", "").strip()
    relevant: List[Dict[str, Any]] = []

    if live_articles:
        for art in live_articles:
            pub = int(art.get("published_at", 0) or 0)
            age_sec = ref_ts - pub
            if age_sec < -600 or age_sec > 6 * 3600:
                continue
            tier = str(art.get("source_tier", "TIER_2")).upper()
            imp = str(art.get("impact", "LOW")).upper()
            coins = [str(c).upper() for c in (art.get("coins") or [])]
            cat = str(art.get("category", "")).upper()
            is_rel = (base_coin in coins) or ("BTC" in coins) or (cat == "MACRO") or (imp == "HIGH")
            if not is_rel:
                continue
            weight = 1.5 if tier in ("TIER_1", "OFFICIAL") else 0.75
            if imp == "HIGH":
                weight *= 1.6
            elif imp == "MEDIUM":
                weight *= 1.15
            # Exponential recency decay (half-life = 3 hours)
            decay = 0.5 ** (max(0.0, age_sec) / 10800.0)
            sent = str(art.get("sentiment", "NEUTRAL")).upper()
            sign = 1.0 if sent == "BULLISH" else (-1.0 if sent == "BEARISH" else 0.0)
            relevant.append({
                "title": str(art.get("title", "")),
                "source": str(art.get("source", "")),
                "sentiment": sent,
                "impact": imp,
                "age_min": max(0, int(age_sec // 60)),
                "signed_w": sign * weight * decay,
                "abs_w": weight * decay,
            })

    total_w = sum(x["abs_w"] for x in relevant)
    net_w = sum(x["signed_w"] for x in relevant)
    norm_score = (net_w / max(total_w, 1.5)) if relevant else 0.0  # [-1, +1]
    norm_score = max(-1.0, min(1.0, norm_score))

    # Capped live probability tilt: max +-3.0% so news augments without destabilizing calibration
    live_tilt = round(norm_score * 0.03, 4)
    if norm_score >= 0.20:
        bias = "BULLISH"
    elif norm_score <= -0.20:
        bias = "BEARISH"
    else:
        bias = "NEUTRAL"

    top_headline = relevant[0]["title"] if relevant else None
    high_cnt = sum(1 for x in relevant if x["impact"] == "HIGH")
    fg_val = int((fear_greed or {}).get("value", 50) or 50)
    fg_lbl = str((fear_greed or {}).get("classification", "Neutral") or "Neutral")

    return {
        "bias": bias,
        "score": round(norm_score * 100.0, 1),
        "live_prob_tilt": live_tilt,
        "recent_articles_6h": len(relevant),
        "high_impact_6h": high_cnt,
        "top_headline": top_headline,
        "fear_greed_value": fg_val,
        "fear_greed_label": fg_lbl,
    }
