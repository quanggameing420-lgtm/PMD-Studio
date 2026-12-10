from pmdstudio.oscilloscope import OscilloscopeView, FPS_CHOICES


def test_rolling_scope_maps_note_ticks_around_a_stationary_playhead():
    x0 = OscilloscopeView._rolling_x(0, 96, 10, 110, 96)
    x1 = OscilloscopeView._rolling_x(96, 96, 10, 110, 96)
    x2 = OscilloscopeView._rolling_x(192, 96, 10, 110, 96)
    assert x0 < x1 < x2
    assert x1 == 42.0  # 32% playhead position


def test_scope_timer_updates_existing_trace_items_without_full_redraw():
    import inspect

    tick = inspect.getsource(OscilloscopeView._tick)
    update = inspect.getsource(OscilloscopeView._update_trace)
    assert 'self._update_dynamic()' in tick
    assert 'self.redraw()' not in tick
    assert 'c.coords(halo, *points)' in update
    assert 'c.coords(core, *points)' in update
    assert 'smooth=False' in update


def test_each_visible_scope_channel_has_its_own_note_overlay_geometry():
    import inspect
    draw = inspect.getsource(OscilloscopeView._draw_channel_panel)
    update = inspect.getsource(OscilloscopeView._update_roll_channel)
    assert 'self._roll_geometry[idx]' in draw
    assert 'self._roll_note_items[idx]' in draw
    assert 'visible_notes = self._rolling_note_instances(idx, now)' in update
    assert 'self._mini_items[item] = (pid, rec)' in update


def test_fps_selector_is_retained_for_scope_refresh_rate():
    assert FPS_CHOICES == ('15', '30', '60')
