from core.file_manager import FileManager


def test_find_pdfs_nonexistent_folder_returns_empty_list():
    assert FileManager.find_pdfs("/this/path/does/not/exist") == []


def test_find_pdfs_finds_nested_and_unicode_names(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "not_a_pdf.txt").write_text("hi")

    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "c.pdf").write_bytes(b"%PDF-1.4")

    weird = tmp_path / "weird name with spaces & (parens) äöü.pdf"
    weird.write_bytes(b"%PDF-1.4")

    found = {p.name for p in FileManager.find_pdfs(tmp_path)}
    assert found == {"a.pdf", "c.pdf", "weird name with spaces & (parens) äöü.pdf"}


def test_find_pdfs_returns_sorted_results(tmp_path):
    (tmp_path / "b.pdf").write_bytes(b"%PDF")
    (tmp_path / "a.pdf").write_bytes(b"%PDF")

    found = [p.name for p in FileManager.find_pdfs(tmp_path)]

    assert found == sorted(found)


def test_find_pdfs_ignores_non_pdf_files(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"%PDF")
    (tmp_path / "b.txt").write_text("hi")
    (tmp_path / "c.docx").write_bytes(b"fake")

    found = [p.name for p in FileManager.find_pdfs(tmp_path)]

    assert found == ["a.pdf"]


def test_find_pdfs_is_case_insensitive_for_extension(tmp_path):
    (tmp_path / "scan.PDF").write_bytes(b"%PDF-1.4")

    found = FileManager.find_pdfs(tmp_path)

    assert len(found) == 1


def test_find_pdfs_does_not_duplicate_when_mixed_case_present(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "b.PDF").write_bytes(b"%PDF-1.4")
    (tmp_path / "c.Pdf").write_bytes(b"%PDF-1.4")

    found = [p.name for p in FileManager.find_pdfs(tmp_path)]

    assert sorted(found) == ["a.pdf", "b.PDF", "c.Pdf"]


def test_find_pdfs_ignores_directories_named_like_a_pdf(tmp_path):
    (tmp_path / "looks_like_a.pdf").mkdir()

    assert FileManager.find_pdfs(tmp_path) == []
