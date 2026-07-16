import pytest

from gui.main_window import format_duration


@pytest.mark.parametrize(
    "seconds, expected",
    [
        (0, "0s"),
        (1, "1s"),
        (45, "45s"),
        (59, "59s"),
        (60, "1 Min"),
        (61, "1 Min 1s"),
        (125, "2 Min 5s"),
        (600, "10 Min"),
        (-5, "0s"),  # negative Restzeiten (Rundungsartefakt) duerfen nicht absurd wirken
    ],
)
def test_format_duration(seconds, expected):
    assert format_duration(seconds) == expected
