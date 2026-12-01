"""
Recommendation texts in Russian, Kazakh and English.

A recommendation is generated once with a template key and its measured parameters
({"key": ..., "params": {...}}); every language is rendered from the same numbers, so RU, KZ and
EN always say the same thing. English output reproduces the historical analyst wording.

Parameters named "scenario" or "rule" hold technical keys (account_takeover_ato, ...) and are
rendered as human names. Numeric strings get a decimal comma in Russian and Kazakh.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

LANGS = ("ru", "kk", "en")


def norm_lang(lang: Optional[str]) -> str:
    """'kz' (as users write it) and 'kk' (ISO 639) are both Kazakh; anything unknown is Russian."""
    code = (lang or "ru").strip().lower()
    if code in ("kz", "kk", "kaz"):
        return "kk"
    return code if code in LANGS else "ru"


SCENARIO_NAMES: Dict[str, Dict[str, str]] = {
    "ru": {
        "normal_activity": "Обычная активность",
        "unusual_amount": "Необычная сумма",
        "new_recipient_risk": "Новый получатель",
        "duplicate_payment": "Повторный платёж",
        "suspicious_sequence": "Подозрительная серия",
        "structuring_smurfing": "Дробление суммы",
        "account_takeover_ato": "Захват аккаунта (ATO)",
    },
    "kk": {
        "normal_activity": "Қалыпты белсенділік",
        "unusual_amount": "Әдеттен тыс сома",
        "new_recipient_risk": "Жаңа алушы",
        "duplicate_payment": "Қайталанатын төлем",
        "suspicious_sequence": "Күдікті тізбек",
        "structuring_smurfing": "Соманы бөлшектеу",
        "account_takeover_ato": "Аккаунтты басып алу (ATO)",
    },
    "en": {
        "normal_activity": "Normal activity",
        "unusual_amount": "Unusual amount",
        "new_recipient_risk": "New recipient",
        "duplicate_payment": "Duplicate payment",
        "suspicious_sequence": "Suspicious sequence",
        "structuring_smurfing": "Structuring (smurfing)",
        "account_takeover_ato": "Account takeover (ATO)",
    },
}

RULE_NAMES: Dict[str, Dict[str, str]] = {
    lang: {
        **SCENARIO_NAMES[lang],
        "unusual_frequency": {"ru": "Частота операций", "kk": "Операциялар жиілігі", "en": "Transaction frequency"}[lang],
        "global": {"ru": "Общий порог решения", "kk": "Жалпы шешім шегі", "en": "Global decision threshold"}[lang],
        "decision_threshold": {"ru": "Общий порог решения", "kk": "Жалпы шешім шегі", "en": "Global decision threshold"}[lang],
    }
    for lang in LANGS
}


def scenario_name(key: str, lang: str) -> str:
    return SCENARIO_NAMES[norm_lang(lang)].get(key, key)


def rule_name(key: str, lang: str) -> str:
    lang = norm_lang(lang)
    for prefix in ("hypothesis_", "fp_"):
        if key.startswith(prefix):
            key = key[len(prefix):]
    return RULE_NAMES[lang].get(key, SCENARIO_NAMES[lang].get(key, key))


T = Dict[str, str]  # one text in three languages

# Each template: title, explanation parts (rendered in order, a part with "requires" is skipped when that
# parameter is missing — e.g. no measurement), expected_impact.
TEMPLATES: Dict[str, Dict[str, Any]] = {
    # ------------------------------------------------------------------ internal AI analyst
    "missed_amount_outliers": {
        "title": {
            "en": "Lower unusual amount multiplier threshold and raise rule weight",
            "ru": "Снизить порог кратности суммы и повысить вес правила «Необычная сумма»",
            "kk": "«Әдеттен тыс сома» ережесінің еселік шегін төмендетіп, салмағын арттыру",
        },
        "explanation": [
            {
                "en": "{n} unusual-amount risk events scored avg {avg_score} (< {threshold}).",
                "ru": "{n} рискованных операций с необычной суммой получили в среднем {avg_score} балла риска при пороге блокировки {threshold}.",
                "kk": "Әдеттен тыс сомасы бар {n} қауіпті операция орташа есеппен {avg_score} тәуекел балын алды, ал бұғаттау шегі — {threshold}.",
            },
            {
                "requires": "ratio_span",
                "en": "Missed events had amount-to-typical-max ratios of {ratio_span}x against the {old_thresh}x threshold.",
                "ru": "У пропущенных операций сумма превышала обычный максимум клиента в {ratio_span} раза при пороге {old_thresh}.",
                "kk": "Өткізілген операцияларда сома клиенттің әдеттегі максимумынан {ratio_span} есе асты, ал шек — {old_thresh}.",
            },
        ],
        "expected_impact": {
            "en": "Captures moderate-to-high amount deviations when paired with channel/recipient context.",
            "ru": "Ловит умеренные и крупные отклонения суммы в сочетании с контекстом канала и получателя.",
            "kk": "Арна мен алушы контекстімен бірге сомадағы орташа және ірі ауытқуларды ұстайды.",
        },
    },
    "missed_new_recipient_context": {
        "title": {
            "en": "Tighten contextual amount ratio for new recipients",
            "ru": "Ужесточить порог суммы для переводов новым получателям",
            "kk": "Жаңа алушыларға аударымдар үшін сома шегін қатайту",
        },
        "explanation": [
            {
                "en": "{n} risky new-recipient transfers scored avg {avg_score}.",
                "ru": "{n} рискованных переводов новым получателям получили в среднем {avg_score} балла риска.",
                "kk": "Жаңа алушыларға {n} қауіпті аударым орташа есеппен {avg_score} тәуекел балын алды.",
            },
            {
                "requires": "signals_span",
                "en": "Missed transfers carried {signals_span} contextual signals; the rule requires {required}.",
                "ru": "У пропущенных переводов было {signals_span} контекстных признаков риска, правило требует {required}.",
                "kk": "Өткізілген аударымдарда {signals_span} контекстік тәуекел белгісі болды, ереже {required} талап етеді.",
            },
        ],
        "expected_impact": {
            "en": "Counts an elevated amount as a risk signal from {new_ctx}x the customer's average instead of {old_ctx}x.",
            "ru": "Повышенная сумма считается признаком риска при превышении средней суммы клиента в {new_ctx} раза вместо {old_ctx}.",
            "kk": "Жоғары сома клиенттің орташа сомасынан {old_ctx} емес, {new_ctx} есе асқанда тәуекел белгісі саналады.",
        },
    },
    "narrow_duplicate_window": {
        "title": {
            "en": "Expand duplicate payment detection window and weight",
            "ru": "Расширить окно поиска повторных платежей и повысить вес правила",
            "kk": "Қайталанатын төлемдерді іздеу терезесін кеңейтіп, ереже салмағын арттыру",
        },
        "explanation": [
            {
                "en": "{n} duplicate payment events were missed (avg score={avg_score}).",
                "ru": "Пропущено повторных платежей: {n} (средний балл риска {avg_score}).",
                "kk": "Өткізілген қайталанатын төлемдер: {n} (орташа тәуекел балы {avg_score}).",
            },
            {
                "requires": "min_span",
                "en": "Missed retries came {min_span} min after the matching payment; the window is {old_win} min.",
                "ru": "Пропущенные повторы приходили через {min_span} мин после исходного платежа, а окно правила — {old_win} мин.",
                "kk": "Өткізілген қайталаулар бастапқы төлемнен {min_span} мин кейін келді, ал ереже терезесі — {old_win} мин.",
            },
        ],
        "expected_impact": {
            "en": "Matches near-identical retries up to {new_win} minutes after the original payment.",
            "ru": "Находит почти одинаковые повторы в течение {new_win} мин после исходного платежа.",
            "kk": "Бастапқы төлемнен кейін {new_win} мин ішіндегі бірдей дерлік қайталауларды табады.",
        },
    },
    "missed_burst_sequences": {
        "title": {
            "en": "Widen sequence burst window and lower burst count threshold",
            "ru": "Расширить окно серии операций и снизить порог числа операций в серии",
            "kk": "Операциялар сериясының терезесін кеңейтіп, сериядағы операциялар санының шегін төмендету",
        },
        "explanation": [
            {
                "en": "{n} sequence anomalies were missed (avg score={avg_score}).",
                "ru": "Пропущено подозрительных серий: {n} (средний балл риска {avg_score}).",
                "kk": "Өткізілген күдікті сериялар: {n} (орташа тәуекел балы {avg_score}).",
            },
            {
                "requires": "ops_span",
                "en": "Missed sequences had {ops_span} operations in the {old_win}-min window; the burst threshold is {old_thresh}.",
                "ru": "В пропущенных сериях было {ops_span} операций за {old_win} мин, а порог серии — {old_thresh}.",
                "kk": "Өткізілген серияларда {old_win} мин ішінде {ops_span} операция болды, ал серия шегі — {old_thresh}.",
            },
        ],
        "expected_impact": {
            "en": "Flags bursts of {new_thresh}+ operations within {new_win} min; the dampening for routine business B2B invoices is unchanged.",
            "ru": "Отмечает серии от {new_thresh} операций за {new_win} мин; поправка для обычных B2B-счетов бизнеса не меняется.",
            "kk": "{new_win} мин ішінде {new_thresh} және одан көп операциядан тұратын серияларды белгілейді; бизнестің әдеттегі B2B шоттарына арналған түзету өзгермейді.",
        },
    },
    "velocity_sensitivity": {
        "title": {
            "en": "Adjust rolling hourly velocity threshold",
            "ru": "Скорректировать порог частоты операций за час",
            "kk": "Сағаттағы операциялар жиілігінің шегін түзету",
        },
        "explanation": [
            {
                "en": "Lowering frequency threshold from {old} to {new} tx/hour adds velocity score to rapid sequences; its effect on false positives is measured in validation.",
                "ru": "Снижение порога частоты с {old} до {new} операций в час добавляет балл риска быстрым сериям; влияние на ложные блокировки проверяется на срезе подбора.",
                "kk": "Жиілік шегін сағатына {old}-ден {new} операцияға дейін төмендету жылдам серияларға тәуекел балын қосады; жалған бұғаттауларға әсері іріктеу бөлігінде тексеріледі.",
            },
        ],
        "expected_impact": {
            "en": "Reinforces sequence detection through correlated velocity signals.",
            "ru": "Усиливает обнаружение серий за счёт связанных сигналов частоты.",
            "kk": "Байланысты жиілік сигналдары арқылы серияларды анықтауды күшейтеді.",
        },
    },
    "missed_structuring_splits": {
        "title": {
            "en": "Widen structuring window and detect {new_thresh}-slice sub-threshold splitting",
            "ru": "Расширить окно контроля дробления и ловить дробление на {new_thresh} части ниже порога",
            "kk": "Бөлшектеуді бақылау терезесін кеңейтіп, шектен төмен {new_thresh} бөлікке бөлшектеуді ұстау",
        },
        "explanation": [
            {
                "en": "{n} structuring transfers were missed (avg score={avg_score}).",
                "ru": "Пропущено переводов с дроблением суммы: {n} (средний балл риска {avg_score}).",
                "kk": "Соманы бөлшектеген өткізілген аударымдар: {n} (орташа тәуекел балы {avg_score}).",
            },
            {
                "requires": "slices_span",
                "en": "Missed series had {slices_span} slices inside the {old_win}-min window; the rule requires {old_thresh}.",
                "ru": "В пропущенных сериях было {slices_span} частей за {old_win} мин, а правило требует {old_thresh}.",
                "kk": "Өткізілген серияларда {old_win} мин ішінде {slices_span} бөлік болды, ал ереже {old_thresh} талап етеді.",
            },
            {
                "requires": "cum_span",
                "en": "Series with enough slices reached a cumulative {cum_span}x of typical max against the {old_ctx}x threshold.",
                "ru": "Серии с достаточным числом частей набрали в сумме {cum_span} обычного максимума клиента при пороге {old_ctx}.",
                "kk": "Бөліктері жеткілікті сериялардың жиынтығы клиенттің әдеттегі максимумынан {cum_span} есе болды, ал шек — {old_ctx}.",
            },
        ],
        "expected_impact": {
            "en": "Catches cumulative near-threshold structuring series while avoiding single normal errands.",
            "ru": "Ловит серии дробления с накопленной суммой около порога, не задевая единичные обычные платежи.",
            "kk": "Жиынтық сомасы шекке жақын бөлшектеу серияларын ұстайды, жеке әдеттегі төлемдерге тиіспейді.",
        },
    },
    "missed_account_takeover": {
        "title": {
            "en": "Extend device/geo shift lookback for rapid new-recipient cash-out",
            "ru": "Увеличить окно связи смены устройства или геолокации с быстрым выводом новому получателю",
            "kk": "Құрылғы не геолокация ауысуын жаңа алушыға жылдам шығарумен байланыстыру терезесін ұлғайту",
        },
        "explanation": [
            {
                "en": "{n} ATO transfers were missed (avg score={avg_score}).",
                "ru": "Пропущено переводов при захвате аккаунта: {n} (средний балл риска {avg_score}).",
                "kk": "Аккаунтты басып алу кезіндегі өткізілген аударымдар: {n} (орташа тәуекел балы {avg_score}).",
            },
            {
                "requires": "signals_span",
                "en": "Missed takeovers showed {signals_span} takeover signals; the rule requires {required} within a {old_win}-min device/geo lookback.",
                "ru": "У пропущенных случаев было {signals_span} признаков захвата, правило требует {required} в пределах {old_win} мин после смены устройства или геолокации.",
                "kk": "Өткізілген жағдайларда {signals_span} басып алу белгісі болды, ереже құрылғы не геолокация ауысқаннан кейін {old_win} мин ішінде {required} талап етеді.",
            },
        ],
        "expected_impact": {
            "en": "Detects session takeover followed by an atypical transfer to a new payee without penalizing ordinary travel.",
            "ru": "Обнаруживает захват сессии с последующим нетипичным переводом новому получателю, не наказывая обычные поездки клиента.",
            "kk": "Сессияны басып алудан кейінгі жаңа алушыға әдеттен тыс аударымды анықтайды, клиенттің әдеттегі сапарларына кедергі келтірмейді.",
        },
    },
    "high_false_positive_rate": {
        "title": {
            "en": "Raise global decision threshold to curb false blocks",
            "ru": "Повысить общий порог решения, чтобы сократить ложные блокировки",
            "kk": "Жалған бұғаттауларды азайту үшін жалпы шешім шегін көтеру",
        },
        "explanation": [
            {
                "en": "False positive rate reached {fpr} ({n_fp} legitimate transactions blocked).",
                "ru": "Доля ложных блокировок достигла {fpr} (заблокировано легальных операций: {n_fp}).",
                "kk": "Жалған бұғаттаулар үлесі {fpr} жетті (бұғатталған заңды операциялар: {n_fp}).",
            },
            {
                "requires": "rule",
                "en": "Lowest-precision rule is '{rule}' ({rule_precision} precision).",
                "ru": "Наименьшая точность у правила «{rule}» ({rule_precision}).",
                "kk": "Ең төмен дәлдік — «{rule}» ережесінде ({rule_precision}).",
            },
        ],
        "expected_impact": {
            "en": "Reduces false blocks on borderline legitimate transactions.",
            "ru": "Сокращает ложные блокировки пограничных легальных операций.",
            "kk": "Шекаралық заңды операциялардағы жалған бұғаттауларды азайтады.",
        },
    },
    "near_threshold_misses": {
        "title": {
            "en": "Slightly lower decision threshold for near-miss risk scores",
            "ru": "Немного снизить общий порог решения для операций чуть ниже порога",
            "kk": "Шекке сәл жетпеген операциялар үшін жалпы шешім шегін сәл төмендету",
        },
        "explanation": [
            {
                "en": "{n_near}/{n_fn} missed risk events scored within 10 points below threshold {old_dt}.",
                "ru": "{n_near} из {n_fn} пропущенных рискованных операций набрали балл в пределах 10 пунктов ниже порога {old_dt}.",
                "kk": "Өткізілген {n_fn} қауіпті операцияның {n_near}-і {old_dt} шегінен 10 баллдан аз төмен болды.",
            },
        ],
        "expected_impact": {
            "en": "Converts borderline multi-signal detections into alerts; validate FPR impact before adopting.",
            "ru": "Превращает пограничные срабатывания по нескольким признакам в блокировки; перед внедрением проверьте рост ложных блокировок.",
            "kk": "Бірнеше белгі бойынша шекаралық анықтауларды бұғаттауға айналдырады; енгізер алдында жалған бұғаттаулардың өсуін тексеріңіз.",
        },
    },
    # ------------------------------------------------------------------ external engines
    "ext_black_box_hypothesis": {
        "title": {
            "en": "Strengthen checks for the «{scenario}» scenario",
            "ru": "Усилить проверку сценария «{scenario}»",
            "kk": "«{scenario}» сценарийін тексеруді күшейту",
        },
        "explanation": [
            {
                "en": "Black-Box assessment: in the «{scenario}» scenario {fn} of {risk} risky operations were missed (detection {recall}). The external system's internal rules are not available: these operations did not reach the external blocking threshold.",
                "ru": "Black-Box оценка: в сценарии «{scenario}» пропущено {fn} из {risk} рискованных операций (обнаружение {recall}). Внутренние правила внешней системы недоступны: эти операции не достигли внешнего порога блокировки.",
                "kk": "Black-Box бағасы: «{scenario}» сценарийінде {risk} қауіпті операцияның {fn}-і өткізілді (анықтау {recall}). Сыртқы жүйенің ішкі ережелері қолжетімсіз: бұл операциялар сыртқы бұғаттау шегіне жетпеді.",
            },
        ],
        "expected_impact": {
            "en": "Calibrate the external score cutoff / review zone or hand the cases to the vendor team ({codes}).",
            "ru": "Откалибровать внешний порог скоринга / зону Review или передать команде вендора кейсы ({codes}).",
            "kk": "Сыртқы скоринг шегін / Review аймағын калибрлеу немесе жағдайларды вендор тобына беру ({codes}).",
        },
    },
    "ext_white_box_tuning": {
        "title": {
            "en": "Strengthen checks for the «{scenario}» scenario",
            "ru": "Усилить проверку сценария «{scenario}»",
            "kk": "«{scenario}» сценарийін тексеруді күшейту",
        },
        "explanation": [
            {
                "en": "White-Box diagnostics: {fn} of {risk} risky operations missed in «{scenario}» ({config}).",
                "ru": "White-Box диагностика: в сценарии «{scenario}» пропущено {fn} из {risk} рискованных операций ({config}).",
                "kk": "White-Box диагностикасы: «{scenario}» сценарийінде {risk} қауіпті операцияның {fn}-і өткізілді ({config}).",
            },
        ],
        "expected_impact": {
            "en": "Tune the parameters above, then verify on the tuning slice.",
            "ru": "Скорректировать указанные параметры, затем проверить на срезе подбора.",
            "kk": "Көрсетілген параметрлерді түзетіп, іріктеу бөлігінде тексеру.",
        },
    },
    "ext_false_positive_guardrail": {
        "title": {
            "en": "Reduce false blocks in the «{scenario}» scenario",
            "ru": "Снизить ложные блокировки в сценарии «{scenario}»",
            "kk": "«{scenario}» сценарийіндегі жалған бұғаттауларды азайту",
        },
        "explanation": [
            {
                "en": "{fp} legitimate operations were blocked by mistake in the «{scenario}» scenario (FPR={fpr}).",
                "ru": "Ошибочно заблокировано {fp} законных операций в сценарии «{scenario}» (FPR={fpr}).",
                "kk": "«{scenario}» сценарийінде {fp} заңды операция қате бұғатталды (FPR={fpr}).",
            },
        ],
        "expected_impact": {
            "en": "Fewer false alarms on legitimate operations.",
            "ru": "Уменьшение ложных срабатываний на законных операциях.",
            "kk": "Заңды операциялардағы жалған дабылдардың азаюы.",
        },
    },
}

_NUMERIC = re.compile(r"^[−-]?\d+(\.\d+)?(%|x)?(–\d+(\.\d+)?(%|x)?)?$")


def _localize_value(name: str, value: Any, lang: str) -> str:
    if name == "scenario":
        return scenario_name(str(value), lang)
    if name == "rule":
        return rule_name(str(value), lang)
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    text = str(value)
    if lang in ("ru", "kk") and _NUMERIC.match(text):
        text = text.replace(".", ",")
    return text


def render(key: str, params: Dict[str, Any], lang: str) -> Dict[str, str]:
    """Title, explanation and expected impact of one recommendation in one language."""
    lang = norm_lang(lang)
    tpl = TEMPLATES[key]
    values = {k: _localize_value(k, v, lang) for k, v in params.items() if v is not None}

    def fill(text: Dict[str, str]) -> str:
        return text[lang].format(**values)

    parts: List[str] = []
    for part in tpl["explanation"]:
        need = part.get("requires")
        if need and params.get(need) in (None, ""):
            continue
        parts.append(fill(part))
    return {
        "title": fill(tpl["title"]),
        "explanation": " ".join(parts),
        "expected_impact": fill(tpl["expected_impact"]),
    }


def render_all(key: str, params: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    return {lang: render(key, params, lang) for lang in LANGS}


def with_texts(rec: Dict[str, Any], key: str, params: Dict[str, Any], base_lang: str = "en") -> Dict[str, Any]:
    """
    Attach {"text": {key, params}, "i18n": {ru, kk, en}} to a recommendation and fill its legacy
    title/explanation/expected_impact fields with the base_lang rendering.
    """
    i18n = render_all(key, params)
    rec.update(i18n[base_lang])
    rec["text"] = {"key": key, "params": params}
    rec["i18n"] = i18n
    return rec


def localized(rec: Dict[str, Any], lang: str) -> Dict[str, str]:
    """A stored recommendation's texts in lang; falls back to the legacy fields for old rows."""
    lang = norm_lang(lang)
    i18n = rec.get("i18n") or {}
    if lang in i18n:
        return i18n[lang]
    text = rec.get("text") or {}
    if text.get("key") in TEMPLATES:
        return render(text["key"], text.get("params") or {}, lang)
    return {
        "title": str(rec.get("title", "")),
        "explanation": str(rec.get("explanation", "")),
        "expected_impact": str(rec.get("expected_impact", "")),
    }
