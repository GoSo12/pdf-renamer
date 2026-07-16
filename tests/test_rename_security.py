"""Regressionstests fuer den Path-Traversal-Befund aus TODO.md.

get_unique_path()/rename_current_pdf() pruefen aktuell nicht, dass der berechnete
Zielpfad innerhalb des Quellordners bleibt. Diese Tests beschreiben das GEWUENSCHTE
(sichere) Verhalten und sind daher bewusst als xfail markiert, bis der Fix umgesetzt
ist - sobald sie unerwartet gruen werden (XPASS), ist der Bug behoben und der
xfail-Marker sollte entfernt werden.
"""

from pathlib import Path

import pytest


@pytest.mark.xfail(
    reason=(
        "bekannter Bug, siehe TODO.md: get_unique_path() validiert nicht, dass der "
        "Zielpfad innerhalb des Quellordners bleibt - '../' im Dateinamen entkommt."
    )
)
def test_get_unique_path_rejects_relative_path_traversal(window, tmp_path):
    inner = tmp_path / "inner"
    inner.mkdir()

    result = Path(window.get_unique_path(str(inner), "../escaped.pdf"))

    assert str(result.resolve()).startswith(str(inner.resolve()))


@pytest.mark.xfail(
    reason=(
        "bekannter Bug, siehe TODO.md: ein absoluter Pfad im Dateinamensfeld wird "
        "nicht abgelehnt - os.path.join() verwirft dabei den 'folder'-Teil komplett."
    )
)
def test_get_unique_path_rejects_absolute_filename(window, tmp_path):
    inner = tmp_path / "inner"
    inner.mkdir()
    absolute_evil_name = str(tmp_path / "escaped.pdf")

    result = Path(window.get_unique_path(str(inner), absolute_evil_name))

    assert str(result.resolve()).startswith(str(inner.resolve()))
