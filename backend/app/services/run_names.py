"""Human names of experiment runs for reports.

Runs created by the evolution and retest steps carry internal names such as
"[Evo-Retest] External Antifraud B (Black-Box) (updated)". Reports never show those: the name is rebuilt
from what the run is (engine, role, slice). Names without an internal tag (runs the user started) are
kept as stored, with the engine's mode translated.
"""

from __future__ import annotations

import re
from typing import Optional

_TAG = re.compile(r"^\[(?P<tag>[^\]]+)\]\s*(?P<rest>.*)$")
_TRAILING = re.compile(r"\s*\((?P<inner>[^()]*)\)\s*$")

_MODE = {
    "ru": {"(Black-Box)": "(чёрный ящик)", "(White-Box)": "(прозрачный ящик)"},
    "kk": {"(Black-Box)": "(қара жәшік)", "(White-Box)": "(ашық жәшік)"},
    "en": {"(Black-Box)": "(black box)", "(White-Box)": "(white box)"},
}

_ON_SLICE = {
    "ru": {"evaluation": "на контрольном срезе", "all": "на всём наборе", "validation": "на срезе подбора", "calibration": "на калибровочном срезе"},
    "kk": {"evaluation": "бақылау бөлігінде", "all": "толық жинақта", "validation": "іріктеу бөлігінде", "calibration": "калибрлеу бөлігінде"},
    "en": {"evaluation": "on the control slice", "all": "on the full set", "validation": "on the tuning slice", "calibration": "on the calibration slice"},
}

# role -> template; {key} is the candidate or threshold key, {on} the slice phrase.
_ROLES = {
    "ru": {
        "retest": "обновлённая версия · retest {on}",
        "current": "текущая версия · проверка {on}",
        "threshold": "новый порог {key} · проверка {on}",
        "candidate": "кандидат {key} · проверка {on}",
        "original": "исходная версия · проверка {on}",
        "compare": "сравнение движков · {on}",
        "other": "проверка {on}",
    },
    "kk": {
        "retest": "жаңартылған нұсқа · {on} қайта тексеру",
        "current": "ағымдағы нұсқа · {on} тексеру",
        "threshold": "жаңа шек {key} · {on} тексеру",
        "candidate": "үміткер {key} · {on} тексеру",
        "original": "бастапқы нұсқа · {on} тексеру",
        "compare": "қозғалтқыштарды салыстыру · {on}",
        "other": "{on} тексеру",
    },
    "en": {
        "retest": "updated version · retest {on}",
        "current": "current version · check {on}",
        "threshold": "new threshold {key} · check {on}",
        "candidate": "candidate {key} · check {on}",
        "original": "original version · check {on}",
        "compare": "engine comparison · {on}",
        "other": "check {on}",
    },
}


def _role(tag: str) -> tuple[str, Optional[str]]:
    """Role of an internal tag, and the candidate key when the tag itself carries it."""
    m = re.match(r"^Evo-(?:Validation|Final) Candidate (?P<key>\S+)$", tag)
    if m:
        return "candidate", m.group("key")
    return {
        "Retest": ("retest", None),
        "Evo-Retest": ("retest", None),
        "Evo-Retest-Base": ("current", None),
        "Evo-BB-Base": ("current", None),
        "Evo-Ext-Base": ("current", None),
        "Evo-BB-Policy": ("threshold", None),
        "Evo-BB": ("threshold", None),
        "Evo-Ext-Cand": ("candidate", None),
        "Evo-Ext": ("candidate", None),
        "Evo-Validation Baseline": ("original", None),
        "Evo-Final Baseline": ("original", None),
        "Compare": ("compare", None),
    }.get(tag, ("other", None))


def _engine(text: str, lang: str) -> str:
    for src, dst in _MODE[lang].items():
        text = text.replace(src, dst)
    return text.strip()


def report_run_name(name: str, split_name: Optional[str], lang: str = "ru") -> str:
    lang = lang if lang in _ROLES else "ru"
    m = _TAG.match(name or "")
    if not m:
        return _engine(name or "", lang)
    tag, rest = m.group("tag").strip(), m.group("rest")
    if tag == "Demo":
        return _engine(rest, lang)
    role, key = _role(tag)
    # "(updated)", "(T1)", "(B-1.2-updated)": the role says it; a key is kept for thresholds and candidates.
    trailing = _TRAILING.search(rest)
    if trailing and role in ("retest", "threshold", "candidate"):
        key = key or trailing.group("inner")
        rest = rest[: trailing.start()]
    on = _ON_SLICE[lang].get(split_name or "", _ON_SLICE[lang]["all"])
    return f"{_engine(rest, lang)}, " + _ROLES[lang][role].format(key=key or "", on=on)
