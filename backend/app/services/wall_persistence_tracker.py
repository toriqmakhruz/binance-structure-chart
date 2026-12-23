import time
from typing import Dict, Any, List


class WallPersistenceTracker:
    """
    Lightweight in-memory tracker to distinguish Persistent Whale Walls (real liquidity)
    from Spoofing / Flashing Walls (walls that appear briefly or vanish & reappear).
    """

    def __init__(self):
        # Key: f"{symbol}_{market}_{side}_{bucket_price}" -> record
        self._records: Dict[str, Dict[str, Any]] = {}
        self._last_eval_ts: Dict[str, float] = {}
        self._last_prune: float = time.time()

    def _bucket_price(self, price: float) -> str:
        if price >= 1000:
            return f"{round(price, 0):.0f}"
        if price >= 10:
            return f"{round(price, 2):.2f}"
        if price >= 0.1:
            return f"{round(price, 4):.4f}"
        return f"{round(price, 6):.6f}"

    def _format_age(self, age_sec: int) -> str:
        if age_sec >= 3600:
            return f"{age_sec // 3600}j+"
        if age_sec >= 60:
            return f"{age_sec // 60}m+"
        return f"{age_sec}s"

    def _prune_old(self, now: float) -> None:
        if now - self._last_prune < 60.0:
            return
        self._last_prune = now
        stale_keys = [k for k, v in self._records.items() if now - v["last_seen"] > 900.0]
        for k in stale_keys:
            del self._records[k]

    def evaluate_walls(
        self,
        symbol: str,
        market: str,
        side: str,
        walls: List[Dict[str, Any]],
        price_key: str = "price",
        usd_key: str = "usd"
    ) -> List[Dict[str, Any]]:
        """
        Annotates each wall dict with:
          - wall_status: 'PERSISTENT' | 'SPOOF' | 'NEW'
          - age_sec: int
          - wall_badge: human-readable badge string
        """
        now = time.time()
        self._prune_old(now)

        sym = symbol.upper().strip()
        mkt = market.lower().strip()
        sd = side.upper().strip()
        eval_key = f"{sym}_{mkt}_{sd}"
        prev_eval = self._last_eval_ts.get(eval_key, 0.0)

        enriched: List[Dict[str, Any]] = []
        for w in walls:
            p = float(w.get(price_key, 0.0) or 0.0)
            usd = float(w.get(usd_key, 0.0) or 0.0)
            if p <= 0 or usd <= 0:
                enriched.append({
                    **w,
                    "wall_status": "NEW",
                    "age_sec": 0,
                    "wall_badge": "⏳ BARU"
                })
                continue

            b_key = f"{sym}_{mkt}_{sd}_{self._bucket_price(p)}"
            rec = self._records.get(b_key)

            if rec is None:
                rec = {
                    "first_seen": now,
                    "last_seen": now,
                    "seen_count": 1,
                    "flash_count": 0,
                    "max_usd": usd,
                    "last_usd": usd,
                }
                self._records[b_key] = rec
            else:
                # True spoof: wall was ABSENT on the previous snapshot and reappeared, OR size flashed down >55%
                if prev_eval > 0 and rec["last_seen"] < (prev_eval - 1.0):
                    rec["flash_count"] += 1
                    rec["first_seen"] = now  # reset continuous age
                elif rec["max_usd"] > 0 and usd < rec["max_usd"] * 0.45 and rec["seen_count"] >= 2:
                    rec["flash_count"] += 1

                rec["last_seen"] = now
                rec["seen_count"] += 1
                if usd > rec["max_usd"]:
                    rec["max_usd"] = usd
                rec["last_usd"] = usd

            age_sec = int(max(0.0, now - rec["first_seen"]))
            if rec["flash_count"] >= 1:
                status = "SPOOF"
                badge = "👻 SPOOF"
            elif age_sec >= 90 and rec["seen_count"] >= 3:
                status = "PERSISTENT"
                badge = f"🛡️ ASLI ({self._format_age(age_sec)})"
            else:
                status = "NEW"
                badge = f"⏳ BARU ({self._format_age(age_sec)})" if age_sec >= 5 else "⏳ BARU"

            enriched.append({
                **w,
                "wall_status": status,
                "age_sec": age_sec,
                "wall_badge": badge
            })

        self._last_eval_ts[eval_key] = now
        return enriched


wall_persistence_tracker = WallPersistenceTracker()
