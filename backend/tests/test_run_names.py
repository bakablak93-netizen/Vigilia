"""Reports show what a run is, never its internal name ("[Evo-Retest] ...")."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.run_names import report_run_name  # noqa: E402


def test_retest_on_the_control_slice():
    name = "[Evo-Retest] External Antifraud B (Black-Box) (updated)"
    assert report_run_name(name, "evaluation", "ru") == (
        "External Antifraud B (чёрный ящик), обновлённая версия · retest на контрольном срезе"
    )
    assert report_run_name(name, "evaluation", "en") == (
        "External Antifraud B (black box), updated version · retest on the control slice"
    )
    assert report_run_name(name, "evaluation", "kk").startswith("External Antifraud B (қара жәшік), жаңартылған нұсқа")


def test_every_internal_tag_is_rewritten():
    names = [
        ("[Retest] External Antifraud B (Black-Box) (B-1.2-updated)", "all"),
        ("[Evo-Retest-Base] External Antifraud B (Black-Box)", "evaluation"),
        ("[Evo-BB-Base] External Antifraud B (Black-Box)", "evaluation"),
        ("[Evo-BB-Policy] External Antifraud B (Black-Box) (T1)", "evaluation"),
        ("[Evo-BB] External Antifraud B (Black-Box) (T1)", "all"),
        ("[Evo-Ext-Base] External Antifraud B", "evaluation"),
        ("[Evo-Ext-Cand] External Antifraud B (B)", "evaluation"),
        ("[Evo-Validation Baseline] Defense v1.0", "validation"),
        ("[Evo-Final Candidate D] Defense v1.1", "evaluation"),
        ("[Compare] External Antifraud B (Defense v1.0)", "all"),
        ("[Demo] Baseline Stress Test (Defense v1.0)", "all"),
    ]
    for name, split in names:
        for lang in ("ru", "kk", "en"):
            out = report_run_name(name, split, lang)
            assert "[" not in out and "Black-Box" not in out and "(updated)" not in out, (name, lang, out)
    assert "новый порог T1" in report_run_name(names[3][0], "evaluation", "ru")
    assert "кандидат D" in report_run_name(names[8][0], "evaluation", "ru")


def test_user_names_are_kept():
    assert report_run_name("Мой прогон", "all", "ru") == "Мой прогон"
