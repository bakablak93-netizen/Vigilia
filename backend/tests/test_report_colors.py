"""Rule 3 of CLAUDE.md in the HTML report: green only for an improvement that detects at least half."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.reports import shift_gain_class  # noqa: E402


def test_shift_gain_is_not_green_with_low_detection():
    # Black-box retest on the control slice: improved, 38.9% detection, +33.3 pp vs baseline under the shift.
    assert shift_gain_class("improved", 0.3889, 33.3) == ""


def test_shift_gain_is_not_green_unless_improved():
    for verdict in ("mixed", "rejected_regression", "no_improvement_found", None):
        assert shift_gain_class(verdict, 0.9, 40.0) != "val-good", verdict


def test_shift_gain_green_only_for_a_strong_improvement():
    assert shift_gain_class("improved", 0.944, 38.9) == "val-good"
    assert shift_gain_class("improved", 0.5, 10.0) == "val-good"
    assert shift_gain_class("improved", 0.944, 0.0) == ""


def test_shift_loss_is_red():
    assert shift_gain_class("improved", 0.9, -5.0) == "val-danger"
    assert shift_gain_class("mixed", 0.2, -1.0) == "val-danger"
