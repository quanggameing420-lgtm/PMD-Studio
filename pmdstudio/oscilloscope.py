"""Lightweight YM2608 oscilloscope with per-channel rolling piano-roll overlays.

The v6-style trace renderer updates existing canvas lines in place.  Each
hardware waveform channel owns a rolling note grid under its live trace; the
FM3 grid combines MML parts C and X because both feed the same FM3 output.
"""
from __future__ import annotations

import bisect
import math
import time
import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional, Sequence

from .pianoroll import drum_events

WAVEFORM_CHANNELS = (
    'FM1', 'FM2', 'FM3', 'FM4', 'FM5', 'FM6',
    'SSG1', 'SSG2', 'SSG3',
)
WAVEFORM_PARTS = ('A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I')
WAVEFORM_PART_IDS = (('A',), ('B',), ('C', 'X'), ('D',), ('E',), ('F',), ('G',), ('H',), ('I',))
LEVEL_CHANNELS = (
    'BD / Kick · ADPCM-A 1', 'SD / Snare · ADPCM-A 2',
    'TOP / Cymbal · ADPCM-A 3', 'HH · ADPCM-A 4',
    'TOM · ADPCM-A 5', 'RIM · ADPCM-A 6', 'ADPCM-B · J part',
)
WAVE_COLORS = (
    '#64d8ff', '#f6c85f', '#a78bfa', '#5eead4', '#fda4af', '#86efac',
    '#93c5fd', '#fdba74', '#c4b5fd',
)
LEVEL_COLORS = ('#e6a23c', '#e87979', '#a78bfa', '#5eead4', '#86efac', '#f472b6', '#60a5fa')

LANE = 112
CHANNEL_CARD_HEIGHT = 138
FPS_CHOICES = ('15', '30', '60')
DEFAULT_FPS = 30
GAIN_CHOICES = ('1', '2', '4', '8', '16', '32')
ROLL_WINDOW_BARS = 6.0
ROLL_PLAYHEAD_FRACTION = 0.32
GRID_LINE_COUNT = 8


class OscilloscopeView(ttk.Frame):
    """Nine fast waveform traces and seven YM2608 source-level meters."""

    def __init__(self, master,
                 provider: Optional[Callable[[int], Sequence[float]]] = None,
                 status_provider: Optional[Callable[[], str]] = None,
                 level_provider: Optional[Callable[[int], float]] = None,
                 on_detach: Optional[Callable[[], None]] = None,
                 detach_text: str = 'Detach window',
                 gain: float = 4.0, auto: bool = False, view: str = 'Blocks',
                 fps: int = DEFAULT_FPS, focus: Optional[int] = None,
                 detail_provider: Optional[Callable[[int, int], Sequence[float]]] = None,
                 info_provider: Optional[Callable[[int], Optional[dict]]] = None,
                 tone_text_provider: Optional[Callable[[int, str, bool], str]] = None,
                 pan_provider: Optional[Callable[[int], Optional[int]]] = None,
                 lfo_config_provider: Optional[Callable[[int], str]] = None,
                 on_focus: Optional[Callable[[Optional[int]], None]] = None,
                 on_note: Optional[Callable[[str, object], None]] = None,
                 overlay: bool = True,
                 on_audio_toggle: Optional[Callable[[str], None]] = None,
                 audio_state_provider: Optional[Callable[[str], str]] = None):
        super().__init__(master)
        self.fps_var = tk.StringVar(value=str(fps))
        self.focus = focus
        self.detail_provider = detail_provider  # retained for compatibility; small v6 buffers are used
        self.info_provider = info_provider
        self.tone_text_provider = tone_text_provider
        self.pan_provider = pan_provider
        self.lfo_config_provider = lfo_config_provider
        self._pan_items = {}
        self._pan_cache = {}
        self._pan_cache_time = 0.0
        self._lfo_text_item = None
        self._lfo_text_cache = None
        self.on_focus = on_focus
        self.on_note = on_note
        self.on_audio_toggle = on_audio_toggle
        self.audio_state_provider = audio_state_provider
        self.document = None
        self.channel_colors = {}
        self.playback_position = None
        self.on_detach = on_detach
        self.gain_var = tk.StringVar(value=f'{gain:g}')
        self.auto_var = tk.BooleanVar(value=auto)
        self.view_var = tk.StringVar(value=view)
        self.overlay_var = tk.BooleanVar(value=bool(overlay))
        self.provider = provider
        self.status_provider = status_provider
        self.level_provider = level_provider
        self._running = True
        self._wave = [[] for _ in WAVEFORM_CHANNELS]
        self._levels = [0.0 for _ in LEVEL_CHANNELS]
        self._wave_visible = [True] * len(WAVEFORM_CHANNELS)
        self._level_visible = [True] * len(LEVEL_CHANNELS)
        self._wave_vars = []
        self._level_vars = []
        self._roll_cache = {}
        self._trace_geometry = {}
        self._trace_items = {}
        self._waiting_items = {}
        self._meter_items = {}
        self._roll_geometry = {}
        self._roll_note_items = {}
        self._roll_grid_items = {}
        self._mini_items = {}
        self._hits = []
        self._audio_hit_targets = []
        self._audio_button_items = []
        self._resize_after_id = None
        self._last_status = None
        self._tone_text_item = None
        self._tone_text_cache = None
        self._tone_channel = None
        self._last_roll_update = 0.0
        self._mml_meter_profile = {}
        self._mml_meter_summary = 'No MML source loaded'

        header = ttk.Frame(self, padding=(8, 6))
        header.pack(fill='x')
        ttk.Label(header, text='98FMPlayer waveform + oscilloscope',
                  font=('Segoe UI', 10, 'bold')).pack(side='left')
        self.status = ttk.Label(header, text='Native engine not built', foreground='#9a6700')
        self.status.pack(side='right')
        if on_detach:
            ttk.Button(header, text=detach_text, command=on_detach).pack(side='right', padx=8)
        gain_box = ttk.Combobox(header, textvariable=self.gain_var, values=GAIN_CHOICES, width=4)
        gain_box.pack(side='right')
        ttk.Label(header, text='Gain ×').pack(side='right', padx=(8, 2))
        gain_box.bind('<<ComboboxSelected>>', lambda _e: self._update_dynamic())
        gain_box.bind('<Return>', lambda _e: self._update_dynamic())
        view_box = ttk.Combobox(header, textvariable=self.view_var,
                                values=('Blocks', 'Lanes'), width=7, state='readonly')
        view_box.pack(side='right', padx=(0, 8))
        view_box.bind('<<ComboboxSelected>>', lambda _e: self.redraw())
        ttk.Label(header, text='View').pack(side='right', padx=(8, 2))
        fps_box = ttk.Combobox(header, textvariable=self.fps_var,
                               values=FPS_CHOICES, width=3, state='readonly')
        fps_box.pack(side='right')
        ttk.Label(header, text='FPS').pack(side='right', padx=(8, 2))
        ttk.Checkbutton(header, text='Auto', variable=self.auto_var,
                        command=self._update_dynamic).pack(side='right', padx=6)
        self.back_btn = ttk.Button(header, text='◀ All channels', command=lambda: self.set_focus(None))

        controls = ttk.Frame(self, padding=(8, 0, 8, 5))
        controls.pack(fill='x')
        wavebar = ttk.Frame(controls)
        wavebar.pack(fill='x', anchor='w')
        ttk.Label(wavebar, text='Waveforms:', width=11).pack(side='left')
        for i, name in enumerate(WAVEFORM_CHANNELS):
            var = tk.BooleanVar(value=True)
            self._wave_vars.append(var)
            ttk.Checkbutton(wavebar, text=name, variable=var,
                            command=lambda n=i, v=var: self._toggle(False, n, v.get())).pack(side='left', padx=(0, 5))
        ttk.Button(wavebar, text='Uncheck all', width=10,
                   command=lambda: self.set_all_visible(False, levels=False)).pack(side='left', padx=(4, 2))
        ttk.Button(wavebar, text='Check all', width=8,
                   command=lambda: self.set_all_visible(True, levels=False)).pack(side='left', padx=2)
        # The former 'Piano-roll + trace overlay' control is now the combined waveform/piano-roll view.
        ttk.Checkbutton(wavebar, text='Combine waveform + piano-roll', variable=self.overlay_var,
                        command=self.redraw).pack(side='right', padx=(6, 0))

        levelbar = ttk.Frame(controls)
        levelbar.pack(fill='x', anchor='w')
        ttk.Label(levelbar, text='Meters:', width=11).pack(side='left')
        for i, short in enumerate(('BD', 'SD', 'TOP', 'HH', 'TOM', 'RIM', 'ADPCM-B')):
            var = tk.BooleanVar(value=True)
            self._level_vars.append(var)
            ttk.Checkbutton(levelbar, text=short, variable=var,
                            command=lambda n=i, v=var: self._toggle(True, n, v.get())).pack(side='left', padx=(0, 5))
        ttk.Button(levelbar, text='Uncheck all', width=10,
                   command=lambda: self.set_all_visible(False, levels=True)).pack(side='left', padx=(4, 2))
        ttk.Button(levelbar, text='Check all', width=8,
                   command=lambda: self.set_all_visible(True, levels=True)).pack(side='left', padx=2)

        if self.focus is not None:
            self.back_btn.pack(side='left', padx=10)
        self.canvas = tk.Canvas(self, background='#10151d', highlightthickness=0, height=320)
        sy = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sy.set)
        sy.pack(side='right', fill='y')
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<Configure>', self._on_canvas_configure)
        self.canvas.bind('<Button-1>', self._click)
        self.canvas.bind('<Destroy>', self._on_destroy, add='+')
        self.bind_all('<Escape>', self._escape, add='+')

        self.after(self.frame_ms(), self._tick)
        self.redraw()

    # ------------------------------------------------------------------ setup
    def _on_canvas_configure(self, _event=None):
        """Coalesce the many Configure events emitted while a window is resized.

        A full scope redraw creates grids and note rectangles for nine channels. Running that
        work for every intermediate geometry change can stall Tk's event loop while dragging
        or resizing a window, so only the final settled size triggers a rebuild.
        """
        if not self._running:
            return
        if self._resize_after_id is not None:
            try:
                self.after_cancel(self._resize_after_id)
            except tk.TclError:
                pass
        self._resize_after_id = self.after(120, self._finish_canvas_resize)

    def _finish_canvas_resize(self):
        self._resize_after_id = None
        if self._running:
            self.redraw()

    def _audio_state(self, pid):
        if self.audio_state_provider:
            try:
                return str(self.audio_state_provider(pid) or 'ON').upper()
            except Exception:
                pass
        return 'ON'

    def _draw_audio_badge(self, pid, right, top, compact=False):
        """Draw independent MUTE and SOLO controls for this oscilloscope channel."""
        state = self._audio_state(pid)
        mute_w = 43 if not compact else 28
        solo_w = 36 if not compact else 25
        gap = 3
        mute_left = right - mute_w
        solo_right = mute_left - gap
        solo_left = solo_right - solo_w

        mute_label = 'MUTED' if state == 'MUTE' else ('CUT' if state == 'CUT' else 'MUTE')
        mute_fill = {'ON': '#263747', 'MUTE': '#6d2834', 'SOLO': '#263747', 'CUT': '#4b4654'}.get(state, '#263747')
        solo_fill = '#285f43' if state == 'SOLO' else ('#4b4654' if state == 'CUT' else '#263747')

        for left, box_right, label, fill, is_solo in (
            (solo_left, solo_right, 'S' if compact else 'SOLO', solo_fill, True),
            (mute_left, right, 'X' if compact and state == 'MUTE' else ('M' if compact else mute_label), mute_fill, False),
        ):
            rect = self.canvas.create_rectangle(left, top, box_right, top + 15,
                                                fill=fill, outline='#52677b', width=1)
            text = self.canvas.create_text((left + box_right) / 2, top + 7.5,
                                           text=label, fill='#ffffff',
                                           font=('Consolas', 6 if compact else 7, 'bold'))
            self._audio_button_items.append((pid, rect, text, compact, is_solo))
            self._audio_hit_targets.append((left, top, box_right, top + 15, pid, is_solo))

    def refresh_audio_buttons(self):
        for pid, rect, text, compact, is_solo in self._audio_button_items:
            state = self._audio_state(pid)
            if is_solo:
                label = 'S' if compact else 'SOLO'
                fill = '#285f43' if state == 'SOLO' else ('#4b4654' if state == 'CUT' else '#263747')
            else:
                label = ('X' if compact else 'MUTED') if state == 'MUTE' else ('-' if compact else 'CUT') if state == 'CUT' else ('M' if compact else 'MUTE')
                fill = {'ON': '#263747', 'MUTE': '#6d2834', 'SOLO': '#263747', 'CUT': '#4b4654'}.get(state, '#263747')
            try:
                self.canvas.itemconfigure(rect, fill=fill)
                self.canvas.itemconfigure(text, text=label)
            except tk.TclError:
                pass

    def _toggle_audio(self, pid, solo=False):
        if self.on_audio_toggle:
            try:
                self.on_audio_toggle(pid, solo=bool(solo))
            except TypeError:
                # Preserve compatibility with external callbacks using the older one-arg API.
                self.on_audio_toggle(pid)
            self.refresh_audio_buttons()

    def set_provider(self, provider, status_provider=None, level_provider=None):
        self.provider = provider
        if status_provider is not None:
            self.status_provider = status_provider
        if level_provider is not None:
            self.level_provider = level_provider
        self.redraw()

    def set_document(self, document, channel_colors=None):
        """Cache note events for each output channel and inspect this MML's RSS map."""
        self.document = document
        if channel_colors is not None:
            self.channel_colors = dict(channel_colors)
        self._roll_cache = {}
        self._mml_meter_profile = {}
        if document is not None:
            for idx, pids in enumerate(WAVEFORM_PART_IDS):
                records = []
                base_result = None
                total = 1.0
                loop_start = loop_end = None
                for pid in pids:
                    result = document.results.get(pid)
                    if result is None:
                        continue
                    if base_result is None or pid == pids[0]:
                        base_result = result
                    total = max(total, float(getattr(result, 'ticks', 0) or 0))
                    for rec in result.log:
                        if rec.tok.kind == 'note' and rec.pitch is not None and rec.dur > 0:
                            records.append((pid, rec))
                if base_result is not None:
                    loop_start = getattr(base_result, 'loop_tick', None)
                    loop_end = total if loop_start is not None else None
                    inf_start = getattr(base_result, 'inf_start', None)
                    inf_len = getattr(base_result, 'inf_len', None)
                    if inf_start is not None and inf_len:
                        loop_start = float(inf_start)
                        loop_end = float(inf_start) + float(inf_len)
                records.sort(key=lambda item: (float(item[1].tick), float(item[1].dur), item[0]))
                pitches = [int(rec.pitch) for _pid, rec in records]
                self._roll_cache[idx] = {
                    'pids': pids, 'result': base_result,
                    'notes': records,
                    'ticks': [float(rec.tick) for _pid, rec in records],
                    'lo': min(pitches) if pitches else 48,
                    'hi': max(pitches) if pitches else 72,
                    'total': total,
                    'loop_start': float(loop_start) if loop_start is not None else None,
                    'loop_end': float(loop_end) if loop_end is not None else None,
                }
            try:
                from collections import Counter
                profile = Counter()
                for hit in drum_events(document):
                    if hit.action == 'hit':
                        profile[hit.lane] += 1
                self._mml_meter_profile = dict(profile)
                self._mml_meter_summary = (
                    'MML RSS hits: '
                    + ' · '.join(f'{name} {profile.get(lane, 0):,}' for lane, name in (
                        ('bass', 'BD'), ('snare', 'SD'), ('cymbal', 'TOP'),
                        ('hat', 'HH'), ('tom', 'TOM'), ('rim', 'RIM')))
                    + (' · no J/ADPCM-B part' if 'J' not in document.results else ' · J/ADPCM-B present')
                )
            except Exception as exc:
                self._mml_meter_summary = f'MML meter analysis unavailable: {exc}'
        else:
            self._mml_meter_summary = 'No MML source loaded'
        self.redraw()

    def set_channel_colors(self, channel_colors):
        self.channel_colors = dict(channel_colors or {})
        self.redraw()

    def set_playback_position(self, position):
        self.playback_position = position

    @staticmethod
    def _darken(color, factor=.85):
        try:
            rgb = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
            return '#%02x%02x%02x' % tuple(int(v * factor) for v in rgb)
        except Exception:
            return color

    def _wave_color(self, idx):
        pids = WAVEFORM_PART_IDS[idx]
        color = self.channel_colors.get(pids[0], WAVE_COLORS[idx])
        return self._darken(color) if pids[0] in self.channel_colors else color

    def _level_color(self, idx):
        pid = 'K' if idx < 6 else 'J'
        color = self.channel_colors.get(pid, LEVEL_COLORS[idx])
        return self._darken(color) if pid in self.channel_colors else color

    def _toggle(self, is_level, idx, show):
        target = self._level_visible if is_level else self._wave_visible
        target[idx] = bool(show)
        self.redraw()

    def set_all_visible(self, show, levels=False):
        """Toggle every waveform trace or every level meter as a group."""
        target = self._level_visible if levels else self._wave_visible
        variables = self._level_vars if levels else self._wave_vars
        for idx in range(len(target)):
            target[idx] = bool(show)
        for var in variables:
            var.set(bool(show))
        self.redraw()

    def _on_destroy(self, _event):
        self._running = False

    def _set_status(self, message, color):
        if message != self._last_status:
            try:
                self.status.configure(text=message, foreground=color)
                self._last_status = message
            except tk.TclError:
                pass

    def _tick(self):
        if not self._running or not self.winfo_exists():
            return
        # A hidden Notebook tab has no visible waveform. Avoid polling the native DLL and
        # touching Canvas objects until the scope tab is shown (detached windows remain mapped).
        try:
            if not self.winfo_ismapped():
                self.after(self.frame_ms(), self._tick)
                return
        except tk.TclError:
            return
        started = time.perf_counter()
        if self.provider:
            try:
                # Keep v6-sized buffers: the trace object is updated in place.
                for idx in range(len(WAVEFORM_CHANNELS)):
                    if self._wave_visible[idx] or idx == self.focus:
                        self._wave[idx] = list(self.provider(idx) or ())
                if self.level_provider:
                    for idx in range(len(LEVEL_CHANNELS)):
                        if self._level_visible[idx]:
                            value = self.level_provider(idx)
                            self._levels[idx] = max(0.0, min(1.0, float(value or 0.0)))
                message = self.status_provider() if self.status_provider else 'Embedded engine connected'
                self._set_status(message, '#238636')
            except Exception as exc:
                self._set_status(f'Engine read error: {exc}', '#cf222e')
        else:
            self._set_status('Native engine not built — piano roll remains available', '#9a6700')
        self._update_dynamic()
        spent = (time.perf_counter() - started) * 1000
        self.after(max(1, int(self.frame_ms() - spent)), self._tick)

    # ---------------------------------------------------------- note timeline
    def _part_position(self, idx, clock):
        cache = self._roll_cache.get(idx)
        result = cache.get('result') if cache else None
        if result is None:
            return None
        loop = getattr(result, 'loop_tick', None)
        total = float(getattr(result, 'ticks', 0) or 0)
        inf_start = getattr(result, 'inf_start', None)
        inf_len = getattr(result, 'inf_len', None)
        if inf_start is not None and inf_len:
            start, length = float(inf_start), float(inf_len)
            if clock >= start + length:
                return start + (clock - start) % length
            return clock
        if clock < total:
            return clock
        if loop is None or total - float(loop) <= 0:
            return None
        loop = float(loop)
        return loop + (clock - loop) % (total - loop)

    def _part_clock(self, idx):
        cache = self._roll_cache.get(idx, {})
        absolute = float(self.playback_position[0]) if self.playback_position else 0.0
        pos = self._part_position(idx, absolute)
        if pos is not None:
            return float(pos)
        return min(float(cache.get('total', 0.0)), max(0.0, absolute))

    @staticmethod
    def _rolling_x(tick, now, left, right, bar_ticks,
                   window_bars=ROLL_WINDOW_BARS,
                   playhead_fraction=ROLL_PLAYHEAD_FRACTION):
        width = max(1.0, float(right) - float(left))
        span = max(1.0, float(bar_ticks) * float(window_bars))
        return float(left) + width * float(playhead_fraction) + (float(tick) - float(now)) * width / span

    def _rolling_note_instances(self, idx, now):
        cache = self._roll_cache.get(idx, {})
        notes = cache.get('notes', ())
        ticks = cache.get('ticks', ())
        if not notes:
            return []
        bar_ticks = float(getattr(self.document, 'bar_ticks', 96) or 96)
        left_span = bar_ticks * ROLL_WINDOW_BARS * ROLL_PLAYHEAD_FRACTION
        right_span = bar_ticks * ROLL_WINDOW_BARS - left_span
        low, high = now - left_span, now + right_span
        loop_start, loop_end = cache.get('loop_start'), cache.get('loop_end')
        candidates = []
        if loop_start is not None and loop_end is not None and loop_end > loop_start and now >= loop_start:
            length = loop_end - loop_start
            lo_idx = bisect.bisect_left(ticks, loop_start)
            hi_idx = bisect.bisect_left(ticks, loop_end)
            loop_count = self.playback_position[2] if self.playback_position else 0
            shifts = (-length, 0.0, length) if int(loop_count or 0) > 0 else (0.0, length)
            for shift in shifts:
                a = max(lo_idx, bisect.bisect_left(ticks, low - shift))
                b = min(hi_idx, bisect.bisect_right(ticks, high - shift))
                for note_idx in range(a, b):
                    pid_rec = notes[note_idx]
                    rec = pid_rec[1]
                    shown_tick = float(rec.tick) + shift
                    if shown_tick + float(rec.dur) >= low and shown_tick <= high:
                        candidates.append((pid_rec, shown_tick))
        else:
            max_dur = max((float(item[1].dur) for item in notes), default=0.0)
            a = bisect.bisect_left(ticks, low - max_dur)
            b = bisect.bisect_right(ticks, high)
            candidates = [(notes[i], float(notes[i][1].tick)) for i in range(a, b)]
        return candidates

    # ------------------------------------------------------------- drawing
    def _draw_channel_panel(self, idx, left, top, right, bottom):
        """Draw a rolling piano roll; the lightweight live trace is layered above it."""
        c = self.canvas
        color = self._wave_color(idx)
        cache = self._roll_cache.get(idx, {})
        label = WAVEFORM_CHANNELS[idx]
        part_label = 'C + X' if idx == 2 else WAVEFORM_PARTS[idx]
        c.create_rectangle(left, top, right, bottom, fill='#0d141e', outline='#263445')
        c.create_text(left + 8, top + 4, anchor='nw',
                      text=f'{label}  ·  PART {part_label}',
                      fill=color, font=('Consolas', 8, 'bold'))
        self._draw_audio_badge(WAVEFORM_PARTS[idx], right - 7, top + 3)
        pan = self._pan_label(idx)
        pan_item = c.create_text(right - 93, top + 4, anchor='ne', text=f'PAN {pan}',
                                 fill='#9fb3c8', font=('Consolas', 7, 'bold'))
        self._pan_items[idx] = pan_item
        plot_left, plot_right = left + 6, right - 6
        plot_top, plot_bottom = top + 20, bottom - 5
        plot_w, plot_h = max(1.0, plot_right - plot_left), max(1.0, plot_bottom - plot_top)
        lo, hi = int(cache.get('lo', 48)) - 1, int(cache.get('hi', 72)) + 1
        lo, hi = max(0, lo), min(127, hi)
        if hi <= lo:
            lo, hi = 47, 73
        row_h = plot_h / max(1, hi - lo + 1)
        geometry = {
            'left': plot_left, 'right': plot_right, 'top': plot_top, 'bottom': plot_bottom,
            'lo': lo, 'hi': hi, 'row_h': row_h,
            'bar_ticks': float(getattr(self.document, 'bar_ticks', 96) or 96),
        }
        grid_items = []
        if self.overlay_var.get():
            for pitch in range(lo, hi + 1):
                yy = plot_top + (hi - pitch) * row_h
                strong = pitch % 12 == 0
                c.create_line(plot_left, yy, plot_right, yy,
                              fill='#314255' if strong else '#1e2a38', width=1,
                              tags=(f'roll_grid_{idx}',))
            c.create_rectangle(plot_left, plot_top, plot_right, plot_bottom,
                               outline='#34465b', fill='', tags=(f'roll_grid_{idx}',))
            for _ in range(GRID_LINE_COUNT):
                line = c.create_line(0, plot_top, 0, plot_bottom, fill='#314255', width=1,
                                     tags=(f'roll_grid_{idx}',))
                text = c.create_text(0, top + 4, anchor='nw', text='', fill='#8193a8',
                                     font=('Consolas', 6), tags=(f'roll_grid_{idx}',))
                grid_items.append((line, text))
        self._roll_geometry[idx] = geometry
        self._roll_grid_items[idx] = grid_items
        self._roll_note_items[idx] = {}
        if self.overlay_var.get():
            self._update_roll_channel(idx, force=True)
            playhead_x = plot_left + plot_w * ROLL_PLAYHEAD_FRACTION
            c.create_line(playhead_x, plot_top, playhead_x, plot_bottom,
                          fill='#ffd166', width=1.4, tags=('roll_playhead',))
            c.create_polygon(playhead_x - 3, plot_top, playhead_x + 3, plot_top,
                             playhead_x, plot_top + 5, fill='#ffd166', outline='',
                             tags=('roll_playhead',))

        mid = (plot_top + plot_bottom) / 2.0
        amp = max(5.0, (plot_bottom - plot_top) / 2.0 - 2.0)
        self._trace_geometry[idx] = (plot_left, plot_right, mid, amp)

    def _update_roll_channel(self, idx, force=False):
        geometry = self._roll_geometry.get(idx)
        if geometry is None or not self.overlay_var.get():
            return
        c = self.canvas
        cache = self._roll_cache.get(idx, {})
        now = self._part_clock(idx)
        left, right = geometry['left'], geometry['right']
        top, bottom = geometry['top'], geometry['bottom']
        bar_ticks = geometry['bar_ticks']
        width = max(1.0, right - left)
        left_span = bar_ticks * ROLL_WINDOW_BARS * ROLL_PLAYHEAD_FRACTION
        first_bar = math.floor((now - left_span) / bar_ticks)
        loop_count = self.playback_position[2] if self.playback_position else 0
        if now < left_span and int(loop_count or 0) == 0:
            first_bar = max(0, first_bar)
        for offset, (line_id, text_id) in enumerate(self._roll_grid_items.get(idx, ())):
            bar = first_bar + offset
            tick = bar * bar_ticks
            x = self._rolling_x(tick, now, left, right, bar_ticks)
            visible = left <= x <= right
            c.coords(line_id, x, top, x, bottom)
            c.coords(text_id, x + 2, top + 1)
            c.itemconfigure(line_id, state='normal' if visible else 'hidden',
                            fill='#52657a' if bar % 4 == 0 else '#314255')
            c.itemconfigure(text_id, state='normal' if visible else 'hidden', text=str(bar + 1))

        visible_notes = self._rolling_note_instances(idx, now) if self.overlay_var.get() else []
        wanted = {}
        lo, hi, row_h = geometry['lo'], geometry['hi'], geometry['row_h']
        for (pid, rec), shown_tick in visible_notes:
            x0 = self._rolling_x(shown_tick, now, left, right, bar_ticks)
            x1 = self._rolling_x(shown_tick + float(rec.dur), now, left, right, bar_ticks)
            if x1 < left or x0 > right:
                continue
            x0, x1 = max(left, x0), min(right, x1)
            pitch = int(rec.pitch)
            y0 = top + (hi - pitch) * row_h
            y1 = y0 + max(1.5, row_h - .8)
            key = (id(rec), round(shown_tick, 4), pid)
            wanted[key] = (pid, rec, x0, y0, max(x0 + 1.2, x1 - .35), y1)

        existing = self._roll_note_items.setdefault(idx, {})
        for key in list(existing):
            if key not in wanted:
                item = existing.pop(key)
                self._mini_items.pop(item, None)
                c.delete(item)
        for key, (pid, rec, x0, y0, x1, y1) in wanted.items():
            item = existing.get(key)
            fill = self.channel_colors.get(pid, self._wave_color(idx))
            if item is None:
                item = c.create_rectangle(x0, y0, x1, y1, fill=fill,
                                          outline=self._darken(fill, .62),
                                          tags=('mini_note', f'roll_note_{idx}'))
                existing[key] = item
                self._mini_items[item] = (pid, rec)
            else:
                c.coords(item, x0, y0, x1, y1)
                c.itemconfigure(item, fill=fill, state='normal')
        # Restore the channel trace above the moving note rectangles.
        c.tag_raise('roll_playhead')
        c.tag_raise('scope_trace')

    def _draw_tone_panel(self, idx, left, top, right, bottom):
        c = self.canvas
        c.create_rectangle(left, top, right, bottom, fill='#0d131c', outline='#263445')
        c.create_text(left + 10, top + 7, anchor='nw',
                      text=f'TONE  {WAVEFORM_CHANNELS[idx]}  ·  PMD live registers',
                      fill=self._wave_color(idx), font=('Consolas', 9, 'bold'))
        value = self._tone_text(idx)
        if not value:
            value = 'Waiting for live tone registers…\n\nFM tone data is available while\nthe native engine is playing.'
        # Keep the tone block above the dedicated LFO-command inspector.
        value = '\n'.join(value.splitlines()[:9])
        lfo_top = max(top + 150, bottom - 112)
        self._tone_text_cache = value
        self._tone_channel = idx
        self._tone_text_item = c.create_text(left + 10, top + 31, anchor='nw',
                                             text=value, width=max(140, right - left - 20),
                                             fill='#d7e3f0', font=('Consolas', 8))
        c.create_line(left + 8, lfo_top, right - 8, lfo_top, fill='#2a3a4b')
        c.create_text(left + 10, lfo_top + 7, anchor='nw', text='LFO CONFIG  ·  MML COMMANDS',
                      fill='#f6c85f', font=('Consolas', 8, 'bold'))
        lfo = self._lfo_text(idx)
        self._lfo_text_cache = lfo
        self._lfo_text_item = c.create_text(left + 10, lfo_top + 25, anchor='nw',
                                            text=lfo, width=max(140, right - left - 20),
                                            fill='#c7d3df', font=('Consolas', 8))

    def _lfo_text(self, idx):
        if not self.lfo_config_provider or idx >= 9:
            return 'No LFO configuration provider.'
        try:
            return self.lfo_config_provider(idx) or 'No explicit LFO commands in this channel.'
        except Exception as exc:
            return f'LFO view unavailable: {exc}'

    def _pan_label(self, idx):
        if idx >= 6:
            return 'N/A'
        if not self.pan_provider:
            return '—'
        now = time.perf_counter()
        if now - self._pan_cache_time >= 0.125:
            updated = {}
            for channel in range(6):
                try:
                    updated[channel] = self.pan_provider(channel)
                except Exception:
                    updated[channel] = None
            self._pan_cache = updated
            self._pan_cache_time = now
        state = self._pan_cache.get(idx)
        if state is None:
            return '—'
        return {0: 'OFF', 1: 'L', 2: 'R', 3: 'L/R'}.get(int(state) & 3, '—')

    def _tone_text(self, idx):
        if idx >= 6 or not self.tone_text_provider:
            return ''
        try:
            return (self.tone_text_provider(idx, 'PMD', False) or '').strip('\n')
        except Exception:
            return ''

    def _update_tone_panel(self):
        if self._tone_text_item is None or self._tone_channel is None:
            return
        text = self._tone_text(self._tone_channel)
        if not text:
            text = 'Waiting for live tone registers…\n\nFM tone data is available while\nthe native engine is playing.'
        text = '\n'.join(text.splitlines()[:9])
        if text != self._tone_text_cache:
            try:
                self.canvas.itemconfigure(self._tone_text_item, text=text)
                self._tone_text_cache = text
            except tk.TclError:
                self._tone_text_item = None

    def _update_lfo_panel(self):
        if self._lfo_text_item is None or self._tone_channel is None:
            return
        value = self._lfo_text(self._tone_channel)
        if value != self._lfo_text_cache:
            try:
                self.canvas.itemconfigure(self._lfo_text_item, text=value)
                self._lfo_text_cache = value
            except tk.TclError:
                self._lfo_text_item = None

    def _draw_meters(self, y, width, level_count):
        if not level_count:
            return y
        c = self.canvas
        y += 3
        c.create_text(10, y, anchor='nw',
                      text='YM2608 RHYTHM  •  ADPCM-A (6 RSS VOICES) + ADPCM-B / J  •  LEVEL METERS',
                      fill='#9fb3c8', font=('Consolas', 9, 'bold'))
        self._draw_audio_badge('K', width - 57, y - 1, compact=True)
        self._draw_audio_badge('J', width - 27, y - 1, compact=True)
        y += 18
        c.create_text(10, y, anchor='nw', text=self._mml_meter_summary,
                      fill='#8193a8', font=('Consolas', 7))
        y += 15
        columns = 2
        col_w = (width - 8) / columns
        visible_indices = [idx for idx, show in enumerate(self._level_visible) if show]
        for k, idx in enumerate(visible_indices):
            x0 = 3 + (k % columns) * (col_w + 2)
            yy = y + (k // columns) * 25
            c.create_rectangle(x0, yy, x0 + col_w - 2, yy + 22,
                               fill='#111923', outline='#263445')
            c.create_text(x0 + 7, yy + 11, anchor='w', text=LEVEL_CHANNELS[idx],
                          fill=self._level_color(idx), font=('Consolas', 8, 'bold'))
            bx0, bx1 = x0 + min(150, col_w * .48), x0 + col_w - 55
            c.create_rectangle(bx0, yy + 6, bx1, yy + 16, fill='#1e2a38', outline='')
            fraction = max(0.0, min(1.0, self._levels[idx]))
            bar_id = c.create_rectangle(bx0, yy + 6, bx0 + (bx1 - bx0) * fraction, yy + 16,
                                        fill=self._level_color(idx), outline='')
            db_text = self._level_db_text(fraction)
            db_id = c.create_text(x0 + col_w - 7, yy + 11, anchor='e', text=db_text,
                                  fill='#aab8c5', font=('Consolas', 8))
            self._meter_items[idx] = (bar_id, db_id, bx0, bx1, yy)
        return y + math.ceil(len(visible_indices) / columns) * 25

    @staticmethod
    def _level_db_text(fraction):
        fraction = max(0.0, min(1.0, float(fraction)))
        return f'{(fraction - 1.0) * 48.0:4.0f} dB' if fraction > 0.004 else ' -inf dB'

    def _draw_trace_panel(self, idx, left, top, right, bottom):
        self._draw_channel_panel(idx, left, top, right, bottom)
        # The bright green live signal is deliberately painted last, above notes/grid.
        self._update_trace(idx)

    def _update_trace(self, idx):
        geometry = self._trace_geometry.get(idx)
        if geometry is None:
            return
        c = self.canvas
        x0, x1, mid, amp = geometry
        samples = self._wave[idx]
        if len(samples) >= 2:
            if self.auto_var.get():
                peak = max((abs(float(value)) for value in samples), default=0.0)
                gain = min(1.0 / peak, 64.0) if peak > 0.004 else 1.0
            else:
                gain = self._gain()
            points = []
            count = len(samples)
            for j, value in enumerate(samples):
                try:
                    sample = max(-1.0, min(1.0, float(value) * gain))
                except (TypeError, ValueError):
                    sample = 0.0
                points.extend((x0 + (x1 - x0) * j / (count - 1), mid - sample * amp))
            halo, core = self._trace_items.get(idx, (None, None))
            if halo is None:
                halo = c.create_line(*points, fill='#087b35', width=4.2,
                                     smooth=False, capstyle='round', tags=('scope_trace',))
                core = c.create_line(*points, fill='#00ed62', width=1.8,
                                     smooth=False, capstyle='round', tags=('scope_trace',))
                self._trace_items[idx] = (halo, core)
            else:
                c.coords(halo, *points)
                c.coords(core, *points)
                c.itemconfigure(halo, state='normal')
                c.itemconfigure(core, state='normal')
            waiting = self._waiting_items.pop(idx, None)
            if waiting is not None:
                c.delete(waiting)
            c.tag_raise('scope_trace')
        else:
            for item in self._trace_items.get(idx, ()):
                c.itemconfigure(item, state='hidden')
            if idx not in self._waiting_items:
                self._waiting_items[idx] = c.create_text(
                    x0 + 4, mid, anchor='w', text='waiting for samples…',
                    fill='#617287', font=('Consolas', 8))

    def _update_dynamic(self):
        if not hasattr(self, 'canvas') or not self.canvas.winfo_exists():
            return
        for idx in tuple(self._trace_geometry):
            self._update_trace(idx)
        now = time.perf_counter()
        if (self.overlay_var.get() and self._resize_after_id is None
                and now - self._last_roll_update >= 0.12):
            for idx in tuple(self._roll_geometry):
                self._update_roll_channel(idx)
            self._last_roll_update = now
        for idx, (bar_id, text_id, bx0, bx1, yy) in self._meter_items.items():
            fraction = max(0.0, min(1.0, self._levels[idx]))
            self.canvas.coords(bar_id, bx0, yy + 6, bx0 + (bx1 - bx0) * fraction, yy + 16)
            self.canvas.itemconfigure(text_id, text=self._level_db_text(fraction))
        self._update_tone_panel()
        self._update_lfo_panel()
        for idx, item in self._pan_items.items():
            try:
                label = self._pan_label(idx)
                self.canvas.itemconfigure(item, text=f'PAN {label}')
            except tk.TclError:
                pass

    def redraw(self):
        """Rebuild static grids/tiles; the timer only updates existing traces and notes."""
        if not hasattr(self, 'canvas') or not self.canvas.winfo_exists():
            return
        c = self.canvas
        c.delete('all')
        self._trace_geometry = {}
        self._trace_items = {}
        self._waiting_items = {}
        self._meter_items = {}
        self._roll_geometry = {}
        self._roll_note_items = {}
        self._roll_grid_items = {}
        self._mini_items = {}
        self._audio_hit_targets = []
        self._audio_button_items = []
        self._tone_text_item = None
        self._tone_text_cache = None
        self._tone_channel = None
        self._lfo_text_item = None
        self._lfo_text_cache = None
        self._pan_items = {}
        width = max(300, c.winfo_width())
        view_h = max(200, c.winfo_height())
        wave_idx = [idx for idx in range(len(WAVEFORM_CHANNELS)) if self._wave_visible[idx]]
        level_count = sum(self._level_visible)
        meter_h = (18 + 15 + math.ceil(level_count / 2) * 25) if level_count else 0
        blocks = self.view_var.get() == 'Blocks'
        self._hits = []
        y = 4
        c.create_text(10, y, anchor='nw', text='WAVEFORMS + CHANNEL PIANO ROLLS  •  98FMPLAYER / LIBOPNA',
                      fill='#9fb3c8', font=('Consolas', 9, 'bold'))
        y += 18

        if self.focus is not None and self._wave_visible[self.focus]:
            idx = self.focus
            panel_h = max(245, view_h - y - meter_h - 14)
            tone_text = self._tone_text(idx)
            tone_w = min(420, max(280, width // 3)) if idx < 6 else 0
            trace_right = width - 4 - (tone_w + 8 if tone_w else 0)
            self._draw_trace_panel(idx, 4, y, trace_right, y + panel_h)
            if self.info_provider:
                try:
                    info = self.info_provider(idx)
                except Exception:
                    info = None
                if info:
                    text = (f"tone @{info.get('tone', '?')}   vol {info.get('volume', '?')}   "
                            f"key {info.get('key', '?')}   {'playing' if info.get('playing') else 'idle'}")
                    c.create_text(trace_right - 8, y + 8, anchor='ne', text=text,
                                  fill='#9fb3c8', font=('Consolas', 8, 'bold'))
            if tone_w:
                self._draw_tone_panel(idx, width - 4 - tone_w, y,
                                      width - 4, y + panel_h)
            self._hits.append((4, y, trace_right, y + panel_h, idx))
            y += panel_h + 8
        elif blocks and wave_idx:
            cols = 3 if len(wave_idx) > 2 else max(1, len(wave_idx))
            rows = -(-len(wave_idx) // cols)
            gap = 7
            tile_h = CHANNEL_CARD_HEIGHT
            tile_w = (width - 8 - gap * (cols - 1)) / cols
            for k, idx in enumerate(wave_idx):
                row, col = divmod(k, cols)
                left = 4 + col * (tile_w + gap)
                top = y + row * (tile_h + gap)
                self._draw_trace_panel(idx, left, top, left + tile_w, top + tile_h)
                self._hits.append((left, top, left + tile_w, top + tile_h, idx))
            y += rows * (tile_h + gap) + 3
        else:
            lane_h = LANE
            for idx in wave_idx:
                self._draw_trace_panel(idx, 3, y, width - 4, y + lane_h - 4)
                self._hits.append((3, y, width - 4, y + lane_h - 4, idx))
                y += lane_h

        y = self._draw_meters(y, width, level_count)
        c.configure(scrollregion=(0, 0, width, max(view_h, y + 6)))
        self._update_dynamic()

    def frame_ms(self):
        try:
            return max(5, round(1000 / int(self.fps_var.get())))
        except (ValueError, ZeroDivisionError):
            return round(1000 / DEFAULT_FPS)

    def set_focus(self, idx, notify=True):
        if idx is not None and not 0 <= idx < len(WAVEFORM_CHANNELS):
            return
        self.focus = idx
        if notify and self.on_focus:
            self.on_focus(idx)
        if idx is None:
            self.back_btn.pack_forget()
        else:
            self.back_btn.pack(side='left', padx=10)
        self.redraw()

    def _escape(self, _event=None):
        try:
            if self.winfo_exists() and self.focus is not None and self.winfo_viewable():
                self.set_focus(None)
        except tk.TclError:
            pass

    def _click(self, event):
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        for left, top, right, bottom, pid, solo in reversed(self._audio_hit_targets):
            if left <= x <= right and top <= y <= bottom:
                self._toggle_audio(pid, solo=solo)
                return 'break'
        overlapping = self.canvas.find_overlapping(x - 1, y - 1, x + 1, y + 1)
        for item in reversed(overlapping):
            if item in self._mini_items and self.on_note:
                self.on_note(*self._mini_items[item])
                return 'break'
        if self.focus is not None:
            self.set_focus(None)
            return 'break'
        for left, top, right, bottom, idx in self._hits:
            if left <= x <= right and top <= y <= bottom:
                self.set_focus(idx)
                return 'break'

    def _gain(self):
        try:
            return max(0.25, min(128.0, float(self.gain_var.get())))
        except (TypeError, ValueError):
            return 1.0

    def shutdown(self):
        self._running = False
        if self._resize_after_id is not None:
            try:
                self.after_cancel(self._resize_after_id)
            except tk.TclError:
                pass
            self._resize_after_id = None
