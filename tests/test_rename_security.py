"""Regressionstests fuer den Path-Traversal-Fix aus TODO.md.

get_unique_path() reduziert den uebergebenen Dateinamen jetzt auf
os.path.basename(), bevor er mit dem Zielordner kombiniert wird - Pfadanteile
im String ("../geheim.pdf", ein absoluter Pfad) koennen den Zielordner damit
nicht mehr verlassen.
"""

from pathlib import Path


def test_get_unique_path_rejects_relative_path_traversal(window, tmp_path):
    inner = tmp_path / "inner"
    inner.mkdir()

    result = Path(window.get_unique_path(str(inner), "../escaped.pdf"))

    assert str(result.resolve()).startswith(str(inner.resolve()))
    assert result.name == "escaped.pdf"


def test_get_unique_path_rejects_absolute_filename(window, tmp_path):
    inner = tmp_path / "inner"
    inner.mkdir()
    absolute_evil_name = str(tmp_path / "escaped.pdf")

    result = Path(window.get_unique_path(str(inner), absolute_evil_name))

    assert str(result.resolve()).startswith(str(inner.resolve()))
    assert result.name == "escaped.pdf"


def test_get_unique_path_rejects_nested_traversal(window, tmp_path):
    inner = tmp_path / "inner"
    inner.mkdir()

    result = Path(window.get_unique_path(str(inner), "../../../../etc/evil.pdf"))

    assert str(result.resolve()).startswith(str(inner.resolve()))
    assert result.name == "evil.pdf"


def test_get_unique_path_still_resolves_collisions_after_sanitizing(window, tmp_path):
    inner = tmp_path / "inner"
    inner.mkdir()
    (inner / "escaped.pdf").write_bytes(b"x")

    result = Path(window.get_unique_path(str(inner), "../escaped.pdf"))

    assert result == inner / "escaped_1.pdf"
