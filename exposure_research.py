"""Aggregate a supplied options-chain snapshot under a stated positioning assumption."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from math import fsum, isfinite
from pathlib import Path

from point_in_time import csv_rows, utc_timestamp


COLUMNS = (
    "contract", "right", "strike", "expires_at", "multiplier", "open_interest",
    "oi_available_at", "greeks_available_at", "delta", "gamma", "vanna", "charm",
)


def _chain_as_of(payload, as_of, expiry_limit):
    latest = {}
    seen = set()
    identities = {}
    for line, row in csv_rows(payload, COLUMNS):
        try:
            contract, right = row["contract"].strip(), row["right"].strip().lower()
            expiry = utc_timestamp(row["expires_at"])
            strike = float(row["strike"])
            multiplier, interest = int(row["multiplier"]), int(row["open_interest"])
            open_interest_at = utc_timestamp(row["oi_available_at"])
            greeks_at = utc_timestamp(row["greeks_available_at"])
            delta, gamma, vanna, charm = (float(row[key]) for key in ("delta", "gamma", "vanna", "charm"))
            if (not contract or right not in ("call", "put") or not 0 < strike <= 10**12
                    or not 0 < multiplier <= 10**6 or not 0 <= interest <= 10**12
                    or not all(isfinite(value) and abs(value) <= 10**12
                               for value in (delta, gamma, vanna, charm))
                    or gamma < 0 or not -1 <= delta <= 1
                    or (right == "call" and delta < 0) or (right == "put" and delta > 0)):
                raise ValueError("Invalid contract identity, open interest, or long-option Greeks")
            if open_interest_at >= expiry or greeks_at >= expiry:
                raise ValueError("Snapshot availability must precede expiration")
            identity = (right, expiry, strike, multiplier)
            if identities.setdefault(contract, identity) != identity:
                raise ValueError("Contract revisions must preserve contract identity")
            visible_at = max(open_interest_at, greeks_at)
            key = (visible_at, greeks_at, open_interest_at)
            if (contract, key) in seen:
                raise ValueError("Duplicate publication for the same contract")
            seen.add((contract, key))
            if visible_at > as_of or expiry <= as_of or (expiry_limit is not None and expiry > expiry_limit):
                continue
            if contract not in latest or key > latest[contract][0]:
                latest[contract] = (key, identity, interest, (delta, gamma, vanna, charm))
        except (ValueError, OverflowError) as exc:
            raise ValueError(f"Chain CSV line {line}: {exc}") from exc
    return latest


def run_exposure(payload, *, underlying, source, as_of, spot, positioning,
                 expiry_limit=None, convergence_threshold=None):
    if not underlying.strip() or not source.strip():
        raise ValueError("Underlying and source are required")
    if positioning not in ("calls-long-puts-short", "calls-short-puts-long"):
        raise ValueError("Specify an explicit positioning assumption")
    if not isfinite(spot) or not 0 < spot <= 10**12:
        raise ValueError("Spot must be finite and positive")
    if convergence_threshold is not None and (
        not isfinite(convergence_threshold) or convergence_threshold < 0
    ):
        raise ValueError("Convergence threshold must be finite and nonnegative")
    cutoff = utc_timestamp(as_of)
    expiration = utc_timestamp(expiry_limit) if expiry_limit else None
    if expiration is not None and expiration <= cutoff:
        raise ValueError("Expiration limit must be after the snapshot cutoff")
    chain = _chain_as_of(payload, cutoff, expiration)
    if not chain:
        raise ValueError("No unexpired contracts had open interest and Greeks available by the cutoff")
    rows = defaultdict(list)
    weights = defaultdict(list)
    interest_publications, greek_publications = [], []
    for _, (publication, identity, open_interest, greeks) in sorted(chain.items()):
        _, greeks_at, interest_at = publication
        interest_publications.append(interest_at)
        greek_publications.append(greeks_at)
        right, _, strike, multiplier = identity
        delta, gamma, vanna, charm = greeks
        assumed_long = (right == "call") == (positioning == "calls-long-puts-short")
        units = open_interest * multiplier * (1 if assumed_long else -1)
        rows[strike].append((units * delta * spot, units * gamma * spot ** 2 / 100,
                             units * vanna * spot / 100, units * charm * spot))
        weights[right].append((strike, open_interest))
    keys = ("delta_dollars", "gamma_dollars_per_1pct_spot", "vanna_delta_dollars_per_iv_point",
            "charm_delta_dollars_per_elapsed_day")
    by_strike = [{"strike": strike, **dict(zip(keys, (fsum(values) for values in zip(*records))))}
                 for strike, records in sorted(rows.items())]
    centroids = {}
    for side in ("call", "put"):
        interest = sum(weight for _, weight in weights[side])
        centroids[side] = (fsum(strike * weight for strike, weight in weights[side]) / interest
                           if interest else None)
    call, put = centroids["call"], centroids["put"]
    gap = abs(call - put) if call is not None and put is not None else None
    return {
        "model": "signed-open-interest-exposure-v1",
        "underlying": underlying,
        "source": source,
        "input_sha256": sha256(payload).hexdigest(),
        "as_of": cutoff.isoformat(),
        "expiry_limit": expiration.isoformat() if expiration else None,
        "spot": spot,
        "positioning": positioning,
        "contract_count": len(chain),
        "open_interest_available_at_range": [min(interest_publications).isoformat(),
                                             max(interest_publications).isoformat()],
        "greeks_available_at_range": [min(greek_publications).isoformat(),
                                      max(greek_publications).isoformat()],
        "exposures": {key: fsum(strike[key] for strike in by_strike) for key in keys},
        "strike_exposures": by_strike,
        "oi_centroids": centroids,
        "centroid_gap": gap,
        "convergence_threshold": convergence_threshold,
        "within_convergence_threshold": gap <= convergence_threshold
        if gap is not None and convergence_threshold is not None else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("chain", type=Path)
    for field in ("underlying", "source", "as-of"):
        parser.add_argument(f"--{field}", required=True)
    parser.add_argument("--spot", type=float, required=True)
    parser.add_argument("--positioning", required=True,
                        choices=("calls-long-puts-short", "calls-short-puts-long"))
    parser.add_argument("--expiry-limit")
    parser.add_argument("--convergence-threshold", type=float)
    args = parser.parse_args()
    try:
        report = run_exposure(args.chain.read_bytes(), underlying=args.underlying, source=args.source,
                              as_of=args.as_of, spot=args.spot, positioning=args.positioning,
                              expiry_limit=args.expiry_limit,
                              convergence_threshold=args.convergence_threshold)
        print(json.dumps(report, indent=2, allow_nan=False))
    except (OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
