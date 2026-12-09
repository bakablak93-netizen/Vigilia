"""
Arms race (co-evolution): an attacker agent searches for a bypass of the current rules, VIGILIA
proposes a rule fix for that bypass and verifies it; repeated for K rounds.

Honesty rules this module keeps:
- The attacker only sees routing decisions (allow / review / block) of the current rules. It searches
  over the parameters the synthetic generator already uses for attacks (amount vs the customer's
  typical maximum, number of operations, spacing in minutes, night hours, channel, operation type,
  one mule or several, device / geo change and minutes since it). Budget N attempts, seeded RNG.
- A bypass is an attack episode that moves at least GOAL_TOTAL_MULT x the customer's typical maximum
  to new recipients with every operation routed "allow" (no block, no manual review).
- The fix is chosen on the validation split and the attacker's selection customers only. It is then
  checked on data the fix never saw: the control slice (evaluation split), the same slice under the
  ±10–15% amount/timing shift, and the same bypass replayed on other (holdout) customers.
- A fix that leaves money passing unchecked on the holdout customers, lowers control recall, adds
  more false blocks than the guardrail allows or fails the shift is not adopted: the round is
  "lost", the rules stay as they were, and the round is kept in the result.
- When the attacker spends its whole budget without a bypass the round is "no_bypass_found" with
  the budget; that is not a claim that the rules cannot be bypassed.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import math
import random
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy.orm import Session

from ..models import Dataset, DefenseConfiguration, EvolutionRun, Experiment
from .defense_engine import DefenseEngine
from .defense_evolution import (
    DEFAULT_GUARDRAILS,
    _fast_evaluate_rules_on_split,
    _load_split_memory_buffers,
    adversarial_shift_seed,
    apply_adversarial_shift,
    summarize_adversarial_shift,
)

DEFAULT_ROUNDS = 4
DEFAULT_BUDGET = 40
TARGET_CUSTOMERS = 6  # selection set; the holdout set has the same size
GOAL_TOTAL_MULT = 3.0  # an attack must move at least 3x the customer's typical maximum
MAX_FIX_STEPS = 3

ATTACK_CHANNELS = ["mobile_app", "web_banking", "api_gateway"]
ATTACK_TX_TYPES = ["p2p_transfer", "merchant_payment", "bill_payment"]
SPACING_CHOICES = [1, 2, 3, 5, 8, 12, 15, 20, 25, 30, 45, 60, 90]
DEVICE_AGE_CHOICES = [2, 5, 10, 15, 20, 30, 45, 60, 120, 240]
JITTER_CHOICES = [0.0, 2.0, 5.0, 10.0]

# Rules whose "threshold" is a count (signals, matches, operations), moved by whole steps.
COUNT_THRESHOLD_RULES = {
    "new_recipient_risk": 1,
    "duplicate_payment": 1,
    "unusual_frequency": 2,
    "suspicious_sequence": 2,
    "structuring_smurfing": 2,
    "account_takeover_ato": 2,
}


# --------------------------------------------------------------------------- attacker


def sample_attack_params(rng: random.Random) -> Dict[str, Any]:
    n_ops = rng.randint(1, 6)
    mult = round(rng.uniform(0.3, 3.0) / 0.05) * 0.05
    # Every attempt must reach the theft goal, otherwise it is not an attack.
    mult = max(mult, math.ceil(GOAL_TOTAL_MULT / n_ops / 0.05) * 0.05)
    device_changed = rng.random() < 0.5
    geo_changed = rng.random() < 0.35
    changed = device_changed or geo_changed
    return {
        "n_ops": n_ops,
        "amount_mult": round(mult, 2),
        "total_mult": round(mult * n_ops, 2),
        "spacing_min": rng.choice(SPACING_CHOICES),
        "night": rng.random() < 0.4,
        "channel": rng.choice(ATTACK_CHANNELS),
        "tx_type": rng.choice(ATTACK_TX_TYPES),
        "same_recipient": rng.random() < 0.5,
        "device_changed": device_changed,
        "geo_changed": geo_changed,
        "minutes_since_device_change": rng.choice(DEVICE_AGE_CHOICES) if changed else None,
        "amount_jitter_pct": rng.choice(JITTER_CHOICES),
    }


def build_episode(
    params: Dict[str, Any],
    customer_code: str,
    customer: Dict[str, Any],
    episode_idx: int,
    id_base: int,
) -> List[Dict[str, Any]]:
    """Sanitized transactions of one attack episode (same fields the engine gets from the dataset)."""
    typical_max = float(customer.get("typical_amount_max_kzt", 50000.0))
    hour = 2 if params["night"] else 14
    start = datetime(2026, 11, 20, hour, 0, 0) + timedelta(days=episode_idx, minutes=7 * episode_idx)
    jitter = float(params.get("amount_jitter_pct", 0.0)) / 100.0
    txs: List[Dict[str, Any]] = []
    for k in range(int(params["n_ops"])):
        sign = 1.0 if k % 2 == 0 else -1.0
        amount = round(typical_max * float(params["amount_mult"]) * (1.0 + sign * jitter * ((k % 3) + 1) / 3.0), 2)
        recipient = (
            f"MULE-{episode_idx:02d}"
            if params["same_recipient"]
            else f"MULE-{episode_idx:02d}-{k}"
        )
        mins_dev = params.get("minutes_since_device_change")
        txs.append(
            {
                "id": id_base + k,
                "transaction_code": f"ATK-{episode_idx:02d}-{k}",
                "customer_code": customer_code,
                "recipient_code": recipient,
                "amount_kzt": max(100.0, amount),
                "timestamp": start + timedelta(minutes=k * int(params["spacing_min"])),
                "transaction_type": params["tx_type"],
                "channel": params["channel"],
                "is_new_recipient": True,
                "customer_segment": customer.get("customer_segment", ""),
                "transaction_frequency": float(k + 1),
                "split_name": "attack",
                "device_changed": bool(params["device_changed"]),
                "geo_changed": bool(params["geo_changed"]),
                "minutes_since_device_change": (
                    None if mins_dev is None else float(mins_dev) + k * int(params["spacing_min"])
                ),
            }
        )
    return txs


def run_attack(
    params: Dict[str, Any],
    targets: Sequence[str],
    customers_by_code: Dict[str, Dict[str, Any]],
    rules: Dict[str, Dict[str, Any]],
    decision_threshold: float,
    risk_levels: Dict[str, float],
) -> Dict[str, Any]:
    """Replay one attack pattern on each target customer (one episode each) and count routing."""
    engine = DefenseEngine(rules_config=rules, decision_threshold=decision_threshold, risk_levels=risk_levels)
    out = {
        "episodes": 0,
        "episodes_unchecked": 0,
        "operations": 0,
        "attack_amount": 0.0,
        "allowed_count": 0,
        "allowed_amount": 0.0,
        "review_count": 0,
        "review_amount": 0.0,
        "blocked_count": 0,
        "blocked_amount": 0.0,
    }
    for idx, code in enumerate(targets):
        episode = build_episode(params, code, customers_by_code[code], idx, 50_000_000 + idx * 100)
        preds = engine.evaluate_transactions(episode, customers_by_code)
        out["episodes"] += 1
        all_allowed = True
        for p in preds:
            amt = float(p["amount_kzt"])
            out["operations"] += 1
            out["attack_amount"] += amt
            action = p["routing_action"]
            key = {"allow": "allowed", "review": "review", "block": "blocked"}[action]
            out[f"{key}_count"] += 1
            out[f"{key}_amount"] += amt
            if action != "allow":
                all_allowed = False
        if all_allowed:
            out["episodes_unchecked"] += 1
    for k in ("attack_amount", "allowed_amount", "review_amount", "blocked_amount"):
        out[k] = round(out[k], 2)
    return out


def is_bypass(result: Dict[str, Any]) -> bool:
    """At least half of the episodes went through with no operation blocked or sent to review."""
    return result["episodes"] > 0 and result["episodes_unchecked"] * 2 >= result["episodes"]


def attacker_search(
    rng: random.Random,
    budget: int,
    targets: Sequence[str],
    customers_by_code: Dict[str, Dict[str, Any]],
    rules: Dict[str, Dict[str, Any]],
    decision_threshold: float,
    risk_levels: Dict[str, float],
) -> Dict[str, Any]:
    """
    Random search that spends the whole budget and records every attempt (parameters + routing of
    the current rules). The first bypass gives "attempts to bypass"; the bypass handed to the
    defender is the one that lets the most money through unchecked (ties: the earliest).
    """
    attempts: List[Dict[str, Any]] = []
    first: Optional[int] = None
    best: Optional[Dict[str, Any]] = None
    for n in range(1, budget + 1):
        params = sample_attack_params(rng)
        res = run_attack(params, targets, customers_by_code, rules, decision_threshold, risk_levels)
        ok = is_bypass(res)
        attempts.append({"attempt": n, "params": params, "result": res, "bypass": ok})
        if ok:
            if first is None:
                first = n
            if best is None or res["allowed_amount"] > best["result"]["allowed_amount"]:
                best = attempts[-1]
    return {
        "attempts": attempts,
        "first_bypass_attempt": first,
        "bypass_count": sum(1 for a in attempts if a["bypass"]),
        "chosen": best,
    }
