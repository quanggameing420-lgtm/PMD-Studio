from pathlib import Path
import inspect

from pmdstudio.document import Document
from pmdstudio.fold import fold_document, _part_loop_issues
from pmdstudio.layout import space_document, format_document
from pmdstudio.sim import notes_only
from pmdstudio.oscilloscope import OscilloscopeView
from pmdstudio.pianoroll import ChannelPanel

FIXTURE = Path(__file__).parent / 'fixtures' / 'pc98_adventuring_with_oneesan.mml'


def test_oneesan_fold_then_space_keeps_multiline_brackets_balanced():
    source = FIXTURE.read_text(encoding='utf-8')
    doc = Document(source)
    assert _part_loop_issues(doc) == {}
    before = {pid: notes_only(result) for pid, result in doc.results.items()}

    report = fold_document(doc)
    assert any(not message.startswith('skipped folding:') for _pid, message in report)
    assert _part_loop_issues(doc) == {}

    spaced = space_document(doc)
    reparsed = Document(spaced)
    assert _part_loop_issues(reparsed) == {}
    after = {pid: notes_only(result) for pid, result in reparsed.results.items()}
    assert after == before


def test_space_writer_never_invents_a_synthetic_loop_close_per_line():
    doc = Document(FIXTURE.read_text(encoding='utf-8'))
    fold_document(doc)
    expected = [
        (line.block.ids, [token.text for token in line.block.tokens])
        for line in doc.lines if line.kind == 'part'
    ]
    reparsed = Document(space_document(doc))
    actual = [
        (line.block.ids, [token.text for token in line.block.tokens])
        for line in reparsed.lines if line.kind == 'part'
    ]
    assert actual == expected
    # B's open loop crosses physical continuation lines; its real ]4 must remain on the later line.
    b_lines = [line for line in reparsed.lines if line.kind == 'part' and line.block.ids == 'B']
    assert any(token.kind == 'loop_close' and token.text == ']4'
               for line in b_lines for token in line.block.tokens)


def test_column_formatter_falls_back_safely_for_cross_line_loop_parts():
    doc = Document(FIXTURE.read_text(encoding='utf-8'))
    fold_document(doc)
    output = format_document(doc)
    reparsed = Document(output)
    assert _part_loop_issues(reparsed) == {}


def test_scope_has_debounced_resize_and_skips_hidden_notebook_work():
    source = inspect.getsource(OscilloscopeView)
    assert 'def _on_canvas_configure' in source
    assert 'after(120, self._finish_canvas_resize)' in source
    assert 'not self.winfo_ismapped()' in source
    assert 'self._resize_after_id is None' in source


def test_channel_panel_exposes_shared_mute_state_for_scope_controls():
    panel = object.__new__(ChannelPanel)
    panel.audio_muted = {'A'}
    panel.audio_solo = None
    assert panel.audio_state('A') == 'MUTE'
    assert panel.audio_state('B') == 'ON'
    panel.audio_solo = 'B'
    assert panel.audio_state('B') == 'SOLO'
    assert panel.audio_state('A') == 'CUT'


def test_scope_draws_mute_badges_for_waveform_and_adpcm_groups():
    draw = inspect.getsource(OscilloscopeView._draw_channel_panel)
    meters = inspect.getsource(OscilloscopeView._draw_meters)
    click = inspect.getsource(OscilloscopeView._click)
    assert "self._draw_audio_badge(WAVEFORM_PARTS[idx]" in draw
    assert "self._draw_audio_badge('K'" in meters
    assert "self._draw_audio_badge('J'" in meters
    assert 'self._audio_hit_targets' in click


def test_mml_editor_has_scroll_synchronized_line_number_gutter():
    from pathlib import Path
    app_source = (Path(__file__).parents[1] / 'pmd_simple.py').read_text(encoding='utf-8')
    assert 'self.line_gutter = tk.Canvas' in app_source
    assert 'yscrollcommand=self._editor_yscroll' in app_source
    assert 'self.ed.dlineinfo' in app_source
    assert 'def _draw_line_numbers' in app_source


def test_main_piano_roll_resize_redraw_is_debounced():
    from pathlib import Path
    source = (Path(__file__).parents[1] / 'pmdstudio' / 'pianoroll.py').read_text(encoding='utf-8')
    assert "self.cv.bind('<Configure>', self._on_canvas_configure)" in source
    assert 'self.after(120, self._finish_canvas_resize)' in source
    assert 'def _on_canvas_destroy' in source
