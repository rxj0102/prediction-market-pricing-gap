"""ladderkit: coherent, fee aware and debiased densities from Kalshi threshold ladders.

A ladder is a set of contracts on one event, each paying 1 dollar when the
outcome X exceeds a strike k. Their prices estimate the survival function
S(k) = P(X > k). The functions here check a ladder for fee-net arbitrage,
repair it into a valid survival function, debias it with one monotone map,
and score the result against the settled value.
"""
from .core import (
    apply_llo,
    bands,
    fee,
    fee_net_arbitrage,
    fit_llo,
    log_score,
    naive_pmf,
    outcome_bin,
    repair,
    rps,
    survival_to_pmf,
)

__all__ = [
    "apply_llo", "bands", "fee", "fee_net_arbitrage", "fit_llo", "log_score",
    "naive_pmf", "outcome_bin", "repair", "rps", "survival_to_pmf",
]
