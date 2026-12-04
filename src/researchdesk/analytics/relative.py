"""Relative value against the company's own 5-year history (DESIGN.md 7.2, 7.3).

    value from P/E        = median year-end P/E        * current EPS
    value from P/B        = median year-end P/B        * current book value per share
    value from EV/EBITDA  = (median year-end EV/EBITDA * current EBITDA
                             - debt + cash - minority interest) / shares

Against peers (same fiscal year end, peers from data/curated/peers.csv):

    value from peer P/E   = median peer year-end P/E * current EPS     (and so on)

The relative value is the median of every method available, own and peer.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass


@dataclass(frozen=True)
class RelativeResult:
    by_method: dict[str, float]
    value_per_share: float | None
    basis: str


def own_history(items: dict[str, float], non_financial: bool) -> RelativeResult:
    """``items`` holds the named inputs produced by the inputs builder."""
    out: dict[str, float] = {}
    if "pe_median_5y" in items and items.get("eps_0", 0) > 0:
        out["pe"] = items["pe_median_5y"] * items["eps_0"]
    if "pb_median_5y" in items and items.get("bvps_0", 0) > 0:
        out["pb"] = items["pb_median_5y"] * items["bvps_0"]
    if non_financial and "ev_ebitda_median_5y" in items and items.get("ebitda_0", 0) > 0:
        equity = (items["ev_ebitda_median_5y"] * items["ebitda_0"] - items["debt"]
                  + items["cash"] - items.get("minority_interest", 0.0))
        out["ev_ebitda"] = equity / items["diluted_shares"]
    if not non_financial:
        out.pop("ev_ebitda", None)   # EV is meaningless for a bank (DESIGN.md 7.3)
    value = statistics.median(out.values()) if out else None
    return RelativeResult(out, value, "own 5-year history; no peer set on file")


def with_peers(own: RelativeResult, items: dict[str, float], peer_medians: dict[str, float],
               non_financial: bool, peers: list[str]) -> RelativeResult:
    """Add peer-median methods to the own-history result."""
    out = dict(own.by_method)
    if "pe" in peer_medians and items.get("eps_0", 0) > 0:
        out["peer_pe"] = peer_medians["pe"] * items["eps_0"]
    if "pb" in peer_medians and items.get("bvps_0", 0) > 0:
        out["peer_pb"] = peer_medians["pb"] * items["bvps_0"]
    if non_financial and "ev_ebitda" in peer_medians and items.get("ebitda_0", 0) > 0:
        equity = (peer_medians["ev_ebitda"] * items["ebitda_0"] - items["debt"]
                  + items["cash"] - items.get("minority_interest", 0.0))
        out["peer_ev_ebitda"] = equity / items["diluted_shares"]
    value = statistics.median(out.values()) if out else None
    basis = own.basis if not peers else f"own 5-year history and peers: {', '.join(peers)}"
    return RelativeResult(out, value, basis)
