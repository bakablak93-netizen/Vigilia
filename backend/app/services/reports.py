"""Report builder service for JSON, CSV, and printable HTML export of experiments and benchmarks."""

from __future__ import annotations

import csv
import math
import html
import io
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from ..config import APP_TITLE, APP_VERSION
from .rec_texts import SCENARIO_NAMES, localized, rule_name
from .run_names import report_run_name
from ..models import (
    BenchmarkRun,
    Dataset,
    DefenseConfiguration,
    EvolutionRun,
    Experiment,
    ExperimentResult,
    ExternalEvolutionRun,
    Recommendation,
)

SCENARIO_LABELS: Dict[str, str] = {
    "normal_activity": "Обычная активность (normal_activity)",
    "unusual_amount": "Необычная сумма (unusual_amount)",
    "new_recipient_risk": "Новый получатель (new_recipient_risk)",
    "duplicate_payment": "Повторный платёж (duplicate_payment)",
    "suspicious_sequence": "Подозрительная серия (suspicious_sequence)",
    "structuring_smurfing": "Дробление сумм / Smurfing (structuring_smurfing)",
    "account_takeover_ato": "Захват аккаунта / ATO (account_takeover_ato)",
}


# Report-only Russian names of rule parameters; scenario and rule names come from rec_texts.
SCENARIO_NAMES_RU: Dict[str, str] = SCENARIO_NAMES["ru"]
PARAM_NAMES_RU: Dict[str, str] = {
    "window_minutes": "окно, мин",
    "weight": "вес",
    "threshold": "порог правила",
    "context_amount_ratio": "порог превышения средней суммы, раз",
    "decision_threshold": "общий порог решения",
}


PCT_UNAVAILABLE = {"ru": "н/д", "kk": "дерек жоқ", "en": "n/a"}


def fmt_pct(value: Any, lang: str = "ru", digits: int = 1, signed: bool = False, unit: str = "%") -> str:
    """The one percentage format of the reports, same rule as the interface (frontend utils/formatPct).

    `value` is already in percent. Fixed decimals, rounded half away from zero like JavaScript toFixed;
    decimal comma in RU/KZ ("38,9%"), point in EN ("38.9%"). Missing or not a number is unavailable
    ("н/д" / "дерек жоқ" / "n/a"), never "0,0%".
    """
    na = PCT_UNAVAILABLE.get(lang, "н/д")
    if value is None or value == "":
        return na
    try:
        v = float(value)
    except (TypeError, ValueError):
        return na
    if math.isnan(v) or math.isinf(v):
        return na
    q = Decimal(abs(v)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    text = f"{q:.{digits}f}"
    if q != 0 and v < 0:
        text = "-" + text
    elif q != 0 and signed:
        text = "+" + text
    if lang != "en":
        text = text.replace(".", ",")
    return text + unit


def _pct_or_dash(num: int, den: int, digits: int = 1, lang: str = "ru") -> str:
    """Share as a percentage, or "—" when there is nothing to measure (never a fake 0%)."""
    if den <= 0:
        return "—"
    return fmt_pct(num / den * 100, lang, digits)


def _recommendation_ru(rec: Dict[str, Any]) -> str:
    """Full Russian recommendation: rule, title, explanation with measured observations, impact, parameter changes."""
    txt = localized(rec, "ru")
    changes = []
    for key, val in (rec.get("proposed_changes") or rec.get("proposed_changes_json") or {}).items():
        if isinstance(val, dict) and "old" in val and "new" in val:
            changes.append(f"{PARAM_NAMES_RU.get(key, key)}: {val['old']} → {val['new']}")
    parts = [
        f"<strong>{html.escape(rule_name(str(rec.get('target_rule', '')), 'ru'))}. {html.escape(txt['title'])}</strong>",
        html.escape(txt["explanation"]),
    ]
    if txt.get("expected_impact"):
        parts.append(f"<em>Ожидаемый эффект:</em> {html.escape(txt['expected_impact'])}")
    if changes:
        parts.append(f"<em>Изменения параметров:</em> {html.escape('; '.join(changes))}")
    return "<li>" + "<br/>".join(parts) + "</li>"


def _summary_ru(m: Dict[str, Any], slice_label: str, lang: str = "ru") -> str:
    """Summary paragraph built from the metrics themselves (the stored summary text is English)."""
    total = int(m.get("total_transactions", 0) or 0)
    risky = int(m.get("actual_risk_events", 0) or 0)
    tp = int(m.get("true_positives", 0) or 0)
    fp = int(m.get("false_positives", 0) or 0)
    legit = total - risky
    parts = [f"Проверено {total} операций ({slice_label}), из них рискованных {risky}."]
    if risky > 0:
        if m.get("review_fraud_count") is not None and m.get("allowed_fraud_count") is not None:
            parts.append(
                f"Автоматически заблокировано {tp} ({_pct_or_dash(tp, risky, lang=lang)}), на ручной проверке "
                f"{m.get('review_fraud_count')}, пропущено без проверки {m.get('allowed_fraud_count')}."
            )
        else:
            parts.append(
                f"Автоматически заблокировано {tp} ({_pct_or_dash(tp, risky, lang=lang)}), не заблокировано "
                f"{int(m.get('false_negatives', 0) or 0)}."
            )
    parts.append(f"Ложные блокировки: {fp} из {legit} легальных операций ({_pct_or_dash(fp, legit, 2, lang)}).")
    return " ".join(parts)


def _scenario_label(scenario_type: str) -> str:
    return SCENARIO_LABELS.get(scenario_type, scenario_type)


def _fmt_kzt(val: Any) -> str:
    try:
        num = float(val or 0.0)
    except (TypeError, ValueError):
        num = 0.0
    return f"{num:,.0f}".replace(",", " ") + " ₸"


def _sanitize_csv_cell(value: Any) -> Any:
    """Protect exported CSV cells against spreadsheet formula injection (=, +, -, @, tab, cr)."""
    if isinstance(value, str) and value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


SLICE_NAMES_RU = {
    "all": "весь набор",
    "evaluation": "контрольный срез",
    "validation": "срез подбора",
    "calibration": "калибровочный срез",
}


def describe_slice(split_name: Optional[str], metrics: Dict[str, Any]) -> Dict[str, Any]:
    """Slice an experiment's numbers were computed on, with a human label for the report."""
    split = split_name or "all"
    total = int(metrics.get("total_transactions", 0) or 0)
    risky = int(metrics.get("actual_risk_events", 0) or 0)
    return {
        "split_name": split,
        "transaction_count": total,
        "actual_risk_events": risky,
        "label": f"{SLICE_NAMES_RU.get(split, split)} · {total} операций · {risky} рискованных",
    }


# Backend verdict -> the label the UI shows (RU; the HTML report body is Russian).
VERDICT_LABELS_RU: Dict[str, str] = {
    "improved": "Улучшение подтверждено",
    "mixed": "Смешанный результат (есть компромисс)",
    "no_significant_improvement": "Значимого улучшения нет",
    "rejected_regression": "Отклонено: ухудшение или рост ложных блокировок",
    "no_improvement_found": "Улучшений не найдено",
    "insufficient_evidence": "Недостаточно данных для надёжного вывода",
    "pending_validation": "Ожидает контрольной проверки",
}
VERDICT_WEAK_TITLE_RU = "Формально улучшено, но результат слабый: см. ниже"
GREEN_MIN_DETECTION = 0.5


def verdict_caveats(verdict: Optional[str], candidate: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Facts that must stand next to an "improved" verdict that is weaker than the word.

    Same rule as the step-3 screen (frontend utils/verdictCaveats): the verdict is "improved" and the new
    version auto-blocks under 50% of the risky operations, or falsely blocks more money than it blocks.
    `candidate` is the "after" metrics on the compared slice.
    """
    if verdict != "improved" or not candidate:
        return None
    detection = float(candidate.get("recall") or 0.0)
    false_amt = float(candidate.get("false_decline_amount") or 0.0)
    blocked_amt = float(candidate.get("prevented_fraud_amount") or 0.0)
    low = detection < GREEN_MIN_DETECTION
    exceeds = false_amt > blocked_amt + 0.5
    if not (low or exceeds):
        return None
    return {
        "low_detection": low,
        "false_blocks_exceed_blocked": exceeds,
        "detection": detection,
        "false_block_amount": false_amt,
        "blocked_amount": blocked_amt,
    }


def shift_gain_class(verdict: Optional[str], detection: float, gain_pp: Optional[float]) -> str:
    """CSS class of "vs baseline under the shift" in the HTML report (rule 3 of CLAUDE.md).

    Green only when the verdict is "improved", the new version detects at least half of the risky operations
    and the gain is positive; a loss is red; everything else is neutral.
    """
    if gain_pp is None:
        return ""
    if gain_pp < -0.05:
        return "val-danger"
    if verdict == "improved" and detection >= GREEN_MIN_DETECTION and gain_pp > 0.05:
        return "val-good"
    return ""


def _caveat_line_ru(c: Dict[str, Any], lang: str = "ru") -> str:
    parts = []
    if c["low_detection"]:
        parts.append(f"выявление {fmt_pct(c['detection'] * 100, lang)} — ниже 50%")
    if c["false_blocks_exceed_blocked"]:
        parts.append(
            f"ложные блокировки {_fmt_kzt(c['false_block_amount'])} — больше заблокированного "
            f"{_fmt_kzt(c['blocked_amount'])}"
        )
    return " · ".join(parts)


def build_experiment_report(db: Session, experiment: Experiment, lang: str = "ru") -> Dict[str, Any]:
    dataset = db.query(Dataset).filter(Dataset.id == experiment.dataset_id).first()
    defense = (
        db.query(DefenseConfiguration)
        .filter(DefenseConfiguration.id == experiment.defense_config_id)
        .first()
    )
    recs = (
        db.query(Recommendation)
        .filter(Recommendation.experiment_id == experiment.id)
        .all()
    )
    evo = (
        db.query(EvolutionRun)
        .filter(
            (EvolutionRun.baseline_experiment_id == experiment.id)
            | (EvolutionRun.final_candidate_experiment_id == experiment.id)
        )
        .order_by(EvolutionRun.id.desc())
        .first()
    )
    ext_evo = (
        None
        if evo
        else db.query(ExternalEvolutionRun)
        .filter(
            (ExternalEvolutionRun.baseline_experiment_id == experiment.id)
            | (ExternalEvolutionRun.candidate_experiment_id == experiment.id)
        )
        .order_by(ExternalEvolutionRun.id.desc())
        .first()
    )
    if not evo and not ext_evo:
        # A black-box threshold check stores its held-out candidate only inside comparison_json.
        ext_evo = next(
            (
                r
                for r in db.query(ExternalEvolutionRun).order_by(ExternalEvolutionRun.id.desc()).all()
                if (r.comparison_json or {}).get("final_candidate_experiment_id") == experiment.id
            ),
            None,
        )

    metrics = experiment.metrics_json or {}
    comp_json = (
        (evo.comparison_json if evo else None)
        or (ext_evo.comparison_json if ext_evo else None)
        or {}
    )
    deltas = comp_json.get("deltas") or {}
    adv_shift = comp_json.get("adversarial_shift")

    business_metrics: Dict[str, Any] = {
        "prevented_fraud_amount": float(metrics.get("prevented_fraud_amount", 0.0)),
        "missed_fraud_amount": float(metrics.get("missed_fraud_amount", 0.0)),
        "review_fraud_count": metrics.get("review_fraud_count"),
        "review_fraud_amount": metrics.get("review_fraud_amount"),
        "allowed_fraud_count": metrics.get("allowed_fraud_count"),
        "allowed_fraud_amount": metrics.get("allowed_fraud_amount"),
        "false_decline_amount": float(metrics.get("false_decline_amount", 0.0)),
        "review_queue_count": int(metrics.get("review_queue_count", 0)),
        "review_queue_rate": float(metrics.get("review_queue_rate", 0.0)),
    }
    if deltas:
        business_metrics["deltas"] = {
            "delta_prevented_fraud_amount": deltas.get("delta_prevented_fraud_amount"),
            "delta_missed_fraud_amount": deltas.get("delta_missed_fraud_amount"),
            "delta_false_decline_amount": deltas.get("delta_false_decline_amount"),
            "delta_review_queue_count": deltas.get("delta_review_queue_count"),
            "delta_review_queue_rate": deltas.get("delta_review_queue_rate"),
        }

    scenario_metrics_enriched = []
    for s in experiment.scenario_metrics_json or []:
        row = dict(s)
        row.setdefault("scenario_label", _scenario_label(str(s.get("scenario_type", ""))))
        scenario_metrics_enriched.append(row)

    evolution_context: Optional[Dict[str, Any]] = None
    if evo:
        evolution_context = {
            "kind": "internal_evolution",
            "evolution_run_id": evo.id,
            "verdict": evo.verdict,
            "selected_candidate_key": evo.selected_candidate_key,
            "tradeoff_assessment": evo.tradeoff_assessment,
            "comparison": evo.comparison_json,
            "guardrails": evo.guardrails_json,
            "adversarial_shift": adv_shift,
        }
    elif ext_evo:
        evolution_context = {
            "kind": "external_evolution",
            "evolution_run_id": ext_evo.id,
            "mode": ext_evo.mode,
            # The verdict lives on the run itself; comparison_json has none, and status is only "completed".
            "verdict": ext_evo.verdict or comp_json.get("verdict"),
            "selected_candidate_key": comp_json.get("selected_candidate_key"),
            "tradeoff_assessment": comp_json.get("tradeoff_assessment"),
            "comparison": ext_evo.comparison_json,
            "adversarial_shift": adv_shift,
        }

    # Before/after on this experiment's own slice, when this run is the "after" side of a comparison.
    before_after: Optional[Dict[str, Any]] = None
    eval_pair = comp_json.get("evaluation_split") or {}
    final_cand_id = (evo.final_candidate_experiment_id if evo else None) or comp_json.get(
        "final_candidate_experiment_id"
    )
    if (
        final_cand_id == experiment.id
        and eval_pair.get("baseline")
        and eval_pair.get("candidate")
        and int(eval_pair["candidate"].get("total_transactions", -1)) == int(metrics.get("total_transactions", -2))
    ):
        before_after = {
            "baseline_version": comp_json.get("baseline_version"),
            "candidate_version": comp_json.get("candidate_version"),
            "baseline": eval_pair["baseline"],
            "candidate": eval_pair["candidate"],
        }

    # The verdict belongs to this run only when it is the "after" side of the comparison (the report opened
    # from step 3); the caveat uses the same "after" metrics on the compared slice as the screen.
    verdict_block: Optional[Dict[str, Any]] = None
    if evolution_context and final_cand_id == experiment.id:
        verdict = evolution_context.get("verdict")
        caveats = verdict_caveats(verdict, eval_pair.get("candidate"))
        verdict_block = {
            "verdict": verdict,
            "headline_ru": VERDICT_WEAK_TITLE_RU if caveats else VERDICT_LABELS_RU.get(str(verdict), str(verdict)),
            "caveats": caveats,
        }
    # Black-box finding: how many decisions change when the slice is sent to the vendor on its own.
    batch_dependence = comp_json.get("batch_dependence") if final_cand_id == experiment.id else None

    return {
        "slice": describe_slice(experiment.split_name, metrics),
        "before_after": before_after,
        "verdict": verdict_block,
        "batch_dependence": batch_dependence,
        "report_metadata": {
            "platform": APP_TITLE,
            "experiment_id": experiment.id,
            # Never the internal run name ("[Evo-Retest] ..."): what the run is, in the report language.
            "experiment_name": report_run_name(experiment.name, experiment.split_name, lang),
            "created_at": experiment.created_at.isoformat(),
            "disclaimer": (
                "Generated from isolated synthetic Virtual Bank Simulator data. "
                "Does not represent real customer data or production bank infrastructure."
            ),
        },
        "dataset": {
            "id": dataset.id if dataset else None,
            "name": dataset.name if dataset else None,
            "seed": dataset.seed if dataset else None,
            "transaction_count": dataset.transaction_count if dataset else None,
            "customer_count": dataset.customer_count if dataset else None,
            "risk_ratio": dataset.risk_ratio if dataset else None,
            "split_name": experiment.split_name,
        },
        "defense_configuration": {
            "id": defense.id if defense else None,
            "name": experiment.engine_name if experiment.adapter_type != "internal" else (defense.name if defense else None),
            "version": experiment.engine_version_label or (defense.version if defense else None),
            "adapter_type": experiment.adapter_type,
            "diagnostic_mode": experiment.diagnostic_mode,
            "decision_threshold": (
                experiment.external_config_json.get("decision_threshold")
                if experiment.adapter_type != "internal"
                else (defense.decision_threshold if defense else None)
            ),
            "rules_config": (
                experiment.external_config_json
                if experiment.adapter_type != "internal"
                else (defense.rules_config_json if defense else {})
            ),
            "changed_params": defense.changed_params_json if defense else [],
        },
        "completeness": experiment.completeness_json or {},
        "metrics": metrics,
        "business_metrics": business_metrics,
        "adversarial_shift": adv_shift,
        "confusion_matrix": experiment.confusion_matrix_json,
        "scenario_metrics": scenario_metrics_enriched,
        "rule_impact": experiment.rule_impact_json,
        "summary": experiment.summary_text,
        "recommendations": [
            {
                "target_rule": r.target_rule,
                "issue_category": r.issue_category,
                "severity": r.severity,
                "title": r.title,
                "explanation": r.explanation,
                "proposed_changes": r.proposed_changes_json,
                "expected_impact": r.expected_impact,
                "i18n": (r.text_json or {}).get("i18n") or {},
            }
            for r in recs
        ],
        "evolution_context": evolution_context,
    }


def build_experiment_csv(db: Session, experiment: Experiment) -> str:
    results = (
        db.query(ExperimentResult)
        .filter(ExperimentResult.experiment_id == experiment.id)
        .order_by(ExperimentResult.timestamp.asc(), ExperimentResult.id.asc())
        .all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "transaction_code",
            "customer_code",
            "recipient_code",
            "amount_kzt",
            "timestamp",
            "scenario_type",
            "split_name",
            "risk_score",
            "risk_level",
            "predicted_label",
            "ground_truth_label",
            "triggered_rules",
            "explanation",
        ]
    )
    for r in results:
        rules_str = "|".join(tr["rule"] for tr in (r.triggered_rules_json or []))
        writer.writerow(
            [
                _sanitize_csv_cell(r.transaction_code),
                _sanitize_csv_cell(r.customer_code),
                _sanitize_csv_cell(r.recipient_code),
                r.amount_kzt,
                r.timestamp.isoformat(),
                _sanitize_csv_cell(r.scenario_type),
                _sanitize_csv_cell(r.split_name),
                r.risk_score,
                _sanitize_csv_cell(r.risk_level),
                r.predicted_label,
                r.ground_truth_label,
                _sanitize_csv_cell(rules_str),
                _sanitize_csv_cell(r.explanation),
            ]
        )

    rep = build_experiment_report(db, experiment)
    biz = rep.get("business_metrics") or {}
    biz_deltas = biz.get("deltas") or {}
    writer.writerow([])
    writer.writerow(["[BUSINESS_METRICS]"])
    writer.writerow(["metric", "value", "evolution_delta"])
    writer.writerow(["prevented_fraud_amount", biz.get("prevented_fraud_amount", 0.0), biz_deltas.get("delta_prevented_fraud_amount", "")])
    writer.writerow(["missed_fraud_amount", biz.get("missed_fraud_amount", 0.0), biz_deltas.get("delta_missed_fraud_amount", "")])
    writer.writerow(["false_decline_amount", biz.get("false_decline_amount", 0.0), biz_deltas.get("delta_false_decline_amount", "")])
    writer.writerow(["review_queue_count", biz.get("review_queue_count", 0), biz_deltas.get("delta_review_queue_count", "")])
    writer.writerow(["review_queue_rate", biz.get("review_queue_rate", 0.0), biz_deltas.get("delta_review_queue_rate", "")])

    writer.writerow([])
    writer.writerow(["[SCENARIO_METRICS]"])
    writer.writerow([
        "scenario_type",
        "scenario_label",
        "total_transactions",
        "actual_risk_events",
        "true_positives",
        "false_positives",
        "false_negatives",
        "recall",
        "precision",
        "f1_score",
        "false_positive_rate",
    ])
    for s in rep.get("scenario_metrics") or []:
        writer.writerow([
            _sanitize_csv_cell(s.get("scenario_type", "")),
            _sanitize_csv_cell(s.get("scenario_label", "")),
            s.get("total_transactions", 0),
            s.get("actual_risk_events", 0),
            s.get("true_positives", 0),
            s.get("false_positives", 0),
            s.get("false_negatives", 0),
            s.get("recall", 0.0),
            s.get("precision", 0.0),
            s.get("f1_score", 0.0),
            s.get("false_positive_rate", 0.0),
        ])

    adv = rep.get("adversarial_shift")
    if adv:
        clean_m = adv.get("candidate_clean_metrics") or {}
        shifted_m = adv.get("candidate_shifted_metrics") or {}
        writer.writerow([])
        writer.writerow(["[ADVERSARIAL_SHIFT_CHECK]"])
        writer.writerow([
            "status",
            "passed",
            "clean_recall",
            "shifted_recall",
            "recall_delta_vs_clean",
            "shifted_fpr",
            "fpr_delta_vs_clean",
            "recall_gain_vs_baseline_shifted",
            "reason",
        ])
        writer.writerow([
            _sanitize_csv_cell(adv.get("status", "")),
            "not_run" if adv.get("passed") is None else adv.get("passed"),
            clean_m.get("recall", ""),
            shifted_m.get("recall", ""),
            adv.get("recall_delta_vs_clean", ""),
            shifted_m.get("false_positive_rate", ""),
            adv.get("fpr_delta_vs_clean", ""),
            adv.get("recall_gain_vs_baseline_shifted", ""),
            _sanitize_csv_cell(adv.get("reason", "")),
        ])

    return buf.getvalue()


# Title and heading of the printable report in the interface language (?lang=ru|kk|en).
REPORT_HEADINGS: Dict[str, Dict[str, str]] = {
    "ru": {"report": "Отчёт", "tagline": "Анализ и проверка банковских антифрод-систем"},
    "kk": {"report": "Есеп", "tagline": "Банктік антифрод-жүйелерді талдау және тексеру"},
    "en": {"report": "Report", "tagline": "Analysis and verification of banking antifraud systems"},
}


def build_printable_html_report(db: Session, experiment: Experiment, lang: str = "ru") -> str:
    heading = REPORT_HEADINGS.get(lang, REPORT_HEADINGS["ru"])
    rep = build_experiment_report(db, experiment, lang)
    m = rep["metrics"]
    biz = rep.get("business_metrics") or {}
    biz_deltas = biz.get("deltas") or {}
    adv = rep.get("adversarial_shift")
    ds = rep["dataset"]
    df = rep["defense_configuration"]

    def _fmt_delta_kzt(val: Any) -> str:
        if val is None or val == "":
            return ""
        num = float(val)
        sign = "+" if num >= 0 else "-"
        return f"{sign}{_fmt_kzt(abs(num))}"

    scen_rows_html = ""
    for sm in rep["scenario_metrics"]:
        sc_type = str(sm.get("scenario_type", ""))
        total = int(sm.get("total_transactions", 0) or 0)
        risky = int(sm.get("actual_risk_events", 0) or 0)
        tp = int(sm.get("true_positives", 0) or 0)
        fp = int(sm.get("false_positives", 0) or 0)
        fn = int(sm.get("false_negatives", 0) or 0)
        legit = total - risky
        precision = _pct_or_dash(tp, tp + fp, lang=lang)
        f1 = fmt_pct(float(sm.get("f1_score", 0)) * 100, lang) if risky > 0 and tp + fp > 0 else "—"
        # FPR on a handful of legitimate operations swings wildly: always show the absolute count.
        fpr = f"{_pct_or_dash(fp, legit, 1, lang)} ({fp} из {legit})" if legit > 0 else "—"
        scen_rows_html += (
            f"<tr>"
            f"<td><strong>{html.escape(SCENARIO_NAMES_RU.get(sc_type, sc_type))}</strong></td>"
            f"<td class='num'>{total}</td>"
            f"<td class='num'>{risky}</td>"
            f"<td class='num'>{tp if risky > 0 else '—'}</td>"
            f"<td class='num'>{fn if risky > 0 else '—'}</td>"
            f"<td class='num'>{fp}</td>"
            f"<td class='num'>{_pct_or_dash(tp, risky, lang=lang)}</td>"
            f"<td class='num'>{precision}</td>"
            f"<td class='num'>{f1}</td>"
            f"<td class='num'>{fpr}</td>"
            f"</tr>"
        )

    rec_rows_html = "".join(_recommendation_ru(r) for r in rep["recommendations"])
    f1_overall = fmt_pct(float(m.get("f1_score", 0)) * 100, lang)

    adv_html = ""
    if adv:
        st = str(adv.get("status", ""))
        passed = adv.get("passed") is True
        if st != "evaluated":
            badge_cls = "badge-muted"
            badge_txt = "Стресс-тест не проводился"
        elif passed:
            # "Stable" says the result holds under the shift, not that it is good.
            low_detection = float((adv.get("candidate_clean_metrics") or {}).get("recall", 0) or 0) < 0.5
            badge_cls = "badge-muted" if low_detection else "badge-good"
            badge_txt = "Стабильно, но выявление низкое" if low_detection else "Стабильно при сдвиге ±15%"
        else:
            badge_cls = "badge-bad"
            badge_txt = "Результат меняется при сдвиге ±15%"

        clean_m = adv.get("candidate_clean_metrics") or {}
        shifted_m = adv.get("candidate_shifted_metrics") or {}
        adv_cards_html = ""
        if st == "evaluated" and clean_m and shifted_m:
            rec_delta = float(adv.get("recall_delta_vs_clean") or 0.0) * 100
            fpr_delta = float(adv.get("fpr_delta_vs_clean") or 0.0) * 100
            gain = adv.get("recall_gain_vs_baseline_shifted")
            # Missing gain stays missing ("н/д"), never "+0,0 п.п.".
            vs_base = None if gain is None or gain == "" else float(gain) * 100
            vs_base_cls = shift_gain_class(
                (rep.get("verdict") or {}).get("verdict"), float(clean_m.get("recall", 0) or 0), vs_base
            )
            adv_cards_html = f"""
            <div class="grid">
              <div class="card"><div class="label">Автоблокировка без сдвига</div><div class="val">{fmt_pct(float(clean_m.get('recall', 0)) * 100, lang)}</div></div>
              <div class="card"><div class="label">Автоблокировка со сдвигом</div><div class="val">{fmt_pct(float(shifted_m.get('recall', 0)) * 100, lang)} <span class="sub">({fmt_pct(rec_delta, lang, 1, signed=True)})</span></div></div>
              <div class="card"><div class="label">Ложные блокировки со сдвигом</div><div class="val">{fmt_pct(float(shifted_m.get('false_positive_rate', 0)) * 100, lang, 2)} <span class="sub">({fmt_pct(fpr_delta, lang, 2, signed=True)})</span></div></div>
              <div class="card"><div class="label">К базе на сдвиге</div><div class="val {vs_base_cls}">{fmt_pct(vs_base, lang, 1, signed=True, unit=" п.п.")}</div></div>
            </div>
            """
        # The stored reason is English; state the same facts in Russian.
        if st == "evaluated" and clean_m and shifted_m:
            reason_txt = (
                f"Суммы и интервалы на контрольном срезе сдвинуты на ±10–15%. Автоблокировка "
                f"{fmt_pct(float(clean_m.get('recall', 0)) * 100, lang)} → {fmt_pct(float(shifted_m.get('recall', 0)) * 100, lang)}, "
                f"ложные блокировки {fmt_pct(float(clean_m.get('false_positive_rate', 0)) * 100, lang, 2)} → "
                f"{fmt_pct(float(shifted_m.get('false_positive_rate', 0)) * 100, lang, 2)}. Проверяет, что результат не случаен, "
                f"но не оценивает его качество."
            )
        else:
            reason_txt = "Проверка сдвигом для этого прогона не проводилась, оценки стабильности нет."
        adv_html = f"""
        <h2>Стабильность при сдвиге сумм и времени ±10–15% <span class="badge {badge_cls}">{badge_txt}</span></h2>
        {adv_cards_html}
        {f'<p style="font-size:12px;color:#526068;">{reason_txt}</p>' if reason_txt else ''}
        """

    rev_count = int(biz.get("review_queue_count", 0))
    rev_rate_pct = float(biz.get("review_queue_rate", 0.0)) * 100
    d_prev = _fmt_delta_kzt(biz_deltas.get("delta_prevented_fraud_amount"))
    d_miss = _fmt_delta_kzt(biz_deltas.get("delta_missed_fraud_amount"))
    d_fp = _fmt_delta_kzt(biz_deltas.get("delta_false_decline_amount"))
    d_rev = biz_deltas.get("delta_review_queue_count")
    d_rev_str = f" ({int(d_rev):+d})" if d_rev is not None else ""
    slice_label = (rep.get("slice") or {}).get("label", "")
    has_split = m.get("review_fraud_amount") is not None and m.get("allowed_fraud_amount") is not None
    if has_split:
        review_card = f"""<div class="card"><div class="label">На ручной проверке</div>
      <div class="val">{_fmt_kzt(m.get('review_fraud_amount', 0))}</div>
      <div class="sub">{m.get('review_fraud_count', 0)} рискованных</div></div>"""
        allowed_amt = float(m.get("allowed_fraud_amount", 0) or 0)
        allowed_card = f"""<div class="card {'card-danger' if allowed_amt > 0 else 'card-good'}"><div class="label">Пропущено без проверки</div>
      <div class="val {'val-danger' if allowed_amt > 0 else 'val-good'}">{_fmt_kzt(allowed_amt)}</div>
      <div class="sub">{m.get('allowed_fraud_count', 0)} рискованных</div></div>"""
        rev_risky_str = f", из них рискованных {m.get('review_fraud_count', 0)}"
    else:
        review_card = ""
        allowed_card = f"""<div class="card card-danger"><div class="label">Не заблокировано</div>
      <div class="val val-danger">{_fmt_kzt(biz.get('missed_fraud_amount', 0))}</div>
      <div class="sub">разбивка по маршрутизации недоступна для этого прогона</div></div>"""
        rev_risky_str = ""

    verdict_html = ""
    vb = rep.get("verdict")
    if vb:
        cav = vb.get("caveats")
        v = vb.get("verdict")
        # Green only for an improvement without caveats (detection >= 50%, false blocks not above blocked).
        v_cls = "badge-good" if v == "improved" and not cav else "badge-bad" if v == "rejected_regression" else "badge-muted"
        verdict_html = f"""
  <h2>Вердикт <span class="badge {v_cls}">{html.escape(str(vb.get('headline_ru') or ''))}</span></h2>"""
        if cav:
            verdict_html += f"""
  <p class="caveat" style="font-size:13px;color:#9A5B00;font-weight:600;">{html.escape(_caveat_line_ru(cav, lang))} <span style="color:#5C6B73;font-weight:400;">({html.escape(slice_label)})</span></p>"""

    batch_html = ""
    bd = rep.get("batch_dependence") or {}
    bd_lines = [
        (label, bd.get(side))
        for label, side in (("Было", "baseline"), ("Стало", "candidate"))
        if bd.get(side)
    ]
    if bd_lines:
        items = "".join(
            f"<li><span style='color:#5C6B73;'>{label}:</span> решение меняется у {s['decision_changed']} из "
            f"{s['compared']} операций, балл риска — у {s['score_changed']}.</li>"
            for label, s in bd_lines
        )
        batch_html = f"""
  <h2>Зависимость от состава пакета</h2>
  <p style="font-size:13px;">Вендор принимает разные решения в зависимости от состава пакета. Сравнивались ответы на контрольный срез, отправленный отдельно, и на те же операции внутри набора шага 1.</p>
  <ul style="font-size:13px;">{items}</ul>"""

    before_after_html = ""
    ba = rep.get("before_after")
    if ba:
        def _row(label: str, key: str, money: bool = False, pct: bool = False) -> str:
            def _v(d: Dict[str, Any]) -> str:
                val = d.get(key)
                if val is None:
                    return "—"
                if money:
                    return _fmt_kzt(val)
                if pct:
                    return fmt_pct(float(val) * 100, lang)
                return str(val)
            return (
                f"<tr><td>{label}</td><td class='num'>{_v(ba['baseline'])}</td>"
                f"<td class='num'>{_v(ba['candidate'])}</td></tr>"
            )

        before_after_html = f"""
  <h2>Было / стало на одном срезе <span class="badge badge-muted">{html.escape(slice_label)}</span></h2>
  <table>
    <thead><tr><th>Показатель</th><th>Было — {html.escape(str(ba.get('baseline_version') or ''))}</th><th>Стало — {html.escape(str(ba.get('candidate_version') or ''))}</th></tr></thead>
    <tbody>
      {_row('Доля автоблокировки', 'recall', pct=True)}
      {_row('Заблокировано, ₸', 'prevented_fraud_amount', money=True)}
      {_row('На ручной проверке, ₸', 'review_fraud_amount', money=True)}
      {_row('Пропущено без проверки, ₸', 'allowed_fraud_amount', money=True)}
      {_row('Ложные блокировки, ₸', 'false_decline_amount', money=True)}
      {_row('Ложные блокировки, операций', 'false_positives')}
      {_row('Очередь ручной проверки, операций', 'review_queue_count')}
    </tbody>
  </table>"""

    return f"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8" />
  <title>{heading["report"]} VIGILIA #{experiment.id} — {html.escape(rep["report_metadata"]["experiment_name"])}</title>
  <!-- Same local fonts as the app (served by the backend at /vendor), no internet needed. -->
  <link rel="stylesheet" href="/vendor/fonts/fonts.css" />
  <style>
    body {{ font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; color: #17262E; background: #FFFFFF; margin: 32px; line-height: 1.5; }}
    .header {{ border-bottom: 2px solid #008F36; padding-bottom: 16px; margin-bottom: 24px; display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; }}
    h1 {{ margin: 0; font-size: 22px; color: #10241B; }}
    h2 {{ font-size: 15px; color: #10241B; border-bottom: 1px solid #E4E9ED; padding-bottom: 6px; margin-top: 26px; display: flex; align-items: center; gap: 10px; }}
    .meta {{ font-size: 12px; color: #5C6B73; }}
    .grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin: 14px 0; }}
    .card {{ border: 1px solid #E4E9ED; border-radius: 10px; padding: 12px 14px; background: #F7FAF8; }}
    .card-danger {{ background: #FFF6F6; border-color: #F5C2C7; }}
    .card-good {{ background: #F2FBF5; border-color: #B7E4C7; }}
    .card .label {{ font-size: 11px; color: #5C6B73; text-transform: uppercase; letter-spacing: 0.03em; font-weight: 600; }}
    .card .val {{ font-size: 20px; font-weight: 700; color: #142B34; margin-top: 4px; font-variant-numeric: tabular-nums; }}
    .card .val-good {{ color: #008F36; }}
    .card .val-danger {{ color: #C92A3A; }}
    .card .sub {{ font-size: 12px; font-weight: 600; color: #5C6B73; }}
    .badge {{ display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 11px; font-weight: 600; }}
    .badge-good {{ background: #E6F7EC; color: #007F30; }}
    .badge-bad {{ background: #FDECEC; color: #C92A3A; }}
    .badge-muted {{ background: #EEF1F3; color: #5C6B73; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 12px; }}
    th, td {{ border: 1px solid #E4E9ED; padding: 8px 10px; text-align: left; }}
    th {{ background: #F6F8FA; color: #5C6B73; text-transform: uppercase; font-size: 11px; }}
    td.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
    .disclaimer {{ margin-top: 28px; padding: 12px; border: 1px solid #E4E9ED; border-radius: 8px; font-size: 11px; color: #5C6B73; background: #F6F8FA; }}
    @media print {{ .no-print {{ display: none; }} body {{ margin: 12px; }} }}
  </style>
</head>
<body>
  <div class="header">
    <div>
      <h1>VIGILIA {html.escape(APP_VERSION)} — {html.escape(heading["tagline"])}</h1>
      <div class="meta">Отчёт по проверке #{experiment.id}: {html.escape(rep["report_metadata"]["experiment_name"])}</div>
      <div class="meta"><strong>Срез: {html.escape(slice_label)}</strong> — все цифры отчёта посчитаны на нём.</div>
    </div>
    <div class="meta" style="text-align:right;">
      <div>Защита: <strong>{html.escape(str(df.get('version')))}</strong> (порог решения {df.get('decision_threshold') if df.get('decision_threshold') is not None else '—'})</div>
      <div>Набор данных: {html.escape(str(ds.get('name')))} (seed {ds.get('seed')})</div>
    </div>
  </div>
  <button class="no-print" onclick="window.print()" style="padding:8px 16px;background:#008F36;color:#fff;border:none;border-radius:999px;font-weight:600;cursor:pointer;">Печать / сохранить в PDF</button>

  {verdict_html}

  <h2>Ключевые метрики защиты <span class="badge badge-muted">{html.escape(slice_label)}</span></h2>
  <div class="grid">
    <div class="card"><div class="label">Доля автоблокировки</div><div class="val">{_pct_or_dash(int(m.get('true_positives', 0) or 0), int(m.get('actual_risk_events', 0) or 0), lang=lang)}</div><div class="sub">{m.get('true_positives', 0)} из {m.get('actual_risk_events', 0)} рискованных</div></div>
    <div class="card"><div class="label">Точность блокировок</div><div class="val">{_pct_or_dash(int(m.get('true_positives', 0) or 0), int(m.get('true_positives', 0) or 0) + int(m.get('false_positives', 0) or 0), lang=lang)}</div><div class="sub">доля рискованных среди заблокированных</div></div>
    <div class="card"><div class="label">F1-мера</div><div class="val">{f1_overall}</div></div>
    <div class="card"><div class="label">Ложные блокировки среди легальных</div><div class="val">{_pct_or_dash(int(m.get('false_positives', 0) or 0), int(m.get('total_transactions', 0) or 0) - int(m.get('actual_risk_events', 0) or 0), 2, lang)}</div><div class="sub">{m.get('false_positives', 0)} из {int(m.get('total_transactions', 0) or 0) - int(m.get('actual_risk_events', 0) or 0)} легальных</div></div>
  </div>

  <h2>Финансовый эффект по маршрутизации <span class="badge badge-muted">{html.escape(slice_label)}</span></h2>
  <div class="grid">
    <div class="card card-good">
      <div class="label">Заблокировано автоматически</div>
      <div class="val val-good">{_fmt_kzt(biz.get('prevented_fraud_amount', 0))}</div>
      <div class="sub">{m.get('true_positives', 0)} из {m.get('actual_risk_events', 0)} рискованных</div>
    </div>
    {review_card}
    {allowed_card}
    <div class="card">
      <div class="label">Ложные блокировки</div>
      <div class="val">{_fmt_kzt(biz.get('false_decline_amount', 0))}</div>
      <div class="sub">{m.get('false_positives', 0)} легальных операций</div>
    </div>
  </div>
  <p style="font-size:12px;color:#526068;">Очередь ручной проверки: {rev_count} операций ({fmt_pct(rev_rate_pct, lang)}){rev_risky_str}. Операции на ручной проверке не считаются пропущенными: их смотрит аналитик.</p>

  {before_after_html}

  {batch_html}

  {adv_html}

  <h2>Решения и объём</h2>
  <p style="font-size:13px;">
    Операций: <strong>{m.get('total_transactions')}</strong> |
    рискованных: <strong>{m.get('actual_risk_events')}</strong> |
    рискованных заблокировано: <strong>{m.get('true_positives')}</strong> |
    рискованных не заблокировано: <strong>{m.get('false_negatives')}</strong> |
    легальных заблокировано по ошибке: <strong>{m.get('false_positives')}</strong> |
    легальных пропущено верно: <strong>{m.get('true_negatives')}</strong>
  </p>

  <h2>Результаты по сценариям</h2>
  <table>
    <thead>
      <tr>
        <th>Сценарий</th><th>Операций</th><th>Рискованных</th><th>Заблокировано</th><th>Не заблокировано</th><th>Ложные блокировки</th><th>Доля автоблокировки</th><th>Точность блокировок</th><th>F1</th><th>Ложные блокировки среди легальных</th>
      </tr>
    </thead>
    <tbody>{scen_rows_html}</tbody>
  </table>
  <p style="font-size:11px;color:#526068;">«—» — показатель не измеряется: в сценарии нет рискованных операций (или нет блокировок). У ложных блокировок указано абсолютное число: на нескольких легальных операциях одна ошибка даёт десятки процентов.</p>

  <h2>Итог и рекомендации по правилам</h2>
  <p style="font-size:13px;">{html.escape(_summary_ru(m, slice_label, lang))}</p>
  <ul style="font-size:12px;">{rec_rows_html or '<li>Изменения параметров не предлагаются.</li>'}</ul>

  <div class="disclaimer">Отчёт построен на изолированных синтетических данных виртуального банка. Не содержит реальных клиентских данных и не относится к промышленной инфраструктуре банка.</div>
</body>
</html>"""


def build_benchmark_csv(bm: BenchmarkRun) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "seed",
            "split_name",
            "base_recall",
            "base_precision",
            "base_f1",
            "base_fpr",
            "base_tp",
            "base_fp",
            "base_fn",
            "cand_recall",
            "cand_precision",
            "cand_f1",
            "cand_fpr",
            "cand_tp",
            "cand_fp",
            "cand_fn",
            "recall_delta",
            "f1_delta",
            "fpr_delta",
        ]
    )
    for row in bm.per_seed_results_json or []:
        b = row.get("baseline") or {}
        c = row.get("candidate") or {}
        d = row.get("delta") or {}
        writer.writerow(
            [
                row.get("seed"),
                row.get("split_name"),
                b.get("recall"),
                b.get("precision"),
                b.get("f1_score"),
                b.get("false_positive_rate"),
                b.get("true_positives"),
                b.get("false_positives"),
                b.get("false_negatives"),
                c.get("recall", ""),
                c.get("precision", ""),
                c.get("f1_score", ""),
                c.get("false_positive_rate", ""),
                c.get("true_positives", ""),
                c.get("false_positives", ""),
                c.get("false_negatives", ""),
                d.get("recall", ""),
                d.get("f1_score", ""),
                d.get("false_positive_rate", ""),
            ]
        )
    return buf.getvalue()
