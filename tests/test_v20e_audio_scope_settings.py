from types import SimpleNamespace


def test_compile_warning_fingerprint_is_stable_for_same_mml_and_changes_with_source():
    from pmd_simple import compile_warning_fingerprint

    warnings = [('A', 'note token not supported by simulator')]
    first = compile_warning_fingerprint('document-export', 'A cdef', warnings)
    repeated = compile_warning_fingerprint('document-export', 'A cdef', warnings)
    changed = compile_warning_fingerprint('document-export', 'A cdefg', warnings)
    other_warning = compile_warning_fingerprint('document-export', 'A cdef', [('A', 'different warning')])

    assert first == repeated
    assert first != changed
    assert first != other_warning


def test_oscilloscope_solo_button_callback_is_distinct_from_mute():
    from pmdstudio.oscilloscope import OscilloscopeView

    calls = []
    view = OscilloscopeView.__new__(OscilloscopeView)
    view.on_audio_toggle = lambda pid, solo=False: calls.append((pid, solo))
    view.refresh_audio_buttons = lambda: None

    view._toggle_audio('B', solo=True)
    view._toggle_audio('B', solo=False)

    assert calls == [('B', True), ('B', False)]


def test_scope_audio_callback_remains_compatible_with_old_one_argument_handlers():
    from pmdstudio.oscilloscope import OscilloscopeView

    calls = []
    view = OscilloscopeView.__new__(OscilloscopeView)
    view.on_audio_toggle = lambda pid: calls.append(pid)
    view.refresh_audio_buttons = lambda: None
    view._toggle_audio('C', solo=True)
    assert calls == ['C']


def test_embedded_audio_settings_clamp_render_chunk_and_ahead_buffer():
    from pmdstudio.embedded_player import EmbeddedPlayer

    player = EmbeddedPlayer()
    player.configure_output(device=3, latency='low', volume=125,
                            buffer_frames=4500, buffer_seconds=3.0)
    assert player.output_device == 3
    assert player.latency == 'low'
    assert player.volume == 1.0
    assert player.buffer_frames == 4096
    assert player.buffer_seconds == 1.0


def test_embedded_audio_settings_accept_small_render_chunk_and_minimum_buffer():
    from pmdstudio.embedded_player import EmbeddedPlayer

    player = EmbeddedPlayer()
    player.configure_output(buffer_frames=256, buffer_seconds=0.01)
    assert player.buffer_frames == 256
    assert player.buffer_seconds == 0.10


def test_output_device_list_includes_portaudio_host_api(monkeypatch):
    import sys
    from pmdstudio.embedded_player import EmbeddedPlayer

    fake_sd = SimpleNamespace(
        query_hostapis=lambda: [{'name': 'WASAPI'}, {'name': 'DirectSound'}],
        query_devices=lambda: [
            {'name': 'Speakers', 'max_output_channels': 2, 'hostapi': 0},
            {'name': 'Headphones', 'max_output_channels': 2, 'hostapi': 1},
            {'name': 'Mic', 'max_output_channels': 0, 'hostapi': 0},
        ],
    )
    monkeypatch.setitem(sys.modules, 'sounddevice', fake_sd)
    rows = EmbeddedPlayer.list_output_devices()
    assert rows[0] == ('System default', None)
    assert rows[1] == ('0: WASAPI / Speakers', 0)
    assert rows[2] == ('1: DirectSound / Headphones', 1)
    assert len(rows) == 3


def test_oscilloscope_ui_labels_combined_waveform_and_scope():
    from pathlib import Path

    source = Path('pmdstudio/oscilloscope.py').read_text(encoding='utf-8')
    gui = Path('pmd_simple.py').read_text(encoding='utf-8')
    assert '98FMPlayer waveform + oscilloscope' in source
    assert 'Waveform + Oscilloscope' in gui
    assert 'Combine waveform + piano-roll' in source


def test_settings_include_embedded_and_standalone_98fmplayer_configuration():
    from pathlib import Path

    source = Path('pmd_simple.py').read_text(encoding='utf-8')
    assert "'player_engine_dll'" in source
    assert "'external_98fmplayer_exe'" in source
    assert 'Standalone 98fmplayer.exe' in source
    assert 'Embedded engine DLL' in source
    assert 'player_buffer_frames' in source



def test_audio_device_index_zero_is_not_confused_with_system_default():
    from pmd_simple import resolve_audio_device

    device_map = {'System default': None, '0: WASAPI / Speakers': 0, '1: DirectSound / Headphones': 1}
    assert resolve_audio_device(device_map, 'System default') == ''
    assert resolve_audio_device(device_map, '0: WASAPI / Speakers') == 0
    assert resolve_audio_device(device_map, '1: DirectSound / Headphones') == 1


def test_register_monitor_migrates_old_saved_layout_names():
    from pmdstudio.registermonitor import RegisterMonitor

    class Var:
        def __init__(self, value): self.value = value
        def get(self): return self.value
        def set(self, value): self.value = value

    monitor = RegisterMonitor.__new__(RegisterMonitor)
    monitor.port_var = Var('Port 0')
    monitor.layout_var = Var('Side-by-side Grid')
    monitor.refresh_var = Var('60')
    monitor.freeze_var = Var(False)
    monitor.color_var = Var(True)
    monitor._render_cache = {}
    monitor._draw_grid = lambda: None
    monitor.restore_view_state({'layout': 'HOOT Big Hex'})
    assert monitor.layout_var.get() == 'Stacked Grid'
    monitor.restore_view_state({'layout': 'Grid'})
    assert monitor.layout_var.get() == 'Stacked Grid'
    monitor.restore_view_state({'layout': 'Vertical'})
    assert monitor.layout_var.get() == 'Vertical List'


def test_launch_standalone_98fmplayer_uses_documented_drag_drop_workflow(tmp_path, monkeypatch):
    import pmd_simple

    executable = tmp_path / '98fmplayer.exe'
    song = tmp_path / 'compiled.m2'
    executable.write_bytes(b'fake executable')
    song.write_bytes(b'fake PMD output')
    launched = []
    notices = []
    monkeypatch.setattr(pmd_simple.subprocess, 'Popen', lambda args, **kwargs: launched.append((args, kwargs)))
    monkeypatch.setattr(pmd_simple.messagebox, 'showinfo', lambda *args, **kwargs: notices.append(args))

    class Status:
        def __init__(self): self.text = ''
        def config(self, **kwargs): self.text = kwargs.get('text', self.text)

    app = SimpleNamespace(
        cfg={'external_98fmplayer_exe': str(executable)},
        _last_compiled_file=str(song), player=SimpleNamespace(last_song=None),
        status=Status(),
    )
    assert pmd_simple.App.open_in_98fmplayer(app) is True
    assert launched[0][0] == [str(executable)]
    assert str(song) in notices[0][1]
    assert 'drag the compiled file' in app.status.text
