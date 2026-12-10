from pathlib import Path
from types import SimpleNamespace

from pmdstudio.document import Document
from pmdstudio.registermonitor import RegisterMonitor
from pmdstudio.oscilloscope import OscilloscopeView
from pmd_simple import App

ROOT = Path(__file__).parents[1]


def test_register_monitor_replaces_hoot_big_hex_with_vertical_grid_layout():
    monitor = RegisterMonitor.__new__(RegisterMonitor)
    monitor.layout_var = SimpleNamespace(get=lambda: 'Vertical List')
    assert monitor._layout_metrics() == (310, 24, 54, 10, 9)
    monitor.layout_var = SimpleNamespace(get=lambda: 'Side-by-side Grid')
    assert monitor._layout_metrics() == (RegisterMonitor.LEFT + 16 * RegisterMonitor.CELL_W + 8,
                                         RegisterMonitor.ROW_H, RegisterMonitor.CELL_W,
                                         RegisterMonitor.LEFT, 9)
    assert RegisterMonitor.LAYOUT_CHOICES == ('Stacked Grid', 'Side-by-side Grid', 'Vertical List')


def test_combined_register_monitor_stacks_port_zero_above_port_one():
    monitor = RegisterMonitor.__new__(RegisterMonitor)
    monitor.port_var = SimpleNamespace(get=lambda: 'Port 0 + 1')
    monitor.layout_var = SimpleNamespace(get=lambda: 'Stacked Grid')
    assert monitor._visible_ports() == (0, 1)
    assert monitor._bank_x(0) == 0
    assert monitor._bank_x(1) == 0
    assert monitor._bank_y(0) == 0
    assert monitor._bank_y(1) == RegisterMonitor.TOP + 16 * RegisterMonitor.ROW_H + RegisterMonitor.BANK_GAP
    assert RegisterMonitor.DEFAULT_PORT_MODE == 'Port 0 + 1'
    assert RegisterMonitor.DEFAULT_LAYOUT == 'Stacked Grid'


def test_register_monitor_vertical_grid_stacks_port_0_and_1_banks():
    monitor = RegisterMonitor.__new__(RegisterMonitor)
    monitor.port_var = SimpleNamespace(get=lambda: 'Port 0 + 1')
    monitor.layout_var = SimpleNamespace(get=lambda: 'Vertical Grid')
    assert monitor._visible_ports() == (0, 1)
    assert monitor._bank_x(0) == 0
    assert monitor._bank_x(1) == 0
    expected_y = monitor.TOP + 256 * monitor._layout_metrics()[1] + monitor.BANK_GAP
    assert monitor._bank_y(1) == expected_y
    monitor.layout_var = SimpleNamespace(get=lambda: 'Side-by-side Grid')
    assert monitor._bank_x(1) == monitor._bank_width() + monitor.BANK_GAP
    assert monitor._bank_y(1) == 0


def test_stacked_grid_keeps_each_port_as_a_16_by_16_hex_matrix():
    monitor = RegisterMonitor.__new__(RegisterMonitor)
    monitor.port_var = SimpleNamespace(get=lambda: 'Port 0 + 1')
    monitor.layout_var = SimpleNamespace(get=lambda: 'Stacked Grid')
    assert not monitor._is_vertical_list()
    assert monitor._has_stacked_banks()
    assert monitor._layout_metrics()[1] == RegisterMonitor.ROW_H
    assert monitor._bank_y(1) > RegisterMonitor.TOP + 15 * RegisterMonitor.ROW_H


def test_register_monitor_persists_layout_and_90_fps_state():
    monitor = RegisterMonitor.__new__(RegisterMonitor)
    monitor.port_var = SimpleNamespace(get=lambda: 'Port 0 + 1')
    monitor.layout_var = SimpleNamespace(get=lambda: 'Vertical List')
    monitor.refresh_var = SimpleNamespace(get=lambda: '90')
    monitor.freeze_var = SimpleNamespace(get=lambda: False)
    monitor.color_var = SimpleNamespace(get=lambda: True)
    monitor.selected = (1, 0xB4)
    monitor.selected_part = 'E'
    state = monitor.get_view_state()
    assert state['layout'] == 'Vertical List'
    assert state['refresh_fps'] == '90'
    assert state['mode'] == 'Port 0 + 1'


def test_oscilloscope_check_all_and_uncheck_all_update_every_checkbox():
    class Var:
        def __init__(self): self.value = True
        def set(self, value): self.value = bool(value)

    scope = OscilloscopeView.__new__(OscilloscopeView)
    scope._wave_visible = [True] * 9
    scope._level_visible = [True] * 7
    scope._wave_vars = [Var() for _ in range(9)]
    scope._level_vars = [Var() for _ in range(7)]
    scope.redraw = lambda: None
    scope.set_all_visible(False, levels=False)
    assert scope._wave_visible == [False] * 9
    assert all(not x.value for x in scope._wave_vars)
    assert scope._level_visible == [True] * 7
    scope.set_all_visible(False, levels=True)
    assert scope._level_visible == [False] * 7
    assert all(not x.value for x in scope._level_vars)
    scope.set_all_visible(True, levels=False)
    assert all(scope._wave_visible) and all(x.value for x in scope._wave_vars)


def test_timeline_loop_marker_uses_mml_global_loop_point():
    doc = Document('A c d e L f g\nB c d e L f g\n')
    dummy = SimpleNamespace(doc=doc, _total_ticks=1, _loop_tick=None)
    App._update_timeline_range(dummy)
    assert dummy._loop_tick == 72.0
    assert dummy._total_ticks == 120.0


def test_higan_retour_no_explicit_mml_loop_marks_whole_song_region(tmp_path):
    doc = Document('A c d e f\nB c d e f\n')
    dummy = SimpleNamespace(doc=doc, _total_ticks=1, _loop_tick=None)
    App._update_timeline_range(dummy)
    assert dummy._loop_tick == 0.0


def test_main_app_uses_loop_relative_seek_and_custom_cache_folder_path():
    source = (ROOT / 'pmd_simple.py').read_text(encoding='utf-8')
    assert 'self.player.seek_loop_position(loop_target, driver_target)' in source
    assert 'self._cache_root_for_path(compile_path, self.cfg.get(\'cache_folder\', \'\'))' in source
    assert 'current_pass = max(0, int(self._last_loop_count))' in source
    assert 'self._display_to_driver_clock' not in source


def test_native_seek_reloads_rhythm_rom_and_preserves_raw_zero_loop_index():
    source = (ROOT / 'native' / 'pmdstudio_engine.c').read_text(encoding='utf-8')
    seek = source[source.index('pmdstudio_seek_position'):source.index('pmdstudio_seek_clock')]
    assert 'fmplayer_drum_rom_load(&e->opna.drum);' in seek
    assert 'target_loop == 0' not in seek
    assert 'e->work.timerb_cnt_loop' in seek
    assert 'fmplayer_drum_rom_load(&e->opna.drum);' in seek
    assert 'opna_timer_mix(&e->timer, scratch, 32);' in seek


def test_audio_callback_ring_copy_is_locked_against_seek_flush():
    source = (ROOT / 'pmdstudio' / 'embedded_player.py').read_text(encoding='utf-8')
    start = source.index('        def callback(outdata, frames')
    end = source.index('        self._producer = threading.Thread', start)
    callback = source[start:end]
    assert 'with lock:' in callback
    assert 'state[\'r\'] += n' in callback
    assert callback.index('with lock:') < callback.index('ring[s0:s0 + n1]')


def test_register_refresh_supports_60_and_90_fps():
    source = (ROOT / 'pmdstudio' / 'registermonitor.py').read_text(encoding='utf-8')
    assert "values=('30', '60', '90')" in source
    assert 'min(90, int(self.refresh_var.get() or 60))' in source
    assert "tk.StringVar(value='60')" in source


def test_cache_folder_helper_returns_selected_path(tmp_path):
    chosen = tmp_path / 'custom_cache'
    result = App._cache_root_for_path(str(tmp_path / 'song.mml'), str(chosen))
    assert Path(result) == chosen
    default = App._cache_root_for_path(str(tmp_path / 'song.mml'))
    assert Path(default) == tmp_path / '.pmdstudio-cache'



def test_slider_uses_loop_relative_clock_not_monotonic_absolute_clock_for_whole_song():
    dummy = SimpleNamespace(_total_ticks=20688.0, _mml_loop_start=None)
    # After the first loop, absolute is already > one song, but the UI must
    # follow the reset loop-relative counter.
    assert App._slider_ticks_for_position(dummy, 25000, 4321, 1) == 4321
    assert App._slider_ticks_for_position(dummy, 4321, 4321, 0) == 4321


def test_slider_maps_explicit_mml_loop_to_loop_start_plus_local_clock():
    dummy = SimpleNamespace(_total_ticks=20688.0, _mml_loop_start=6000.0)
    assert App._slider_ticks_for_position(dummy, 25000, 500, 1) == 6500
    assert App._slider_ticks_for_position(dummy, 5500, 5500, 0) == 5500


def test_slider_seek_maps_to_first_pass_and_repeated_region():
    class Var:
        def __init__(self, value): self.value = value
        def get(self): return self.value
    dummy = SimpleNamespace(_total_ticks=20688.0, _last_loop_count=1,
                            loop_enabled_var=Var(True), _mml_loop_start=6000.0)
    assert App._map_slider_to_driver_position(dummy, 3000) == (0, 3000)
    assert App._map_slider_to_driver_position(dummy, 9000) == (1, 3000)


def test_slider_seek_maps_whole_song_loop_without_absolute_drift():
    class Var:
        def __init__(self, value): self.value = value
        def get(self): return self.value
    dummy = SimpleNamespace(_total_ticks=20688.0, _last_loop_count=2,
                            loop_enabled_var=Var(True), _mml_loop_start=None)
    assert App._map_slider_to_driver_position(dummy, 7000) == (2, 7000)


def test_native_seek_uses_fine_32_sample_replay_steps_and_open_clears_end_flag():
    source = (ROOT / 'native' / 'pmdstudio_engine.c').read_text(encoding='utf-8')
    seek = source[source.index('pmdstudio_seek_position'):source.index('pmdstudio_seek_clock')]
    assert 'int16_t scratch[32 * 2]' in seek
    assert 'opna_timer_mix(&e->timer, scratch, 32)' in seek
    open_part = source[source.index('pmdstudio_open(void'):source.index('pmdstudio_render(void')]
    assert 'e->stop_after_mix = 0;' in open_part


def test_register_monitor_vertical_grid_click_selects_port1_bank():
    class FakeCanvas:
        def canvasx(self, x): return x
        def canvasy(self, y): return y

    monitor = RegisterMonitor.__new__(RegisterMonitor)
    monitor.port_var = SimpleNamespace(get=lambda: 'Port 0 + 1')
    monitor.layout_var = SimpleNamespace(get=lambda: 'Vertical Grid')
    monitor.canvas = FakeCanvas()
    monitor.selected = None
    monitor._update_detail = lambda: None
    monitor._paint_all = lambda: None
    address = 0x25
    y = monitor._bank_y(1) + monitor.TOP + address * monitor._layout_metrics()[1] + 12
    monitor._click(SimpleNamespace(x=75, y=y))
    assert monitor.selected == (1, address)


def test_opening_new_file_stops_old_playback_before_replacing_document(monkeypatch, tmp_path):
    import pmd_simple

    order = []

    class Player:
        available = True
        last_song = 'old_song.m2'

    app = App.__new__(App)
    app.player = Player()
    app.do_stop = lambda: order.append('stop-and-flush')
    app.set_text = lambda text, undoable=False: order.append('replace-buffer')
    app.title = lambda _title: None
    app.clear = lambda: None
    app.log = lambda _message: None
    app.do_info = lambda _clear=False: None
    monkeypatch.setattr(pmd_simple.export, 'read_text',
                        lambda _path: (order.append('read-new-file') or 'A c d', 'utf-8'))
    app.open_file(str(tmp_path / 'new.mml'))
    assert order[:3] == ['stop-and-flush', 'read-new-file', 'replace-buffer']
