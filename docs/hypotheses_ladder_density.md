# Pre-registration: coherent and debiased densities from the Kalshi CPI ladder

Status: frozen on 2026-12-09, after counting the settled events available and before computing any density, score or arbitrage statistic. Change it only by dated amendments added at the end, without editing what came before.

This is a separate study from `docs/hypotheses.md` (Kalshi S&P 500 ladder against SPXW options). Nothing here changes that plan or its 60 session threshold.

## Question

Kalshi lists a ladder of contracts on monthly CPI, each paying 1 dollar if the CPI change exceeds a strike. Read naively, the midpoints do not always form a valid distribution, and prediction market prices show a favourite longshot pattern. Does repairing the ladder into a coherent distribution, and then debiasing it with one monotone map fitted on past events, forecast the settled value better than the naive reading?

## Data

- Series KXCPI (and its earlier tickers CPI-*), every event settled by 2026-12-09, from `backfill_ladder.py KXCPI --days 8`. The count before any analysis: 534 settled markets in 65 events.
- Outcome: the market's `expiration_value`, the single decimal value Kalshi settled on. No outside data source.
- Quotes: hourly candles, closing yes bid and yes ask. A strike is quoted when bid > 0, ask < 1 and ask > bid.

## Unit and snapshot

- One event. Primary snapshot: the last hourly candle whose end is at or before the event's close time minus 24 hours. Secondary snapshot, descriptive only: the last candle at or before the close.
- An event is usable when at least 3 strikes are quoted at the snapshot. Only quoted strikes enter.
- Bins: with quoted strikes k1 < ... < kn, the bins are X <= k1, (k1, k2], ..., X > kn. All densities for an event use the same bins.

## Densities

Fee function, Kalshi's standard taker fee per contract without rounding: fee(p) = 0.07 p (1 - p).

- **D0, naive.** S(ki) = midpoint. Bin masses are the differences of S; negative masses are set to zero and the masses renormalised to 1.
- **D1, repaired.** S minimises the sum of w_i (S_i - mid_i)^2 with w_i = 1 / max(spread_i, 0.01), subject to S nonincreasing in strike and bid_i - fee(bid_i) <= S_i <= ask_i + fee(ask_i). If those bands admit no nonincreasing S, the bands are dropped and only monotonicity is kept.
- **D2, debiased.** S' = logistic(a + b logit(S_D1)), with S_D1 clipped to [0.005, 0.995]. (a, b) come from an unpenalised logistic regression of the outcome 1{X > ki} on logit(S_D1(ki)), over every quoted strike at the primary snapshot of every usable event that closed before the event being scored. The map is monotone, so D2 stays a valid distribution.

## Sample for the tests

Usable events with at least 12 earlier usable events, so D2 always has a fitted map. Events before that are reported as a count only.

## Metrics and hypotheses

- Primary metric: ranked probability score (RPS) on the event's bins, lower is better. Secondary metric: log score of the bin holding the outcome, with every bin floored at 0.001 and renormalised (log score only).
- **H1.** Mean RPS(D2) minus RPS(D0) is zero.
- **H2.** Mean RPS(D1) minus RPS(D0) is zero.
- Tests: two sided paired t tests across events, Holm correction across H1 and H2, and bootstrap 95 percent intervals of the mean difference (10,000 resamples of events, seed 20261209). Log score differences are reported without tests.

## Arbitrage statistic (descriptive)

Over every hourly candle in the last 168 hours before each settled event closes, an event-hour has a fee-net static arbitrage when two quoted strikes ki < kj satisfy (bid_j - fee(bid_j)) - (ask_i + fee(ask_i)) > 0: buying yes at the lower strike and selling yes at the higher strike costs less than nothing and never pays negative. Reported: the share of event-hours with an arbitrage, with a bootstrap interval that resamples events, and the median size of the largest edge when one exists. Candle closes are treated as simultaneous across strikes, which they may not be exactly.

## Gate (week 2 of the build plan)

Stop the density engine and write up a negative note if either holds:

1. Fewer than 30 usable events.
2. The mean RPS difference D2 minus D0 is zero or positive, and the arbitrage share is below 1 percent.

Passing the gate is not a confirmed finding. This first pass uses every settled event, so any later change to the method is checked on events that settle after 2026-12-09, which no one has seen.

## Reporting

- Every specification run, including dropped ones, is a row in `results/results_log.csv`.
- Failing results are reported in the README with the same prominence as passing ones.

## Amendments
