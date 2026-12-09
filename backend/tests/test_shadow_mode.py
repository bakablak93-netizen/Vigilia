"""Shadow mode: both rule sets on a new stream, disagreements counted, verdict without any action."""

from app.services.defense_engine import (
    DEFAULT_DECISION_THRESHOLD,
    DEFAULT_RISK_LEVELS,
    DEFAULT_RULES_CONFIG,
)
from app.services.shadow_mode import build_stream, classify, run_shadow_decisions, summarize_decisions


def _op(n, old, new, amount, fraud):
    return {"n": n, "code": f"T{n}", "amount": amount, "fraud": fraud, "old": {"route": old}, "new": {"route": new}, "kind": classify(old, new)}


def _hand_ops():
    return [
        _op(1, "allow", "allow", 100.0, False),   # same
        _op(2, "block", "block", 900.0, True),    # same
        _op(3, "allow", "block", 500.0, True),    # new blocks, old passed: fraud intercepted
        _op(4, "review", "block", 300.0, False),  # new blocks, old passed (review): false block added
        _op(5, "block", "allow", 700.0, True),    # new passes, old blocked: fraud released
        _op(6, "block", "review", 200.0, False),  # new passes, old blocked: false block removed
        _op(7, "allow", "review", 50.0, False),   # review routing differs
        _op(8, "review", "allow", 80.0, True),    # review routing differs, fraud
    ]


def test_disagreement_counters_on_a_hand_made_example():
    s = summarize_decisions(_hand_ops())
    assert (s["operations"], s["same"], s["disagreements"]) == (8, 2, 6)
    k = s["kinds"]
    assert k["new_block_old_pass"] == {"count": 2, "amount": 800.0, "fraud_count": 1, "fraud_amount": 500.0, "legit_count": 1, "legit_amount": 300.0}
    assert k["new_pass_old_block"] == {"count": 2, "amount": 900.0, "fraud_count": 1, "fraud_amount": 700.0, "legit_count": 1, "legit_amount": 200.0}
    assert k["review_diff"] == {"count": 2, "amount": 130.0, "fraud_count": 1, "fraud_amount": 80.0, "legit_count": 1, "legit_amount": 50.0}
    assert s["intercepted_fraud_amount"] == 500.0 and s["added_false_block_amount"] == 300.0
    assert s["released_fraud_amount"] == 700.0 and s["removed_false_block_amount"] == 200.0
    assert s["fraud_operations"] == 4 and s["legit_operations"] == 4
    # old blocks fraud #2, #5 of 4 -> 50%; new blocks #2, #3 -> 50%
    assert s["old"]["recall"] == 0.5 and s["new"]["recall"] == 0.5
    assert s["old"]["false_blocks"] == 1 and s["old"]["false_block_amount"] == 200.0
    assert s["new"]["false_blocks"] == 1 and s["new"]["false_block_amount"] == 300.0
    assert summarize_decisions([])["old"]["recall"] is None  # no fraud in the stream -> unavailable, not 0


def test_stream_is_a_new_dataset_and_both_decisions_are_recorded():
    stream, cust, truth = build_stream(1042, transaction_count=400, customer_count=40)
    src, _, _ = build_stream(42, transaction_count=400, customer_count=40)
    assert [t["amount_kzt"] for t in stream] != [t["amount_kzt"] for t in src]
    assert all("ground_truth_label" not in t and "scenario_type" not in t for t in stream)
    cfg = {"rules_config": DEFAULT_RULES_CONFIG, "decision_threshold": DEFAULT_DECISION_THRESHOLD, "risk_levels": DEFAULT_RISK_LEVELS}
    stricter = {**cfg, "decision_threshold": 30.0}
    ops = run_shadow_decisions(stream, cust, truth, cfg, stricter)
    assert len(ops) == 400 and [o["n"] for o in ops] == list(range(1, 401))
    assert all(o["old"]["route"] in ("allow", "review", "block") and o["new"]["route"] in ("allow", "review", "block") for o in ops)
    assert all(o["kind"] == classify(o["old"]["route"], o["new"]["route"]) for o in ops)
    # A lower block threshold can only add blocks, never release one.
    s = summarize_decisions(ops)
    assert s["kinds"]["new_pass_old_block"]["count"] == 0
    assert s["kinds"]["new_block_old_pass"]["count"] > 0
    assert run_shadow_decisions(stream, cust, truth, cfg, stricter) == ops  # deterministic


def _summary(old_recall, new_recall, intercepted, added_false, released=0.0, fpr=0.005, fraud_ops=50):
    return {
        "old": {"recall": old_recall}, "new": {"recall": new_recall, "false_positive_rate": fpr},
        "intercepted_fraud_amount": intercepted, "added_false_block_amount": added_false,
        "released_fraud_amount": released, "fraud_operations": fraud_ops,
    }


def test_verdict_rule():
    from app.services.shadow_mode import shadow_verdict

    ok = shadow_verdict(_summary(0.2, 0.8, 1_000_000, 100_000))
    assert ok["verdict"] == "enable" and ok["failed"] == [] and ok["action_taken"] is None
    # Regression in detection -> do not enable, whatever the money says.
    reg = shadow_verdict(_summary(0.8, 0.6, 5_000_000, 0))
    assert reg["verdict"] == "do_not_enable" and "no_detection_drop" in reg["failed"]
    # Releases more fraud money than it intercepts -> do not enable.
    assert shadow_verdict(_summary(0.5, 0.5, 100.0, 0.0, released=200.0))["verdict"] == "do_not_enable"
    # Too many false blocks overall -> do not enable.
    assert shadow_verdict(_summary(0.2, 0.8, 1e6, 0, fpr=0.03))["verdict"] == "do_not_enable"
    # Never "enable" when false-block money exceeds intercepted money or detection is below 50%.
    fb = shadow_verdict(_summary(0.2, 0.8, 100_000, 150_000))
    assert fb["verdict"] == "enable_with_review" and fb["failed"] == ["false_blocks_not_above_intercepted"]
    weak = shadow_verdict(_summary(0.1, 0.4, 1_000_000, 0))
    assert weak["verdict"] == "enable_with_review" and weak["failed"] == ["detection_at_least_min"]
    thin = shadow_verdict(_summary(0.2, 0.8, 1e6, 0, fraud_ops=4))
    assert thin["verdict"] == "enable_with_review" and thin["failed"] == ["enough_fraud"]
    # No fraud at all in the stream: detection is unknown, so it can never be "enable".
    none = shadow_verdict(_summary(None, None, 0, 0, fraud_ops=0))
    assert none["verdict"] == "do_not_enable"


# --------------------------------------------------------------------------- endpoints

from test_arms_race import _validated_run  # noqa: E402
from test_comparison_scope import client  # noqa: E402,F401  (fixture)


def _rules_snapshot(client):
    return [
        (c["id"], c["version"], c["decision_threshold"], c["rules_config_json"], c["risk_levels_json"], c["is_baseline"])
        for c in client.get("/api/defense/configurations").json()
    ]


def test_shadow_run_endpoints_history_and_rules_untouched(client):
    db, run = _validated_run(client)
    db.close()
    rules_before = _rules_snapshot(client)
    exps_before = len(client.get("/api/experiments").json())
    evos_before = client.get(f"/api/evolution/runs/{run.id}").json()

    r = client.post("/api/shadow", json={"evolution_run_id": run.id})
    assert r.status_code == 201
    sh = r.json()
    assert sh["stream"]["kind"] == "synthetic_new_dataset"
    assert sh["stream"]["seed"] == 1042 and sh["stream"]["source_seed"] == 42
    assert sh["stream"]["transaction_count"] == 1000 == len(sh["decisions"])
    assert sh["summary"]["operations"] == 1000
    assert sh["summary"]["same"] + sh["summary"]["disagreements"] == 1000
    assert sh["summary"]["disagreements"] == sum(k["count"] for k in sh["summary"]["kinds"].values())
    assert sh["verdict"] in ("enable", "enable_with_review", "do_not_enable")
    assert sh["verdict_detail"]["action_taken"] is None
    assert sh["current_label"] != sh["new_label"]

    # Nothing changed in the active rules, no checks were added, the evolution run is untouched.
    assert _rules_snapshot(client) == rules_before
    assert len(client.get("/api/experiments").json()) == exps_before
    assert client.get(f"/api/evolution/runs/{run.id}").json() == evos_before

    again = client.post("/api/shadow", json={"evolution_run_id": run.id}).json()
    assert again["summary"] == sh["summary"] and again["decisions"] == sh["decisions"]
    other = client.post("/api/shadow", json={"evolution_run_id": run.id, "stream_seed": 7, "transaction_count": 300}).json()
    assert other["stream"]["seed"] == 7 and other["summary"]["operations"] == 300

    hist = client.get(f"/api/shadow?evolution_run_id={run.id}").json()
    assert [h["id"] for h in hist] == [other["id"], again["id"], sh["id"]] and "decisions" not in hist[0]
    assert client.get(f"/api/shadow/{sh['id']}").json()["decisions"] == sh["decisions"]
    assert client.get("/api/shadow/999999").status_code == 404
    assert client.post("/api/shadow", json={"evolution_run_id": 999999}).status_code == 404
    assert client.post("/api/demo/reset").status_code in (200, 201)
    assert client.get("/api/shadow").json() == []


def test_shadow_needs_verified_new_rules(client):
    ds = client.post(
        "/api/datasets/generate", json={"seed": 42, "transaction_count": 300, "customer_count": 40, "risk_ratio": 0.05}
    ).json()
    cfg_id = [c for c in client.get("/api/defense/configurations").json() if c["is_baseline"]][0]["id"]
    exp = client.post("/api/experiments", json={"dataset_id": ds["id"], "defense_config_id": cfg_id, "split_name": "all"}).json()
    evo = client.post("/api/evolution/analyze", json={"experiment_id": exp["id"]}).json()
    assert client.post("/api/shadow", json={"evolution_run_id": evo["id"]}).status_code == 409


# --------------------------------------------------------------------------- report

def _fake_run(ops, verdict_summary_override=None):
    from app.models import ShadowRun
    from app.services.shadow_mode import shadow_verdict

    s = summarize_decisions(ops)
    s.update(verdict_summary_override or {})
    vd = shadow_verdict(s)
    return ShadowRun(
        id=7, evolution_run_id=3, current_config_id=1, new_config_id=2, current_label="Defense v1.0",
        new_label="Defense v1.1", step3_verdict="mixed", verdict=vd["verdict"],
        stream_json={"kind": "synthetic_new_dataset", "seed": 1042, "source_seed": 42, "transaction_count": len(ops),
                     "customer_count": 5, "fraud_operations": s["fraud_operations"]},
        summary_json=s, verdict_json=vd, decisions_json=ops, duration_ms=120,
    )


def test_report_has_the_same_numbers_and_honest_labels():
    from app.services.shadow_report import build_shadow_html, build_shadow_report

    ops = _hand_ops()
    run = _fake_run(ops)
    s = run.summary_json
    rep = build_shadow_report(run, "ru")
    assert rep["totals"]["operations"] == 8 and rep["totals"]["disagreements"] == 6 and rep["totals"]["same"] == 2
    by = {k["type"]: k for k in rep["disagreements_by_type"]}
    for k in ("new_block_old_pass", "new_pass_old_block", "review_diff"):
        assert by[k]["count"] == s["kinds"][k]["count"] and by[k]["fraud_amount"] == s["kinds"][k]["fraud_amount"]
    assert [d["operation"] for d in rep["disagreements"]] == [o["code"] for o in ops if o["kind"] != "same"]
    new = rep["sides"][1]
    assert new["false_blocks"] == {"count": s["new"]["false_blocks"], "amount": s["new"]["false_block_amount"]}
    assert new["fraud_passed_unchecked"]["amount"] == s["new"]["allowed_fraud_amount"]
    # Releases fraud money and lowers detection -> "do not enable", red, nothing switched on.
    assert rep["verdict"]["key"] == "do_not_enable" and rep["verdict"]["tone"] == "red"
    assert rep["verdict"]["action_taken"] is None and "«Не включать»" in rep["verdict"]["rule"]
    assert rep["dataset"]["label"].startswith("Поток: новый синтетический набор") and "seed 1042" in rep["dataset"]["label"]

    for lang, verdict, na in (("ru", "Не включать", "н/д"), ("kk", "Қоспау", "дерек жоқ"), ("en", "Do not enable", "n/a")):
        doc = build_shadow_html(run, lang)
        assert f"class=\"chip bad\">{verdict}<" in doc
        assert "1042" in doc and "Defense v1.1" in doc
        assert "class='good'" not in doc and 'class="chip good"' not in doc

    # No fraud at all: detection is unavailable ("н/д"), never 0%, and the verdict is not green.
    legit = [dict(o, fraud=False) for o in ops]
    rep0 = build_shadow_report(_fake_run(legit), "ru")
    assert rep0["sides"][1]["detection"] is None and rep0["sides"][1]["detection_label"] == "н/д"
    assert rep0["verdict"]["tone"] != "green"


def test_shadow_export_endpoint(client):
    db, run = _validated_run(client)
    db.close()
    sh = client.post("/api/shadow", json={"evolution_run_id": run.id}).json()
    js = client.get(f"/api/shadow/{sh['id']}/export?format=json&lang=en").json()
    assert js["totals"]["operations"] == sh["summary"]["operations"]
    assert js["totals"]["disagreements"] == sh["summary"]["disagreements"]
    assert js["verdict"]["key"] == sh["verdict"] and js["verdict"]["action_taken"] is None
    assert len(js["disagreements"]) == sh["summary"]["disagreements"]
    doc = client.get(f"/api/shadow/{sh['id']}/export?format=html&lang=kk")
    assert doc.status_code == 200 and doc.headers["content-type"].startswith("text/html")
    assert "Көлеңкелі режим" in doc.text
    assert client.get("/api/shadow/999999/export").status_code == 404
