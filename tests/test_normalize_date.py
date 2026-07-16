import pytest

from gui.main_window import normalize_date


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("15.07.2026", "2026.07.15"),
        ("2026-07-15", "2026.07.15"),
        ("2026.07.15", "2026.07.15"),
        ("", "0000.00.00"),
        (None, "0000.00.00"),
        ("not a date", "0000.00.00"),
        ("31.02.2026", "0000.00.00"),  # kalendarisch ungueltig (Februar hat keinen 31.)
        ("15/07/2026", "0000.00.00"),  # nicht unterstuetztes Trennzeichen
    ],
)
def test_normalize_date(raw, expected):
    assert normalize_date(raw) == expected
