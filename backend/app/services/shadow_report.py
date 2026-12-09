"""HTML and JSON reports of a shadow run: the same numbers and the same honesty rules as the screen.

- the stream is labelled (new synthetic set, its seed, operation and fraud counts, source seed);
- disagreements are split by type with money, and inside each type into fraud / legitimate;
- money of each side is split by routing: blocked / manual review / passed unchecked, false blocks next to it;
- the verdict, the rule that produced it and every check are printed; nothing is switched on automatically;
- green only for "can be enabled" with new detection >= 50%, red for "do not enable", amber otherwise;
- anything missing is "н/д" / "дерек жоқ" / "n/a", never 0.

Screen strings live in shadow_texts.json (a copy of frontend i18n/shadow.ts; a frontend test keeps them equal).
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..models import ShadowRun
from .reports import PCT_UNAVAILABLE, _fmt_kzt, fmt_pct
from .shadow_mode import SHADOW_THRESHOLDS

GREEN_MIN_DETECTION = 0.5
SCREEN_TEXTS: Dict[str, Dict[str, Any]] = json.loads(
    (Path(__file__).with_name("shadow_texts.json")).read_text(encoding="utf-8")
)

REPORT_TEXTS: Dict[str, Dict[str, Any]] = {
    "ru": {
        "report": "Отчёт",
        "setup": "Прогон #{id} · исходная проверка #{evo} · {sec} с",
        "step3": "Вердикт шага 3: {v}",
        "disagree_title": "Расхождения · весь поток · {ops} операций",
        "kind_cols": ["Тип", "Операций", "Сумма", "Мошенничество", "Законные"],
        "total_disagree": "Всего расхождений",
        "fraud_group": "Мошеннические операции ({fraud}) — куда их направили правила",
        "list_title": "Все расхождения ({n})",
    },
    "kk": {
        "report": "Есеп",
        "setup": "Іске қосу #{id} · бастапқы тексеру #{evo} · {sec} с",
        "step3": "3-қадам үкімі: {v}",
        "disagree_title": "Айырмашылықтар · бүкіл ағын · {ops} операция",
        "kind_cols": ["Түрі", "Операция", "Сома", "Алаяқтық", "Заңды"],
        "total_disagree": "Барлық айырмашылықтар",
        "fraud_group": "Алаяқтық операциялар ({fraud}) — ережелер оларды қайда жіберді",
        "list_title": "Барлық айырмашылықтар ({n})",
    },
    "en": {
        "report": "Report",
        "setup": "Run #{id} · source check #{evo} · {sec} s",
        "step3": "Step 3 verdict: {v}",
        "disagree_title": "Disagreements · whole stream · {ops} operations",
        "kind_cols": ["Type", "Operations", "Amount", "Fraud", "Legitimate"],
        "total_disagree": "All disagreements",
        "fraud_group": "Fraudulent operations ({fraud}) — where the rules sent them",
        "list_title": "All disagreements ({n})",
    },
}

DIFF_KINDS = ("new_block_old_pass", "new_pass_old_block", "review_diff")
TONE_CLS = {"green": "good", "amber": "warn", "red": "bad"}


def verdict_tone(verdict: Optional[str], new_recall: Optional[float]) -> str:
    """Same rule as the screen (frontend utils/shadow.shadowVerdictTone)."""
    if verdict == "do_not_enable":
        return "red"
    if verdict == "enable" and isinstance(new_recall, (int, float)) and new_recall >= GREEN_MIN_DETECTION:
        return "green"
    return "amber"


def _lang(lang: str) -> str:
    return lang if lang in SCREEN_TEXTS else "ru"


def _fill(template: str, **kw: Any) -> str:
    out = template
    for k, v in kw.items():
        out = out.replace("{" + k + "}", str(v))
    return out


def _int(v: Any, lang: str) -> str:
    if v is None:
        return PCT_UNAVAILABLE[lang]
    s = f"{int(v):,}"
    return s.replace(",", " ") if lang != "en" else s


def _money(v: Any, lang: str) -> str:
    if v is None:
        return PCT_UNAVAILABLE[lang]
    return _fmt_kzt(v).replace(" ", " ")


def _pct(share: Any, lang: str, digits: int = 1) -> str:
    return fmt_pct(None if share is None else float(share) * 100, lang, digits)


def _thresholds(run: ShadowRun) -> Dict[str, Any]:
    return {**SHADOW_THRESHOLDS, **((run.verdict_json or {}).get("thresholds") or {})}


def _th_vars(th: Dict[str, Any], lang: str) -> Dict[str, Any]:
    return {
        "fpr": fmt_pct(th["max_fpr"] * 100, lang, 1),
        "det": fmt_pct(th["min_detection"] * 100, lang, 0),
        "minf": th["min_fraud_operations"],
    }


def _check_value(key: str, v: Any, lang: str) -> str:
    if v is None:
        return PCT_UNAVAILABLE[lang]
    if key == "enough_fraud":
        return _int(v, lang)
    if key in ("fraud_not_released", "false_blocks_not_above_intercepted"):
        return _money(v, lang)
    if key == "fpr_within_limit":
        return _pct(v, lang, 2)
    return _pct(v, lang, 1)


def _check_label(c: Dict[str, Any], lang: str, th: Dict[str, Any]) -> str:
    """Same text as the screen: the label, the value and (for comparisons between the two sides) the limit."""
    tx = SCREEN_TEXTS[lang]
    label = _fill(tx["checks"].get(c["key"], c["key"]), **_th_vars(th, lang))
    out = f"{label}: {_check_value(c['key'], c.get('value'), lang)}"
    if c.get("limit") is not None and c["key"] not in ("enough_fraud", "detection_at_least_min", "fpr_within_limit"):
        out += f" / {_check_value(c['key'], c['limit'], lang)}"
    return out


def build_shadow_report(run: ShadowRun, lang: str = "ru") -> Dict[str, Any]:
    lang = _lang(lang)
    tx, rt = SCREEN_TEXTS[lang], REPORT_TEXTS[lang]
    stream = run.stream_json or {}
    s = run.summary_json or {}
    vd = run.verdict_json or {}
    th = _thresholds(run)
    new_recall = (s.get("new") or {}).get("recall")
    tone = verdict_tone(run.verdict, new_recall)
    disagreements = [d for d in (run.decisions_json or []) if d.get("kind") != "same"]

    def side(key: str, label: str) -> Dict[str, Any]:
        r = s.get(key) or {}
        return {
            "rules": label,
            "detection": r.get("recall"),
            "detection_label": _pct(r.get("recall"), lang),
            "fraud_blocked": {"count": r.get("blocked_fraud"), "amount": r.get("blocked_fraud_amount")},
            "fraud_manual_review": {"count": r.get("review_fraud"), "amount": r.get("review_fraud_amount")},
            "fraud_passed_unchecked": {"count": r.get("allowed_fraud"), "amount": r.get("allowed_fraud_amount")},
            "false_blocks": {"count": r.get("false_blocks"), "amount": r.get("false_block_amount")},
            "false_positive_rate": r.get("false_positive_rate"),
            "legit_sent_to_review": r.get("review_legit"),
        }

    return {
        "report": "shadow_mode",
        "id": run.id,
        "lang": lang,
        "title": tx["title"],
        "evolution_run_id": run.evolution_run_id,
        "current_rules": run.current_label,
        "new_rules": run.new_label,
        "step3_verdict": run.step3_verdict,
        "dataset": {
            **stream,
            "label": _fill(
                tx["stream"],
                seed=stream.get("seed"),
                ops=_int(stream.get("transaction_count"), lang),
                fraud=_int(stream.get("fraud_operations"), lang),
                cust=_int(stream.get("customer_count"), lang),
            ),
            "note": _fill(tx["streamNote"], src=stream.get("source_seed")),
        },
        "scope": {"slice": "whole_stream", "operations": s.get("operations"), "fraud_operations": s.get("fraud_operations")},
        "totals": {
            "operations": s.get("operations"),
            "same": s.get("same"),
            "disagreements": s.get("disagreements"),
            "fraud_operations": s.get("fraud_operations"),
            "fraud_amount": s.get("fraud_amount"),
            "legit_operations": s.get("legit_operations"),
        },
        "disagreements_by_type": [
            {"type": k, "label": tx["kinds"][k], **((s.get("kinds") or {}).get(k) or {})} for k in DIFF_KINDS
        ],
        "money": {
            "intercepted_fraud_amount": s.get("intercepted_fraud_amount"),
            "added_false_block_amount": s.get("added_false_block_amount"),
            "released_fraud_amount": s.get("released_fraud_amount"),
            "removed_false_block_amount": s.get("removed_false_block_amount"),
        },
        "sides": [side("old", f"{tx['current']} · {run.current_label}"), side("new", f"{tx['next']} · {run.new_label}")],
        "verdict": {
            "key": run.verdict,
            "label": tx["verdict"].get(run.verdict, run.verdict),
            "tone": tone,
            "failed": vd.get("failed") or [],
            "action_taken": None,
            "note": f"{tx['noAction']} {tx['reviewMeaning']}",
            "rule": _fill(tx["ruleText"], **_th_vars(th, lang)),
            "thresholds": th,
            "checks": [{**c, "label": _check_label(c, lang, th)} for c in vd.get("checks") or []],
        },
        "disagreements": [
            {
                "n": d.get("n"),
                "operation": d.get("code"),
                "amount": d.get("amount"),
                "type": d.get("kind"),
                "current": (d.get("old") or {}).get("route"),
                "new": (d.get("new") or {}).get("route"),
                "fraud": d.get("fraud"),
            }
            for d in disagreements
        ],
        "duration_ms": run.duration_ms,
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "setup_label": rt["setup"].format(id=run.id, evo=run.evolution_run_id, sec=round((run.duration_ms or 0) / 1000, 2)),
    }


def build_shadow_html(run: ShadowRun, lang: str = "ru") -> str:
    lang = _lang(lang)
    tx, rt = SCREEN_TEXTS[lang], REPORT_TEXTS[lang]
    rep = build_shadow_report(run, lang)
    e = html.escape
    tot = rep["totals"]

    kind_rows = ""
    for k in rep["disagreements_by_type"]:
        kind_rows += (
            f"<tr><td>{e(k['label'])}</td><td class='num'>{_int(k.get('count'), lang)}</td>"
            f"<td class='num'>{_money(k.get('amount'), lang)}</td>"
            f"<td class='num'>{_int(k.get('fraud_count'), lang)} · {_money(k.get('fraud_amount'), lang)}</td>"
            f"<td class='num'>{_int(k.get('legit_count'), lang)} · {_money(k.get('legit_amount'), lang)}</td></tr>"
        )
    kind_rows += (
        f"<tr class='tot'><td>{e(rt['total_disagree'])}</td><td class='num'>{_int(tot['disagreements'], lang)}</td>"
        f"<td colspan='3'></td></tr>"
        f"<tr><td>{e(tx['same'])}</td><td class='num'>{_int(tot['same'], lang)}</td><td colspan='3'></td></tr>"
    )

    side_rows = ""
    for sd in rep["sides"]:
        fb = sd["false_blocks"]
        side_rows += (
            f"<tr><td>{e(sd['rules'])}</td><td class='num'>{e(sd['detection_label'])}</td>"
            + "".join(
                f"<td class='num'>{_int(sd[key]['count'], lang)} · {_money(sd[key]['amount'], lang)}</td>"
                for key in ("fraud_blocked", "fraud_manual_review", "fraud_passed_unchecked")
            )
            + f"<td class='num {'warn' if (fb['count'] or 0) > 0 else ''}'>{_int(fb['count'], lang)} · {_money(fb['amount'], lang)}</td></tr>"
        )

    vd = rep["verdict"]
    checks = "".join(
        f"<li class='{'' if c['passed'] else 'bad'}'>{'✓' if c['passed'] else '✗'} {e(c['label'])}</li>" for c in vd["checks"]
    )
    route = tx["route"]
    list_rows = "".join(
        f"<tr><td>{e(str(d['operation']))}</td><td class='num'>{_money(d['amount'], lang)}</td>"
        f"<td>{e(tx['kinds'].get(d['type'], d['type']))}</td>"
        f"<td>{e(route.get(d['current'], d['current']))}</td><td>{e(route.get(d['new'], d['new']))}</td>"
        f"<td class='{'warn' if d['fraud'] else ''}'>{e(tx['isFraud'] if d['fraud'] else tx['isLegit'])}</td></tr>"
        for d in rep["disagreements"]
    )
    step3 = ""
    if run.step3_verdict != "improved":
        step3 = f"<p class='warn'>{e(tx['step3NotImproved'])} ({e(rt['step3'].format(v=run.step3_verdict))})</p>"

    return f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>VIGILIA · {e(tx['title'])} #{run.id}</title>
<style>
body{{font-family:Inter,Segoe UI,Arial,sans-serif;color:#111;margin:28px;max-width:1200px}}
h1{{font-size:24px;margin:0 0 4px}} h2{{font-size:17px;margin:22px 0 8px}}
.sub{{color:#667;font-size:12px}} .bad{{color:#C62828}} .good{{color:#15803D}} .warn{{color:#B26A00}}
table{{border-collapse:collapse;width:100%;font-size:13px}} th,td{{border:1px solid #DDE;padding:6px 8px;vertical-align:top;text-align:left}}
th{{background:#F4F6F8}} td.num{{text-align:right;white-space:nowrap}} tr.tot td{{font-weight:600}}
.chip{{display:inline-block;border:1px solid currentColor;border-radius:999px;padding:1px 10px;font-size:14px;font-weight:600}}
ul.checks{{list-style:none;padding:0}}
</style></head><body>
<h1>VIGILIA · {e(tx['title'])} · {e(rt['report'])} #{run.id}</h1>
<p>{e(_fill(tx['rules'], cur=run.current_label, new=run.new_label))}<br>
<strong>{e(rep['dataset']['label'])}</strong><br><span class="sub">{e(rep['dataset']['note'])} · {e(rep['setup_label'])}</span></p>
{step3}
<h2>{e(tx['resultTitle'])} <span class="chip {TONE_CLS[vd['tone']]}">{e(vd['label'])}</span></h2>
<p>{e(vd['note'])}</p>
<h2>{e(rt['disagree_title'].format(ops=_int(tot['operations'], lang)))}</h2>
<table><thead><tr>{''.join(f'<th>{e(c)}</th>' for c in rt['kind_cols'])}</tr></thead><tbody>{kind_rows}</tbody></table>
<h2>{e(_fill(tx['tableTitle'], ops=_int(tot['operations'], lang), fraud=_int(tot['fraud_operations'], lang)))}</h2>
<p class="sub">{e(rt['fraud_group'].format(fraud=_int(tot['fraud_operations'], lang)))}</p>
<table><thead><tr><th>{e(tx['colRules'])}</th><th>{e(tx['colDetect'])}</th><th>{e(tx['colBlocked'])}</th><th>{e(tx['colReview'])}</th><th>{e(tx['colPassed'])}</th><th>{e(tx['colFalse'])}</th></tr></thead>
<tbody>{side_rows}</tbody></table>
<h2>{e(tx['ruleTitle'])}</h2><p>{e(vd['rule'])}</p><ul class="checks">{checks}</ul>
<h2>{e(rt['list_title'].format(n=_int(len(rep['disagreements']), lang)))}</h2>
<table><thead><tr><th>{e(tx['colOp'])}</th><th>{e(tx['colAmount'])}</th><th>{e(rt['kind_cols'][0])}</th><th>{e(tx['colOld'])}</th><th>{e(tx['colNew'])}</th><th>{e(tx['colTruth'])}</th></tr></thead>
<tbody>{list_rows}</tbody></table>
</body></html>"""
