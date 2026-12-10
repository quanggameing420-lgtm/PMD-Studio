from pmdstudio.oscilloscope import (
    OscilloscopeView, WAVEFORM_PARTS, WAVEFORM_PART_IDS, FPS_CHOICES,
    LEVEL_CHANNELS,
)


def test_scope_channels_map_to_the_same_part_ids_as_channel_list():
    assert WAVEFORM_PARTS == ('A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I')
    assert WAVEFORM_PART_IDS[2] == ('C', 'X')  # FM3 and FM3 extended share one output


def test_scope_uses_channel_list_palette_for_waveforms_and_meters():
    scope = object.__new__(OscilloscopeView)
    scope.channel_colors = {'A': '#e6194b', 'I': '#00796b', 'K': '#f58231', 'J': '#911eb4'}
    assert scope._wave_color(0) == '#c3153f'
    assert scope._wave_color(8) == '#00665a'
    assert scope._level_color(0) == '#d06e29'
    assert scope._level_color(6) == '#7b1999'


def test_scope_is_the_lightweight_trace_view_with_per_channel_rolls():
    import inspect

    tick = inspect.getsource(OscilloscopeView._tick)
    update = inspect.getsource(OscilloscopeView._update_trace)
    redraw = inspect.getsource(OscilloscopeView.redraw)
    draw_panel = inspect.getsource(OscilloscopeView._draw_channel_panel)
    update_roll = inspect.getsource(OscilloscopeView._update_roll_channel)
    assert 'self._update_dynamic()' in tick
    assert 'self.redraw()' not in tick
    assert 'smooth=False' in update
    assert 'c.coords(halo, *points)' in update and 'c.coords(core, *points)' in update
    assert 'CHANNEL_CARD_HEIGHT' in redraw
    assert '_draw_trace_panel' in redraw
    assert 'Piano' in draw_panel or 'roll' in draw_panel.lower()
    assert 'self._rolling_note_instances' in update_roll
    assert "tags=('mini_note'" in update_roll


def test_scope_retains_the_fps_selector_choices():
    assert FPS_CHOICES == ('15', '30', '60')
    scope = object.__new__(OscilloscopeView)

    class Value:
        def __init__(self, value): self.value = value
        def get(self): return self.value

    for fps, expected in (('15', 67), ('30', 33), ('60', 17)):
        scope.fps_var = Value(fps)
        assert scope.frame_ms() == expected


def test_scope_mini_piano_roll_uses_each_channel_notes_and_source_map():
    from pmdstudio.document import Document

    doc = Document('#Tempo 120\nA o4 l4 c d e f\nB o4 l4 g a b >c\nC o4 l4 e f g a\nX o5 l4 c d e f\n')
    assert all(pid in doc.results for pid in ('A', 'B', 'C', 'X'))
    assert WAVEFORM_PART_IDS[0] == ('A',)
    assert WAVEFORM_PART_IDS[1] == ('B',)
    assert WAVEFORM_PART_IDS[2] == ('C', 'X')
    assert all(any(r.tok.kind == 'note' for r in doc.results[pid].log) for pid in ('A', 'B', 'C', 'X'))


def test_focus_panel_restores_live_pmd_tone_register_view():
    import inspect
    text = inspect.getsource(OscilloscopeView._draw_tone_panel)
    update = inspect.getsource(OscilloscopeView._update_tone_panel)
    assert 'PMD live registers' in text
    assert 'tone_text_provider' in inspect.getsource(OscilloscopeView._tone_text)
    assert 'itemconfigure' in update


def test_overlay_control_is_owned_by_scope_not_main_piano_roll():
    import inspect
    from pmdstudio.pianoroll import PianoRoll
    init = inspect.getsource(OscilloscopeView.__init__)
    assert 'Piano-roll + trace overlay' in init
    assert not hasattr(PianoRoll, 'set_waveform_overlay')
    assert not hasattr(PianoRoll, '_draw_waveform_overlay')
