"""Week 2 gate of the ladder density study (docs/hypotheses_ladder_density.md).

Reads the backfill from `backfill_ladder.py KXCPI`, builds D0 (naive), D1
(repaired) and D2 (debiased) at the pre-registered snapshot, scores them
against the settled value, and measures how often the ladder holds a fee-net
static arbitrage in its last 168 hours.

Writes:
  results/ladder_density_<SERIES>_events.csv   one row per usable event
  results/ladder_density_<SERIES>_summary.csv  the tested and descriptive numbers

Usage:
  python ladder_density_gate.py KXCPI
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from ladderkit import (apply_llo, fee_net_arbitrage, fit_llo, log_score, naive_pmf,
                       outcome_bin, repair, rps, survival_to_pmf)

SEED = 20261209
BOOT = 10_000
MIN_STRIKES = 3
MIN_PRIOR = 12
PRIMARY_HOURS = 24
ARB_WINDOW_HOURS = 168


def parse_value(v):
    if pd.isna(v):
        return np.nan
    s = str(v).strip().rstrip("%").strip()
    try:
        return float(s)
    except ValueError:
        return np.nan


def strike_of(row):
    if pd.notna(row["floor_strike"]):
        return float(row["floor_strike"])
    tail = row["ticker"].rsplit("-T", 1)[1]
    # Old tickers write negative strikes as TN0.1.
    return -float(tail[1:]) if tail.startswith("N") else float(tail)


def load(series):
    base = Path("data/kalshi_ladders") / series
    m = pd.read_csv(base / "markets.csv")
    m = m[m["strike_type"].isna() | (m["strike_type"] == "greater")].copy()
    m["strike"] = m.apply(strike_of, axis=1)
    m["value"] = m["expiration_value"].map(parse_value)
    m["close"] = pd.to_datetime(m["close_time"], utc=True, format="ISO8601")
    c = pd.read_csv(base / "candles.csv.gz")
    c["end"] = pd.to_datetime(c["end_period_utc"], utc=True)
    c = c.merge(m[["ticker", "event_ticker", "strike"]], on="ticker")
    c["quoted"] = (c["yes_bid_close"] > 0) & (c["yes_ask_close"] < 1) & \
                  (c["yes_ask_close"] > c["yes_bid_close"])
    return m, c


def event_table(m):
    """One row per event: close time, settled value, and a consistency check
    between each market's result and value > strike."""
    rows = []
    for ev, g in m.groupby("event_ticker"):
        vals = g["value"].dropna()
        value = vals.mode().iloc[0] if len(vals) else np.nan
        implied = g["strike"].map(lambda k: "yes" if round(value, 6) > round(k, 6) else "no")
        rows.append({"event": ev, "close": g["close"].max(), "value": value,
                     "markets": len(g), "result_mismatches": int((implied != g["result"]).sum())})
    return pd.DataFrame(rows).sort_values("close").reset_index(drop=True)


def ladder_at(cev, t):
    q = cev[(cev["end"] == t) & cev["quoted"]].sort_values("strike")
    return (q["strike"].to_numpy(), q["yes_bid_close"].to_numpy(),
            q["yes_ask_close"].to_numpy())


def snapshot_time(cev, close, hours):
    ends = cev.loc[cev["end"] <= close - pd.Timedelta(hours=hours), "end"]
    return ends.max() if len(ends) else pd.NaT


def build(series, hours):
    m, c = load(series)
    events = event_table(m)
    out = []
    for _, e in events.iterrows():
        cev = c[c["event_ticker"] == e["event"]]
        t = snapshot_time(cev, e["close"], hours)
        if pd.isna(t) or pd.isna(e["value"]):
            continue
        k, bid, ask = ladder_at(cev, t)
        if len(k) < MIN_STRIKES:
            continue
        mid = (bid + ask) / 2
        S1, used = repair(mid, bid, ask)
        out.append({"event": e["event"], "close": e["close"], "snapshot": t,
                    "value": e["value"], "result_mismatches": e["result_mismatches"],
                    "strikes": k, "bid": bid, "ask": ask, "mid": mid, "S1": S1,
                    "used_bands": used, "bin": outcome_bin(e["value"], k),
                    "arb_edge": fee_net_arbitrage(bid, ask)[0]})
    return events, out


def score(rows):
    """D0, D1, D2 scores. D2 uses a map fitted only on earlier events."""
    recs = []
    for i, r in enumerate(rows):
        prior = rows[:i]
        if len(prior) >= MIN_PRIOR:
            s = np.concatenate([p["S1"] for p in prior])
            y = np.concatenate([(round(p["value"], 6) > np.round(p["strikes"], 6)).astype(float)
                                for p in prior])
            a, b, ok = fit_llo(s, y)
        else:
            a, b, ok = 0.0, 1.0, False
        pmf0 = naive_pmf(r["mid"])
        pmf1 = survival_to_pmf(r["S1"])
        pmf2 = survival_to_pmf(np.minimum.accumulate(apply_llo(r["S1"], a, b)))
        recs.append({
            "event": r["event"], "close": r["close"].strftime("%Y-%m-%d"),
            "snapshot_utc": r["snapshot"].strftime("%Y-%m-%dT%H:%MZ"),
            "n_strikes": len(r["strikes"]), "value": r["value"], "bin": r["bin"],
            "used_bands": r["used_bands"], "arb_edge_at_snapshot": round(r["arb_edge"], 4),
            "naive_inverted": bool(np.any(np.diff(np.clip(r["mid"], 0, 1)) > 0)),
            "prior_events": len(prior), "llo_a": round(a, 4), "llo_b": round(b, 4),
            "llo_converged": ok,
            "rps_d0": rps(pmf0, r["bin"]), "rps_d1": rps(pmf1, r["bin"]),
            "rps_d2": rps(pmf2, r["bin"]),
            "log_d0": log_score(pmf0, r["bin"]), "log_d1": log_score(pmf1, r["bin"]),
            "log_d2": log_score(pmf2, r["bin"]),
            "result_mismatches": r["result_mismatches"],
        })
    return pd.DataFrame(recs)


def boot_mean(x, rng):
    x = np.asarray(x)
    idx = rng.integers(0, len(x), size=(BOOT, len(x)))
    means = x[idx].mean(axis=1)
    return np.percentile(means, [2.5, 97.5])


def arbitrage_share(series):
    m, c = load(series)
    events = event_table(m)
    per = []
    for _, e in events.iterrows():
        cev = c[(c["event_ticker"] == e["event"]) & (c["end"] <= e["close"]) &
                (c["end"] > e["close"] - pd.Timedelta(hours=ARB_WINDOW_HOURS))]
        hours = arb = hours2 = 0
        edges = []
        for t, g in cev.groupby("end"):
            hours += 1
            q = g[g["quoted"]].sort_values("strike")
            if len(q) < 2:
                continue
            hours2 += 1
            edge = fee_net_arbitrage(q["yes_bid_close"].to_numpy(), q["yes_ask_close"].to_numpy())[0]
            if edge > 0:
                arb += 1
                edges.append(edge)
        if hours:
            per.append({"event": e["event"], "hours": hours, "hours_2plus": hours2,
                        "arb_hours": arb, "edges": edges})
    return pd.DataFrame(per)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("series")
    args = ap.parse_args()
    rng = np.random.default_rng(SEED)
    Path("results").mkdir(exist_ok=True)

    events, rows = build(args.series, PRIMARY_HOURS)
    scored = score(rows)
    scored.to_csv(f"results/ladder_density_{args.series}_events.csv", index=False)
    test = scored[scored["prior_events"] >= MIN_PRIOR]

    summary = [("settled events", len(events)),
               ("events with a result and value > strike mismatch",
                int((events["result_mismatches"] > 0).sum())),
               ("usable events at the primary snapshot", len(scored)),
               ("events in the tests (at least 12 earlier usable events)", len(test))]

    pvals = {}
    for name, col in (("H1 D2 minus D0", "rps_d2"), ("H2 D1 minus D0", "rps_d1")):
        d = (test[col] - test["rps_d0"]).to_numpy()
        t = stats.ttest_1samp(d, 0.0)
        lo, hi = boot_mean(d, rng)
        pvals[name] = t.pvalue
        summary += [(f"{name}: mean RPS difference", round(d.mean(), 5)),
                    (f"{name}: bootstrap 95 percent interval", f"{lo:.5f} to {hi:.5f}"),
                    (f"{name}: t statistic", round(t.statistic, 3)),
                    (f"{name}: unadjusted p", round(t.pvalue, 4))]
    order = sorted(pvals, key=pvals.get)
    holm = {}
    running = 0.0
    for i, name in enumerate(order):
        running = max(running, min(1.0, (len(order) - i) * pvals[name]))
        holm[name] = running
    for name in pvals:
        summary.append((f"{name}: Holm adjusted p", round(holm[name], 4)))
    for col in ("rps_d0", "rps_d1", "rps_d2", "log_d0", "log_d1", "log_d2"):
        summary.append((f"mean {col} (tested events)", round(test[col].mean(), 5)))
    summary += [("log score D2 minus D0, mean (not tested)",
                 round((test["log_d2"] - test["log_d0"]).mean(), 5)),
                ("log score D1 minus D0, mean (not tested)",
                 round((test["log_d1"] - test["log_d0"]).mean(), 5)),
                ("usable events whose midpoints are not monotone",
                 int(scored["naive_inverted"].sum())),
                ("usable events where the fee-net bands admit no valid ladder",
                 int((~scored["used_bands"]).sum())),
                ("last fitted map a, b", f"{scored['llo_a'].iloc[-1]}, {scored['llo_b'].iloc[-1]}")]

    # Secondary snapshot, descriptive only.
    _, rows_last = build(args.series, 0)
    last = score(rows_last)
    last_t = last[last["prior_events"] >= MIN_PRIOR]
    for col in ("rps_d1", "rps_d2"):
        summary.append((f"secondary snapshot, mean {col} minus rps_d0 (not tested, {len(last_t)} events)",
                        round((last_t[col] - last_t["rps_d0"]).mean(), 5)))

    arb = arbitrage_share(args.series)
    share_all = arb["arb_hours"].sum() / arb["hours"].sum()
    share_2 = arb["arb_hours"].sum() / arb["hours_2plus"].sum()
    idx = rng.integers(0, len(arb), size=(BOOT, len(arb)))
    a_h, h, h2 = arb["arb_hours"].to_numpy(), arb["hours"].to_numpy(), arb["hours_2plus"].to_numpy()
    lo_all, hi_all = np.percentile(a_h[idx].sum(1) / h[idx].sum(1), [2.5, 97.5])
    lo_2, hi_2 = np.percentile(a_h[idx].sum(1) / np.maximum(h2[idx].sum(1), 1), [2.5, 97.5])
    edges = np.concatenate([e for e in arb["edges"] if e]) if arb["arb_hours"].sum() else np.array([])
    summary += [("arbitrage: event-hours in the last 168 hours", int(arb["hours"].sum())),
                ("arbitrage: share of all event-hours", f"{share_all:.4f} ({lo_all:.4f} to {hi_all:.4f})"),
                ("arbitrage: share of event-hours with 2 or more quoted strikes",
                 f"{share_2:.4f} ({lo_2:.4f} to {hi_2:.4f})"),
                ("arbitrage: events with at least one arbitrage hour", int((arb["arb_hours"] > 0).sum())),
                ("arbitrage: median largest edge when present, dollars per pair",
                 round(float(np.median(edges)), 4) if len(edges) else "none")]

    gate_fail_1 = len(scored) < 30
    h1_mean = (test["rps_d2"] - test["rps_d0"]).mean()
    gate_fail_2 = (h1_mean >= 0) and (share_all < 0.01)
    summary.append(("gate", "stop" if (gate_fail_1 or gate_fail_2) else "continue"))

    out = pd.DataFrame(summary, columns=["quantity", "value"])
    out.to_csv(f"results/ladder_density_{args.series}_summary.csv", index=False)
    print(out.to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
