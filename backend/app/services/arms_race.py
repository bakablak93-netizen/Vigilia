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

from ..models import ArmsRace, Dataset, DefenseConfiguration, EvolutionRun, Experiment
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


def compute_fix_lifetimes(rounds: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    For every adopted fix: how many following rounds in a row the attacker found no bypass against
    rules that include it. The first later round with a bypass breaks it. If the race stops first,
    the lifetime is a lower bound ("held >= M rounds, race stopped"), never "forever".
    """
    out: List[Dict[str, Any]] = []
    for i, rd in enumerate(rounds):
        if rd.get("outcome") != "defended":
            continue
        held = 0
        broken_in: Optional[int] = None
        broken_attempt: Optional[int] = None
        for later in rounds[i + 1 :]:
            if later.get("first_bypass_attempt") is not None:
                broken_in = int(later["round"])
                broken_attempt = int(later["first_bypass_attempt"])
                break
            held += 1
        out.append(
            {
                "fix_round": int(rd["round"]),
                "held_rounds": held,
                "censored": broken_in is None,
                "broken_in_round": broken_in,
                "broken_at_attempt": broken_attempt,
            }
        )
    return out


HEATMAP_MIN_ATTEMPTS = 5

HEATMAP_DIMENSIONS: List[Tuple[str, List[str]]] = [
    ("time_of_day", ["day", "night"]),
    ("amount_mult", ["lt_0_75", "0_75_1_5", "1_5_3", "ge_3"]),
    ("n_ops", ["1", "2_3", "4_6"]),
    ("spacing_min", ["le_5", "6_20", "gt_20"]),
    ("device_or_geo_change", ["no", "yes"]),
    ("channel", list(ATTACK_CHANNELS)),
]


def _heatmap_bin(dim: str, p: Dict[str, Any]) -> str:
    if dim == "time_of_day":
        return "night" if p["night"] else "day"
    if dim == "amount_mult":
        m = float(p["amount_mult"])
        return "lt_0_75" if m < 0.75 else "0_75_1_5" if m < 1.5 else "1_5_3" if m < 3.0 else "ge_3"
    if dim == "n_ops":
        n = int(p["n_ops"])
        return "1" if n == 1 else "2_3" if n <= 3 else "4_6"
    if dim == "spacing_min":
        s = int(p["spacing_min"])
        return "le_5" if s <= 5 else "6_20" if s <= 20 else "gt_20"
    if dim == "device_or_geo_change":
        return "yes" if (p["device_changed"] or p["geo_changed"]) else "no"
    return str(p["channel"])


def build_heatmap(rounds: Sequence[Dict[str, Any]], min_attempts: int = HEATMAP_MIN_ATTEMPTS) -> Dict[str, Any]:
    """Bypass share per parameter bin over every attempt of every round; thin cells are marked, not coloured."""
    cells: Dict[Tuple[str, str], Dict[str, int]] = {
        (d, b): {"attempts": 0, "bypasses": 0} for d, bins in HEATMAP_DIMENSIONS for b in bins
    }
    total = 0
    for rd in rounds:
        for a in rd.get("attempts") or []:
            total += 1
            for d, _bins in HEATMAP_DIMENSIONS:
                c = cells[(d, _heatmap_bin(d, a["params"]))]
                c["attempts"] += 1
                c["bypasses"] += 1 if a["bypass"] else 0
    rows = []
    for d, bins in HEATMAP_DIMENSIONS:
        row = []
        for b in bins:
            c = cells[(d, b)]
            enough = c["attempts"] >= min_attempts
            row.append(
                {
                    "bin": b,
                    "attempts": c["attempts"],
                    "bypasses": c["bypasses"],
                    "share": round(c["bypasses"] / c["attempts"], 4) if enough else None,
                    "low_data": not enough,
                }
            )
        rows.append({"dimension": d, "cells": row})
    return {"total_attempts": total, "min_attempts": min_attempts, "rows": rows}


def top_heatmap_cells(heatmap: Dict[str, Any], n: int = 3) -> List[Dict[str, Any]]:
    flat = [
        {"dimension": r["dimension"], **c}
        for r in heatmap["rows"]
        for c in r["cells"]
        if not c["low_data"]
    ]
    flat.sort(key=lambda c: (-c["share"], -c["attempts"]))
    return flat[:n]


# --------------------------------------------------------------------------- defender


def _candidate_moves(rules: Dict[str, Dict[str, Any]], decision_threshold: float) -> List[Dict[str, Any]]:
    """Every single parameter change that makes the rules more sensitive, in bounded steps."""
    moves: List[Dict[str, Any]] = []
    for rule, cfg in rules.items():
        if not cfg.get("enabled", False):
            continue
        for param, value in cfg.items():
            if param in ("enabled", "description") or not isinstance(value, (int, float)) or isinstance(value, bool):
                continue
            v = float(value)
            news: List[float] = []
            if param == "threshold":
                if rule in COUNT_THRESHOLD_RULES:
                    floor = COUNT_THRESHOLD_RULES[rule]
                    news = [v - 1.0] if v - 1.0 >= floor else []
                else:
                    news = [round(v * f, 2) for f in (0.9, 0.8, 0.7)]
            elif param == "weight":
                news = [v + d for d in (4.0, 8.0, 12.0)]
            elif param == "window_minutes":
                news = [float(round(v * f)) for f in (1.5, 2.0, 3.0)]
            elif param == "context_amount_ratio":
                news = [round(v * f, 2) for f in (0.9, 0.8, 0.7)]
            elif param == "min_amount_kzt":
                news = [round(v * 0.5, 2)]
            elif param == "amount_tolerance_pct":
                news = [round(v * 2.0, 4)]
            elif param == "night_bonus":
                news = [v + 6.0]
            for nv in news:
                if nv != v:
                    moves.append({"rule": rule, "param": param, "old": v, "new": nv})
    for d in (5.0, 10.0):
        moves.append({"rule": "decision_threshold", "param": "decision_threshold", "old": decision_threshold, "new": decision_threshold - d})
    return moves


def _apply_move(rules: Dict[str, Dict[str, Any]], thr: float, move: Dict[str, Any]) -> Tuple[Dict[str, Dict[str, Any]], float]:
    new_rules = deepcopy(rules)
    if move["rule"] == "decision_threshold":
        return new_rules, float(move["new"])
    old = new_rules[move["rule"]][move["param"]]
    new_rules[move["rule"]][move["param"]] = int(move["new"]) if isinstance(old, int) and float(move["new"]).is_integer() else move["new"]
    return new_rules, thr


def _brief_metrics(m: Dict[str, Any]) -> Dict[str, Any]:
    keys = [
        "total_transactions",
        "actual_risk_events",
        "true_positives",
        "false_negatives",
        "false_positives",
        "recall",
        "false_positive_rate",
        "prevented_fraud_amount",
        "review_fraud_count",
        "review_fraud_amount",
        "allowed_fraud_count",
        "allowed_fraud_amount",
        "false_decline_amount",
        "review_queue_count",
    ]
    return {k: m.get(k) for k in keys}


def defender_propose(
    params: Dict[str, Any],
    targets: Sequence[str],
    customers_by_code: Dict[str, Dict[str, Any]],
    rules: Dict[str, Dict[str, Any]],
    thr: float,
    risk_levels: Dict[str, float],
    val_buf: Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[int, Dict[str, Any]]],
    guardrails: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Greedy search (up to MAX_FIX_STEPS parameter changes) for a fix that stops the bypass on the
    selection customers without exceeding the false-block guardrail or losing recall on the
    validation split. Never looks at the control slice.
    """
    val_txs, val_cust, val_gt = val_buf
    base_val = _fast_evaluate_rules_on_split(val_txs, val_cust, val_gt, rules, thr, risk_levels)["metrics"]
    max_fp_inc = int(guardrails.get("max_fp_increase", 8))

    cur_rules, cur_thr = deepcopy(rules), float(thr)
    cur_allowed = run_attack(params, targets, customers_by_code, cur_rules, cur_thr, risk_levels)["allowed_amount"]
    changes: List[Dict[str, Any]] = []
    tried = 0
    for _ in range(MAX_FIX_STEPS):
        scored: List[Tuple[float, Dict[str, Any], Dict[str, Dict[str, Any]], float]] = []
        for mv in _candidate_moves(cur_rules, cur_thr):
            r2, t2 = _apply_move(cur_rules, cur_thr, mv)
            tried += 1
            allowed = run_attack(params, targets, customers_by_code, r2, t2, risk_levels)["allowed_amount"]
            if allowed < cur_allowed - 0.01:
                scored.append((allowed, mv, r2, t2))
        if not scored:
            break
        scored.sort(key=lambda s: s[0])
        best = None
        for allowed, mv, r2, t2 in scored[:12]:
            vm = _fast_evaluate_rules_on_split(val_txs, val_cust, val_gt, r2, t2, risk_levels)["metrics"]
            fp_inc = int(vm["false_positives"]) - int(base_val["false_positives"])
            rec_drop = float(base_val["recall"]) - float(vm["recall"])
            if fp_inc > max_fp_inc or rec_drop > 1e-9:
                continue
            key = (round(allowed, 2), fp_inc)
            if best is None or key < best[0]:
                best = (key, mv, r2, t2, vm)
        if best is None:
            break
        _, mv, cur_rules, cur_thr, _vm = best
        changes.append(mv)
        cur_allowed = best[0][0]
        if cur_allowed <= 0.0:
            break

    val_after = _fast_evaluate_rules_on_split(val_txs, val_cust, val_gt, cur_rules, cur_thr, risk_levels)["metrics"]
    return {
        "changes": changes,
        "rules": cur_rules,
        "decision_threshold": cur_thr,
        "selection_allowed_amount_after": round(cur_allowed, 2),
        "candidates_tried": tried,
        "validation": {
            "scope": {
                "split_name": "validation",
                "transaction_count": int(base_val["total_transactions"]),
                "actual_risk_events": int(base_val["actual_risk_events"]),
            },
            "before": _brief_metrics(base_val),
            "after": _brief_metrics(val_after),
        },
    }


def verify_fix(
    params: Dict[str, Any],
    holdout: Sequence[str],
    customers_by_code: Dict[str, Dict[str, Any]],
    cur: Tuple[Dict[str, Dict[str, Any]], float],
    cand: Tuple[Dict[str, Dict[str, Any]], float],
    risk_levels: Dict[str, float],
    ctrl_buf: Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[int, Dict[str, Any]]],
    shift_seed: int,
    guardrails: Dict[str, Any],
) -> Dict[str, Any]:
    """Check a proposed fix on data it was not chosen on. Returns the decision and every number."""
    ctrl_txs, ctrl_cust, ctrl_gt = ctrl_buf
    base_m = _fast_evaluate_rules_on_split(ctrl_txs, ctrl_cust, ctrl_gt, cur[0], cur[1], risk_levels)["metrics"]
    cand_m = _fast_evaluate_rules_on_split(ctrl_txs, ctrl_cust, ctrl_gt, cand[0], cand[1], risk_levels)["metrics"]
    shifted = apply_adversarial_shift(ctrl_txs, seed=shift_seed)
    base_sh = _fast_evaluate_rules_on_split(shifted, ctrl_cust, ctrl_gt, cur[0], cur[1], risk_levels)["metrics"]
    cand_sh = _fast_evaluate_rules_on_split(shifted, ctrl_cust, ctrl_gt, cand[0], cand[1], risk_levels)["metrics"]
    shift = summarize_adversarial_shift(cand_m, cand_sh, base_sh, guardrails, tx_count=len(shifted), seed=shift_seed)

    hold_before = run_attack(params, holdout, customers_by_code, cur[0], cur[1], risk_levels)
    hold_after = run_attack(params, holdout, customers_by_code, cand[0], cand[1], risk_levels)

    fp_inc = int(cand_m["false_positives"]) - int(base_m["false_positives"])
    reasons: List[str] = []
    if hold_after["allowed_amount"] > 0.0:
        reasons.append("bypass_still_open")
    if float(cand_m["recall"]) < float(base_m["recall"]) - 1e-9:
        reasons.append("control_recall_drop")
    if fp_inc > int(guardrails.get("max_fp_increase", 8)) or float(cand_m["false_positive_rate"]) > float(
        guardrails.get("max_fpr", 0.025)
    ):
        reasons.append("false_blocks_over_limit")
    if not shift.get("passed"):
        reasons.append("shift_unstable")

    return {
        "accepted": not reasons,
        "reasons": reasons,
        "control": {
            "scope": {
                "split_name": "evaluation",
                "transaction_count": int(base_m["total_transactions"]),
                "actual_risk_events": int(base_m["actual_risk_events"]),
            },
            "before": _brief_metrics(base_m),
            "after": _brief_metrics(cand_m),
            "false_blocks_delta": fp_inc,
        },
        "shift": {
            "scope": {
                "split_name": "evaluation",
                "transaction_count": len(shifted),
                "actual_risk_events": int(cand_sh["actual_risk_events"]),
                "range": "±10–15%",
                "seed": shift_seed,
            },
            "passed": bool(shift.get("passed")),
            "before": _brief_metrics(base_sh),
            "after": _brief_metrics(cand_sh),
            "recall_delta_vs_clean": shift.get("recall_delta_vs_clean"),
            "fpr_delta_vs_clean": shift.get("fpr_delta_vs_clean"),
        },
        "holdout_attack": {"before": hold_before, "after": hold_after},
    }


# --------------------------------------------------------------------------- orchestration


def _pick_targets(customer_codes: Sequence[str], seed: int) -> Tuple[List[str], List[str]]:
    rng = random.Random(seed * 7919 + 17)
    pool = sorted(customer_codes)
    picked = rng.sample(pool, min(len(pool), TARGET_CUSTOMERS * 2))
    half = len(picked) // 2
    return sorted(picked[:half]), sorted(picked[half:])


def _round_seed(seed: int, round_no: int) -> int:
    return seed * 1000 + round_no


def start_rules_for_run(db: Session, evo_run: EvolutionRun) -> Tuple[DefenseConfiguration, str]:
    """The rules VIGILIA adopted: the candidate when its verdict is 'improved', otherwise the base."""
    if evo_run.verdict == "improved" and evo_run.candidate_config_id:
        cfg = db.query(DefenseConfiguration).filter(DefenseConfiguration.id == evo_run.candidate_config_id).first()
        if cfg:
            return cfg, "adopted_candidate"
    cfg = db.query(DefenseConfiguration).filter(DefenseConfiguration.id == evo_run.baseline_config_id).first()
    return cfg, "candidate_not_adopted"


def compute_arms_race(
    db: Session,
    evo_run: EvolutionRun,
    rounds: int = DEFAULT_ROUNDS,
    budget: int = DEFAULT_BUDGET,
    seed: Optional[int] = None,
) -> Dict[str, Any]:
    """Pure computation (no writes). Same inputs and seed give the same result."""
    t0 = time.perf_counter()
    base_exp = db.query(Experiment).filter(Experiment.id == evo_run.baseline_experiment_id).first()
    if base_exp is None:
        raise ValueError("baseline experiment of the evolution run not found")
    dataset = db.query(Dataset).filter(Dataset.id == base_exp.dataset_id).first()
    start_cfg, start_reason = start_rules_for_run(db, evo_run)
    if start_cfg is None:
        raise ValueError("defense configuration of the evolution run not found")
    seed = int(dataset.seed if seed is None else seed)
    guardrails = {**DEFAULT_GUARDRAILS, **(evo_run.guardrails_json or {})}
    risk_levels = deepcopy(start_cfg.risk_levels_json)

    val_buf = _load_split_memory_buffers(db, dataset.id, "validation")
    ctrl_buf = _load_split_memory_buffers(db, dataset.id, "evaluation")
    customers_by_code = val_buf[1]
    selection, holdout = _pick_targets(list(customers_by_code.keys()), seed)
    shift_seed = adversarial_shift_seed(dataset)

    rules = deepcopy(start_cfg.rules_config_json)
    thr = float(start_cfg.decision_threshold)
    out_rounds: List[Dict[str, Any]] = []
    for r in range(1, int(rounds) + 1):
        rng = random.Random(_round_seed(seed, r))
        search = attacker_search(rng, int(budget), selection, customers_by_code, rules, thr, risk_levels)
        chosen = search["chosen"]
        rd: Dict[str, Any] = {
            "round": r,
            "seed": _round_seed(seed, r),
            "budget": int(budget),
            "first_bypass_attempt": search["first_bypass_attempt"],
            "bypass_count": search["bypass_count"],
            "attempts": search["attempts"],
            "rules_before": {"rules_config": deepcopy(rules), "decision_threshold": thr},
            "attack_scope": {
                "customers": len(selection),
                "episodes": len(selection),
                "goal_total_mult": GOAL_TOTAL_MULT,
            },
        }
        if chosen is None:
            rd.update({"outcome": "no_bypass_found", "chosen_attempt": None, "bypass": None, "attack": None, "defense": None})
            out_rounds.append(rd)
            continue
        params, attack_res = chosen["params"], chosen["result"]
        rd["chosen_attempt"] = chosen["attempt"]
        rd["bypass"] = params
        rd["attack"] = attack_res
        proposal = defender_propose(params, selection, customers_by_code, rules, thr, risk_levels, val_buf, guardrails)
        defense: Dict[str, Any] = {
            "changes": proposal["changes"],
            "candidates_tried": proposal["candidates_tried"],
            "selection_allowed_amount_after": proposal["selection_allowed_amount_after"],
            "validation": proposal["validation"],
        }
        if not proposal["changes"]:
            defense.update({"accepted": False, "reasons": ["no_candidate"], "verification": None})
        else:
            ver = verify_fix(
                params,
                holdout,
                customers_by_code,
                (rules, thr),
                (proposal["rules"], proposal["decision_threshold"]),
                risk_levels,
                ctrl_buf,
                shift_seed,
                guardrails,
            )
            defense.update({"accepted": ver["accepted"], "reasons": ver["reasons"], "verification": ver})
            if ver["accepted"]:
                rules, thr = proposal["rules"], float(proposal["decision_threshold"])
        rd["defense"] = defense
        rd["outcome"] = "defended" if defense["accepted"] else "lost"
        out_rounds.append(rd)

    ctrl_final = _fast_evaluate_rules_on_split(ctrl_buf[0], ctrl_buf[1], ctrl_buf[2], rules, thr, risk_levels)["metrics"]
    ctrl_start = _fast_evaluate_rules_on_split(
        ctrl_buf[0], ctrl_buf[1], ctrl_buf[2], start_cfg.rules_config_json, start_cfg.decision_threshold, risk_levels
    )["metrics"]
    lifetimes = compute_fix_lifetimes(out_rounds)
    heatmap = build_heatmap(out_rounds)
    summary = {
        "rounds": len(out_rounds),
        "defended": sum(1 for x in out_rounds if x["outcome"] == "defended"),
        "lost": sum(1 for x in out_rounds if x["outcome"] == "lost"),
        "no_bypass_found": sum(1 for x in out_rounds if x["outcome"] == "no_bypass_found"),
        "control_scope": {
            "split_name": "evaluation",
            "transaction_count": int(ctrl_start["total_transactions"]),
            "actual_risk_events": int(ctrl_start["actual_risk_events"]),
        },
        "control_start": _brief_metrics(ctrl_start),
        "control_final": _brief_metrics(ctrl_final),
        "fix_lifetimes": lifetimes,
        "heatmap": heatmap,
        "heatmap_top": top_heatmap_cells(heatmap),
    }
    return {
        "seed": seed,
        "rounds_requested": int(rounds),
        "budget": int(budget),
        "start_config_id": start_cfg.id,
        "start_config_label": start_cfg.version,
        "start_reason": start_reason,
        "dataset_id": dataset.id,
        "selection_customers": selection,
        "holdout_customers": holdout,
        "guardrails": {k: guardrails[k] for k in ("max_fp_increase", "max_fpr", "max_shift_recall_drop", "max_shift_fpr_increase")},
        "rounds": out_rounds,
        "summary": summary,
        "final_rules": {"rules_config": rules, "decision_threshold": thr},
        "duration_ms": int((time.perf_counter() - t0) * 1000),
    }


def run_arms_race(
    db: Session,
    evo_run: EvolutionRun,
    rounds: int = DEFAULT_ROUNDS,
    budget: int = DEFAULT_BUDGET,
    seed: Optional[int] = None,
) -> ArmsRace:
    res = compute_arms_race(db, evo_run, rounds=rounds, budget=budget, seed=seed)
    race = ArmsRace(
        evolution_run_id=evo_run.id,
        dataset_id=res["dataset_id"],
        start_config_id=res["start_config_id"],
        start_config_label=res["start_config_label"],
        start_reason=res["start_reason"],
        seed=res["seed"],
        rounds_requested=res["rounds_requested"],
        budget=res["budget"],
        status="completed",
        precomputed=False,
        duration_ms=res["duration_ms"],
        summary_json=res["summary"],
        rounds_json=res["rounds"],
        details_json={
            "selection_customers": res["selection_customers"],
            "holdout_customers": res["holdout_customers"],
            "guardrails": res["guardrails"],
            "final_rules": res["final_rules"],
        },
    )
    db.add(race)
    db.commit()
    db.refresh(race)
    return race


def race_to_dict(race: ArmsRace, include_rounds: bool = True) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "id": race.id,
        "evolution_run_id": race.evolution_run_id,
        "dataset_id": race.dataset_id,
        "start_config_id": race.start_config_id,
        "start_config_label": race.start_config_label,
        "start_reason": race.start_reason,
        "seed": race.seed,
        "rounds_requested": race.rounds_requested,
        "budget": race.budget,
        "status": race.status,
        "precomputed": bool(race.precomputed),
        "duration_ms": race.duration_ms,
        "created_at": race.created_at.isoformat() if race.created_at else None,
        "summary": race.summary_json,
        "details": race.details_json,
    }
    if include_rounds:
        out["rounds"] = race.rounds_json
    else:
        out["summary"] = {k: v for k, v in (race.summary_json or {}).items() if k != "heatmap"}
    return out
