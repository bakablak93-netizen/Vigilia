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


# --------------------------------------------------------------------------- rounds on a real run

from test_comparison_scope import client  # noqa: E402,F401  (fixture)


def _validated_run(client):
    from app.database import get_db
    from app.main import app
    from app.models import EvolutionRun

    ds = client.post(
        "/api/datasets/generate",
        json={"seed": 42, "transaction_count": 1000, "customer_count": 100, "risk_ratio": 0.05},
    ).json()
    cfg_id = [c for c in client.get("/api/defense/configurations").json() if c["is_baseline"]][0]["id"]
    exp = client.post(
        "/api/experiments", json={"dataset_id": ds["id"], "defense_config_id": cfg_id, "split_name": "all"}
    ).json()
    evo = client.post("/api/evolution/analyze", json={"experiment_id": exp["id"]}).json()
    val = client.post(
        "/api/evolution/validate", json={"evolution_run_id": evo["id"], "candidate_key": evo["selected_candidate_key"]}
    ).json()
    db = next(app.dependency_overrides[get_db]())
    return db, db.get(EvolutionRun, val["id"])


def _strip_timing(res):
    return {k: v for k, v in res.items() if k != "duration_ms"}


def test_rounds_are_deterministic_and_checked_on_the_control_slice(client):
    from app.services.arms_race import compute_arms_race

    db, run = _validated_run(client)
    a = compute_arms_race(db, run, rounds=3, budget=20)
    b = compute_arms_race(db, run, rounds=3, budget=20)
    assert _strip_timing(a) == _strip_timing(b)
    assert a["start_reason"] in ("adopted_candidate", "candidate_not_adopted")
    assert [r["round"] for r in a["rounds"]] == [1, 2, 3]
    for r in a["rounds"]:
        assert len(r["attempts"]) == 20
        if r["outcome"] == "no_bypass_found":
            assert r["first_bypass_attempt"] is None and r["defense"] is None
            continue
        assert r["attack"]["allowed_amount"] > 0
        ver = r["defense"]["verification"]
        if ver is not None:
            assert ver["control"]["scope"] == {"split_name": "evaluation", "transaction_count": 396, "actual_risk_events": 18}
            assert ver["shift"]["scope"]["transaction_count"] == 396
        assert (r["outcome"] == "defended") == r["defense"]["accepted"]
    db.close()


def test_regressing_fix_is_rejected_and_the_round_is_lost(client, monkeypatch):
    from copy import deepcopy

    from app.services import arms_race as ar

    db, run = _validated_run(client)
    start = ar.start_rules_for_run(db, run)[0]

    def regressing(params, targets, cust, rules, thr, risk_levels, val_buf, guardrails):
        return {
            "changes": [{"rule": "decision_threshold", "param": "decision_threshold", "old": thr, "new": 5.0}],
            "rules": deepcopy(rules),
            "decision_threshold": 5.0,  # blocks nearly everything: closes the bypass with mass false blocks
            "selection_allowed_amount_after": 0.0,
            "candidates_tried": 1,
            "validation": {},
        }

    monkeypatch.setattr(ar, "defender_propose", regressing)
    res = ar.compute_arms_race(db, run, rounds=3, budget=30)
    found = [r for r in res["rounds"] if r["outcome"] != "no_bypass_found"]
    assert found, "the attacker should find at least one bypass in 3x30 attempts on the demo data"
    for r in found:
        assert r["outcome"] == "lost"
        assert r["defense"]["accepted"] is False
        assert "false_blocks_over_limit" in r["defense"]["reasons"]
        assert r["defense"]["verification"]["control"]["false_blocks_delta"] > 8
    # Rejected fixes are never carried into the next round.
    for r in res["rounds"]:
        assert r["rules_before"]["decision_threshold"] == start.decision_threshold
    assert res["final_rules"]["decision_threshold"] == start.decision_threshold
    assert res["summary"]["defended"] == 0
    db.close()


def test_fix_lifetime_on_a_hand_made_example():
    from app.services.arms_race import compute_fix_lifetimes

    def rd(n, outcome, first):
        return {"round": n, "outcome": outcome, "first_bypass_attempt": first}

    rounds = [
        rd(1, "defended", 3),      # fix 1
        rd(2, "no_bypass_found", None),
        rd(3, "no_bypass_found", None),
        rd(4, "defended", 17),     # breaks fix 1 at attempt 17; fix 2
        rd(5, "lost", 2),          # breaks fix 2 immediately
        rd(6, "defended", 9),      # fix 3
        rd(7, "no_bypass_found", None),  # race stops: fix 3 is only a lower bound
    ]
    assert compute_fix_lifetimes(rounds) == [
        {"fix_round": 1, "held_rounds": 2, "censored": False, "broken_in_round": 4, "broken_at_attempt": 17},
        {"fix_round": 4, "held_rounds": 0, "censored": False, "broken_in_round": 5, "broken_at_attempt": 2},
        {"fix_round": 6, "held_rounds": 1, "censored": True, "broken_in_round": None, "broken_at_attempt": None},
    ]
    # A fix in the last round has held >= 0 rounds; lost rounds have no lifetime.
    assert compute_fix_lifetimes([rd(1, "lost", 1), rd(2, "defended", 4)]) == [
        {"fix_round": 2, "held_rounds": 0, "censored": True, "broken_in_round": None, "broken_at_attempt": None}
    ]


def test_heatmap_marks_thin_cells_instead_of_colouring_them():
    from app.services.arms_race import HEATMAP_MIN_ATTEMPTS, build_heatmap, top_heatmap_cells

    def att(night, ok, mult=1.0):
        return {
            "params": {
                "night": night, "amount_mult": mult, "n_ops": 3, "spacing_min": 30,
                "device_changed": False, "geo_changed": False, "channel": "web_banking",
            },
            "bypass": ok,
        }

    # 10 day attempts (4 bypasses), 2 night attempts (both bypasses): night is too thin to rate.
    attempts = [att(False, i < 4) for i in range(10)] + [att(True, True), att(True, True)]
    hm = build_heatmap([{"attempts": attempts[:6]}, {"attempts": attempts[6:]}])
    assert hm["total_attempts"] == 12 and hm["min_attempts"] == HEATMAP_MIN_ATTEMPTS
    tod = {c["bin"]: c for c in next(r for r in hm["rows"] if r["dimension"] == "time_of_day")["cells"]}
    assert tod["day"] == {"bin": "day", "attempts": 10, "bypasses": 4, "share": 0.4, "low_data": False}
    assert tod["night"]["low_data"] is True and tod["night"]["share"] is None
    assert tod["night"]["attempts"] == 2 and tod["night"]["bypasses"] == 2
    empty = {c["bin"]: c for c in next(r for r in hm["rows"] if r["dimension"] == "amount_mult")["cells"]}["ge_3"]
    assert empty["attempts"] == 0 and empty["share"] is None and empty["low_data"] is True
    # Thin cells never make the top list, however high their raw share.
    top = top_heatmap_cells(hm)
    assert all(not c["low_data"] for c in top)
    assert ("time_of_day", "night") not in [(c["dimension"], c["bin"]) for c in top]


def test_endpoints_run_read_list_and_stay_deterministic(client):
    db, run = _validated_run(client)
    db.close()
    body = {"evolution_run_id": run.id, "rounds": 4, "budget": 40}
    a = client.post("/api/arms-race", json=body)
    b = client.post("/api/arms-race", json=body)
    assert a.status_code == 201 and b.status_code == 201
    a, b = a.json(), b.json()
    assert a["id"] != b["id"]
    assert a["rounds"] == b["rounds"]
    assert {k: v for k, v in a["summary"].items()} == b["summary"]
    assert a["rounds_requested"] == 4 and a["budget"] == 40 and len(a["rounds"]) == 4
    assert a["summary"]["heatmap"]["total_attempts"] == 160
    assert a["precomputed"] is False

    other = client.post("/api/arms-race", json={**body, "seed": 7}).json()
    assert other["seed"] == 7 and other["rounds"] != a["rounds"]

    got = client.get(f"/api/arms-race/{a['id']}").json()
    assert got["rounds"] == a["rounds"] and got["summary"] == a["summary"]
    hist = client.get(f"/api/arms-race?evolution_run_id={run.id}").json()
    assert [h["id"] for h in hist] == [other["id"], b["id"], a["id"]]
    assert "rounds" not in hist[0] and "heatmap" not in hist[0]["summary"]
    assert client.get("/api/arms-race/999999").status_code == 404
    assert client.post("/api/arms-race", json={**body, "evolution_run_id": 999999}).status_code == 404
    assert client.post("/api/arms-race", json={**body, "budget": 1}).status_code == 422

    # Reset removes the races with everything else.
    assert client.post("/api/demo/reset").status_code in (200, 201)
    assert client.get("/api/arms-race").json() == []


def test_race_needs_a_verified_fix(client):
    ds = client.post(
        "/api/datasets/generate",
        json={"seed": 42, "transaction_count": 300, "customer_count": 40, "risk_ratio": 0.05},
    ).json()
    cfg_id = [c for c in client.get("/api/defense/configurations").json() if c["is_baseline"]][0]["id"]
    exp = client.post(
        "/api/experiments", json={"dataset_id": ds["id"], "defense_config_id": cfg_id, "split_name": "all"}
    ).json()
    evo = client.post("/api/evolution/analyze", json={"experiment_id": exp["id"]}).json()
    r = client.post("/api/arms-race", json={"evolution_run_id": evo["id"]})
    assert r.status_code == 409


def test_html_and_json_reports_carry_the_same_numbers(client):
    from app.services.arms_race_report import round_tone

    db, run = _validated_run(client)
    db.close()
    race = client.post("/api/arms-race", json={"evolution_run_id": run.id}).json()
    js = client.get(f"/api/arms-race/{race['id']}/export?format=json&lang=ru").json()
    assert js["report_type"] == "arms_race" and js["summary"]["rounds"] == 4
    for raw, row in zip(race["rounds"], js["rounds"]):
        assert row["outcome"] == raw["outcome"]
        assert row["first_bypass_attempt"] == raw["first_bypass_attempt"]
        assert row["attempts_recorded"] == raw["budget"]
        if raw["attack"]:
            assert row["attack"]["allowed_amount"] == raw["attack"]["allowed_amount"]
        if raw["outcome"] == "lost":
            assert row["tone"] == "red" and row["fix"]["accepted"] is False
        if raw["outcome"] == "no_bypass_found":
            assert row["tone"] == "neutral" and row["control"] is None
        ver = (raw["defense"] or {}).get("verification")
        if ver:
            assert row["control"]["scope"] == {"split_name": "evaluation", "transaction_count": 396, "actual_risk_events": 18}
            assert row["control"]["false_blocks_after"] == ver["control"]["after"]["false_positives"]
    assert js["heatmap"] == race["summary"]["heatmap"]
    assert [l["fix_round"] for l in js["fix_lifetimes"]] == [l["fix_round"] for l in race["summary"]["fix_lifetimes"]]

    for lang, needle, na in (("ru", "контрольный срез · 396 операций · 18 рискованных", "н/д"),
                             ("kk", "бақылау бөлігі · 396 операция · 18 қауіпті", "дерек жоқ"),
                             ("en", "held-out slice · 396 operations · 18 risky", "n/a")):
        doc = client.get(f"/api/arms-race/{race['id']}/export?format=html&lang={lang}").text
        assert f'<html lang="{lang}">' in doc
        if any(r["defense"] and r["defense"]["verification"] for r in race["rounds"]):
            assert needle in doc
        for low in ("неуязв", "invulnerable"):
            assert low not in doc.lower()
    # A lost round is red in the HTML, and a round without a bypass is never green.
    assert round_tone({"outcome": "lost"}) == "red"
    assert round_tone({"outcome": "no_bypass_found"}) == "neutral"
    assert round_tone({"outcome": "defended", "defense": {"verification": {"control": {"after": {"recall": 0.3}}}}}) == "amber"
    assert client.get("/api/arms-race/999999/export").status_code == 404


def test_html_report_marks_thin_cells_and_censored_lifetimes():
    from types import SimpleNamespace

    from app.services.arms_race_report import build_arms_race_html

    race = SimpleNamespace(
        id=1, evolution_run_id=1, start_config_label="Defense v1.1", start_reason="adopted_candidate", seed=42,
        rounds_requested=2, budget=10, duration_ms=500, precomputed=False, details_json={},
        rounds_json=[
            {"round": 1, "outcome": "defended", "budget": 10, "first_bypass_attempt": 3, "bypass_count": 2,
             "attempts": [], "bypass": {"n_ops": 2, "amount_mult": 1.5, "spacing_min": 30, "night": False, "channel": "web_banking"},
             "attack": {"allowed_amount": 1000.0, "episodes": 6, "operations": 12},
             "defense": {"changes": [], "accepted": True, "reasons": [], "verification": None}},
            {"round": 2, "outcome": "no_bypass_found", "budget": 10, "first_bypass_attempt": None, "bypass_count": 0,
             "attempts": [], "bypass": None, "attack": None, "defense": None},
        ],
        summary_json={
            "rounds": 2, "defended": 1, "lost": 0, "no_bypass_found": 1,
            "control_scope": {"split_name": "evaluation", "transaction_count": 396, "actual_risk_events": 18},
            "control_start": {"recall": None, "false_positives": 2}, "control_final": {"recall": 0.5, "false_positives": 2},
            "fix_lifetimes": [{"fix_round": 1, "held_rounds": 1, "censored": True, "broken_in_round": None, "broken_at_attempt": None}],
            "heatmap": {"total_attempts": 20, "min_attempts": 5, "rows": [
                {"dimension": "time_of_day", "cells": [
                    {"bin": "day", "attempts": 18, "bypasses": 0, "share": 0.0, "low_data": False},
                    {"bin": "night", "attempts": 2, "bypasses": 2, "share": None, "low_data": True}]}]},
            "heatmap_top": [],
        },
    )
    doc = build_arms_race_html(race, "ru")
    assert "<td class='low'>ночь<br><em>мало данных</em>" in doc
    assert "<td class='zero'>день<br>0%" in doc
    assert "rgba(239,68,68" not in doc  # nothing is painted as danger here
    assert "продержалась раундов: ≥ 1 (гонка остановлена)" in doc
    assert "выявление н/д → 50,0%" in doc  # a missing start value stays unavailable, not 0
    assert "обход не найден за 10 попыток" in doc
