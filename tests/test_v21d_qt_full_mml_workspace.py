from pathlib import Path


def test_qt_full_mml_view_is_a_workspace_dock_and_mirrors_source():
    source = (Path(__file__).resolve().parents[1] / "pmdstudio" / "gui.py").read_text(encoding="utf-8")
    assert "self.dock('Full MML View', full_box, Qt.RightDockWidgetArea)" in source
    assert "self.full_mml_text.setReadOnly(True)" in source
    assert "self._update_full_mml_view()" in source
    assert "def copy_full_mml_view(self):" in source
    assert "def save_full_mml_view(self):" in source


def test_qt_preview_save_copy_does_not_change_project_path():
    source = (Path(__file__).resolve().parents[1] / "pmdstudio" / "gui.py").read_text(encoding="utf-8")
    method = source.split("    def save_full_mml_view(self):", 1)[1].split("\n    # --- analysis", 1)[0]
    assert "self.path =" not in method
    assert "export.write_text(target" in method
