# Pre-registration: Kalshi next day ladder against SPXW option probabilities

Status: frozen on 2026-11-24, before any test was run and with three matched sessions reported in the README. Change it only by dated amendments added at the end, without editing what came before.

## Why write this now

The matching in `match_close.py` already produces gaps for three sessions. Every new session makes it easier to pick a test, a filter or a sample after seeing which one looks good. Fixing them now, while the sample is too small to test anything, keeps the later result honest.

## Unit and sample

- One session D pairs the closing SPXW chain expiring on the next session with the Kalshi KXINXU ladder that settles at 16:00 on that next session, as built by `match_close.py`.
- Strikes enter when the option probability is between 0.05 and 0.95 (`NEAR`) and the Kalshi spread is at most 10 cents (`TIGHT`). Option quotes below 0.10 are dropped before fitting (`MIN_OTM_MID`). These constants are frozen at their current values.
- Strike level results are averaged within each session first. Tests run across sessions, so each session counts once.
- Testing starts when 60 sessions with settled results are collected, about three months of trading days. No test is run before that point. Descriptive tables may be updated, and are labelled as not tested.

## Hypotheses

**H1, agreement.** The mean gap, Kalshi midpoint minus option probability, is zero.
Test: two sided t test on the session means. Supported if p is at least 0.05 after the correction below, and the mean gap lies inside half the average Kalshi spread.

**H2, accuracy.** Kalshi midpoints and option probabilities forecast settlement equally well.
Test: Brier score of each against the settled result, the paired difference averaged within each session, then a two sided t test across sessions. A significant difference names the better forecaster.

**Secondary, not tested for significance.** The gap by option probability bucket (0.05 to 0.25, 0.25 to 0.75, 0.75 to 0.95), to see whether any disagreement sits in the tails, as the favourite longshot pattern in the calibration table would suggest.

## Corrections and reporting

- Holm correction across H1 and H2.
- Every specification that is run, including ones dropped later, is a row in `results/results_log.csv` with its date and reason. The count of rows is reported next to any result.
- Results that fail are reported in the README with the same prominence as results that pass.

## What would change the plan

- If Kalshi or Cboe change the contract design, the settlement source or the quote feed, the sample stops at that date and an amendment says what follows.
- If the collector misses sessions, the missing dates are listed. They are not filled from other sources.

## Amendments

**Amendment 1, 2026-11-24. Option quote source.** From the evening of 2026-11-19, Cboe's delayed quote feed answers requests from GitHub runners with 403 Forbidden, so no closing chain was saved for the sessions of 2026-11-19, 2026-11-20 and 2026-11-23. The collector now falls back to Yahoo Finance when Cboe refuses, and records the source of every chain in the manifest. Yahoo shows the live quotes of Cboe's overnight session, which opens at 20:15 Eastern, so a Yahoo chain counts as a closing chain only if it was taken after the close and before 20:15 on the session day. Later Yahoo chains are kept and labelled overnight, and are not matched.

Consequences for the plan, fixed before any test:
- Sessions from both sources count toward the 60 session threshold.
- H1 and H2 are reported on all sessions, and again separately for each source.
- If the two sources give significantly different mean gaps on H1, that is reported as a difference between the data sources and not as evidence about the markets.
- Missed sessions are listed and not filled, as before.

**Amendment 2, 2026-11-25. Yahoo chains taken after the close have no quotes.** Amendment 1 assumed that a Yahoo chain taken after the close and before 20:15 Eastern holds the closing quotes. It does not. In that window Yahoo reports a bid and an ask of zero for every option: in the chain saved after the close of 2026-11-24, none of the 520 rows expiring on the next session has a quote, while the Yahoo chain taken at 15:36 Eastern the same day has a positive bid on 82 percent of them. A Yahoo chain cannot be a closing chain.

Consequences, fixed before any test:
- The collector labels a chain with two-sided quotes on fewer than 20 percent of its rows `no_quotes`. It is kept, never matched, and does not count as the session's closing chain, so a later run that reaches Cboe can still save one.
- The chain saved after the close of 2026-11-24 is relabelled `no_quotes` in the manifest.
- Missed sessions so far: 2026-11-19, 2026-11-20, 2026-11-23 and 2026-11-24. They are listed and not filled.
- Until a closing chain can again be collected every session, the 60 session threshold is not getting closer. Any change to how the option side is collected will be a further amendment, made before any test.

**Amendment 3, 2026-11-25. Midday snapshots of the same day ladder replace closing chains.** Cboe refuses GitHub runners and Yahoo has no quotes after the close (Amendment 2), so closing chains can no longer be collected every session. A comparison just before the close with the next session's ladder is not possible either: Kalshi opens each next day ladder at 16:00 Eastern, when the session ends. From the first session after this amendment, the unit is a midday snapshot of the same day's ladder.

- Snapshot: the first collector run on session D from 12:00 Eastern (and before 14:00) while the index is still ticking, with two-sided quotes on at least 20 percent of option rows.
- Pair: the Kalshi KXINXU ladder that settles at 16:00 on session D against the SPXW options expiring on session D, which settle on the same close.
- Match time: the time of the index quote returned with the chain. Yahoo's quotes run about 15 minutes behind: on 2026-11-24 the put call parity forward of the next day chain downloaded at 15:36 Eastern was 7181.5, against an index of 7179.1 at 15:21 (the time Yahoo returned with the chain) and 7173.5 at 15:36. Kalshi midpoints are read from Kalshi's price history at the match time, so both markets are compared at the same minute. Time to settlement runs from the match time.
- Unchanged: the filters (NEAR, TIGHT, MIN_OTM_MID), the session averaging, H1, H2, the secondary table, the Holm correction, the results log and the rule that missed sessions are listed and not filled.
- Sample: only midday sessions collected after this amendment count toward the 60 session threshold. The three closing sessions of 2026-11-16 to 2026-11-18 stay in the README as a descriptive table and are not pooled with the new unit. A dry run of the matching on the midday snapshots of 2026-11-18 and 2026-11-19, done only to check the code, is not part of the sample.
- Reported alongside each test: the source of each chain (Amendment 1 still applies) and, for each session, the gap between the parity forward and the index at the match time, as a check on the timing.
- The matching is `match_close.py --midday`, which writes `data/derived/matched_midday.csv`.

**Amendment 4, 2026-11-26. Correction to Amendment 2.** Amendment 2 says Yahoo reports a bid and ask of zero for every option between the close and 20:15 Eastern. That is too strong. A live test on 2026-11-25, downloading the chain from outside GitHub, found two-sided quotes on most SPXW contracts expiring on the next session (2026-11-27) after the close:

| Download (Eastern) | Contracts with bid and ask | Latest last trade (Eastern) |
| --- | --- | --- |
| 16:16 | 574 of 687 | 16:01 |
| 16:26 | 554 of 687 | 16:11 |
| 16:45 | 555 of 687 | 16:15 |

The chain the collector saved at 18:13 Eastern the same day had no quotes, and so did the one saved at 18:36 on 2026-11-24. So Yahoo keeps the closing quotes for at least 30 minutes after the 16:15 options close and blanks them some time before 18:13. Nothing in the plan changes: Amendment 3 stands, because a window that short cannot be met every session with the collectors' timing. The test chains were not saved to the repository and are not part of any sample; Kalshi listed no next day ladder that day because of the Thanksgiving holiday.

**Amendment 5, 2026-12-09. Which sessions are eligible.** Written after a check of collection health that counted snapshots, quoted shares and ladder strikes only. No matched gap or Brier score was computed or looked at for any midday session.

- First session. Amendment 3 is dated 2026-11-25 in its text but was committed at 21:17 Eastern on 2026-11-24, before the session of 2026-11-25 opened. The first session after the amendment is therefore 2026-11-25, and its midday snapshot (taken 13:19 Eastern, index quote 13:04) counts.
- Early close sessions. On a day when the exchange closes early, Kalshi lists no KXINXU ladder that settles at 16:00, so the unit defined in Amendment 3 does not exist. Such a session is not eligible: it is listed as not eligible, not as missed, and does not count toward the 60 session threshold. So far this is 2026-11-27, which had only a 13:00 ladder. 2026-12-24 is the next one.
- Collection route. A snapshot counts whether `collector.py` was run by the GitHub workflow, the Mac launchd job or by hand, as long as it meets the Amendment 3 rules (first run from 12:00 Eastern, before 14:00, two-sided quotes on at least 20 percent of option rows). The manifest records which snapshot was used; the commit history records how it was collected.
- Count at this date: 8 eligible sessions (2026-11-25, 2026-11-30, 2026-12-01, 2026-12-02, 2026-12-03, 2026-12-04, 2026-12-07, 2026-12-08), none missed, one not eligible (2026-11-27).
