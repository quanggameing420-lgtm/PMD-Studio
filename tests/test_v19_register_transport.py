from pathlib import Path
import ctypes

from pmdstudio.document import Document
from pmdstudio.registermonitor import RegisterMonitor
from pmdstudio.embedded_player import EmbeddedPlayer
from pmdstudio.oscilloscope import OscilloscopeView

ROOT = Path(__file__).resolve().parents[1]


def test_native_adapter_hooks_opna_register_writes_and_exports_inspection_apis():
    source = (ROOT / 'native' / 'pmdstudio_engine.c').read_text(encoding='utf-8')
    assert 'pmdstudio_opna_writereg' in source
    assert 'opna_timer_writereg(timer, addr, data)' in source
    assert 'e->work.opna_writereg = pmdstudio_opna_writereg' in source
    assert 'pmdstudio_get_register_snapshot' in source
    assert 'pmdstudio_get_pan_state' in source
    assert 'pmdstudio_seek_clock' in source


def test_register_monitor_decodes_common_ym2608_areas():
    assert 'SSG tone A fine' in RegisterMonitor.describe_register(0, 0x00)
    assert 'FM hardware LFO' in RegisterMonitor.describe_register(0, 0x22)
    assert 'FM stereo panning' in RegisterMonitor.describe_register(0, 0xB4)
    assert 'OPNA rhythm' in RegisterMonitor.describe_register(0, 0x10)
    assert 'ADPCM-B' in RegisterMonitor.describe_register(1, 0x10)


def test_embedded_player_reads_two_register_banks_and_pan_from_native_api():
    class FakeDLL:
        def pmdstudio_get_register_snapshot(self, _handle, port, values, seq, count):
            valp = ctypes.cast(values, ctypes.POINTER(ctypes.c_uint8))
            seqp = ctypes.cast(seq, ctypes.POINTER(ctypes.c_uint32))
            for i in range(count):
                valp[i] = (i + port) & 0xFF
                seqp[i] = i + 10
            return count

        def pmdstudio_get_pan_state(self, _handle, channel):
            return (1, 2, 3, 0, 1, 2)[channel]

    player = EmbeddedPlayer()
    player.dll, player.handle = FakeDLL(), 1
    values, sequences = player.get_register_snapshot(1)
    assert values[:3] == [1, 2, 3]
    assert sequences[:3] == [10, 11, 12]
    assert player.get_pan_state(2) == 3


def test_lfo_scope_inspector_extracts_lfo_commands_but_not_pitch_slide():
    from pmd_simple import App

    class Dummy:
        doc = Document('A @23 V118 q0 D0 px1 MW0 M12,1,4,2 *1 #1,7 H7,0 MP-80\n')

    actual = App._scope_lfo_config(Dummy(), 0)
    for command in ('MW0', 'M12,1,4,2', '*1', '#1,7', 'H7,0'):
        assert command in actual
    assert 'MP-80' not in actual


def test_fm_pan_indicator_maps_left_right_flags_and_ssg_center():
    view = OscilloscopeView.__new__(OscilloscopeView)
    view.pan_provider = lambda channel: (1, 2, 3, 0, 1, 2)[channel]
    view._pan_cache = {}
    view._pan_cache_time = 0.0
    assert view._pan_label(0) == 'L'
    assert view._pan_label(1) == 'R'
    assert view._pan_label(2) == 'L/R'
    assert view._pan_label(3) == 'OFF'
    assert view._pan_label(6) == 'N/A'


def test_transport_and_build_copy_features_are_present_in_main_gui():
    source = (ROOT / 'pmd_simple.py').read_text(encoding='utf-8')
    assert "work_path = base + '_edit.mml'" in source
    assert 'def _seek_release(self' in source
    assert 'def _update_transport(self' in source
    assert 'Bar {bar} · Beat {beat}' in source
    assert 'Output device' in source and 'Master volume' in source


def test_native_build_notes_warn_that_old_binary_needs_rebuilding():
    source = (ROOT / 'native' / 'README.md').read_text(encoding='utf-8')
    assert 'register snapshot' in source.lower()
    assert 'native\\build_windows.bat' in source


def test_changing_player_output_pauses_live_native_engine_before_closing_stream():
    calls = []

    class FakeDLL:
        def pmdstudio_set_paused(self, handle, paused):
            calls.append((handle, paused))

    player = EmbeddedPlayer()
    player.dll, player.handle, player.paused = FakeDLL(), 7, False
    player.configure_output(device=None, latency='low', volume=60)
    assert calls == [(7, 1)]
    assert player.paused is True
    assert player.latency == 'low'
    assert player.volume == 0.6


def test_compile_build_copy_is_next_to_original_and_manual_save_is_explicit(monkeypatch, tmp_path):
    from pmd_simple import App, messagebox

    original = tmp_path / 'EXAMPLE1234.mml'
    original.write_text('A c\n', encoding='utf-8')

    class Dummy:
        path = str(original)
        enc = 'utf-8'
        nl = '\n'
        _generated_edit_path = None

        def text(self):
            return 'A d e'

        def title(self, *_args):
            pass

    app = Dummy()
    build_copy = Path(App._working_mml_path(app))
    assert build_copy.name == 'EXAMPLE1234_edit.mml'
    assert build_copy.parent == original.parent
    assert build_copy.read_text(encoding='utf-8') == 'A d e\n'
    assert original.read_text(encoding='utf-8') == 'A c\n'

    monkeypatch.setattr(messagebox, 'askyesno', lambda *_a, **_k: True)
    assert App._write(app) is True
    assert original.read_text(encoding='utf-8') == 'A d e\n'


def test_register_monitor_maps_fm_ssg_lfo_rhythm_and_adpcm_to_highlight_categories():
    assert RegisterMonitor.register_target(0, 0x34) == ('A', 'instrument')
    assert RegisterMonitor.register_target(0, 0x41) == ('B', 'instrument')
    assert RegisterMonitor.register_target(1, 0x62) == ('F', 'instrument')
    assert RegisterMonitor.register_target(0, 0xA1) == ('B', 'pitch')
    assert RegisterMonitor.register_target(1, 0xB5) == ('E', 'pan_lfo')
    assert RegisterMonitor.register_target(0, 0xA8) == ('C', 'pitch_special')
    assert RegisterMonitor.register_target(0, 0x22) == (None, 'lfo')
    assert RegisterMonitor.register_target(0, 0x02) == ('H', 'ssg')
    assert RegisterMonitor.register_target(0, 0x10) == ('R', 'rhythm')
    assert RegisterMonitor.register_target(1, 0x10) == ('J', 'adpcm')


def test_register_monitor_combined_mode_exposes_both_banks():
    class Value:
        def get(self):
            return 'Port 0 + 1'

    monitor = RegisterMonitor.__new__(RegisterMonitor)
    monitor.port_var = Value()
    assert monitor._visible_ports() == (0, 1)


def test_register_monitor_macro_and_lfo_are_source_context_categories():
    from types import SimpleNamespace

    macro = SimpleNamespace(kind='macro', text='!vib')
    lfo = SimpleNamespace(kind='cmd', text='MW12,1,4,2')
    pitch_slide = SimpleNamespace(kind='cmd', text='MP-80')
    assert RegisterMonitor._is_macro_token(macro)
    assert RegisterMonitor._is_lfo_token(lfo)
    assert not RegisterMonitor._is_lfo_token(pitch_slide)


def test_main_gui_wires_register_monitor_palette_playback_and_undocking():
    source = (ROOT / 'pmd_simple.py').read_text(encoding='utf-8')
    assert 'on_detach=self.detach_registers' in source
    assert 'def detach_registers(self)' in source
    assert 'def attach_registers(self)' in source
    assert 'self.registers.set_channel_colors(self.chan.colors)' in source
    assert 'self.registers.set_playback_context(active, self._register_source_context)' in source


def test_register_monitor_implements_color_legend_and_combined_bank_view():
    source = (ROOT / 'pmdstudio' / 'registermonitor.py').read_text(encoding='utf-8')
    assert "'Port 0 + 1'" in source
    assert 'Channel colors: FM/SSG ownership' in source
    assert "'lfo': '#c084fc'" in source
    assert "'macro': '#fb923c'" in source
    assert 'source-context' in source and 'overlay' in source


def test_macro_and_lfo_source_context_follows_expanded_mml_notes():
    from pmdstudio.document import Document
    from pmd_simple import App

    class Dummy:
        doc = Document('!riff cde\n!vib MW12,1,4,2\nA !riff f !vib c g\n')

    context = App._build_register_source_context(Dummy())
    # Notes expanded from !riff keep the macro-call source position.
    assert context[('A', 2, 2)]['macro'] == '!riff'
    # The following source note carries the channel's latest LFO source setting.
    assert context[('A', 2, 15)]['lfo'] == 'MW12,1,4,2'
