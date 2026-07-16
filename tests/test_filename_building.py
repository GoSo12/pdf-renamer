def test_build_filename_combines_date_sender_title(window):
    window.date_edit.setText("2026.07.15")
    window.sender_edit.setText("Finanzamt München")
    window.title_edit.setText("Steuerbescheid 2025")

    assert window.build_filename_from_gui() == "2026.07.15_Finanzamt_München_Steuerbescheid_2025.pdf"


def test_build_filename_strips_slashes(window):
    window.date_edit.setText("")
    window.sender_edit.setText("AOK Bayern/Direktion")
    window.title_edit.setText("")

    assert window.build_filename_from_gui() == "AOK_BayernDirektion.pdf"


def test_build_filename_omits_empty_fields(window):
    window.date_edit.setText("")
    window.sender_edit.setText("Finanzamt München")
    window.title_edit.setText("")

    assert window.build_filename_from_gui() == "Finanzamt_München.pdf"


def test_build_filename_falls_back_when_all_empty(window):
    window.date_edit.setText("")
    window.sender_edit.setText("")
    window.title_edit.setText("")

    assert window.build_filename_from_gui() == "Unbekannt.pdf"


def test_get_unique_path_returns_original_when_no_collision(window, tmp_path):
    result = window.get_unique_path(str(tmp_path), "New.pdf")

    assert result == str(tmp_path / "New.pdf")


def test_get_unique_path_appends_counter_on_collision(window, tmp_path):
    (tmp_path / "Invoice.pdf").write_bytes(b"x")

    result = window.get_unique_path(str(tmp_path), "Invoice.pdf")

    assert result == str(tmp_path / "Invoice_1.pdf")


def test_get_unique_path_increments_past_multiple_collisions(window, tmp_path):
    (tmp_path / "Invoice.pdf").write_bytes(b"x")
    (tmp_path / "Invoice_1.pdf").write_bytes(b"x")
    (tmp_path / "Invoice_2.pdf").write_bytes(b"x")

    result = window.get_unique_path(str(tmp_path), "Invoice.pdf")

    assert result == str(tmp_path / "Invoice_3.pdf")
