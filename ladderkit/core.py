"""Core functions for one threshold ladder.

Conventions: strikes are sorted ascending, and every price array is aligned
with them. S[i] is the price of the contract paying when X > strike[i], so a
valid ladder is nonincreasing in i. A ladder with n strikes has n + 1 bins:
X <= k1, (k1, k2], ..., X > kn.
"""
import numpy as np
from scipy.optimize import minimize

FEE_RATE = 0.07
CLIP = 0.005


def fee(p, rate=FEE_RATE):
    """Kalshi's quadratic taker fee per contract, without rounding to the cent."""
    p = np.asarray(p, dtype=float)
    return rate * p * (1.0 - p)


def bands(bid, ask, rate=FEE_RATE):
    """Prices a buyer and a seller actually face, net of fees, clipped to [0, 1]."""
    bid = np.asarray(bid, dtype=float)
    ask = np.asarray(ask, dtype=float)
    lower = np.clip(bid - fee(bid, rate), 0.0, 1.0)
    upper = np.clip(ask + fee(ask, rate), 0.0, 1.0)
    return lower, upper


def fee_net_arbitrage(bid, ask, rate=FEE_RATE):
    """Largest fee-net edge from buying yes at a lower strike and selling yes at a
    higher strike. The pair always pays 0 or 1, so a positive edge is a static
    arbitrage. Returns (edge, i, j); edge is negative when none exists."""
    lower, upper = bands(bid, ask, rate)
    n = len(lower)
    best, bi, bj = -np.inf, -1, -1
    for i in range(n):
        for j in range(i + 1, n):
            e = lower[j] - upper[i]
            if e > best:
                best, bi, bj = e, i, j
    return float(best), bi, bj


def survival_to_pmf(S):
    """Bin masses from a nonincreasing survival function at the strikes."""
    S = np.asarray(S, dtype=float)
    pmf = np.concatenate(([1.0 - S[0]], S[:-1] - S[1:], [S[-1]]))
    if np.any(pmf < -1e-9):
        raise ValueError("survival function is not nonincreasing")
    pmf = np.clip(pmf, 0.0, None)
    return pmf / pmf.sum()


def naive_pmf(mid):
    """The naive reading: midpoints as S, negative masses set to zero, renormalised."""
    S = np.clip(np.asarray(mid, dtype=float), 0.0, 1.0)
    pmf = np.concatenate(([1.0 - S[0]], S[:-1] - S[1:], [S[-1]]))
    pmf = np.clip(pmf, 0.0, None)
    return pmf / pmf.sum()


def isotonic_decreasing(y, w):
    """Weighted least squares fit of a nonincreasing sequence (pool adjacent violators)."""
    y = np.asarray(y, dtype=float)
    w = np.asarray(w, dtype=float)
    blocks = []  # [value, weight, length]
    for yi, wi in zip(y, w):
        blocks.append([yi, wi, 1])
        while len(blocks) > 1 and blocks[-2][0] < blocks[-1][0]:
            v2, w2, n2 = blocks.pop()
            v1, w1, n1 = blocks.pop()
            blocks.append([(v1 * w1 + v2 * w2) / (w1 + w2), w1 + w2, n1 + n2])
    return np.concatenate([[v] * n for v, _, n in blocks])


def repair(mid, bid, ask, rate=FEE_RATE, min_spread=0.01):
    """Closest nonincreasing survival function to the midpoints, inside the fee-net
    bands when they allow one. Weights are 1 / max(spread, min_spread).
    Returns (S, used_bands)."""
    mid = np.asarray(mid, dtype=float)
    w = 1.0 / np.maximum(np.asarray(ask, float) - np.asarray(bid, float), min_spread)
    lower, upper = bands(bid, ask, rate)
    n = len(mid)
    feasible = all(lower[j] <= upper[i] + 1e-12 for i in range(n) for j in range(i + 1, n))
    if not feasible:
        return np.clip(isotonic_decreasing(mid, w), 0.0, 1.0), False
    # Feasible start: the running maximum of the lower band from the right.
    x0 = np.maximum.accumulate(lower[::-1])[::-1]
    x0 = np.minimum(x0, upper)
    if n == 1:
        return np.clip(mid, lower, upper), True
    cons = {"type": "ineq", "fun": lambda x: x[:-1] - x[1:],
            "jac": lambda x: np.eye(n)[:-1] - np.eye(n)[1:]}
    res = minimize(lambda x: np.sum(w * (x - mid) ** 2), x0,
                   jac=lambda x: 2 * w * (x - mid), method="SLSQP",
                   bounds=list(zip(lower, upper)), constraints=[cons],
                   options={"ftol": 1e-12, "maxiter": 500})
    S = np.clip(res.x, lower, upper)
    # Remove numerical wiggles that break monotonicity by a hair.
    S = np.minimum.accumulate(S)
    return S, True


def _logit(p):
    p = np.clip(np.asarray(p, dtype=float), CLIP, 1 - CLIP)
    return np.log(p / (1 - p))


def fit_llo(s, y, iters=100, tol=1e-10):
    """Unpenalised logistic regression of outcomes y in {0, 1} on logit(s).
    Returns (a, b, converged)."""
    x = _logit(s)
    y = np.asarray(y, dtype=float)
    X = np.column_stack([np.ones_like(x), x])
    beta = np.array([0.0, 1.0])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-X @ beta))
        W = p * (1 - p)
        H = X.T @ (X * W[:, None])
        g = X.T @ (y - p)
        step = np.linalg.solve(H, g)
        beta = beta + step
        if np.max(np.abs(step)) < tol:
            return float(beta[0]), float(beta[1]), True
    return float(beta[0]), float(beta[1]), False


def apply_llo(S, a, b):
    """Linear in log odds map on the survival function. Monotone in S, so a
    nonincreasing S stays nonincreasing."""
    return 1 / (1 + np.exp(-(a + b * _logit(S))))


def outcome_bin(x, strikes, decimals=6):
    """Index of the bin holding x: the number of strikes that x exceeds."""
    x = round(float(x), decimals)
    return int(sum(x > round(float(k), decimals) for k in strikes))


def rps(pmf, b):
    """Ranked probability score over ordered bins, unnormalised. Lower is better."""
    F = np.cumsum(pmf)[:-1]
    O = (np.arange(len(pmf) - 1) >= b).astype(float)
    return float(np.sum((F - O) ** 2))


def log_score(pmf, b, floor=0.001):
    """Natural log of the probability of the realised bin, after flooring every
    bin at `floor` and renormalising. Higher is better."""
    p = np.maximum(np.asarray(pmf, dtype=float), floor)
    p = p / p.sum()
    return float(np.log(p[b]))
