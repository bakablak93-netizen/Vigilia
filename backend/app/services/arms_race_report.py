"""HTML and JSON reports of an arms race: the same numbers and the same honesty rules as the screen.

- every number carries its slice and operation count;
- a lost round is red; "closed" is green only with control-slice detection >= 50%, amber otherwise;
- "no bypass found in N attempts" is grey and never called invulnerable;
- a fix that was never broken has a lower-bound lifetime ("≥ M, race stopped");
- a heatmap cell with too few attempts is "too little data", not a share and not a colour;
- anything missing is "н/д" / "дерек жоқ" / "n/a".
"""

from __future__ import annotations

import html
import math
from typing import Any, Dict, List, Optional

from ..models import ArmsRace
from .reports import PCT_UNAVAILABLE, _fmt_kzt, fmt_pct

GREEN_MIN_DETECTION = 0.5

TEXTS: Dict[str, Dict[str, Any]] = {
    "ru": {
        "title": "Гонка вооружений",
        "report": "Отчёт",
        "lead": "Атакующий ищет обход исправленных правил, VIGILIA правит и проверяет правку.",
        "start": "Стартовые правила",
        "start_adopted": "правка, принятая на шаге 3",
        "start_not_adopted": "правка шага 3 не принята — стартуют исходные правила",
        "setup": "раундов: {rounds} · попыток на раунд: {budget} · seed {seed} · {sec} с",
        "precomputed": "предрасчитано",
        "summary": "Итог: закрыто {d} · проиграно {l} · обход не найден {n}",
        "outcome": {"defended": "закрыто", "defended_weak": "закрыто, выявление ниже 50%", "lost": "проиграно", "no_bypass_found": "обход не найден"},
        "cols": ["Раунд", "Исход", "Атакующий", "Пропускает без проверки", "Правка", "Контрольный срез", "Сдвиг ±10–15%", "Тот же обход у других клиентов"],
        "first": "обход на попытке {n} из {budget}; удачных: {k} из {budget}",
        "not_found": "обход не найден за {budget} попыток",
        "attack_scope": "целевых клиентов: {c} · операций: {ops}",
        "no_change": "правка не найдена",
        "not_needed": "правка не требовалась",
        "recall": "выявление",
        "false_blocks": "ложные блокировки",
        "passed": "пройден",
        "failed": "не пройден",
        "unchecked": "без проверки",
        "reasons": {
            "bypass_still_open": "обход остаётся открытым у других клиентов",
            "control_recall_drop": "выявление на контрольном срезе упало",
            "false_blocks_over_limit": "ложных блокировок больше допуска",
            "shift_unstable": "не выдерживает сдвиг ±10–15%",
            "no_candidate": "правка без регрессии не найдена",
        },
        "lifetime_title": "Срок жизни исправлений",
        "lifetime_none": "Принятых исправлений нет.",
        "lifetime_fix": "Правка раунда {n}",
        "lifetime_held": "продержалась раундов: {m} · сломана в раунде {r} на попытке {a}",
        "lifetime_censored": "продержалась раундов: ≥ {m} (гонка остановлена)",
        "lifetime_note": "Счёт — раунды подряд без нового обхода после принятия правки.",
        "heat_title": "Где чаще находился обход",
        "heat_note": "Доля = обходы / попытки в ячейке. Меньше {min} попыток — «мало данных». Правила между раундами менялись.",
        "heat_total": "Попыток всего: {total} ({rounds} × {budget})",
        "heat_top": "Топ-3 ячейки",
        "low_data": "мало данных",
        "control_final": "Правила после гонки",
        "slice": "контрольный срез · {tx} операций · {risk} рискованных",
        "dims": {
            "time_of_day": "Время суток",
            "amount_mult": "Сумма, × типичного макс.",
            "n_ops": "Операций в эпизоде",
            "spacing_min": "Интервал, мин",
            "device_or_geo_change": "Смена устройства / гео",
            "channel": "Канал",
        },
        "bins": {"day": "день", "night": "ночь", "no": "нет", "yes": "да", "mobile_app": "приложение", "web_banking": "веб-банк", "api_gateway": "API"},
        "params": "{n} оп. × {m}× макс. · каждые {s} мин · {tod} · {ch}",
    },
    "kk": {
        "title": "Қару-жарақ жарысы",
        "report": "Есеп",
        "lead": "Шабуылдаушы түзетілген ережелерді айналып өтуді іздейді, VIGILIA түзетеді және тексереді.",
        "start": "Бастапқы ережелер",
        "start_adopted": "3-қадамда қабылданған түзету",
        "start_not_adopted": "3-қадам түзетуі қабылданбады — бастапқы ережелер",
        "setup": "раундтар: {rounds} · раундқа әрекет: {budget} · seed {seed} · {sec} с",
        "precomputed": "алдын ала есептелген",
        "summary": "Қорытынды: жабылды {d} · ұтылды {l} · айналып өту табылмады {n}",
        "outcome": {"defended": "жабылды", "defended_weak": "жабылды, анықтау 50%-дан төмен", "lost": "ұтылды", "no_bypass_found": "айналып өту табылмады"},
        "cols": ["Раунд", "Нәтиже", "Шабуылдаушы", "Тексерусіз өткізеді", "Түзету", "Бақылау бөлігі", "Ығысу ±10–15%", "Басқа клиенттердегі сол айналып өту"],
        "first": "{budget} әрекеттің {n}-інде айналып өтті; сәтті: {budget} ішінен {k}",
        "not_found": "{budget} әрекетте айналып өту табылмады",
        "attack_scope": "мақсатты клиенттер: {c} · операциялар: {ops}",
        "no_change": "түзету табылмады",
        "not_needed": "түзету қажет болмады",
        "recall": "анықтау",
        "false_blocks": "қате бұғаттаулар",
        "passed": "өтті",
        "failed": "өтпеді",
        "unchecked": "тексерусіз",
        "reasons": {
            "bypass_still_open": "басқа клиенттерде айналып өту ашық қалды",
            "control_recall_drop": "бақылау бөлігінде анықтау төмендеді",
            "false_blocks_over_limit": "қате бұғаттаулар рұқсаттан көп",
            "shift_unstable": "±10–15% ығысуға шыдамайды",
            "no_candidate": "регрессиясыз түзету табылмады",
        },
        "lifetime_title": "Түзетулердің өмір сүру ұзақтығы",
        "lifetime_none": "Қабылданған түзетулер жоқ.",
        "lifetime_fix": "{n}-раунд түзетуі",
        "lifetime_held": "шыдаған раундтар: {m} · {r}-раундта {a}-әрекетте бұзылды",
        "lifetime_censored": "шыдаған раундтар: ≥ {m} (жарыс тоқтатылды)",
        "lifetime_note": "Есеп — түзету қабылданғаннан кейін жаңа айналып өтусіз қатарынан раундтар.",
        "heat_title": "Айналып өту жиі қай жерде табылды",
        "heat_note": "Үлес = ұяшықтағы айналып өту / әрекет. {min}-дан аз әрекет — «дерек аз». Раундтар арасында ережелер өзгерді.",
        "heat_total": "Барлық әрекет: {total} ({rounds} × {budget})",
        "heat_top": "Үздік 3 ұяшық",
        "low_data": "дерек аз",
        "control_final": "Жарыстан кейінгі ережелер",
        "slice": "бақылау бөлігі · {tx} операция · {risk} қауіпті",
        "dims": {
            "time_of_day": "Тәулік уақыты",
            "amount_mult": "Сома, × типтік макс.",
            "n_ops": "Эпизодтағы операциялар",
            "spacing_min": "Аралық, мин",
            "device_or_geo_change": "Құрылғы / гео ауысуы",
            "channel": "Арна",
        },
        "bins": {"day": "күндіз", "night": "түнде", "no": "жоқ", "yes": "иә", "mobile_app": "қосымша", "web_banking": "веб-банк", "api_gateway": "API"},
        "params": "{n} оп. × {m}× макс. · әр {s} мин · {tod} · {ch}",
    },
    "en": {
        "title": "Arms race",
        "report": "Report",
        "lead": "An attacker searches for a bypass of the fixed rules; VIGILIA proposes a fix and verifies it.",
        "start": "Starting rules",
        "start_adopted": "fix adopted at step 3",
        "start_not_adopted": "the step-3 fix was not adopted — original rules",
        "setup": "rounds: {rounds} · attempts per round: {budget} · seed {seed} · {sec} s",
        "precomputed": "precomputed",
        "summary": "Result: closed {d} · lost {l} · no bypass found {n}",
        "outcome": {"defended": "closed", "defended_weak": "closed, detection below 50%", "lost": "lost", "no_bypass_found": "no bypass found"},
        "cols": ["Round", "Outcome", "Attacker", "Lets through unchecked", "Fix", "Control slice", "Shift ±10–15%", "Same bypass on other clients"],
        "first": "bypass at attempt {n} of {budget}; successful: {k} of {budget}",
        "not_found": "no bypass found in {budget} attempts",
        "attack_scope": "target clients: {c} · operations: {ops}",
        "no_change": "no fix found",
        "not_needed": "no fix needed",
        "recall": "detection",
        "false_blocks": "false blocks",
        "passed": "passed",
        "failed": "failed",
        "unchecked": "unchecked",
        "reasons": {
            "bypass_still_open": "the bypass stays open on other clients",
            "control_recall_drop": "detection dropped on the control slice",
            "false_blocks_over_limit": "more false blocks than allowed",
            "shift_unstable": "does not hold under the ±10–15% shift",
            "no_candidate": "no fix without regression found",
        },
        "lifetime_title": "Fix lifetime",
        "lifetime_none": "No fixes were adopted.",
        "lifetime_fix": "Round {n} fix",
        "lifetime_held": "rounds held: {m} · broken in round {r} at attempt {a}",
        "lifetime_censored": "rounds held: ≥ {m} (race stopped)",
        "lifetime_note": "Counted as rounds in a row without a new bypass after the fix was adopted.",
        "heat_title": "Where bypasses were found most often",
        "heat_note": "Share = bypasses / attempts in the cell. Fewer than {min} attempts — “too little data”. Rules changed between rounds.",
        "heat_total": "Attempts in total: {total} ({rounds} × {budget})",
        "heat_top": "Top 3 cells",
        "low_data": "too little data",
        "control_final": "Rules after the race",
        "slice": "held-out slice · {tx} operations · {risk} risky",
        "dims": {
            "time_of_day": "Time of day",
            "amount_mult": "Amount, × typical max",
            "n_ops": "Operations per episode",
            "spacing_min": "Spacing, min",
            "device_or_geo_change": "Device / geo change",
            "channel": "Channel",
        },
        "bins": {"day": "day", "night": "night", "no": "no", "yes": "yes", "mobile_app": "app", "web_banking": "web bank", "api_gateway": "API"},
        "params": "{n} ops × {m}× max · every {s} min · {tod} · {ch}",
    },
}

BIN_NUMERIC = {
    "lt_0_75": "< 0,75",
    "0_75_1_5": "0,75–1,5",
    "1_5_3": "1,5–3",
    "ge_3": "≥ 3",
    "1": "1",
    "2_3": "2–3",
    "4_6": "4–6",
    "le_5": "≤ 5",
    "6_20": "6–20",
    "gt_20": "> 20",
}


def _num(v: Any, lang: str, digits: int = 2) -> str:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return PCT_UNAVAILABLE.get(lang, "н/д")
    if math.isnan(x) or math.isinf(x):
        return PCT_UNAVAILABLE.get(lang, "н/д")
    s = f"{x:.{digits}f}".rstrip("0").rstrip(".")
    return s if lang == "en" else s.replace(".", ",")


def _share(v: Any) -> Optional[float]:
    """0..1 -> percent for fmt_pct; missing stays missing ("н/д"), never 0."""
    return None if v is None or v == "" else float(v) * 100


def _money(v: Any, lang: str) -> str:
    if v is None:
        return PCT_UNAVAILABLE.get(lang, "н/д")
    return _fmt_kzt(v).replace(" ", "\u00a0")  # an amount never wraps away from its digits or "₸"


def _bin_label(b: str, lang: str) -> str:
    tx = TEXTS[lang]
    if b in tx["bins"]:
        return tx["bins"][b]
    lbl = BIN_NUMERIC.get(b, b)
    return lbl.replace(",", ".") if lang == "en" else lbl


def round_tone(rd: Dict[str, Any]) -> str:
    """Same rule as the screen (frontend utils/armsRace.roundTone)."""
    if rd.get("outcome") == "lost":
        return "red"
    if rd.get("outcome") != "defended":
        return "neutral"
    ver = (rd.get("defense") or {}).get("verification") or {}
    recall = ((ver.get("control") or {}).get("after") or {}).get("recall")
    if not isinstance(recall, (int, float)):
        return "amber"
    return "green" if recall >= GREEN_MIN_DETECTION else "amber"


def _outcome_label(rd: Dict[str, Any], lang: str) -> str:
    o = TEXTS[lang]["outcome"]
    if rd.get("outcome") == "defended":
        return o["defended"] if round_tone(rd) == "green" else o["defended_weak"]
    return o.get(str(rd.get("outcome")), str(rd.get("outcome")))


def lifetime_label(l: Dict[str, Any], lang: str) -> str:
    tx = TEXTS[lang]
    if l.get("censored"):
        return tx["lifetime_censored"].format(m=l.get("held_rounds", 0))
    return tx["lifetime_held"].format(m=l.get("held_rounds", 0), r=l.get("broken_in_round"), a=l.get("broken_at_attempt"))


def _slice_label(scope: Dict[str, Any], lang: str) -> str:
    return TEXTS[lang]["slice"].format(tx=scope.get("transaction_count"), risk=scope.get("actual_risk_events"))


def build_arms_race_report(race: ArmsRace, lang: str = "ru") -> Dict[str, Any]:
    tx = TEXTS.get(lang, TEXTS["ru"])
    summ = race.summary_json or {}
    rounds_out: List[Dict[str, Any]] = []
    for rd in race.rounds_json or []:
        d = rd.get("defense") or {}
        ver: Optional[Dict[str, Any]] = d.get("verification")
        rounds_out.append(
            {
                "round": rd.get("round"),
                "outcome": rd.get("outcome"),
                "outcome_label": _outcome_label(rd, lang),
                "tone": round_tone(rd),
                "budget": rd.get("budget"),
                "first_bypass_attempt": rd.get("first_bypass_attempt"),
                "bypass_count": rd.get("bypass_count"),
                "attempts_recorded": len(rd.get("attempts") or []),
                "chosen_attempt": rd.get("chosen_attempt"),
                "bypass_params": rd.get("bypass"),
                "attack": rd.get("attack"),
                "fix": {
                    "changes": d.get("changes") or [],
                    "accepted": d.get("accepted") if rd.get("defense") is not None else None,
                    "reasons": d.get("reasons") or [],
                    "reason_labels": [tx["reasons"].get(r, r) for r in d.get("reasons") or []],
                },
                "control": None
                if not ver
                else {
                    "scope": ver["control"]["scope"],
                    "recall_before": ver["control"]["before"]["recall"],
                    "recall_after": ver["control"]["after"]["recall"],
                    "false_blocks_before": ver["control"]["before"]["false_positives"],
                    "false_blocks_after": ver["control"]["after"]["false_positives"],
                    "false_block_amount_after": ver["control"]["after"]["false_decline_amount"],
                },
                "shift": None
                if not ver
                else {
                    "scope": ver["shift"]["scope"],
                    "passed": ver["shift"]["passed"],
                    "recall_after": ver["shift"]["after"]["recall"],
                },
                "holdout": None
                if not ver
                else {
                    "clients": ver["holdout_attack"]["after"]["episodes"],
                    "operations": ver["holdout_attack"]["after"]["operations"],
                    "unchecked_amount_before": ver["holdout_attack"]["before"]["allowed_amount"],
                    "unchecked_amount_after": ver["holdout_attack"]["after"]["allowed_amount"],
                },
            }
        )
    lifetimes = [{**l, "label": lifetime_label(l, lang)} for l in summ.get("fix_lifetimes") or []]
    return {
        "report_type": "arms_race",
        "id": race.id,
        "title": tx["title"],
        "evolution_run_id": race.evolution_run_id,
        "start_config_label": race.start_config_label,
        "start_reason": race.start_reason,
        "seed": race.seed,
        "rounds_requested": race.rounds_requested,
        "budget": race.budget,
        "duration_ms": race.duration_ms,
        "precomputed": bool(race.precomputed),
        "summary": {k: summ.get(k) for k in ("rounds", "defended", "lost", "no_bypass_found")},
        "control_scope": summ.get("control_scope"),
        "control_start": summ.get("control_start"),
        "control_final": summ.get("control_final"),
        "rounds": rounds_out,
        "fix_lifetimes": lifetimes,
        "heatmap": summ.get("heatmap"),
        "heatmap_top": summ.get("heatmap_top"),
        "guardrails": (race.details_json or {}).get("guardrails"),
    }


TONE_CLS = {"green": "good", "amber": "warn", "red": "bad", "neutral": "muted"}


def build_arms_race_html(race: ArmsRace, lang: str = "ru") -> str:
    lang = lang if lang in TEXTS else "ru"
    tx = TEXTS[lang]
    rep = build_arms_race_report(race, lang)
    e = html.escape

    rows = ""
    for rd, raw in zip(rep["rounds"], race.rounds_json or []):
        if rd["first_bypass_attempt"] is None:
            attacker = tx["not_found"].format(budget=rd["budget"])
            passes = "—"
        else:
            p = rd["bypass_params"] or {}
            attacker = (
                tx["first"].format(n=rd["first_bypass_attempt"], budget=rd["budget"], k=rd["bypass_count"])
                + "<br><span class='sub'>"
                + e(
                    tx["params"].format(
                        n=p.get("n_ops"),
                        m=_num(p.get("amount_mult"), lang),
                        s=p.get("spacing_min"),
                        tod=tx["bins"]["night" if p.get("night") else "day"],
                        ch=tx["bins"].get(p.get("channel"), p.get("channel")),
                    )
                )
                + "</span>"
            )
            a = rd["attack"] or {}
            passes = (
                f"<strong>{e(_money(a.get('allowed_amount'), lang))}</strong><br><span class='sub'>"
                + e(tx["attack_scope"].format(c=a.get("episodes"), ops=a.get("operations")))
                + "</span>"
            )
        if raw.get("defense") is None:
            fix = e(tx["not_needed"])
        else:
            ch = rd["fix"]["changes"]
            fix = "; ".join(f"{e(c['rule'])}.{e(c['param'])} {_num(c['old'], lang)} → {_num(c['new'], lang)}" for c in ch) or e(tx["no_change"])
            if rd["fix"]["reason_labels"]:
                fix += "<br><span class='bad'>" + e("; ".join(rd["fix"]["reason_labels"])) + "</span>"
        if rd["control"]:
            c = rd["control"]
            control = (
                f"<span class='sub'>{e(_slice_label(c['scope'], lang))}</span><br>"
                f"{tx['recall']} {fmt_pct(c['recall_before'] * 100, lang)} → {fmt_pct(c['recall_after'] * 100, lang)}<br>"
                f"{tx['false_blocks']} {c['false_blocks_before']} → {c['false_blocks_after']} · {e(_money(c['false_block_amount_after'], lang))}"
            )
            sh = rd["shift"]
            shift = (
                f"<span class='{'' if sh['passed'] else 'bad'}'>{tx['passed'] if sh['passed'] else tx['failed']}</span><br>"
                f"<span class='sub'>{e(_slice_label(sh['scope'], lang))}</span><br>"
                f"{tx['recall']} {fmt_pct(sh['recall_after'] * 100, lang)}"
            )
            h = rd["holdout"]
            holdout = (
                f"<span class='{'bad' if h['unchecked_amount_after'] > 0 else ''}'>{tx['unchecked']}: "
                f"{e(_money(h['unchecked_amount_before'], lang))} → {e(_money(h['unchecked_amount_after'], lang))}</span><br>"
                f"<span class='sub'>{e(tx['attack_scope'].format(c=h['clients'], ops=h['operations']))}</span>"
            )
        else:
            na = PCT_UNAVAILABLE[lang]
            control = shift = holdout = f"<span class='muted'>{na}</span>"
        rows += (
            f"<tr><td class='num'>{rd['round']}</td>"
            f"<td><span class='chip {TONE_CLS[rd['tone']]}'>{e(rd['outcome_label'])}</span></td>"
            f"<td>{attacker}</td><td>{passes}</td><td>{fix}</td><td>{control}</td><td>{shift}</td><td>{holdout}</td></tr>"
        )

    life = "".join(
        f"<li><strong>{e(tx['lifetime_fix'].format(n=l['fix_round']))}:</strong> "
        f"<span class='{'bad' if (not l['censored'] and l['held_rounds'] == 0) else ''}'>{e(l['label'])}</span></li>"
        for l in rep["fix_lifetimes"]
    ) or f"<li>{e(tx['lifetime_none'])}</li>"

    hm = rep["heatmap"] or {"rows": [], "total_attempts": 0, "min_attempts": 5}
    heat_rows = ""
    for row in hm["rows"]:
        cells = ""
        for c in row["cells"]:
            label = e(_bin_label(c["bin"], lang))
            if c["low_data"] or c["share"] is None:
                cells += f"<td class='low'>{label}<br><em>{e(tx['low_data'])}</em> <span class='sub'>{c['bypasses']}/{c['attempts']}</span></td>"
            elif c["share"] <= 0:
                cells += f"<td class='zero'>{label}<br>{fmt_pct(0, lang, 0)} <span class='sub'>{c['bypasses']}/{c['attempts']}</span></td>"
            else:
                alpha = round(min(1.0, 0.18 + c["share"] * 0.82) * 0.55, 3)
                cells += (
                    f"<td style='background:rgba(239,68,68,{alpha})'>{label}<br>"
                    f"<strong>{fmt_pct(c['share'] * 100, lang, 0)}</strong> <span class='sub'>{c['bypasses']}/{c['attempts']}</span></td>"
                )
        heat_rows += f"<tr><th>{e(tx['dims'].get(row['dimension'], row['dimension']))}</th>{cells}</tr>"
    top = "".join(
        f"<li>{e(tx['dims'].get(c['dimension'], c['dimension']))}: {e(_bin_label(c['bin'], lang))} — "
        f"{fmt_pct(c['share'] * 100, lang, 0)} ({c['bypasses']}/{c['attempts']})</li>"
        for c in rep["heatmap_top"] or []
    )

    cs, cf, cscope = rep["control_start"] or {}, rep["control_final"] or {}, rep["control_scope"] or {}
    summ = rep["summary"]
    lost_cls = "bad" if (summ.get("lost") or 0) > 0 else ""
    head_line = tx["summary"].format(d=summ.get("defended"), l=f"<span class='{lost_cls}'>{summ.get('lost')}</span>", n=summ.get("no_bypass_found"))
    setup = tx["setup"].format(
        rounds=race.rounds_requested, budget=race.budget, seed=race.seed, sec=_num(race.duration_ms / 1000, lang, 1)
    )
    start = f"{e(tx['start'])}: <strong>{e(race.start_config_label)}</strong> ({e(tx['start_adopted'] if race.start_reason == 'adopted_candidate' else tx['start_not_adopted'])})"
    pre = f" <span class='chip warn'>{e(tx['precomputed'])}</span>" if race.precomputed else ""

    return f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>VIGILIA · {e(tx['title'])} #{race.id}</title>
<style>
body{{font-family:Inter,Segoe UI,Arial,sans-serif;color:#111;margin:28px;max-width:1400px}}
h1{{font-size:24px;margin:0 0 4px}} h2{{font-size:17px;margin:22px 0 8px}}
.sub{{color:#667;font-size:12px}} .muted{{color:#667}} .bad{{color:#C62828}} .good{{color:#15803D}} .warn{{color:#B26A00}}
table{{border-collapse:collapse;width:100%;font-size:13px}} th,td{{border:1px solid #DDE;padding:6px 8px;vertical-align:top;text-align:left}}
th{{background:#F4F6F8}} td.num{{text-align:right}}
.chip{{display:inline-block;border:1px solid currentColor;border-radius:999px;padding:1px 8px;font-size:12px;font-weight:600;white-space:nowrap}}
td.low{{background:repeating-linear-gradient(135deg,#EEF0F2 0 4px,#fff 4px 8px);color:#667}}
td.zero{{background:#F7F8F9}}
</style></head><body>
<h1>VIGILIA · {e(tx['title'])} #{race.id}{pre}</h1>
<p>{e(tx['lead'])}<br>{start}<br><span class="sub">{e(setup)}</span></p>
<p><strong>{head_line}</strong></p>
<table><thead><tr>{''.join(f'<th>{e(c)}</th>' for c in tx['cols'])}</tr></thead><tbody>{rows}</tbody></table>
<h2>{e(tx['lifetime_title'])}</h2><ul>{life}</ul><p class="sub">{e(tx['lifetime_note'])}</p>
<p>{e(tx['control_final'])} · {e(_slice_label(cscope, lang))}: {tx['recall']} {fmt_pct(_share(cs.get('recall')), lang)} → {fmt_pct(_share(cf.get('recall')), lang)} · {tx['false_blocks']} {cs.get('false_positives', PCT_UNAVAILABLE[lang])} → {cf.get('false_positives', PCT_UNAVAILABLE[lang])}</p>
<h2>{e(tx['heat_title'])}</h2>
<table><tbody>{heat_rows}</tbody></table>
<p class="sub">{e(tx['heat_total'].format(total=hm['total_attempts'], rounds=race.rounds_requested, budget=race.budget))} · {e(tx['heat_note'].format(min=hm['min_attempts']))}</p>
<h3>{e(tx['heat_top'])}</h3><ol>{top}</ol>
</body></html>"""
