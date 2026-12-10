from pathlib import Path

from pmdstudio import export


def test_mc_compile_rejects_utf8_fallback_with_location(tmp_path, monkeypatch):
    mc = tmp_path / "MC.EXE"
    mc.write_bytes(b"fake compiler for encoding preflight")
    monkeypatch.setattr(export, "find_mc", lambda _explicit=None: str(mc))
    source = tmp_path / "unicode_comment.MML"
    result = export.compile_full(
        str(source), mc=str(mc), text="A o4 l8 c4 ; unsupported — dash\n",
        outdir=str(tmp_path),
    )
    assert not result.ok
    assert "requires CP932 / Shift-JIS" in result.log
    assert "line 1" in result.log and "column" in result.log
    assert "U+2014" in result.log


def test_mc_compile_accepts_ascii_mml_for_cp932(tmp_path, monkeypatch):
    mc = tmp_path / "MC.EXE"
    mc.write_bytes(b"fake compiler for encoding preflight")
    monkeypatch.setattr(export, "find_mc", lambda _explicit=None: str(mc))
    # No DOS runner is needed: this test checks that the CP932 preflight passes
    # and the code reaches normal tool selection.
    source = tmp_path / "ascii.MML"
    result = export.compile_full(
        str(source), mc=str(mc), text="A o4 l8 c4 ; ASCII comment\n",
        outdir=str(tmp_path),
    )
    assert "CP932 / Shift-JIS" not in result.log
