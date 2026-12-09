"""Tests for ladderkit.core. Run with: python -m pytest test_ladderkit.py"""
import numpy as np
import pytest

from ladderkit import (apply_llo, bands, fee, fee_net_arbitrage, fit_llo, log_score,
                       naive_pmf, outcome_bin, repair, rps, survival_to_pmf)
from ladderkit.core import isotonic_decreasing

RNG = np.random.default_rng(7)


def random_ladder(n):
    """Quotes around a noisy, sometimes non monotone, survival curve."""
    S = np.sort(RNG.uniform(0.02, 0.98, n))[::-1] + RNG.normal(0, 0.04, n)
    S = np.clip(S, 0.02, 0.98)
    half = RNG.uniform(0.005, 0.06, n)
    bid = np.clip(np.round(S - half, 2), 0.01, 0.98)
    ask = np.clip(np.round(S + half, 2), bid + 0.01, 0.99)
    return bid, ask, (bid + ask) / 2


def test_fee_peaks_at_half():
    assert fee(0.5) == pytest.approx(0.0175)
    assert fee(0.0) == 0 and fee(1.0) == 0


def test_bands_are_net_of_fees():
    lower, upper = bands([0.40], [0.42])
    assert lower[0] == pytest.approx(0.40 - 0.07 * 0.4 * 0.6)
    assert upper[0] == pytest.approx(0.42 + 0.07 * 0.42 * 0.58)


def test_arbitrage_detected_only_when_net_edge_is_positive():
    # Higher strike bid 0.60 against lower strike ask 0.50: edge before fees 0.10.
    edge, i, j = fee_net_arbitrage([0.45, 0.60], [0.50, 0.62])
    assert edge > 0 and (i, j) == (0, 1)
    # A one cent inversion is eaten by fees.
    edge, _, _ = fee_net_arbitrage([0.45, 0.51], [0.50, 0.53])
    assert edge < 0


def test_repair_keeps_a_valid_ladder_unchanged():
    bid = np.array([0.80, 0.50, 0.20])
    ask = np.array([0.82, 0.52, 0.22])
    mid = (bid + ask) / 2
    S, used = repair(mid, bid, ask)
    assert used
    np.testing.assert_allclose(S, mid, atol=1e-8)


@pytest.mark.parametrize("n", [1, 2, 3, 5, 9, 15])
def test_repair_is_monotone_and_inside_bands(n):
    for _ in range(200):
        bid, ask, mid = random_ladder(n)
        S, used = repair(mid, bid, ask)
        assert np.all(np.diff(S) <= 1e-12)
        assert np.all((S >= 0) & (S <= 1))
        if used:
            lower, upper = bands(bid, ask)
            assert np.all(S >= lower - 1e-9) and np.all(S <= upper + 1e-9)
        else:
            assert fee_net_arbitrage(bid, ask)[0] > 0
        pmf = survival_to_pmf(S)
        assert pmf.sum() == pytest.approx(1.0) and np.all(pmf >= 0)


def test_repair_beats_random_feasible_candidates():
    for _ in range(50):
        bid, ask, mid = random_ladder(6)
        S, used = repair(mid, bid, ask)
        if not used:
            continue
        w = 1 / np.maximum(ask - bid, 0.01)
        lower, upper = bands(bid, ask)
        best = np.sum(w * (S - mid) ** 2)
        for _ in range(300):
            c = np.sort(RNG.uniform(lower.min(), upper.max(), 6))[::-1]
            if np.all(c >= lower) and np.all(c <= upper):
                assert np.sum(w * (c - mid) ** 2) >= best - 1e-9


def test_isotonic_is_monotone_and_optimal_against_random_candidates():
    for _ in range(50):
        y = RNG.uniform(0, 1, 7)
        w = RNG.uniform(0.5, 2, 7)
        fit = isotonic_decreasing(y, w)
        assert np.all(np.diff(fit) <= 1e-12)
        best = np.sum(w * (fit - y) ** 2)
        for _ in range(300):
            c = np.sort(RNG.uniform(0, 1, 7))[::-1]
            assert np.sum(w * (c - y) ** 2) >= best - 1e-9


def test_naive_pmf_is_a_distribution_even_when_ladder_is_inverted():
    pmf = naive_pmf([0.30, 0.45, 0.10])
    assert pmf.sum() == pytest.approx(1.0) and np.all(pmf >= 0)


def test_llo_preserves_order_and_identity():
    S = np.array([0.95, 0.7, 0.4, 0.1, 0.02])
    out = apply_llo(S, 0.3, 1.4)
    assert np.all(np.diff(out) < 0)
    np.testing.assert_allclose(apply_llo(S, 0.0, 1.0), S, atol=1e-12)


def test_fit_llo_recovers_parameters():
    s = RNG.uniform(0.02, 0.98, 20000)
    a, b = -0.2, 1.3
    p = apply_llo(s, a, b)
    y = (RNG.uniform(size=s.size) < p).astype(float)
    ah, bh, ok = fit_llo(s, y)
    assert ok
    assert ah == pytest.approx(a, abs=0.06) and bh == pytest.approx(b, abs=0.06)


def test_outcome_bin_treats_equality_as_not_exceeding():
    strikes = [0.1, 0.2, 0.3]
    assert outcome_bin(0.0, strikes) == 0
    assert outcome_bin(0.1, strikes) == 0
    assert outcome_bin(0.1 + 0.2, strikes) == 2  # 0.30000000000000004 rounds to 0.3
    assert outcome_bin(0.4, strikes) == 3


def test_scores():
    assert rps(np.array([0, 1.0, 0, 0]), 1) == 0
    assert rps(np.array([1.0, 0, 0, 0]), 3) == 3
    assert log_score(np.array([0.5, 0.5]), 0) == pytest.approx(np.log(0.5))
    assert log_score(np.array([1.0, 0.0]), 1) == pytest.approx(np.log(0.001 / 1.001))
