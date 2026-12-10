from pathlib import Path


def test_compile_cache_reuses_output_and_invalidates_when_mml_or_dependency_changes(tmp_path, monkeypatch):
    from pmdstudio import export

    compiler = tmp_path / 'MC.EXE'
    compiler.write_bytes(b'fake compiler binary v1')
    companion = tmp_path / 'VOICE.FF'
    companion.write_bytes(b'voice-bank-1')
    source = tmp_path / 'EXAMPLE1234_edit.mml'
    text = '#Filename TEST.M2\n#include VOICE.FF\nA cdef\n'
    calls = []

    monkeypatch.setattr(export, 'find_mc', lambda explicit=None: str(compiler))

    def fake_compile(mml_path, **kwargs):
        calls.append((mml_path, kwargs.get('text')))
        outdir = Path(kwargs['outdir'])
        outdir.mkdir(parents=True, exist_ok=True)
        output = outdir / 'TEST.M2'
        output.write_bytes(b'compiled-song-' + str(len(calls)).encode())
        return export.CompileResult(ok=True, log='fake MC succeeded', made=[str(output)],
                                    lengths={'A': [96]}, emulator='fake')

    monkeypatch.setattr(export, 'compile_full', fake_compile)
    first = export.compile_cached(str(source), text=text, cache_root=str(tmp_path / 'cache'))
    second = export.compile_cached(str(source), text=text, cache_root=str(tmp_path / 'cache'))
    assert first.ok and not first.cached
    assert second.ok and second.cached
    assert len(calls) == 1
    assert Path(second.made[0]).read_bytes().startswith(b'compiled-song-')

    changed_source = export.compile_cached(str(source), text=text + 'A gfed\n',
                                           cache_root=str(tmp_path / 'cache'))
    assert changed_source.ok and not changed_source.cached
    assert len(calls) == 2

    companion.write_bytes(b'voice-bank-2')
    dependency_changed = export.compile_cached(str(source), text=text,
                                                cache_root=str(tmp_path / 'cache'))
    assert dependency_changed.ok and not dependency_changed.cached
    assert len(calls) == 3

    compiler.write_bytes(b'fake compiler binary v2')
    compiler_changed = export.compile_cached(str(source), text=text,
                                              cache_root=str(tmp_path / 'cache'))
    assert compiler_changed.ok and not compiler_changed.cached
    assert len(calls) == 4


def test_pmd_tone_editor_round_trips_four_operator_definition():
    from pmdstudio.toneeditor import FMInstrument, parse_pmd_tones, render_pmd_tone

    original = FMInstrument(
        number=23, algorithm=4, feedback=7,
        operators=[
            [28, 0, 8, 0, 3, 32, 2, 12, 3, 0],
            [26, 10, 7, 6, 2, 0, 1, 4, 3, 0],
            [28, 0, 8, 0, 3, 30, 2, 12, 7, 0],
            [26, 10, 7, 6, 2, 0, 1, 4, 7, 0],
        ],
        name='Test voice',
    )
    text = render_pmd_tone(original)
    parsed = parse_pmd_tones(text)
    assert len(parsed) == 1
    assert parsed[0].number == 23
    assert parsed[0].algorithm == 4 and parsed[0].feedback == 7
    assert parsed[0].operators == original.operators
    assert parsed[0].name == 'Test voice'


def test_pmd_tone_parser_reads_multiple_tones_from_mml():
    from pmdstudio.toneeditor import parse_pmd_tones

    src = '''; Lead
@ 001 4 5
31 04 03 08 10 24 0 1 2 0
31 04 03 08 10 00 0 1 3 0
31 01 01 01 05 18 0 1 6 0
31 04 03 08 10 04 0 1 5 0

; Bass
@ 023 2 7
28 00 08 00 03 32 2 12 3 0
26 10 07 06 02 00 1 04 3 0
28 00 08 00 03 30 2 12 7 0
26 10 07 06 02 00 1 04 7 0
'''
    tones = parse_pmd_tones(src)
    assert [tone.number for tone in tones] == [1, 23]
    assert [tone.name for tone in tones] == ['Lead', 'Bass']


def test_register_monitor_monochrome_mode_removes_channel_palette_tints():
    from pmdstudio.registermonitor import RegisterMonitor

    class Bool:
        def get(self):
            return False

    monitor = RegisterMonitor.__new__(RegisterMonitor)
    monitor.color_var = Bool()
    monitor._last_values = [[0] * 256 for _ in range(2)]
    monitor._changed_at = [[0.0] * 256 for _ in range(2)]
    monitor.selected = None
    monitor.selected_part = None
    monitor._active_parts = {'A'}
    monitor._active_commands = {}
    monitor.channel_colors = {'A': '#ff0000'}
    a = monitor._style_for(0, 0x40)
    monitor.channel_colors = {'A': '#0000ff'}
    b = monitor._style_for(0, 0x40)
    assert a == b


def test_register_view_state_persists_color_toggle():
    from pmdstudio.registermonitor import RegisterMonitor

    class Value:
        def get(self): return True

    monitor = RegisterMonitor.__new__(RegisterMonitor)
    monitor.port_var = type('Mode', (), {'get': lambda self: 'Port 0 + 1'})()
    monitor.freeze_var = type('Freeze', (), {'get': lambda self: False})()
    monitor.color_var = Value()
    monitor.selected = (1, 0xB4)
    monitor.selected_part = 'E'
    state = monitor.get_view_state()
    assert state['color_enabled'] is True
    assert state['mode'] == 'Port 0 + 1'
    assert state['selected'] == (1, 0xB4)


def test_tone_editor_apply_replaces_existing_definition_without_touching_neighbors():
    from pmd_simple import App
    from pmdstudio.toneeditor import FMInstrument, render_pmd_tone

    class Status:
        def __init__(self): self.message = ''
        def config(self, **kwargs): self.message = kwargs.get('text', '')

    class Dummy:
        source = ('#Title Demo\nA @023 cdef\n' +
                  '@ 023 4 5\n' +
                  '31 04 03 08 10 24 0 1 2 0\n' * 4 +
                  '\nB cdef\n')
        status = Status()
        def text(self): return self.source
        def set_text(self, value, undoable=True): self.source = value
        def insert_mml_block(self, value): self.source += '\n' + value

    instrument = FMInstrument(23, 3, 2)
    dummy = Dummy()
    App.apply_tone_definition(dummy, 23, render_pmd_tone(instrument))
    assert '@ 023 3 2' in dummy.source
    assert '#Title Demo' in dummy.source and 'B cdef' in dummy.source
    assert dummy.source.count('@ 023') == 1


def test_embedded_player_stop_pauses_and_rewinds_without_stopping_stream(tmp_path):
    from pmdstudio.embedded_player import EmbeddedPlayer

    calls = []
    class FakeDLL:
        def pmdstudio_set_paused(self, handle, paused): calls.append(('pause', paused))
        def pmdstudio_seek_clock(self, handle, target, reached): calls.append(('seek', target)); return 0
    class Stream:
        active = True
        def stop(self): calls.append(('stream-stop',))

    song = tmp_path / 'cached.M2'
    song.write_bytes(b'compiled')
    player = EmbeddedPlayer()
    player.dll, player.handle, player.last_song = FakeDLL(), 1, str(song)
    player.stream = Stream()
    player.stop()
    assert ('pause', 1) in calls
    assert ('seek', 0) in calls
    assert ('stream-stop',) not in calls


def test_loop_relative_seek_uses_raw_driver_pass_counter_including_first_pass_zero():
    from pmdstudio.embedded_player import EmbeddedPlayer

    calls = []

    class FakeDLL:
        def pmdstudio_seek_position(self, handle, loop, clock, absolute, local, reached_loop):
            calls.append((int(loop), int(clock)))
            absolute._obj.value = 123
            local._obj.value = int(clock)
            reached_loop._obj.value = int(loop)
            return 0

    player = EmbeddedPlayer()
    player.dll, player.handle = FakeDLL(), 1
    result = player.seek_loop_position(0, 321)
    assert calls == [(0, 321)]
    assert result == (123, 321, 0)
