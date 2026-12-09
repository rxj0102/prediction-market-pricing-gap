"""Backfill one Kalshi threshold ladder series for the ladder density study.

Lists every market in a series (live and archived routes), keeps markets of
settled events, and pulls hourly candles for the last DAYS days before each
market closes. Writes under data/kalshi_ladders/<SERIES>/:

  markets.csv       one row per market: strike, strike type, close time,
                    result and expiration value
  candles.csv.gz    one row per market per hour: closing bid and ask, last
                    trade price, volume and open interest

Free public endpoints, no API key. Raw Kalshi data is not committed (see
.gitignore); rerun this script to rebuild it.

Usage:
  python backfill_ladder.py KXCPI
  python backfill_ladder.py KXCPI --days 8
"""
import argparse
import csv
import datetime as dt
import gzip
import sys
import time
from pathlib import Path

import requests

KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
HOUR = 60
UA = {"User-Agent": "Mozilla/5.0 (research data collector)"}

MARKET_FIELDS = ["ticker", "event_ticker", "status", "strike_type", "floor_strike",
                 "cap_strike", "open_time", "close_time", "result", "expiration_value",
                 "volume", "source"]
CANDLE_FIELDS = ["ticker", "end_period_utc", "yes_bid_close", "yes_ask_close",
                 "price_close", "volume", "open_interest"]


def get(path, params=None, tries=8):
    """Return (status, json). Retries on rate limits and server errors."""
    for attempt in range(tries):
        try:
            r = requests.get(KALSHI + path, params=params, headers=UA, timeout=60)
        except requests.RequestException:
            time.sleep(2 * (attempt + 1))
            continue
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(1.5 * (attempt + 1))
            continue
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, {}
    raise RuntimeError(f"gave up on {path} after {tries} tries")


def paged(path, key, params):
    rows, cursor = [], None
    while True:
        q = dict(params, limit=200)
        if cursor:
            q["cursor"] = cursor
        status, page = get(path, q)
        if status != 200:
            return rows
        rows += page.get(key, [])
        cursor = page.get("cursor")
        if not cursor or not page.get(key):
            return rows
        time.sleep(0.25)


def ts(iso):
    return int(dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp())


def pick(d, name):
    """Live candles use name_dollars or name_fp, archive candles use name."""
    if not isinstance(d, dict):
        return None
    for k in (name + "_dollars", name, name + "_fp"):
        if d.get(k) is not None:
            return d[k]
    return None


def to_dollars(v):
    """Both routes return prices as dollar strings, such as 0.1400."""
    if v is None or v == "":
        return None
    return float(v)


def list_markets(series):
    by_ticker = {}
    for source, path in (("historical", "/historical/markets"), ("live", "/markets")):
        for m in paged(path, "markets", {"series_ticker": series}):
            m["source"] = source
            m["volume"] = m.get("volume_fp", m.get("volume"))
            by_ticker[m["ticker"]] = m
    return list(by_ticker.values())


def candles(series, market, days):
    ticker = market["ticker"]
    end = ts(market["close_time"])
    start = max(ts(market["open_time"]), end - days * 86400)
    paths = [f"/historical/markets/{ticker}/candlesticks",
             f"/series/{series}/markets/{ticker}/candlesticks"]
    if market["source"] == "live":
        paths.reverse()
    q = {"start_ts": start, "end_ts": end, "period_interval": HOUR}
    out = []
    for path in paths:
        status, page = get(path, q)
        if status == 200 and page.get("candlesticks"):
            out = page["candlesticks"]
            break
    rows = []
    for c in out:
        rows.append({
            "ticker": ticker,
            "end_period_utc": dt.datetime.fromtimestamp(
                c["end_period_ts"], dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "yes_bid_close": to_dollars(pick(c.get("yes_bid"), "close")),
            "yes_ask_close": to_dollars(pick(c.get("yes_ask"), "close")),
            "price_close": to_dollars(pick(c.get("price"), "close")),
            "volume": pick(c, "volume"),
            "open_interest": pick(c, "open_interest"),
        })
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("series")
    ap.add_argument("--days", type=int, default=8)
    args = ap.parse_args()
    out = Path("data/kalshi_ladders") / args.series
    out.mkdir(parents=True, exist_ok=True)

    markets = [m for m in list_markets(args.series)
               if m.get("result") in ("yes", "no") and m.get("close_time")]
    events = sorted({m["event_ticker"] for m in markets})
    print(f"{args.series}: {len(markets)} settled markets in {len(events)} events", flush=True)

    with (out / "markets.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=MARKET_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted(markets, key=lambda m: m["ticker"]))

    all_rows = []
    for i, m in enumerate(sorted(markets, key=lambda m: m["ticker"])):
        all_rows += candles(args.series, m, args.days)
        time.sleep(0.15)
        if (i + 1) % 50 == 0:
            print(f"  {i + 1} of {len(markets)} markets, {len(all_rows)} candles", flush=True)
    with gzip.open(out / "candles.csv.gz", "wt", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CANDLE_FIELDS)
        w.writeheader()
        w.writerows(sorted(all_rows, key=lambda r: (r["ticker"], r["end_period_utc"])))
    print(f"wrote {len(markets)} markets and {len(all_rows)} hourly candles to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
