"""Arms race (co-evolution): attacker search, rounds, fix lifetime, vulnerability heatmap."""

import random

from app.services.arms_race import (
    ATTACK_CHANNELS,
    ATTACK_TX_TYPES,
    GOAL_TOTAL_MULT,
    attacker_search,
    is_bypass,
    run_attack,
    sample_attack_params,
)
from app.services.defense_engine import DEFAULT_DECISION_THRESHOLD, DEFAULT_RISK_LEVELS, DEFAULT_RULES_CONFIG
from app.services.simulator import generate_synthetic_dataset


def _customers():
    customers, _ = generate_synthetic_dataset(transaction_count=200, customer_count=30, seed=7)
    return {
        c.customer_code: {
            "customer_type": c.customer_type,
            "customer_segment": c.customer_segment,
            "account_age_days": c.account_age_days,
            "typical_amount_min_kzt": c.typical_amount_min_kzt,
            "typical_amount_max_kzt": c.typical_amount_max_kzt,
            "avg_amount_kzt": c.avg_amount_kzt,
            "std_amount_kzt": c.std_amount_kzt,
        }
        for c in customers
    }


def _search(seed, budget=25):
    cust = _customers()
    targets = sorted(cust)[:6]
    return attacker_search(
        random.Random(seed), budget, targets, cust, DEFAULT_RULES_CONFIG, DEFAULT_DECISION_THRESHOLD, DEFAULT_RISK_LEVELS
    )


def test_attacker_is_deterministic_by_seed_and_records_every_attempt():
    a, b, c = _search(11), _search(11), _search(12)
    assert a == b
    assert [x["params"] for x in a["attempts"]] != [x["params"] for x in c["attempts"]]
    assert len(a["attempts"]) == 25
    assert [x["attempt"] for x in a["attempts"]] == list(range(1, 26))
    for x in a["attempts"]:
        r = x["result"]
        assert r["allowed_count"] + r["review_count"] + r["blocked_count"] == r["operations"]
        assert x["bypass"] == is_bypass(r)
    if a["first_bypass_attempt"] is not None:
        assert a["attempts"][a["first_bypass_attempt"] - 1]["bypass"]
        assert not any(x["bypass"] for x in a["attempts"][: a["first_bypass_attempt"] - 1])
        assert a["chosen"]["result"]["allowed_amount"] == max(
            x["result"]["allowed_amount"] for x in a["attempts"] if x["bypass"]
        )
    assert a["bypass_count"] == sum(1 for x in a["attempts"] if x["bypass"])


def test_attack_uses_only_generator_parameters_and_reaches_the_theft_goal():
    rng = random.Random(3)
    for _ in range(200):
        p = sample_attack_params(rng)
        assert p["channel"] in ATTACK_CHANNELS and p["tx_type"] in ATTACK_TX_TYPES
        assert 1 <= p["n_ops"] <= 6
        assert p["amount_mult"] * p["n_ops"] >= GOAL_TOTAL_MULT - 1e-9
        assert (p["minutes_since_device_change"] is None) == (not (p["device_changed"] or p["geo_changed"]))


def test_bypass_means_no_check_at_all():
    cust = _customers()
    targets = sorted(cust)[:4]
    loud = {
        "n_ops": 6, "amount_mult": 6.0, "total_mult": 36.0, "spacing_min": 1, "night": True,
        "channel": "api_gateway", "tx_type": "p2p_transfer", "same_recipient": True,
        "device_changed": True, "geo_changed": True, "minutes_since_device_change": 2, "amount_jitter_pct": 0.0,
    }
    res = run_attack(loud, targets, cust, DEFAULT_RULES_CONFIG, DEFAULT_DECISION_THRESHOLD, DEFAULT_RISK_LEVELS)
    assert res["episodes_unchecked"] == 0 and not is_bypass(res)
