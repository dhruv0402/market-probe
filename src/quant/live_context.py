"""
Live Market Pulse & User Portfolio Context Provider for FinBot.
Caches index quotes (60s TTL) and reads latest audited calls + user watchlist/saved calls from SQLite.
"""

import os
import sqlite3
import time
from typing import Dict, Any, List

import yfinance as yf

DB_PATH = os.environ.get(
    "MARKETPROBE_DB_PATH",
    os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data", "marketprobe.db"),
)

_MARKET_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None}
CACHE_TTL_SEC = 60.0

INDICES = {
    "^NSEI": "NIFTY 50",
    "^BSESN": "SENSEX",
    "^NSEBANK": "BANK NIFTY",
    "^INDIAVIX": "INDIA VIX",
}


def get_live_market_pulse() -> Dict[str, Any]:
    """Return cached live Indian market indices + latest audited DB calls."""
    now = time.time()
    if _MARKET_CACHE["data"] is not None and (now - _MARKET_CACHE["ts"]) < CACHE_TTL_SEC:
        return _MARKET_CACHE["data"]

    indices_data: List[Dict[str, Any]] = []
    try:
        tickers = yf.Tickers(" ".join(INDICES.keys()))
        for sym, label in INDICES.items():
            try:
                info = tickers.tickers[sym].fast_info
                price = float(getattr(info, "last_price", 0) or 0)
                prev = float(getattr(info, "previous_close", 0) or 0)
                chg_pct = ((price - prev) / prev * 100.0) if prev > 0 else 0.0
                if price > 0:
                    indices_data.append({
                        "symbol": sym,
                        "name": label,
                        "price": round(price, 2),
                        "change_pct": round(chg_pct, 2),
                    })
            except Exception:
                continue
    except Exception:
        pass

    latest_calls: List[Dict[str, Any]] = []
    db_stats: Dict[str, Any] = {}
    if os.path.exists(DB_PATH):
        try:
            conn = sqlite3.connect(DB_PATH)
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            rows = cur.execute(
                """
                SELECT r.ticker, r.action, r.entry_price, r.target_price, r.stoploss_price,
                       r.outcome_status AS outcome, r.call_timestamp AS date_called, i.name AS creator_name
                FROM recommendations r
                LEFT JOIN influencers i ON r.influencer_id = i.id
                ORDER BY r.call_timestamp DESC, r.id DESC
                LIMIT 5
                """
            ).fetchall()
            latest_calls = [dict(r) for r in rows]

            stats_row = cur.execute(
                """
                SELECT COUNT(*) AS total_calls,
                       SUM(CASE WHEN outcome_status IN ('HIT', 'TARGET_HIT') THEN 1 ELSE 0 END) AS hits,
                       SUM(CASE WHEN outcome_status IN ('MISS', 'SL_HIT') THEN 1 ELSE 0 END) AS sls
                FROM recommendations
                """
            ).fetchone()
            if stats_row:
                db_stats = dict(stats_row)
            conn.close()
        except Exception:
            pass

    result = {
        "indices": indices_data,
        "latest_calls": latest_calls,
        "db_stats": db_stats,
        "fetched_at": int(now),
    }
    _MARKET_CACHE["ts"] = now
    _MARKET_CACHE["data"] = result
    return result


def get_user_portfolio_context(user_id: str) -> Dict[str, Any]:
    """Fetch user's watchlist and saved calls from SQLite for personalized portfolio advice."""
    watchlist: List[str] = []
    saved_calls: List[Dict[str, Any]] = []
    if not os.path.exists(DB_PATH):
        return {"watchlist": watchlist, "saved_calls": saved_calls}

    try:
        from src.backend.security import get_user_watchlist, get_user_saved_calls
        watchlist = get_user_watchlist(user_id) or []
        saved_ids = get_user_saved_calls(user_id) or []
        if saved_ids:
            conn = sqlite3.connect(DB_PATH)
            conn.row_factory = sqlite3.Row
            placeholders = ",".join("?" for _ in saved_ids[:10])
            rows = conn.execute(
                f"SELECT id, ticker, action, entry_price, target_price, stoploss_price, outcome_status AS outcome FROM recommendations WHERE id IN ({placeholders})",
                saved_ids[:10],
            ).fetchall()
            saved_calls = [dict(r) for r in rows]
            conn.close()
    except Exception:
        pass

    return {"watchlist": watchlist, "saved_calls": saved_calls}


def format_live_context_for_prompt(user_id: str) -> str:
    """Build a concise text block of live market indices, latest calls, and user portfolio."""
    pulse = get_live_market_pulse()
    portfolio = get_user_portfolio_context(user_id)

    lines: List[str] = []
    if pulse["indices"]:
        idx_str = " | ".join(
            f"{i['name']}: {i['price']} ({'+' if i['change_pct'] > 0 else ''}{0.0 if abs(i['change_pct']) < 0.005 else i['change_pct']}%)"
            for i in pulse["indices"]
        )
        lines.append(f"Live Indian Market Indices: {idx_str}")

    if pulse["latest_calls"]:
        calls_str = "; ".join(
            f"{c['action']} {c['ticker']} @ {c['entry_price']} (TGT {c['target_price']}, SL {c['stoploss_price']}, {c['outcome']}) by {c.get('creator_name') or 'Desk'}"
            for c in pulse["latest_calls"][:3]
        )
        lines.append(f"Latest Audited Calls: {calls_str}")

    if portfolio["watchlist"]:
        lines.append(f"User Watchlist Tickers: {', '.join(portfolio['watchlist'][:10])}")
    if portfolio["saved_calls"]:
        saved_str = ", ".join(f"{c['action']} {c['ticker']} ({c['outcome']})" for c in portfolio["saved_calls"][:5])
        lines.append(f"User Saved Calls: {saved_str}")

    return "\n".join(lines)
