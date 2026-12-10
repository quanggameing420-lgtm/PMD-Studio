from pathlib import Path


def test_full_mml_workspace_has_complete_source_controls_and_live_refresh():
    source = (Path(__file__).resolve().parents[1] / "pmd_simple.py").read_text(encoding="utf-8")
    assert "text='Full MML View'" in source
    assert "command=self.copy_full_mml_view" in source
    assert "command=self.save_full_mml_view" in source
    assert "self._update_full_mml_view()" in source
    assert "Complete editor source" in source
    assert "def copy_full_mml_view(self):" in source
    assert "def save_full_mml_view(self):" in source


def test_full_mml_save_copy_does_not_change_active_source_path():
    source = (Path(__file__).resolve().parents[1] / "pmd_simple.py").read_text(encoding="utf-8")
    method = source.split("    def save_full_mml_view(self):", 1)[1].split("\n    def ", 1)[0]
    assert "self.path =" not in method
    assert "export.write_text(target, source, self.enc or 'cp932')" in method
