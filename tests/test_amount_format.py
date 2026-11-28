"""Amount / rate formatting helpers return cents plus formatted display."""
from __future__ import annotations

from decimal import Decimal

from app.commission.schemas.diff import fen_to_display, rate_bp_to_display, ratio_to_display


def test_fen_to_display():
    assert fen_to_display(1250) == "12.50 元"
    assert fen_to_display(0) == "0.00 元"
    assert fen_to_display(1) == "0.01 元"
    assert fen_to_display(100) == "1.00 元"
    assert fen_to_display(-250) == "-2.50 元"


def test_rate_bp_to_display():
    assert rate_bp_to_display(500) == "5.00%"
    assert rate_bp_to_display(0) == "0.00%"
    assert rate_bp_to_display(1234) == "12.34%"


def test_ratio_to_display():
    assert ratio_to_display(1) == "1.0000"
    assert ratio_to_display(Decimal("0.85")) == "0.8500"
    assert ratio_to_display(Decimal("1.2")) == "1.2000"