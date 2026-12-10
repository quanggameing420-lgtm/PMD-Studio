#!/usr/bin/env python3
"""PMD Studio (simple) - Tkinter GUI, no extra packages needed.

Run:  python pmd_simple.py [song.mml]
Needs the `pmdstudio` folder next to this file. MC.EXE is bundled and can be run with
MS-DOS Player or DOSBox. FM and SSG command/instrument helpers are included in this GUI.
"""
import hashlib, json, os, queue, re, sys, threading, tkinter as tk, subprocess
from tkinter import ttk, filedialog, messagebox

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pmdstudio import cli, export
from pmdstudio.document import Document, PART_RX, split_ids
from pmdstudio.layout import format_document, space_document
from pmdstudio.fold import fold_document, loop_bracket_diagnostics
from pmdstudio.diagnostics import token_diagnostics
from pmdstudio.traceview import TraceWindow
from pmdstudio.lexer import _RX, _PATTERNS, _WS, tokenize
from pmdstudio.pianoroll import ChannelPanel, PianoRoll, part_kind, pitched
from pmdstudio.tktools import FMToolsWindow, SSGToolsWindow
from pmdstudio.embedded_player import EmbeddedPlayer
from pmdstudio.oscilloscope import OscilloscopeView
from pmdstudio.registermonitor import RegisterMonitor
from pmdstudio.toneeditor import ToneEditorWorkspace

COLORS = {'comment': '#6a8a6a', 'note': '#1f6feb', 'rest': '#8b949e', 'cmd': '#b35900',
          'loop': '#c2185b', 'octave': '#2e7d32', 'deflen': '#7b1fa2', 'part': '#000000', 'head': '#8250df'}
KEYMAP = {'comment': 'comment', 'note': 'note', 'ext': 'note', 'tie': 'note', 'rest': 'rest', 'lplus': 'deflen',
          'deflen': 'deflen', 'octave': 'octave', 'octsh': 'octave', 'loop_open': 'loop', 'loop_close': 'loop',
          'loop_exit': 'loop', 'gloop': 'loop', 'cmd': 'cmd', 'shot': 'cmd', 'macro': 'cmd'}
SETTINGS_FILE = os.path.join(os.path.expanduser('~'), '.pmdstudio.json')
DEFAULTS = {'dosbox': '', 'mc': '', 'mc_options': '/C', 'autorun': False, 'rhythm_rom': '',
            'ignore_export_warnings': False, 'player_device': '', 'player_latency': 'high', 'player_volume': 80,
            'player_buffer_frames': 2048, 'player_buffer_seconds': 0.5, 'player_engine_dll': '',
            'external_98fmplayer_exe': '', 'accepted_compile_warning_hashes': [],
            'register_colors': True, 'compiled_cache': True, 'cache_folder': '', 'loop_enabled': True}


def load_settings():
    s = dict(DEFAULTS)
    try:
        s.update(json.load(open(SETTINGS_FILE, encoding='utf-8')))
    except Exception:
        pass
    return s


def compile_warning_fingerprint(kind, source, items):
    """Stable key so an accepted warning is not repeated for unchanged source."""
    payload = {
        'kind': str(kind),
        'source': str(source),
        'items': items,
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str,
                           separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def resolve_audio_device(device_map, selected_label):
    """Keep PortAudio device index 0 distinct from the system-default None value."""
    selected = device_map.get(selected_label)
    return '' if selected is None else selected


class App(tk.Tk):
    def __init__(self, path=None):
        super().__init__()
        self.title('PMD Studio v21d'); self.geometry('1300x860')
        self.path, self.enc, self.doc = None, 'utf-8', None
        self._register_source_context = {}
        self.nl = '\r\n' if os.name == 'nt' else '\n'
        self.cfg = load_settings()
        self.autorun = tk.BooleanVar(value=self.cfg['autorun'])
        self.ignore_export_warnings = tk.BooleanVar(value=bool(self.cfg.get('ignore_export_warnings', False)))
        self.busy, self.q = False, queue.Queue()
        self.player = EmbeddedPlayer(os.path.dirname(os.path.abspath(__file__)))
        self.player.configure_output(
            self.cfg.get('player_device') or None,
            self.cfg.get('player_latency', 'high'),
            self.cfg.get('player_volume', 80),
            self.cfg.get('player_buffer_frames', 2048),
            self.cfg.get('player_buffer_seconds', 0.5),
        )
        self._apply_engine_settings(self.player)
        self._accepted_compile_warning_hashes = set(
            str(value) for value in self.cfg.get('accepted_compile_warning_hashes', [])
            if isinstance(value, str)
        )
        self._last_compiled_file = None
        self.pending_play = False
        self._player_paused = False
        self._find_dialog = None
        self._find_var = tk.StringVar(value='')
        self._find_matches = []
        self._find_index = -1
        self._generated_edit_path = None
        self._total_ticks = 1
        self._loop_tick = None          # slider marker: MML L point or whole-song loop start
        self._mml_loop_start = None     # actual source L point; None means whole-song loop
        self._last_absolute_clock = 0
        self._last_loop_clock = 0
        self._last_loop_count = 0
        self.loop_enabled_var = tk.BooleanVar(value=bool(self.cfg.get('loop_enabled', True)))
        self.player.set_loop_enabled(self.loop_enabled_var.get())
        self._seek_dragging = False
        self._seek_in_progress = False

        bar = ttk.Frame(self, padding=4); bar.pack(fill='x')
        def btn(text, fn):
            b = ttk.Button(bar, text=text, command=fn); b.pack(side='left', padx=2); return b
        def sep(): ttk.Separator(bar, orient='vertical').pack(side='left', fill='y', padx=6)
        btn('Open', self.open_dialog); btn('Save', self.save); sep()
        btn('Space notes', self.do_space); btn('Align + space', self.do_align); btn('Fold loops', self.do_fold); sep()
        btn('Info', self.do_info); btn('FM tools', self.open_fm_tools); btn('SSG tools', self.open_ssg_tools); btn('Envelope', self.open_envelope_tools); btn('Vibrato / LFO', self.open_vibrato_tools)
        self.part = ttk.Combobox(bar, width=5, state='readonly'); self.part.pack(side='left', padx=2)
        btn('Trace', self.do_trace); btn('Check errors', self.check_errors); sep()
        self.cbtn = btn('Compile M/M2  (F9)', self.do_compile)
        sep()
        self.play_btn = btn('Play  (F5)', self.do_play)
        self.pause_btn = btn('Pause  (F7)', self.do_pause)
        self.stop_btn = btn('Stop', self.do_stop)
        self.player_label = ttk.Label(bar, text='Player: engine not built', foreground='#9a6700')
        self.player_label.pack(side='left', padx=5)
        btn('Rhythm ROM…', self.choose_rhythm_rom)
        btn('Launch 98FMPlayer', self.open_in_98fmplayer)
        ttk.Checkbutton(bar, text='Autorun MC on save', variable=self.autorun, command=self.store).pack(side='left', padx=6)
        ttk.Checkbutton(bar, text='Ignore export warnings', variable=self.ignore_export_warnings,
                        command=self.store).pack(side='left', padx=6)
        btn('Settings', self.settings_dialog)

        main = ttk.PanedWindow(self, orient='horizontal')
        self.chan = ChannelPanel(main, self.on_chan_change, self.on_chan_select, self.on_audio_change); main.add(self.chan, weight=0)
        right = ttk.PanedWindow(main, orient='vertical'); main.add(right, weight=1)

        top = ttk.Frame(right); right.add(top, weight=3)
        self._line_number_after_id = None
        self.editor_scrollbar = ttk.Scrollbar(top, orient='vertical')
        self.line_gutter = tk.Canvas(top, width=46, background='#f3f5f7',
                                     highlightthickness=0, borderwidth=0)
        self.ed = tk.Text(top, wrap='none', undo=True, autoseparators=True, maxundo=2000,
                          font=('Courier New', 12), tabs=('1c',),
                          yscrollcommand=self._editor_yscroll)
        self.editor_scrollbar.configure(command=self.ed.yview)
        sx = ttk.Scrollbar(top, orient='horizontal', command=self.ed.xview)
        self.ed.configure(xscrollcommand=sx.set)
        self.editor_scrollbar.pack(side='right', fill='y')
        sx.pack(side='bottom', fill='x')
        self.line_gutter.pack(side='left', fill='y')
        self.ed.pack(side='left', fill='both', expand=True)
        self.ed.bind('<Configure>', lambda _e: self._schedule_line_numbers(), add='+')
        for k, c in COLORS.items(): self.ed.tag_configure(k, foreground=c)
        self.ed.tag_configure('part', font=('Courier New', 12, 'bold'))
        self.ed.tag_configure('pick', background='#ffe58a'); self.ed.tag_raise('pick')
        self.ed.tag_configure('find_match', background='#fff2a8', foreground='#24292f')
        self.ed.tag_configure('find_current', background='#ff9f43', foreground='#1f2328')
        self.ed.tag_configure('loop_error', background='#ffd7d7', foreground='#b42318', underline=True)
        self.ed.tag_configure('token_error', background='#ffe0b2', foreground='#b3261e', underline=True,
                              font=('Courier New', 12, 'bold'))
        self.ed.tag_configure('compiler_error', background='#ffc7c7', foreground='#8a1111', underline=True)
        self.ed.tag_raise('loop_error'); self.ed.tag_raise('token_error'); self.ed.tag_raise('compiler_error')
        self.ed.tag_configure('playnow', background='#7ee787', foreground='#000000', underline=True); self.ed.tag_raise('playnow')
        self._channel_line_tags = set()
        self._play_keys = None
        self._play_tag_names = set()

        self.nb = ttk.Notebook(right); right.add(self.nb, weight=3)
        # Keep the existing keyboard/piano-roll view as the first tab.
        self.roll = PianoRoll(self.nb, on_note=self.on_note_click, on_edit=self.on_piano_roll_edit, source_provider=self.text); self.nb.add(self.roll, text='Piano roll')
        self.scope_win = None
        self.register_win = None
        self.scope = OscilloscopeView(self.nb, on_detach=self.detach_scope,
                                      on_focus=self.on_scope_channel_focus, on_note=self.on_note_click,
                                      on_audio_toggle=self.on_scope_audio_toggle,
                                      audio_state_provider=self.scope_audio_state)
        self.nb.add(self.scope, text='Waveform + Oscilloscope')
        self.registers = RegisterMonitor(self.nb, on_detach=self.detach_registers,
                                         color_enabled=self.cfg.get('register_colors', True),
                                         on_color_change=self._on_register_colors_changed)
        self.nb.add(self.registers, text='Registers')
        self.tones = ToneEditorWorkspace(self.nb, get_source=self.text,
                                         on_apply=self.apply_tone_definition,
                                         on_channel_select=self.on_tone_channel_select)
        self.nb.add(self.tones, text='Tone editor')

        # Full-document source view: a live, read-only mirror of the entire MML
        # buffer, separate from the editable source pane above.
        self.full_mml_frame = ttk.Frame(self.nb, padding=6)
        self.nb.add(self.full_mml_frame, text='Full MML View')
        self.full_mml_frame.columnconfigure(0, weight=1)
        self.full_mml_frame.rowconfigure(1, weight=1)
        full_mml_toolbar = ttk.Frame(self.full_mml_frame)
        full_mml_toolbar.grid(row=0, column=0, sticky='ew', pady=(0, 6))
        full_mml_toolbar.columnconfigure(0, weight=1)
        self.full_mml_summary = tk.StringVar(value='Live view of the complete MML editor buffer.')
        ttk.Label(full_mml_toolbar, textvariable=self.full_mml_summary,
                  foreground='#586574').grid(row=0, column=0, sticky='w')
        ttk.Button(full_mml_toolbar, text='Copy all',
                   command=self.copy_full_mml_view).grid(row=0, column=1, padx=3)
        ttk.Button(full_mml_toolbar, text='Save Copy As…',
                   command=self.save_full_mml_view).grid(row=0, column=2, padx=3)
        full_mml_box = ttk.Frame(self.full_mml_frame)
        full_mml_box.grid(row=1, column=0, sticky='nsew')
        full_mml_box.columnconfigure(0, weight=1)
        full_mml_box.rowconfigure(0, weight=1)
        self.full_mml_text = tk.Text(full_mml_box, wrap='none', font=('Consolas', 10),
                                     state='disabled', undo=False)
        self.full_mml_text.grid(row=0, column=0, sticky='nsew')
        full_mml_y = ttk.Scrollbar(full_mml_box, orient='vertical',
                                   command=self.full_mml_text.yview)
        full_mml_y.grid(row=0, column=1, sticky='ns')
        full_mml_x = ttk.Scrollbar(full_mml_box, orient='horizontal',
                                   command=self.full_mml_text.xview)
        full_mml_x.grid(row=1, column=0, sticky='ew')
        self.full_mml_text.configure(yscrollcommand=full_mml_y.set,
                                     xscrollcommand=full_mml_x.set)

        self.console_frame = ttk.Frame(self.nb); self.nb.add(self.console_frame, text='Console')
        cf = self.console_frame
        self.con = tk.Text(cf, height=10, wrap='none', font=('Courier New', 11), state='disabled', background='#f6f8fa')
        sy2 = ttk.Scrollbar(cf, command=self.con.yview); self.con.configure(yscrollcommand=sy2.set)
        sy2.pack(side='right', fill='y'); self.con.pack(fill='both', expand=True)
        transport = ttk.Frame(self, padding=(8, 4))
        self.seek_var = tk.DoubleVar(value=0.0)
        controls = ttk.Frame(transport)
        controls.pack(side='left', padx=(0, 8))
        self.transport_play_btn = ttk.Button(controls, text='▶ Play', width=9, command=self.do_play)
        self.transport_play_btn.pack(side='left', padx=(0, 3))
        self.transport_pause_btn = ttk.Button(controls, text='Ⅱ Pause', width=9, command=self.do_pause)
        self.transport_pause_btn.pack(side='left', padx=3)
        self.transport_stop_btn = ttk.Button(controls, text='■ Stop', width=8, command=self.do_stop)
        self.transport_stop_btn.pack(side='left', padx=3)
        ttk.Separator(transport, orient='vertical').pack(side='left', fill='y', padx=5)
        self.transport_time = ttk.Label(transport, text='00:00.000 / 00:00.000', width=25, anchor='w')
        self.transport_time.pack(side='left')
        ttk.Checkbutton(transport, text='↻ Loop', variable=self.loop_enabled_var,
                        command=self._loop_setting_changed).pack(side='left', padx=(6, 2))
        seek_box = ttk.Frame(transport)
        seek_box.pack(side='left', fill='x', expand=True, padx=10)
        self.loop_marker_canvas = tk.Canvas(seek_box, height=9, background='#f0f2f5',
                                            highlightthickness=0, bd=0)
        self.loop_marker_canvas.pack(fill='x', expand=False)
        self.loop_marker_canvas.bind('<Configure>', lambda _e: self._draw_loop_marker())
        self.seek_scale = ttk.Scale(seek_box, from_=0, to=1, orient='horizontal',
                                     variable=self.seek_var, command=self._seek_preview)
        self.seek_scale.pack(fill='x', expand=True)
        self.transport_beat = ttk.Label(transport, text='Bar 1 · Beat 1', width=19, anchor='e')
        self.transport_beat.pack(side='right')
        self.seek_scale.bind('<ButtonPress-1>', self._seek_press, add='+')
        self.seek_scale.bind('<ButtonRelease-1>', self._seek_release, add='+')
        self.status = ttk.Label(self, text='', anchor='e', padding=3)
        # Bottom bars are packed BEFORE the expanding main area so a short window can never
        # squeeze the transport/slider and status line out of view.
        self.status.pack(side='bottom', fill='x')
        transport.pack(side='bottom', fill='x')
        main.pack(side='top', fill='both', expand=True)

        self.ed.bind('<<Modified>>', self._modified); self._after = None
        self.ed.bind('<KeyRelease>', lambda e: (self.on_cursor(), self._schedule_line_numbers()))
        self.ed.bind('<ButtonRelease-1>', lambda e: (self.on_cursor(), self._schedule_line_numbers()))
        self._schedule_line_numbers()
        self.ed.bind('<Control-z>', self.undo_editor)
        self.ed.bind('<Control-y>', self.redo_editor)
        self.ed.bind('<Control-Shift-z>', self.redo_editor)
        self.bind('<Control-o>', lambda e: (self.open_dialog(), 'break')[1]); self.bind('<Control-s>', lambda e: (self.save(), 'break')[1])
        self.bind('<Control-f>', lambda e: (self.open_find(), 'break')[1])
        self.bind('<F3>', lambda e: (self.find_next(), 'break')[1])
        self.bind('<Shift-F3>', lambda e: (self.find_previous(), 'break')[1])
        self.bind('<F9>', lambda e: self.do_compile())
        self.bind('<F5>', lambda e: self.do_play())
        self.bind('<F7>', lambda e: self.do_pause())
        self.bind('<space>', lambda e: self.do_pause() if self.player.last_song else self.do_play())
        self.bind('<Shift-F5>', lambda e: self.do_stop())
        self.protocol('WM_DELETE_WINDOW', self.close_app)
        self._probe_embedded_player()
        self.after(100, self._play_tick)
        self.after(100, self._poll)
        if path: self.open_file(path)
        else:
            self.ed.insert('1.0', '#Title\t\tuntitled\n#Tempo\t\t120\n#Filename\t.M2\n\nA @000 o4 l4 V12\nA cdef gab>c\n')
            self.ed.edit_reset(); self.ed.edit_modified(False); self.refresh()

    # ---- MML editor line-number gutter
    def _editor_yscroll(self, first, last):
        if hasattr(self, 'editor_scrollbar'):
            self.editor_scrollbar.set(first, last)
        self._schedule_line_numbers()

    def _schedule_line_numbers(self):
        if not hasattr(self, 'line_gutter') or self._line_number_after_id is not None:
            return
        try:
            self._line_number_after_id = self.after_idle(self._draw_line_numbers)
        except tk.TclError:
            self._line_number_after_id = None

    def _draw_line_numbers(self):
        self._line_number_after_id = None
        try:
            if not self.ed.winfo_exists() or not self.line_gutter.winfo_exists():
                return
            line_count = max(1, int(self.ed.index('end-1c').split('.')[0]))
            digits = len(str(line_count))
            width = max(42, 12 + digits * 9)
            if int(self.line_gutter.cget('width')) != width:
                self.line_gutter.configure(width=width)
            canvas = self.line_gutter
            canvas.delete('line_number')
            first = int(self.ed.index('@0,0').split('.')[0])
            last_y = max(0, self.ed.winfo_height() - 1)
            last = int(self.ed.index(f'@0,{last_y}').split('.')[0])
            current = int(self.ed.index('insert').split('.')[0])
            for number in range(first, last + 1):
                info = self.ed.dlineinfo(f'{number}.0')
                if not info:
                    continue
                y = info[1]
                active = number == current
                if active:
                    canvas.create_rectangle(0, y, width, y + info[3],
                                            fill='#e3ebf5', outline='', tags=('line_number',))
                canvas.create_text(width - 6, y, anchor='ne', text=str(number),
                                   fill='#315a82' if active else '#8793a0',
                                   font=('Courier New', 10, 'bold' if active else 'normal'),
                                   tags=('line_number',))
        except (tk.TclError, ValueError):
            return

    # ---- settings
    def store(self):
        self.cfg['autorun'] = self.autorun.get()
        self.cfg['ignore_export_warnings'] = self.ignore_export_warnings.get()
        self.cfg.setdefault('rhythm_rom', '')
        self.cfg.setdefault('player_device', '')
        self.cfg.setdefault('player_latency', 'high')
        self.cfg.setdefault('player_volume', 80)
        self.cfg.setdefault('player_buffer_frames', 2048)
        self.cfg.setdefault('player_buffer_seconds', 0.5)
        self.cfg.setdefault('player_engine_dll', '')
        self.cfg.setdefault('external_98fmplayer_exe', '')
        self.cfg['accepted_compile_warning_hashes'] = sorted(
            getattr(self, '_accepted_compile_warning_hashes', set())
        )[-96:]
        self.cfg['loop_enabled'] = bool(self.loop_enabled_var.get()) if hasattr(self, 'loop_enabled_var') else bool(self.cfg.get('loop_enabled', True))
        try:
            with open(SETTINGS_FILE, 'w', encoding='utf-8') as settings_file:
                json.dump(self.cfg, settings_file, indent=1)
        except Exception:
            pass

    def settings_dialog(self):
        w = tk.Toplevel(self)
        w.title('PMD Studio Settings')
        w.transient(self)
        w.geometry('820x760')
        w.minsize(700, 540)
        w.resizable(True, True)

        shell = ttk.Frame(w)
        shell.pack(fill='both', expand=True)
        canvas = tk.Canvas(shell, highlightthickness=0)
        scroll = ttk.Scrollbar(shell, orient='vertical', command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        canvas.pack(side='left', fill='both', expand=True)
        f = ttk.Frame(canvas, padding=12)
        window_id = canvas.create_window((0, 0), window=f, anchor='nw')
        f.bind('<Configure>', lambda _e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>', lambda e: canvas.itemconfigure(window_id, width=e.width))

        rows = {}
        def add_entry(r, label, key, hint='', browse_kind=None, filetypes=None):
            ttk.Label(f, text=label).grid(row=r, column=0, sticky='w', pady=3)
            value = tk.StringVar(value=str(self.cfg.get(key, '') or ''))
            rows[key] = value
            ttk.Entry(f, textvariable=value, width=62).grid(row=r, column=1, padx=6, sticky='ew')
            if browse_kind == 'file':
                ttk.Button(f, text='Browse', command=lambda v=value, types=filetypes: v.set(
                    filedialog.askopenfilename(parent=w, filetypes=types or [('All files', '*.*')]) or v.get()
                )).grid(row=r, column=2)
            elif browse_kind == 'folder':
                ttk.Button(f, text='Browse', command=lambda v=value: v.set(
                    filedialog.askdirectory(parent=w, initialdir=v.get() or None) or v.get()
                )).grid(row=r, column=2)
            if hint:
                ttk.Label(f, text=hint, foreground='#666', wraplength=680).grid(
                    row=r + 1, column=1, sticky='w', padx=6, pady=(0, 3))
            return value

        f.columnconfigure(1, weight=1)
        ttk.Label(f, text='COMPILER', font=('Segoe UI', 9, 'bold')).grid(row=0, column=0, sticky='w', pady=(0, 4))
        add_entry(1, 'DOS emulator', 'dosbox',
                  'Blank = auto-detect: ' + (export.find_emulator() or 'not found'),
                  'file', [('DOS emulator', '*.exe'), ('All files', '*.*')])
        add_entry(3, 'MC.EXE', 'mc', 'Blank = bundled copy: ' + (export.find_mc() or 'missing'),
                  'file', [('MC.EXE', '*.exe'), ('All files', '*.*')])
        add_entry(5, 'MC options', 'mc_options', '/C prints part lengths; /V attaches FM tones.')

        ttk.Separator(f).grid(row=7, column=0, columnspan=3, sticky='ew', pady=10)
        ttk.Label(f, text='AUDIO OUTPUT', font=('Segoe UI', 9, 'bold')).grid(row=8, column=0, sticky='w')
        device_rows = self.player.list_output_devices()
        device_labels = [label for label, _device in device_rows]
        device_map = {label: device for label, device in device_rows}
        selected_device = self.cfg.get('player_device') or ''
        selected_label = next((label for label, device in device_rows if device == selected_device),
                              next((label for label, device in device_rows
                                    if isinstance(selected_device, str) and selected_device and label.endswith(selected_device)),
                                   device_labels[0] if device_labels else 'System default'))
        device_var = tk.StringVar(value=selected_label)
        ttk.Label(f, text='Output device / audio API').grid(row=9, column=0, sticky='w', pady=3)
        ttk.Combobox(f, textvariable=device_var, values=device_labels, state='readonly', width=60).grid(
            row=9, column=1, padx=6, sticky='ew')
        ttk.Label(f, text='PortAudio latency').grid(row=10, column=0, sticky='w', pady=3)
        latency_var = tk.StringVar(value=self.cfg.get('player_latency', 'high'))
        ttk.Combobox(f, textvariable=latency_var, values=('low', 'high'), state='readonly', width=14).grid(
            row=10, column=1, sticky='w', padx=6)
        ttk.Label(f, text='Render chunk').grid(row=11, column=0, sticky='w', pady=3)
        buffer_frames_var = tk.StringVar(value=str(self.cfg.get('player_buffer_frames', 2048)))
        ttk.Combobox(f, textvariable=buffer_frames_var, values=('256', '512', '1024', '2048', '4096', '8192'),
                     state='readonly', width=14).grid(row=11, column=1, sticky='w', padx=6)
        ttk.Label(f, text='Render-ahead buffer').grid(row=12, column=0, sticky='w', pady=3)
        buffer_seconds_var = tk.StringVar(value=str(self.cfg.get('player_buffer_seconds', 0.5)))
        ttk.Combobox(f, textvariable=buffer_seconds_var,
                     values=('0.10', '0.20', '0.35', '0.50', '0.75', '1.00'),
                     state='readonly', width=14).grid(row=12, column=1, sticky='w', padx=6)
        ttk.Label(f, text='Master volume').grid(row=13, column=0, sticky='w', pady=3)
        volume_var = tk.IntVar(value=int(self.cfg.get('player_volume', 80)))
        ttk.Scale(f, from_=0, to=100, orient='horizontal', variable=volume_var, length=260).grid(
            row=13, column=1, sticky='w', padx=6)
        ttk.Label(f, textvariable=volume_var, width=4).grid(row=13, column=2, sticky='w')
        ttk.Label(f, text=f'OPNA render rate: {self.player_sample_rate()} Hz (fixed by this 98FMPlayer-derived engine)',
                  foreground='#666').grid(row=14, column=1, sticky='w', padx=6)

        ttk.Separator(f).grid(row=15, column=0, columnspan=3, sticky='ew', pady=10)
        ttk.Label(f, text='98FMPLAYER / YM2608 ENGINE', font=('Segoe UI', 9, 'bold')).grid(
            row=16, column=0, sticky='w')
        engine_dll_var = tk.StringVar(value=str(self.cfg.get('player_engine_dll', '') or ''))
        ttk.Label(f, text='Embedded engine DLL').grid(row=17, column=0, sticky='w', pady=3)
        ttk.Entry(f, textvariable=engine_dll_var, width=62).grid(row=17, column=1, padx=6, sticky='ew')
        ttk.Button(f, text='Browse', command=lambda: engine_dll_var.set(
            filedialog.askopenfilename(parent=w, filetypes=[('PMD Studio engine DLL', '*.dll'), ('All files', '*.*')])
            or engine_dll_var.get())).grid(row=17, column=2)
        ttk.Label(f, text='Blank = automatically select the newest compatible pmdstudio_engine.dll. A changed DLL is reloaded when settings are applied.',
                  foreground='#666', wraplength=680).grid(row=18, column=1, sticky='w', padx=6)
        external_exe_var = tk.StringVar(value=str(self.cfg.get('external_98fmplayer_exe', '') or ''))
        ttk.Label(f, text='Standalone 98fmplayer.exe').grid(row=19, column=0, sticky='w', pady=3)
        ttk.Entry(f, textvariable=external_exe_var, width=62).grid(row=19, column=1, padx=6, sticky='ew')
        ttk.Button(f, text='Browse', command=lambda: external_exe_var.set(
            filedialog.askopenfilename(parent=w, filetypes=[('98FMPlayer', '98fmplayer.exe'), ('Executables', '*.exe'), ('All files', '*.*')])
            or external_exe_var.get())).grid(row=19, column=2)
        ttk.Label(f, text='Optional separate player executable. Launch it here, then drag the compiled .M/.M2 file into its window; it has its own output settings.',
                  foreground='#666', wraplength=680).grid(row=20, column=1, sticky='w', padx=6)
        add_entry(21, 'YM2608 rhythm ROM', 'rhythm_rom',
                  'Optional ADPCM-A rhythm samples. The engine also checks its standard search locations.',
                  'file', [('YM2608 rhythm ROM', '*.bin'), ('Binary files', '*.bin'), ('All files', '*.*')])

        chip = ttk.LabelFrame(f, text='Chip accuracy / mixing (same options as 98FMPlayer)', padding=8)
        chip.grid(row=22, column=0, columnspan=3, sticky='ew', pady=(8, 0))
        fm_env_var = tk.BooleanVar(value=bool(self.cfg.get('engine_fm_hires_env', False)))
        fm_sin_var = tk.BooleanVar(value=bool(self.cfg.get('engine_fm_hires_sin', False)))
        ssg_ymf_var = tk.BooleanVar(value=bool(self.cfg.get('engine_ssg_ymf288', False)))
        ssg_mix_var = tk.IntVar(value=int(self.cfg.get('engine_ssg_mix', 100)))
        ppz8_var = tk.StringVar(value=str(self.cfg.get('engine_ppz8_interp', 'sinc')))
        ttk.Checkbutton(chip, text='FM high-resolution envelope', variable=fm_env_var).grid(row=0, column=0, sticky='w')
        ttk.Checkbutton(chip, text='FM high-resolution sine table', variable=fm_sin_var).grid(row=0, column=1, sticky='w', padx=14)
        ttk.Checkbutton(chip, text='SSG YMF288 / OPN3-L mode (bit-exact)', variable=ssg_ymf_var).grid(row=1, column=0, columnspan=2, sticky='w')
        ttk.Label(chip, text='SSG mix level %').grid(row=2, column=0, sticky='w', pady=(4, 0))
        ttk.Spinbox(chip, from_=0, to=400, increment=5, textvariable=ssg_mix_var, width=6).grid(row=2, column=1, sticky='w', padx=14, pady=(4, 0))
        ttk.Label(chip, text='PPZ8 interpolation').grid(row=3, column=0, sticky='w', pady=(4, 0))
        ttk.Combobox(chip, textvariable=ppz8_var, values=('none', 'linear', 'sinc'), state='readonly', width=8).grid(
            row=3, column=1, sticky='w', padx=14, pady=(4, 0))
        ttk.Label(chip, text='SSG mix 100 % = PC-9801-86 balance (ignored in YMF288 mode). Applied to the running engine '
                             'immediately and kept across seeks.', foreground='#666', wraplength=640).grid(
            row=4, column=0, columnspan=3, sticky='w', pady=(4, 0))
        ttk.Separator(f).grid(row=23, column=0, columnspan=3, sticky='ew', pady=10)
        ttk.Label(f, text='EDITOR / DEBUG VIEWS', font=('Segoe UI', 9, 'bold')).grid(row=24, column=0, sticky='w')
        register_colors_var = tk.BooleanVar(value=bool(self.cfg.get('register_colors', True)))
        compiled_cache_var = tk.BooleanVar(value=bool(self.cfg.get('compiled_cache', True)))
        ttk.Checkbutton(f, text='Colorized YM2608 register table', variable=register_colors_var).grid(
            row=25, column=0, columnspan=2, sticky='w', pady=2)
        ttk.Checkbutton(f, text='Reuse precompiled output when source is unchanged', variable=compiled_cache_var).grid(
            row=26, column=0, columnspan=2, sticky='w', pady=2)
        ttk.Label(f, text='The cache checks MML text, MC.EXE and referenced companion files.',
                  foreground='#666').grid(row=27, column=1, sticky='w')
        cache_folder_var = tk.StringVar(value=self.cfg.get('cache_folder', ''))
        ttk.Label(f, text='Precompiled cache folder').grid(row=28, column=0, sticky='w', pady=3)
        ttk.Entry(f, textvariable=cache_folder_var, width=62).grid(row=28, column=1, padx=6, sticky='ew')
        ttk.Button(f, text='Browse folder', command=lambda: cache_folder_var.set(
            filedialog.askdirectory(parent=w, initialdir=cache_folder_var.get() or os.path.dirname(self.path or os.getcwd()))
            or cache_folder_var.get())).grid(row=28, column=2)
        ttk.Label(f, text='Blank = .pmdstudio-cache beside each MML project.',
                  foreground='#666').grid(row=29, column=1, sticky='w', padx=6)
        buttons = ttk.Frame(f)
        buttons.grid(row=30, column=1, sticky='e', pady=12)

        def ok():
            previous_dll = str(self.cfg.get('player_engine_dll', '') or '').strip()
            selected_dll = engine_dll_var.get().strip()
            self.cfg['player_device'] = resolve_audio_device(device_map, device_var.get())
            self.cfg['player_latency'] = latency_var.get() if latency_var.get() in ('low', 'high') else 'high'
            self.cfg['player_buffer_frames'] = int(buffer_frames_var.get() or 2048)
            self.cfg['player_buffer_seconds'] = float(buffer_seconds_var.get() or 0.5)
            self.cfg['player_volume'] = int(volume_var.get())
            self.cfg['player_engine_dll'] = selected_dll
            self.cfg['external_98fmplayer_exe'] = external_exe_var.get().strip()
            for key, value in rows.items():
                self.cfg[key] = value.get().strip()
            self.cfg['engine_fm_hires_env'] = bool(fm_env_var.get())
            self.cfg['engine_fm_hires_sin'] = bool(fm_sin_var.get())
            self.cfg['engine_ssg_ymf288'] = bool(ssg_ymf_var.get())
            try:
                self.cfg['engine_ssg_mix'] = max(0, min(400, int(ssg_mix_var.get())))
            except (tk.TclError, ValueError):
                self.cfg['engine_ssg_mix'] = 100
            self.cfg['engine_ppz8_interp'] = ppz8_var.get() if ppz8_var.get() in ('none', 'linear', 'sinc') else 'sinc'
            self._apply_engine_settings(self.player)
            self.cfg['register_colors'] = bool(register_colors_var.get())
            self.cfg['compiled_cache'] = bool(compiled_cache_var.get())
            self.cfg['cache_folder'] = cache_folder_var.get().strip()
            if getattr(self, 'registers', None) is not None:
                self.registers.set_color_enabled(self.cfg['register_colors'])

            if selected_dll != previous_dll:
                loaded, error = self._replace_audio_engine(selected_dll)
                if not loaded:
                    self.cfg['player_engine_dll'] = previous_dll
                    messagebox.showerror('98FMPlayer engine DLL',
                                         'The selected engine could not be loaded. The previous engine remains active.\n\n' + error,
                                         parent=w)
                    return
            else:
                self.player.configure_output(
                    self.cfg['player_device'] or None,
                    self.cfg['player_latency'],
                    self.cfg['player_volume'],
                    self.cfg['player_buffer_frames'],
                    self.cfg['player_buffer_seconds'],
                )
                if not self.player.available:
                    self.player.load(dll_path=selected_dll or None,
                                     rhythm_rom_path=self.cfg.get('rhythm_rom') or None)
                if self.player.available:
                    self._hook_scope(self.scope)
                    self._update_player_resource_status()
            self._player_paused = True
            self.store()
            w.destroy()
            self.status.config(text='Audio settings saved; playback paused. New buffer/device settings apply on next Play.')

        ttk.Button(buttons, text='Launch standalone 98FMPlayer', command=self.open_in_98fmplayer).pack(side='left', padx=5)
        ttk.Button(buttons, text='OK', command=ok).pack(side='left')

    @staticmethod
    def _cache_root_for_path(source_path, configured=''):
        configured = str(configured or '').strip()
        if configured:
            return os.path.abspath(os.path.expanduser(configured))
        return os.path.join(os.path.dirname(os.path.abspath(source_path)), '.pmdstudio-cache')

    def open_cache_folder(self):
        source = self.path or self._working_mml_path() or os.path.join(os.getcwd(), 'untitled.mml')
        folder = self._cache_root_for_path(source, self.cfg.get('cache_folder', ''))
        os.makedirs(folder, exist_ok=True)
        if hasattr(os, 'startfile'):
            os.startfile(folder)
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', folder])
        else:
            subprocess.Popen(['xdg-open', folder])
        return folder

    def _loop_setting_changed(self):
        enabled = bool(self.loop_enabled_var.get())
        self.player.set_loop_enabled(enabled)
        self.cfg['loop_enabled'] = enabled
        self.store()
        self._draw_loop_marker()
        self.status.config(text=('Song loop enabled' if enabled else
                                 'Song loop disabled; playback will stop at the next song-loop boundary'))

    def player_sample_rate(self):
        from pmdstudio.embedded_player import SAMPLE_RATE
        return SAMPLE_RATE

    # ---- helpers
    def log(self, s=''):
        self.con.configure(state='normal'); self.con.insert('end', str(s) + '\n'); self.con.see('end'); self.con.configure(state='disabled')

    def clear(self):
        self.con.configure(state='normal'); self.con.delete('1.0', 'end'); self.con.configure(state='disabled')

    def console(self): self.nb.select(self.console_frame)

    def text(self): return self.ed.get('1.0', 'end-1c')

    def _update_full_mml_view(self):
        # Refresh the read-only full-source pane from the complete editor buffer.
        view = getattr(self, 'full_mml_text', None)
        if view is None or not view.winfo_exists():
            return
        source = self.text()
        try:
            current = view.get('1.0', 'end-1c')
        except tk.TclError:
            return
        if current != source:
            y = view.yview()
            x = view.xview()
            view.configure(state='normal')
            view.delete('1.0', 'end')
            if source:
                view.insert('1.0', source)
            view.configure(state='disabled')
            try:
                view.yview_moveto(y[0])
                view.xview_moveto(x[0])
            except tk.TclError:
                pass
        line_count = max(1, source.count('\n') + 1)
        self.full_mml_summary.set(
            f'Complete editor source · {line_count:,} lines · {len(source):,} characters · live read-only view'
        )

    def copy_full_mml_view(self):
        # Copy the complete source buffer, not only the visible portion.
        source = self.text()
        self.clipboard_clear()
        self.clipboard_append(source)
        self.status.config(text=f'Copied full MML source ({len(source):,} characters).')

    def save_full_mml_view(self):
        # Save a separate copy without changing the active project path.
        if self.path:
            base, _ext = os.path.splitext(os.path.basename(self.path))
            initialfile = base + '_full.mml'
            initialdir = os.path.dirname(os.path.abspath(self.path))
        else:
            initialfile = 'full_source.mml'
            initialdir = None
        target = filedialog.asksaveasfilename(
            title='Save complete MML source copy',
            initialdir=initialdir,
            initialfile=initialfile,
            defaultextension='.mml',
            filetypes=[('PMD MML', '*.mml *.mm'), ('Text', '*.txt'), ('All files', '*.*')],
        )
        if not target:
            return False
        source = (self.text() + '\n').replace('\n', self.nl)
        try:
            export.write_text(target, source, self.enc or 'cp932')
        except (OSError, UnicodeError) as exc:
            messagebox.showerror('Could not save MML copy', str(exc), parent=self)
            return False
        self.status.config(text=f'Saved full MML copy: {target}')
        return True

    def set_text(self, s, undoable=True):
        """Replace editor contents as one undoable action (or reset history for a new file)."""
        s = str(s)
        if self.text() == s:
            if not undoable:
                self.ed.edit_reset()
                self.ed.edit_modified(False)
            return
        y = self.ed.yview()[0]
        if undoable:
            self.ed.edit_separator()
        # Text.replace is one native undo action; delete+insert become two steps.
        self.ed.replace('1.0', 'end-1c', s)
        if undoable:
            self.ed.edit_separator()
        else:
            self.ed.edit_reset()
        self.ed.edit_modified(False)
        self.ed.yview_moveto(y)
        self._schedule_line_numbers()
        self.refresh()

    def undo_editor(self, _event=None):
        try:
            self.ed.edit_undo()
        except tk.TclError:
            self.status.config(text='nothing to undo')
        self.ed.edit_modified(False)
        self.refresh()
        self.ed.focus_set()
        return 'break'

    def redo_editor(self, _event=None):
        try:
            self.ed.edit_redo()
        except tk.TclError:
            self.status.config(text='nothing to redo')
        self.ed.edit_modified(False)
        self.refresh()
        self.ed.focus_set()
        return 'break'

    def insert_mml(self, snippet):
        snippet = (snippet or '').strip()
        if not snippet or snippet.startswith(';'):
            return
        before = self.ed.get('insert-1c', 'insert')
        after = self.ed.get('insert', 'insert+1c')
        prefix = '' if not before or before[-1].isspace() else ' '
        suffix = '' if not after or after[0].isspace() else ' '
        self.ed.insert('insert', prefix + snippet + suffix)
        self.ed.edit_modified(True)
        self.ed.focus_set()

    def insert_mml_block(self, snippet):
        snippet = (snippet or '').strip()
        if not snippet:
            return
        line_start = self.ed.index('insert linestart')
        line_end = self.ed.index('insert lineend')
        current = self.ed.get(line_start, line_end).strip()
        if snippet.startswith('#'):
            # Global PMD directives belong in the song header, not inside a part body.
            self.ed.insert('1.0', snippet + '\n')
        else:
            block = snippet + '\n\n'
            if current:
                block += self.ed.get(line_start, line_end) + '\n'
            self.ed.insert(line_start, block)
        self.ed.edit_modified(True)
        self.ed.focus_set()

    def apply_tone_definition(self, number, tone_text):
        """Replace an existing five-line PMD tone block or insert a new one."""
        lines = self.text().splitlines()
        header_rx = re.compile(r'^\s*@\s*0*' + re.escape(str(int(number))) + r'\s+[-+]?\d+\s+[-+]?\d+')
        for index, line in enumerate(lines):
            if not header_rx.match(line):
                continue
            end = index + 1
            while end < len(lines) and end < index + 5:
                row = lines[end].split(';', 1)[0].strip()
                if not row:
                    end += 1
                    continue
                if len(re.findall(r'(?<![A-Za-z])[-+]?\d+', row)) < 10:
                    break
                end += 1
            if end >= index + 5:
                replacement = tone_text.splitlines()
                updated = lines[:index] + replacement + lines[end:]
                self.set_text('\n'.join(updated), undoable=True)
                self.status.config(text=f'Updated FM tone @{int(number):03d} in the current MML buffer.')
                return
        self.insert_mml_block(tone_text)
        self.status.config(text=f'Inserted new FM tone @{int(number):03d} at the editor cursor.')

    def _on_register_colors_changed(self, enabled):
        self.cfg['register_colors'] = bool(enabled)
        self.store()
        # Keep the detached view and Settings toggle synchronized through config.
        if getattr(self, 'register_win', None) is not None and self.registers is not None:
            self.registers.set_color_enabled(enabled)

    def open_fm_tools(self):
        FMToolsWindow(self, self.insert_mml, self.insert_mml_block)

    def open_ssg_tools(self):
        SSGToolsWindow(self, self.insert_mml, self.insert_mml_block)

    def _modified(self, _):
        self._schedule_line_numbers()
        if self.ed.edit_modified():
            self.ed.edit_modified(False)
            if self._after: self.after_cancel(self._after)
            self._after = self.after(300, self.refresh)

    def refresh(self):
        self.doc = Document(self.text())
        self._update_full_mml_view()
        self._register_source_context = self._build_register_source_context()
        ids = list(self.doc.results)
        self.part['values'] = ids
        if self.part.get() not in self.doc.results and ids: self.part.set(ids[0])
        self.chan.set_parts([(p, part_kind(p), float(r.ticks) / self.doc.bar_ticks) for p, r in self.doc.results.items()])
        if hasattr(self, 'registers') and self.registers is not None:
            self.registers.set_channel_colors(self.chan.colors)
            self.registers.set_selected_part(self.chan.selected)
        self._update_timeline_range()
        # Keep oscilloscope trace colors identical to the channel-list palette.
        if hasattr(self, 'scope') and self.scope is not None:
            self.scope.set_document(self.doc, self.chan.colors)
        self._play_keys = None
        self.redraw_roll(); self.highlight(); self.on_cursor()

    def redraw_roll(self, recenter=False):
        self.roll.set_data(self.doc, self.chan.colors, self.chan.hidden, self.chan.selected, recenter)

    def on_chan_change(self): self.redraw_roll(True)

    @staticmethod
    def _part_audio_mask(pid):
        """Map PMD logical part IDs to libopna mute-mask bits."""
        if not pid:
            return 0
        if pid.startswith('R') and pid[1:].isdigit():
            return 0x7E00                 # R-pattern definitions are played by K/RSS
        mask = 0
        for part in split_ids(pid):
            if part in 'ABCDEF' and len(part) == 1:
                mask |= 1 << (ord(part) - ord('A'))
            elif part in 'GHI' and len(part) == 1:
                mask |= 1 << (6 + ord(part) - ord('G'))
            elif part == 'J':
                mask |= 0x8000             # ADPCM-B
            elif part == 'K':
                mask |= 0x7E00             # six ADPCM-A rhythm voices
            elif part in ('X', 'Y', 'Z'):
                mask |= 0x0004             # FM3 extended operators share FM3 output
        return mask

    def on_audio_change(self, muted, solo):
        if solo:
            audible = self._part_audio_mask(solo)
            mute_mask = 0xFFFF & ~audible
        else:
            mute_mask = 0
            for pid in muted:
                mute_mask |= self._part_audio_mask(pid)
        applied = self.player.set_channel_mask(mute_mask)
        state = f'solo {solo}' if solo else (f'{len(muted)} channel(s) muted' if muted else 'all channels audible')
        self.status.config(text=f'audio mix: {state}' + ('' if applied else ' (native player mask will apply when engine loads)'))
        if getattr(self, 'scope', None) is not None:
            self.scope.refresh_audio_buttons()

    def scope_audio_state(self, pid):
        return self.chan.audio_state(pid)

    def on_scope_audio_toggle(self, pid, solo=False):
        self.chan.toggle_audio(pid, solo=bool(solo))

    SCOPE_OF_PART = {'A': 0, 'B': 1, 'C': 2, 'D': 3, 'E': 4, 'F': 5, 'G': 6, 'H': 7, 'I': 8}

    def on_scope_channel_focus(self, idx):
        # Scope and Tone Viewer share one FM channel selection. SSG channels have
        # no FM instrument text, so they leave the Tone Viewer selection unchanged.
        if idx is not None and 0 <= idx < 6:
            self.tones.select_channel(idx, notify=False)

    def on_tone_channel_select(self, idx):
        # Keep the oscilloscope focused on the same FM voice without forcing a tab switch.
        if self.scope is not None:
            self.scope.set_focus(idx, notify=False)

    def on_chan_select(self, pid):
        if hasattr(self, 'registers') and self.registers is not None:
            self.registers.set_selected_part(pid)
        if pid: self.part.set(pid)
        if pid in self.SCOPE_OF_PART:
            idx = self.SCOPE_OF_PART[pid]
            # Keep channel selection linked even before the native engine is built;
            # the scope view can remember the chosen channel while idle.
            self.scope.set_focus(idx)
            if idx < 6:
                self.tones.select_channel(idx, notify=False)
        self.redraw_roll(True)
        self.highlight()

    def on_note_click(self, pid, rec):
        self.on_trace_jump(rec, True)

    def on_trace_jump(self, rec, activate=True):
        """Select the source token behind a trace/piano-roll record and show its position."""
        t = rec.tok
        if t.line < 0:
            self.status.config(text=f'{t.text!r} has no direct source position (generated by a macro or pattern)')
            return
        self.ed.tag_remove('pick', '1.0', 'end')
        a, b = f'{t.line + 1}.{t.col}', f'{t.line + 1}.{t.col + (t.span or len(t.text))}'
        self.ed.tag_add('pick', a, b); self.ed.mark_set('insert', a); self.ed.see(a)
        if activate:
            self.ed.focus_set()
        try:
            self.roll.set_cursor(rec.tick)
        except Exception:
            pass
        self.status.config(text=f'trace: line {t.line + 1}, column {t.col + 1}  {t.text}   tick {cli.fmt_ticks(rec.tick)}')

    def on_piano_roll_edit(self, pid, events):
        """Apply a piano-roll edit as one undoable MML source transformation."""
        if not self.doc:
            return False, 'Open an MML file before editing notes.'
        try:
            from pmdstudio.pianoedit import rewrite_part_with_notes
            updated = rewrite_part_with_notes(self.doc, self.text(), pid, events)
        except Exception as exc:
            return False, str(exc)
        if updated == self.text():
            return True, 'No change.'
        self.set_text(updated, undoable=True)
        self.part.set(pid)
        self.status.config(text=f'Piano-roll edit applied to {pid}; use Save to write the original MML file.')
        self.log(f'piano roll: updated {pid} ({len(events)} note event(s)); MML buffer changed')
        return True, 'Piano-roll edit applied.'

    def open_envelope_tools(self):
        """Quick editor for the selected tone's per-operator AR/DR/SR/RR values."""
        panel = getattr(getattr(self, 'tones', None), 'editor', None)
        if panel is None or panel.selected_index < 0:
            messagebox.showinfo('Envelope editor', 'Open the Tone editor tab and select or create an FM tone first.', parent=self)
            if getattr(self, 'tones', None): self.nb.select(self.tones)
            return
        import tkinter as tk
        from tkinter import ttk
        panel._commit_selected()
        w = tk.Toplevel(self); w.title('FM Operator Envelope'); w.transient(self); w.resizable(False, False)
        f = ttk.Frame(w, padding=12); f.pack(fill='both', expand=True)
        ttk.Label(f, text=f'Tone @{panel.number.get():03d} · operator envelope',
                  font=('TkDefaultFont', 10, 'bold')).grid(row=0, column=0, columnspan=3, sticky='w', pady=(0, 8))
        op = tk.IntVar(value=0)
        ttk.Label(f, text='Operator').grid(row=1, column=0, sticky='w')
        op_box = ttk.Combobox(f, textvariable=op, values=(0, 1, 2, 3), state='readonly', width=8)
        op_box.grid(row=1, column=1, sticky='w')
        values = {name: tk.IntVar(value=panel.vars[0][index].get())
                  for index, name in ((0, 'AR'), (1, 'DR'), (2, 'SR'), (3, 'RR'))}
        limits = {'AR': (0, 31), 'DR': (0, 31), 'SR': (0, 31), 'RR': (0, 15)}
        rows = {}
        for row, name in enumerate(('AR', 'DR', 'SR', 'RR'), 2):
            ttk.Label(f, text={'AR': 'Attack rate', 'DR': 'Decay rate', 'SR': 'Sustain rate', 'RR': 'Release rate'}[name]).grid(row=row, column=0, sticky='w', pady=3)
            ttk.Scale(f, from_=limits[name][0], to=limits[name][1], variable=values[name], orient='horizontal', length=180).grid(row=row, column=1, sticky='ew', padx=6)
            value_label = ttk.Label(f, textvariable=values[name], width=4)
            value_label.grid(row=row, column=2)
            rows[name] = row
        def load_op(*_):
            index = max(0, min(3, int(op.get())))
            for name, col in (('AR', 0), ('DR', 1), ('SR', 2), ('RR', 3)):
                values[name].set(panel.vars[index][col].get())
        op_box.bind('<<ComboboxSelected>>', load_op)
        def apply():
            index = max(0, min(3, int(op.get())))
            for name, col in (('AR', 0), ('DR', 1), ('SR', 2), ('RR', 3)):
                panel.vars[index][col].set(int(round(values[name].get())))
            panel._mark_dirty(); panel.apply()
            w.destroy()
        row = ttk.Frame(f); row.grid(row=6, column=0, columnspan=3, sticky='e', pady=(10, 0))
        ttk.Button(row, text='Apply to MML tone', command=apply).pack(side='left', padx=3)
        ttk.Button(row, text='Cancel', command=w.destroy).pack(side='left')
        ttk.Label(f, text='AR = attack · DR = decay · SR = sustain decay · RR = release.\nValues are per operator and update the selected PMD @ tone.',
                  foreground='#586574').grid(row=7, column=0, columnspan=3, sticky='w', pady=(8, 0))

    def open_vibrato_tools(self):
        """Build verified PMD software-LFO commands for the selected MML part."""
        import tkinter as tk
        from tkinter import ttk
        part = self.part.get().strip()
        if not part:
            messagebox.showinfo('Vibrato / LFO', 'Select an MML channel first.', parent=self)
            return
        w = tk.Toplevel(self); w.title(f'PMD Vibrato / LFO · {part}'); w.transient(self); w.resizable(False, False)
        f = ttk.Frame(w, padding=12); f.pack(fill='both', expand=True)
        ttk.Label(f, text=f'Software LFO for part {part}', font=('TkDefaultFont', 10, 'bold')).grid(
            row=0, column=0, columnspan=3, sticky='w', pady=(0, 8))
        wave = tk.IntVar(value=0); delay = tk.IntVar(value=0); speed = tk.IntVar(value=2)
        depth = tk.IntVar(value=3); repeat = tk.IntVar(value=255); bank = tk.StringVar(value='LFO 1')
        target = tk.StringVar(value='Pitch (vibrato)')
        controls = [
            ('Waveform', ttk.Combobox(f, textvariable=wave, values=(0,1,2,3,4,5,6), state='readonly', width=9)),
            ('Delay (ticks)', ttk.Spinbox(f, from_=0, to=255, textvariable=delay, width=9)),
            ('Speed', ttk.Spinbox(f, from_=0, to=255, textvariable=speed, width=9)),
            ('Depth A', ttk.Spinbox(f, from_=-128, to=127, textvariable=depth, width=9)),
            ('Depth B', ttk.Spinbox(f, from_=0, to=255, textvariable=repeat, width=9)),
            ('LFO bank', ttk.Combobox(f, textvariable=bank, values=('LFO 1', 'LFO 2'), state='readonly', width=9)),
            ('Destination', ttk.Combobox(f, textvariable=target, values=('Pitch (vibrato)', 'Volume (tremolo)', 'Pitch + volume'), state='readonly', width=18)),
        ]
        for row, (label, widget) in enumerate(controls, 1):
            ttk.Label(f, text=label).grid(row=row, column=0, sticky='w', pady=2)
            widget.grid(row=row, column=1, sticky='w', pady=2)
        preview = tk.StringVar()
        def command_text():
            from pmdstudio.pianoedit import build_pmd_software_lfo
            destination = {'Pitch (vibrato)': 'pitch', 'Volume (tremolo)': 'volume',
                           'Pitch + volume': 'both'}[target.get()]
            return build_pmd_software_lfo(
                waveform=wave.get(), delay=delay.get(), speed=speed.get(),
                depth_a=depth.get(), depth_b=repeat.get(),
                bank=1 if bank.get() == 'LFO 1' else 2, destination=destination)
        def update(*_):
            try: preview.set(command_text())
            except Exception: preview.set('')
        for var in (wave, delay, speed, depth, repeat, bank, target):
            var.trace_add('write', update)
        update()
        ttk.Label(f, text='Generated PMD MML').grid(row=8, column=0, sticky='w', pady=(8, 2))
        entry = ttk.Entry(f, textvariable=preview, width=58)
        entry.grid(row=8, column=1, columnspan=2, sticky='ew', pady=(8, 2))
        def insert():
            snippet = command_text()
            self.insert_mml(snippet)
            w.destroy()
            self.status.config(text=f'Inserted software LFO command into the editor for {part}; compile to audition.')
        buttons = ttk.Frame(f); buttons.grid(row=9, column=0, columnspan=3, sticky='e', pady=(9, 0))
        ttk.Button(buttons, text='Insert at editor cursor', command=insert).pack(side='left', padx=3)
        ttk.Button(buttons, text='Copy', command=lambda: (self.clipboard_clear(), self.clipboard_append(command_text()))).pack(side='left', padx=3)
        ttk.Button(buttons, text='Close', command=w.destroy).pack(side='left', padx=3)
        ttk.Label(f, text='Triangle waveform (MW0) is a common starting point for vibrato. Values follow the PMD v4.8 software-LFO command ranges.\nThis is PMD software LFO configuration, not the YM2608 hardware-LFO register setting.',
                  foreground='#586574').grid(row=10, column=0, columnspan=3, sticky='w', pady=(8, 0))

    @staticmethod
    def _channel_tint(hexcol, selected=False):
        """Blend a channel's palette color into a readable editor-row background."""
        amount = 0.79 if selected else 0.89
        rgb = [int(hexcol[i:i + 2], 16) for i in (1, 3, 5)]
        return '#%02x%02x%02x' % tuple(round(c + (255 - c) * amount) for c in rgb)

    def _clear_playback_tags(self):
        for tag in tuple(self._play_tag_names):
            try:
                self.ed.tag_remove(tag, '1.0', 'end')
            except tk.TclError:
                pass
        self._play_tag_names.clear()
        self.ed.tag_remove('playnow', '1.0', 'end')

    @staticmethod
    def _playback_tint(hexcol):
        """Make a saturated but readable token background from a channel color."""
        try:
            rgb = [int(hexcol[i:i + 2], 16) for i in (1, 3, 5)]
            # 48% channel color + 52% white: vivid enough to identify the track,
            # while dark foreground text remains legible.
            return '#%02x%02x%02x' % tuple(round(v * .48 + 255 * .52) for v in rgb)
        except Exception:
            return '#ffe58a'

    def highlight(self):
        self._clear_playback_tags()
        self._play_keys = None
        for t in COLORS: self.ed.tag_remove(t, '1.0', 'end')
        self.ed.tag_remove('compiler_error', '1.0', 'end')
        for tag in self._channel_line_tags:
            self.ed.tag_remove(tag, '1.0', 'end')
        self._channel_line_tags.clear()
        for i, line in enumerate(self.text().split('\n'), 1):
            s = line.lstrip()
            if s.startswith(';'): self.ed.tag_add('comment', f'{i}.0', f'{i}.end'); continue
            if line.startswith('#'): self.ed.tag_add('head', f'{i}.0', f'{i}.end'); continue
            m = PART_RX.match(line.rstrip())
            if not m: continue
            ids = split_ids(m.group(1))
            palette = [self.chan.colors[p] for p in ids if p in self.chan.colors]
            if palette:
                channels = [[int(c[j:j + 2], 16) for j in (1, 3, 5)] for c in palette]
                avg = [round(sum(c[k] for c in channels) / len(channels)) for k in range(3)]
                color = '#%02x%02x%02x' % tuple(avg)
                selected = self.chan.selected in ids
                tag = f'channel_line_{i}'
                self.ed.tag_configure(tag, background=self._channel_tint(color, selected))
                self.ed.tag_lower(tag)
                self.ed.tag_add(tag, f'{i}.0', f'{i}.end')
                self._channel_line_tags.add(tag)
            self.ed.tag_add('part', f'{i}.0', f'{i}.{len(m.group(1))}')
            if m.group(2) is None: continue
            off, body, j = m.start(2), m.group(2), 0
            while j < len(body):
                w = _WS.match(body, j)
                if w: j = w.end(); continue
                r = _RX.match(body, j)
                if not r: j += 1; continue
                k = KEYMAP.get(_PATTERNS[int(r.lastgroup[1:])][0])
                if k: self.ed.tag_add(k, f'{i}.{off + j}', f'{i}.{off + r.end()}')
                j = r.end()
        self.ed.tag_raise('pick')
        self.ed.tag_raise('playnow')
        self._apply_loop_error_highlights()

    def _apply_loop_error_highlights(self):
        self.ed.tag_remove('loop_error', '1.0', 'end')
        self.ed.tag_remove('token_error', '1.0', 'end')
        if not self.doc:
            return []
        issues = loop_bracket_diagnostics(self.doc)
        token_issues = token_diagnostics(self.doc)
        for item in token_issues:
            if item['line'] >= 0 and item['col'] >= 0:
                self.ed.tag_add('token_error', f'{item["line"] + 1}.{item["col"]}',
                                f'{item["line"] + 1}.{item["col"] + max(1, item["length"])}')
        self._token_issues = token_issues
        issues = issues + token_issues
        for item in issues:
            line, col = item['line'], item['col']
            if line < 0 or col < 0:
                continue
            start = f'{line + 1}.{col}'
            end = f'{line + 1}.{col + max(1, item["length"])}'
            self.ed.tag_add('loop_error', start, end)
        self.ed.tag_raise('loop_error')
        return issues

    def check_errors(self):
        self.refresh()
        issues = self._apply_loop_error_highlights()
        self.console(); self.clear()
        if not issues:
            self.log('No unmatched loop brackets or unrecognized tokens detected.')
            self.status.config(text='MML structure check: no errors')
            return
        for item in issues:
            line = item['line'] + 1 if item['line'] >= 0 else '?'
            hint = f'  -> {item["hint"]}' if item.get('hint') else ''
            self.log(f'[{item["part"]}] line {line}, column {item["col"] + 1}: {item["message"]}{hint}')
        first = next((x for x in issues if x['line'] >= 0 and x['col'] >= 0), None)
        if first:
            idx = f'{first["line"] + 1}.{first["col"]}'
            self.ed.mark_set('insert', idx); self.ed.see(idx)
        self.status.config(text=f'MML structure check: {len(issues)} problem(s) - first one is selected')

    def on_cursor(self):
        if not self.doc: return
        ln, col = (int(x) for x in self.ed.index('insert').split('.'))
        for item in getattr(self, '_token_issues', ()):
            if item['line'] == ln - 1 and item['col'] <= col <= item['col'] + max(1, item['length']):
                hint = f'  ->  {item["hint"]}' if item.get('hint') else ''
                self.status.config(text=f'[{item["part"]}] col {item["col"] + 1}: {item["message"]}{hint}')
                return
        for l in self.doc.lines:
            if l.kind == 'part' and l.lineno == ln - 1:
                b, r = l.block, self.doc.result_of(l.block)
                line = self.ed.get(f'{ln}.0', f'{ln}.end')
                n = min(len(tokenize(line[l.body_col:max(l.body_col, col)])), len(b.tokens))
                rec = r.first.get(id(b.tokens[n - 1])) if n else (r.first.get(id(b.tokens[0])) if b.tokens else None)
                if rec:
                    self.status.config(text=f'part {b.ids}   bar {cli.bars(self.doc, rec.tick).strip()}   tick {cli.fmt_ticks(rec.tick)}   '
                                            f'o{rec.oct}   default len {cli.fmt_ticks(rec.deflen)}')
                    self.roll.set_cursor(rec.tick); return
        self.status.config(text=f'line {ln}')

    # ---- files
    def open_dialog(self):
        p = filedialog.askopenfilename(filetypes=[('MML', '*.mml *.mm *.txt'), ('All files', '*.*')])
        if p: self.open_file(p)

    def open_file(self, p):
        # Stop/rewind the old song and flush the render-ahead ring before swapping
        # the editor document, so buffered samples from the previous file cannot leak.
        if self.player.available and getattr(self.player, 'last_song', None):
            try:
                self.do_stop()
            except Exception as exc:
                self.log(f'warning: could not stop previous playback cleanly: {exc}')
        text, self.enc = export.read_text(p); self.path = p
        self.nl = '\r\n' if '\r\n' in text else '\n'; text = text.replace('\r\n', '\n').replace('\r', '\n')
        self.set_text(text, undoable=False); self.title(f'PMD Studio v21d - {os.path.basename(p)}'); self.clear(); self.log(f'opened {p} ({self.enc})'); self.do_info(False)

    def _write(self, confirm_overwrite=True):
        if not self.path:
            p = filedialog.asksaveasfilename(defaultextension='.mml', filetypes=[('MML', '*.mml')])
            if not p: return False
            if os.path.exists(p) and confirm_overwrite:
                if not messagebox.askyesno('Overwrite MML?',
                        f'The file already exists:\n\n{p}\n\nOverwrite this original MML file?', parent=self):
                    return False
            self.path = p; self.title(f'PMD Studio v21d - {os.path.basename(p)}')
        elif os.path.exists(self.path) and confirm_overwrite:
            if not messagebox.askyesno('Overwrite original MML?',
                    f'This will replace the original file:\n\n{self.path}\n\nSave these changes over the original MML?', parent=self):
                self.status.config(text='save cancelled; original MML was not changed')
                return False
        export.write_text(self.path, (self.text() + '\n').replace('\n', self.nl), 'utf-8' if self.enc == 'utf-8' else 'cp932')
        return True

    def _working_mml_path(self):
        """Write the current unsaved buffer to NAME_edit.mml beside the real source."""
        if not self.path:
            chosen = filedialog.asksaveasfilename(title='Choose the project/source filename',
                                                   defaultextension='.mml',
                                                   filetypes=[('MML', '*.mml'), ('All files', '*.*')])
            if not chosen:
                return None
            self.path = chosen
            self.title(f'PMD Studio v21d - {os.path.basename(chosen)}')
        base, _ext = os.path.splitext(self.path)
        work_path = base + '_edit.mml'
        if os.path.abspath(work_path) != os.path.abspath(self._generated_edit_path or '') and os.path.exists(work_path):
            if not messagebox.askyesno('Replace generated build source?',
                    f'The build copy already exists:\n\n{work_path}\n\nReplace this _edit.mml file? The original source will remain untouched.', parent=self):
                self.status.config(text='compile cancelled; existing _edit.mml was not changed')
                return None
        export.write_text(work_path, (self.text() + '\n').replace('\n', self.nl),
                          'utf-8' if self.enc == 'utf-8' else 'cp932')
        self._generated_edit_path = os.path.abspath(work_path)
        return work_path

    def save(self):
        if not self._write(): return False
        self.status.config(text=f'saved original MML: {self.path}')
        if self.autorun.get(): self.do_compile(saved=True)
        return True

    # ---- actions
    def do_space(self):
        self.refresh(); self.set_text(space_document(self.doc)); self.console(); self.log('notes spaced (one space between every token)')

    def do_align(self):
        self.refresh(); self.set_text(format_document(self.doc)); self.console(); self.log('aligned: settings line above, notes below, bars in columns')

    def do_fold(self):
        self.refresh(); rep = fold_document(self.doc); self.console()
        for pid, m in rep: self.log(f'  [{pid}] {m}')
        folded = sum(1 for _pid, msg in rep if not msg.startswith('skipped folding:'))
        self.log(f'{folded} loop(s) folded; timing verified identical by simulation' if folded else 'no safe repeats folded')
        # Only re-space after a real fold. Skip diagnostics alone must not rewrite the text.
        if folded: self.set_text(space_document(self.doc))

    def do_info(self, clear=True):
        self.refresh(); self.console()
        if clear: self.clear()
        cli.cmd_info(self.doc, self.log)

    def do_trace(self):
        self.refresh()
        if not self.part.get():
            self.status.config(text='select a channel before opening Trace')
            return
        w = tk.Toplevel(self); w.title('Trace view options'); w.transient(self); w.resizable(False, False)
        f = ttk.Frame(w, padding=12); f.pack(fill='both', expand=True)
        ttk.Label(f, text=f'Trace channel: {self.part.get()}', font=('TkDefaultFont', 10, 'bold')).pack(anchor='w', pady=(0, 8))
        include_notes = tk.BooleanVar(value=True)
        include_octave = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text='Include notes and rests', variable=include_notes).pack(anchor='w')
        ttk.Checkbutton(f, text='Include octave commands (o, <, >)', variable=include_octave).pack(anchor='w')
        def run_trace():
            pid = self.part.get()
            notes, octave = include_notes.get(), include_octave.get()
            w.destroy()
            TraceWindow(self, self.doc, pid, self.on_trace_jump, include_notes=notes, include_octave=octave)
        row = ttk.Frame(f); row.pack(fill='x', pady=(10, 0))
        ttk.Button(row, text='Run trace', command=run_trace).pack(side='right')
        ttk.Button(row, text='Cancel', command=w.destroy).pack(side='right', padx=5)

    # ---- playback tracking: piano-roll highlight + MML text highlight
    def _update_timeline_range(self):
        if not self.doc:
            self._total_ticks = 1.0
            self._loop_tick = None
            self._mml_loop_start = None
        else:
            parts = [(pid, result) for pid, result in self.doc.results.items()
                     if not (pid.startswith('R') and pid[1:].isdigit())]
            lengths = [float(result.ticks) for _pid, result in parts]
            self._total_ticks = max(1.0, max(lengths, default=1.0))
            loop_points = [float(result.loop_tick) for _pid, result in parts
                           if getattr(result, 'loop_tick', None) is not None]
            if loop_points:
                # Use the most common part loop point; ties resolve to the earliest
                # point, which is the safest visible start for a multi-part song.
                counts = {point: loop_points.count(point) for point in set(loop_points)}
                self._mml_loop_start = min((point for point, count in counts.items()
                                            if count == max(counts.values())), default=None)
                self._loop_tick = self._mml_loop_start
            else:
                # Without an MML L point PMD repeats the whole song from tick 0.
                # Mark the full timeline as the repeated region, rather than
                # incorrectly drawing a marker only at the song's end.
                self._mml_loop_start = None
                self._loop_tick = 0.0
        if hasattr(self, 'seek_scale'):
            self.seek_scale.configure(to=self._total_ticks)
            self.seek_var.set(min(float(self.seek_var.get()), self._total_ticks))
            self._draw_loop_marker()

    def _slider_ticks_for_position(self, absolute_clock, loop_clock, loop_count):
        """Map the loop-relative driver counter onto the visible MML timeline.

        `absolute_clock` is monotonic across repeats and is intentionally not
        used for slider positioning: using it after a loop causes the thumb to
        drift beyond the song length. Keep it for piano-roll/source playback
        highlighting, which is still keyed to the absolute driver clock.
        """
        local = max(0.0, float(loop_clock))
        if int(loop_count) > 0 and self._mml_loop_start is not None:
            return min(self._total_ticks, self._mml_loop_start + local)
        return min(self._total_ticks, local)

    def _map_slider_to_driver_position(self, display_ticks):
        """Translate a visible timeline tick into (raw PMD pass index, loop clock)."""
        display = max(0, min(int(self._total_ticks), int(float(display_ticks))))
        current_pass = max(0, int(self._last_loop_count))
        if not self.loop_enabled_var.get():
            return 0, display
        if current_pass > 0 and self._mml_loop_start is not None:
            if display < self._mml_loop_start:
                return 0, display  # go back to the first pass/intro
            return current_pass, max(0, display - int(self._mml_loop_start))
        return current_pass, display

    def _draw_loop_marker(self):
        canvas = getattr(self, 'loop_marker_canvas', None)
        if canvas is None:
            return
        try:
            if not canvas.winfo_exists():
                return
            canvas.delete('all')
            width = max(1, canvas.winfo_width())
        except tk.TclError:
            return
        if not self.loop_enabled_var.get() or self._loop_tick is None or self._total_ticks <= 0:
            return
        ratio = max(0.0, min(1.0, float(self._loop_tick) / float(self._total_ticks)))
        x = 5 + ratio * max(1, width - 10)
        # The tinted strip indicates the repeated region; the brighter marker is
        # its start. A whole-song loop (no MML [ ] loop point) is marked at the end.
        canvas.create_rectangle(x, 2, max(x, width - 4), 7,
                                fill='#385b7d', outline='', tags=('loop_region',))
        canvas.create_line(x, 0, x, 9, fill='#f59e0b', width=2, tags=('loop_marker',))

    def _tempo(self):
        try:
            return max(1.0, float(re.findall(r'[-+]?\d+(?:\.\d+)?', self.doc.meta.get('tempo', '120'))[0]))
        except Exception:
            return 120.0

    def _clock_seconds(self, ticks):
        zen = max(1.0, float(getattr(self.doc, 'zen', 96) or 96)) if self.doc else 96.0
        return max(0.0, float(ticks)) * 240.0 / (zen * self._tempo())

    @staticmethod
    def _fmt_time(seconds):
        seconds = max(0.0, float(seconds))
        minutes = int(seconds // 60)
        return f'{minutes:02d}:{seconds - minutes * 60:06.3f}'

    def _update_transport(self, ticks, loop_count=0):
        ticks = max(0.0, float(ticks))
        if not self._seek_dragging and not self._seek_in_progress:
            self.seek_var.set(min(ticks, self._total_ticks))
        current = self._fmt_time(self._clock_seconds(min(ticks, self._total_ticks)))
        total = self._fmt_time(self._clock_seconds(self._total_ticks))
        self.transport_time.configure(text=f'{current} / {total}')
        zen = max(1.0, float(getattr(self.doc, 'zen', 96) or 96)) if self.doc else 96.0
        bar_ticks = max(1.0, float(getattr(self.doc, 'bar_ticks', zen) or zen)) if self.doc else zen
        beat_ticks = max(1.0, zen / 4.0)
        bar = int(ticks // bar_ticks) + 1
        beat = int((ticks % bar_ticks) // beat_ticks) + 1
        loop_text = f' · Loop {int(loop_count) + 1}' if self.loop_enabled_var.get() else ''
        self.transport_beat.configure(text=f'Bar {bar} · Beat {beat}{loop_text}')

    def _seek_preview(self, _value=None):
        if self._seek_dragging:
            ticks = float(self.seek_var.get())
            self.transport_time.configure(text=f'{self._fmt_time(self._clock_seconds(ticks))} / '
                                            f'{self._fmt_time(self._clock_seconds(self._total_ticks))}')

    def _seek_press(self, _event=None):
        self._seek_dragging = True

    def _seek_release(self, _event=None):
        self._seek_dragging = False
        if not self.player.available:
            self.status.config(text='Seeking requires the embedded native player.')
            return 'break'
        if not getattr(self.player, 'last_song', None):
            self.status.config(text='Play or compile a song before seeking.')
            return 'break'
        if not hasattr(self.player.dll, 'pmdstudio_seek_position'):
            self.status.config(text='Loop-aware seeking requires rebuilding native\\build_windows.bat.')
            return 'break'
        display_target = max(0, min(int(self._total_ticks), int(float(self.seek_var.get()))))
        loop_target, driver_target = self._map_slider_to_driver_position(display_target)
        native_loop_length = self.player.get_loop_length() if hasattr(self.player, 'get_loop_length') else 0
        if native_loop_length:
            driver_target = min(driver_target, max(0, int(native_loop_length) - 1))
        self._seek_in_progress = True
        self.status.config(text=f'Seeking to pass {loop_target + 1}, driver tick {driver_target}…')
        def seek_worker():
            try:
                actual = self.player.seek_loop_position(loop_target, driver_target)
                self.q.put(('seek_done', actual))
            except Exception as exc:
                self.q.put(('seek_error', exc))
        threading.Thread(target=seek_worker, daemon=True).start()
        return 'break'

    def _play_tick(self):
        try:
            position = None
            if (self.player.available and self.player.stream is not None
                    and self.player.stream.active and getattr(self.player, 'last_song', None)):
                # Keep the transport at the final audible position after Loop-off
                # playback ends. Native playback may stop before the ring buffer
                # finishes draining, so querying position only while is_playing()
                # would incorrectly snap the UI back to tick zero.
                position = self.player.get_playback_position()
            if position is None:
                if self._play_keys is not None or self.roll.play_clock is not None:
                    self.roll.clear_play()
                    self._clear_playback_tags()
                    self._play_keys = None
                if self.scope is not None:
                    self.scope.set_playback_position(None)
                if self.registers is not None:
                    self.registers.set_playback_context([])
                if not self._seek_in_progress:
                    self._last_absolute_clock = 0
                    self._last_loop_clock = 0
                    self._last_loop_count = 0
                    self._update_transport(0, 0)
            else:
                clk, loop_clock, loop_count = position
                self._last_absolute_clock = int(clk)
                self._last_loop_clock = int(loop_clock)
                self._last_loop_count = int(loop_count)
                visible_ticks = self._slider_ticks_for_position(clk, loop_clock, loop_count)
                self._update_transport(visible_ticks, loop_count)
                active = self.roll.set_play_clock(clk, loop_clock=loop_clock, loop_count=loop_count)
                if self.registers is not None:
                    self.registers.set_playback_context(active, self._register_source_context)
                if self.scope is not None:
                    self.scope.set_playback_position(position)
                # Include the channel ID in the key: two parts can share source
                # coordinates in synthetic/compound records but must keep their
                # own palette color in the code view.
                keys = frozenset((pid, r.tok.line, r.tok.col, r.tok.span)
                                 for pid, r in active if r.tok.line >= 0)
                if keys != self._play_keys:
                    self._play_keys = keys
                    self._clear_playback_tags()
                    for pid, rec in active:
                        tok = rec.tok
                        if tok.line < 0:
                            continue
                        color = self.chan.colors.get(pid)
                        if not color and pid.startswith('R'):
                            color = self.chan.colors.get('K')
                        if not color:
                            color = '#d97706'
                        tag = 'play_channel_' + ''.join(ch for ch in pid if ch.isalnum())
                        self.ed.tag_configure(tag, background=self._playback_tint(color),
                                              foreground='#111827', underline=True,
                                              font=('Courier New', 12, 'bold'))
                        a = f'{tok.line + 1}.{tok.col}'
                        b = f'{tok.line + 1}.{tok.col + (tok.span or len(tok.text))}'
                        self.ed.tag_add(tag, a, b)
                        self.ed.tag_raise(tag)
                        self._play_tag_names.add(tag)
                    self.ed.tag_raise('pick')
                sel = self.chan.selected
                if self.roll.follow.get() and sel:
                    for pid, rec in active:
                        if pid == sel and rec.tok.line >= 0:
                            self.ed.see(f'{rec.tok.line + 1}.{rec.tok.col}')
                            break
        except Exception as exc:        # never let a display glitch kill the timer
            self.status.config(text=f'playback tracking: {exc}')
        self.after(33, self._play_tick)

    # ---- oscilloscope detach / re-attach
    def _hook_scope(self, view):
        view.set_document(self.doc, self.chan.colors)
        if self.player.available:
            view.set_provider(
                self.player.get_scope,
                lambda: 'Playing' if self.player.is_playing() else ('Paused' if self.player.paused else 'Engine ready'),
                self.player.get_level)
            view.detail_provider = lambda i, n: self.player.get_scope(i, n)
            view.info_provider = self.player.get_track
            view.tone_text_provider = self.player.get_tone_text
            view.pan_provider = self.player.get_pan_state
            view.lfo_config_provider = self._scope_lfo_config
            self.tones.set_source(self.player.get_tone_text)
        self._hook_register_monitor()

    def _hook_register_monitor(self):
        """Bind the register monitor to the shared player and channel palette."""
        if not getattr(self, 'registers', None):
            return
        self.registers.source_note = str(getattr(self.player, 'dll_path', '') or '')
        self.registers.set_channel_colors(getattr(self.chan, 'colors', {}))
        self.registers.set_selected_part(getattr(self.chan, 'selected', None))
        self.registers.set_color_enabled(self.cfg.get('register_colors', True))
        self.registers.set_provider(self.player.get_register_snapshot)

    def _saved_geometry(self, key, default):
        """Last size/position of a detached window, clamped to the visible screen."""
        import re as _re
        geo = str(self.cfg.get(key, '') or '')
        m = _re.fullmatch(r'(\d+)x(\d+)([+-]-?\d+)([+-]-?\d+)', geo)
        if not m:
            return default
        w, h = int(m.group(1)), int(m.group(2))
        x, y = int(m.group(3)), int(m.group(4))
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = max(360, min(w, sw)), max(260, min(h, sh))
        x, y = max(0, min(x, sw - 120)), max(0, min(y, sh - 120))
        return f'{w}x{h}+{x}+{y}'

    def _remember_geometry(self, key, win):
        try:
            self.cfg[key] = win.geometry()
            self.store()
        except tk.TclError:
            pass

    def detach_registers(self):
        """Move the register monitor into a separate window; Dock returns it to its tab."""
        if self.register_win is not None:
            try:
                self.register_win.lift()
            except tk.TclError:
                pass
            return
        state = self.registers.get_view_state()
        old = self.registers
        old.shutdown()
        self.nb.forget(old)
        old.destroy()
        win = tk.Toplevel(self)
        win.title('PMD Studio - YM2608 Register Monitor')
        win.geometry(self._saved_geometry('register_win_geometry', '1120x610'))
        win.minsize(520, 320)
        win.resizable(True, True)
        view = RegisterMonitor(win, on_detach=self.attach_registers, view_state=state,
                               color_enabled=self.cfg.get('register_colors', True),
                               on_color_change=self._on_register_colors_changed)
        view.pack(fill='both', expand=True)
        self.register_win, self.registers = win, view
        self._hook_register_monitor()
        win.protocol('WM_DELETE_WINDOW', self.attach_registers)

    def attach_registers(self):
        """Re-dock the detached register monitor into the main notebook."""
        win = self.register_win
        if win is None:
            return
        state = self.registers.get_view_state()
        old = self.registers
        self._remember_geometry('register_win_geometry', win)
        old.shutdown()
        old.destroy()
        self.register_win = None
        try:
            win.destroy()
        except tk.TclError:
            pass
        view = RegisterMonitor(self.nb, on_detach=self.detach_registers, view_state=state,
                               color_enabled=self.cfg.get('register_colors', True),
                               on_color_change=self._on_register_colors_changed)
        self.registers = view
        self.nb.insert(2, view, text='Registers')
        self._hook_register_monitor()

    def _build_register_source_context(self):
        """Map expanded note positions to their macro call and latest LFO command.

        Macro-expanded tokens retain the source call's line/column, so the
        register monitor can color the affected channel while those notes sound.
        This describes MML source context, not a one-to-one hardware write trace.
        """
        context = {}
        if not self.doc:
            return context
        for pid in self.doc.results:
            current_macro = None
            current_macro_pos = None
            last_lfo = None
            for token in self.doc.part_tokens(pid):
                pos = (getattr(token, 'line', -1), getattr(token, 'col', -1))
                if token.kind == 'macro':
                    current_macro = token.text
                    current_macro_pos = pos
                elif current_macro_pos != pos:
                    current_macro = None
                    current_macro_pos = None
                if RegisterMonitor._is_lfo_token(token):
                    last_lfo = token.text
                if token.kind in ('note', 'rest', 'tie', 'ext', 'cmd') and pos[0] >= 0:
                    entry = {}
                    if current_macro and current_macro_pos == pos:
                        entry['macro'] = current_macro
                    if last_lfo:
                        entry['lfo'] = last_lfo
                    if entry:
                        context[(pid, pos[0], pos[1])] = entry
        return context

    def _scope_lfo_config(self, scope_channel):
        """Show explicit software/hardware LFO commands from the matching MML part."""
        if not self.doc:
            return 'No MML source loaded.'
        channel_parts = (('A',), ('B',), ('C', 'X'), ('D',), ('E',), ('F',), ('G',), ('H',), ('I',))
        pids = channel_parts[int(scope_channel)] if 0 <= int(scope_channel) < len(channel_parts) else ()
        allowed = {'M', 'MA', 'MB', 'MW', 'MWA', 'MWB', 'MD', 'MDA', 'MDB',
                   'MX', 'MXA', 'MXB', 'MM', 'MMA', 'MMB', 'H', '#', '*'}
        rows, seen = [], set()
        for pid in pids:
            for token in self.doc.part_tokens(pid):
                if token.kind != 'cmd':
                    continue
                match = re.match(r'^([A-Za-z*#]+)', token.text)
                if not match or match.group(1).upper() not in allowed:
                    continue
                key = (pid, token.text.upper())
                if key in seen:
                    continue
                seen.add(key)
                rows.append(f'{pid}: {token.text}')
        return '\n'.join(rows[:8]) if rows else f'No explicit LFO commands in {"/".join(pids)}.'

    def detach_scope(self):
        if self.scope_win is not None:
            self.scope_win.lift(); return
        old = self.scope
        gain, auto, vw = old.gain_var.get(), old.auto_var.get(), old.view_var.get()
        fps, focus = old.fps_var.get(), old.focus
        overlay = old.overlay_var.get()
        old.shutdown(); self.nb.forget(old); old.destroy()
        win = tk.Toplevel(self); win.title('PMD Studio - Oscilloscope'); win.geometry(self._saved_geometry('scope_win_geometry', '960x720')); win.minsize(360, 260); win.resizable(True, True)
        view = OscilloscopeView(win, on_detach=self.attach_scope, detach_text='Dock into main window',
                                gain=float(gain), auto=auto, view=vw, fps=int(fps), focus=focus,
                                overlay=overlay, on_focus=self.on_scope_channel_focus,
                                on_note=self.on_note_click, on_audio_toggle=self.on_scope_audio_toggle,
                                audio_state_provider=self.scope_audio_state)
        view.pack(fill='both', expand=True)
        self.scope_win, self.scope = win, view
        self._hook_scope(view)
        win.protocol('WM_DELETE_WINDOW', self.attach_scope)

    def attach_scope(self):
        win = self.scope_win
        if win is None:
            return
        old = self.scope
        gain, auto, vw = old.gain_var.get(), old.auto_var.get(), old.view_var.get()
        fps, focus = old.fps_var.get(), old.focus
        overlay = old.overlay_var.get()
        self._remember_geometry('scope_win_geometry', win)
        old.shutdown(); self.scope_win = None
        win.destroy()
        view = OscilloscopeView(self.nb, on_detach=self.detach_scope, gain=float(gain), auto=auto, view=vw, fps=int(fps), focus=focus,
                                overlay=overlay, on_focus=self.on_scope_channel_focus,
                                on_note=self.on_note_click, on_audio_toggle=self.on_scope_audio_toggle,
                                audio_state_provider=self.scope_audio_state)
        self.nb.add(view, text='Waveform + Oscilloscope'); self.scope = view
        self._hook_scope(view)

    # ---- embedded 98FMPlayer engine
    def open_in_98fmplayer(self):
        """Launch the optional standalone player; its documented load workflow is drag-and-drop."""
        executable = str(self.cfg.get('external_98fmplayer_exe', '') or '').strip()
        song = self._last_compiled_file or getattr(self.player, 'last_song', None)
        if not executable or not os.path.isfile(executable):
            messagebox.showinfo(
                '98FMPlayer',
                'Set the standalone 98FMPlayer executable in Settings → 98FMPlayer engine first.'
            )
            return False
        try:
            subprocess.Popen(
                [os.path.abspath(executable)],
                cwd=os.path.dirname(os.path.abspath(executable)) or None,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            if song and os.path.isfile(song):
                messagebox.showinfo(
                    '98FMPlayer launched',
                    'The standalone player has been launched. Drag this compiled file into its window to load it:\n\n'
                    + os.path.abspath(song), parent=self)
                self.status.config(text='Launched standalone 98FMPlayer; drag the compiled file into its window')
            else:
                self.status.config(text='Launched standalone 98FMPlayer')
            return True
        except Exception as exc:
            messagebox.showerror('98FMPlayer launch failed', str(exc), parent=self)
            return False

    def _apply_engine_settings(self, player=None):
        """Send the saved 98FMPlayer chip options (FM/SSG/PPZ8) to an embedded player."""
        player = player or self.player
        try:
            return player.set_engine_config(
                bool(self.cfg.get('engine_fm_hires_env', False)),
                bool(self.cfg.get('engine_fm_hires_sin', False)),
                bool(self.cfg.get('engine_ssg_ymf288', False)),
                int(self.cfg.get('engine_ssg_mix', 100)),
                str(self.cfg.get('engine_ppz8_interp', 'sinc')))
        except Exception:
            return False

    def _replace_audio_engine(self, dll_path):
        """Load a candidate engine before retiring the current handle."""
        old_player = self.player
        old_mask = old_player.get_channel_mask() if old_player.available else 0
        candidate = EmbeddedPlayer(os.path.dirname(os.path.abspath(__file__)))
        candidate.configure_output(
            self.cfg.get('player_device') or None,
            self.cfg.get('player_latency', 'high'),
            self.cfg.get('player_volume', 80),
            self.cfg.get('player_buffer_frames', 2048),
            self.cfg.get('player_buffer_seconds', 0.5),
        )
        candidate.set_loop_enabled(bool(self.loop_enabled_var.get()))
        self._apply_engine_settings(candidate)
        if not candidate.load(dll_path=dll_path or None,
                              rhythm_rom_path=self.cfg.get('rhythm_rom') or None):
            error = candidate.last_error
            candidate.close()
            return False, error
        candidate.set_channel_mask(old_mask)
        old_player.close()
        self.player = candidate
        self._hook_scope(self.scope)
        self._update_player_resource_status()
        return True, ''

    def _update_player_resource_status(self, playing=False):
        if not self.player.available:
            return
        issues = []
        if not self.player.drum_rom_loaded():
            issues.append('YM2608 rhythm ROM missing (ADPCM-A)')
        pcm_status = self.player.get_pcm_status()
        if pcm_status:
            has_ppc, ppc_missing = pcm_status
            if has_ppc and ppc_missing:
                issues.append('J-part PPC sample missing (ADPCM-B)')
        if issues:
            prefix = 'Player: playing · ' if playing else 'Player: '
            self.player_label.configure(text=prefix + '; '.join(issues), foreground='#9a6700')
        else:
            text = 'Player: playing · Rhythm ROM loaded' if playing else 'Player: engine ready · Rhythm ROM loaded'
            self.player_label.configure(text=text, foreground='#238636')

    def _probe_embedded_player(self):
        if self.player.load(dll_path=self.cfg.get('player_engine_dll') or None,
                            rhythm_rom_path=self.cfg.get('rhythm_rom') or None):
            self._hook_scope(self.scope)
            self._update_player_resource_status()
        else:
            self.player_label.configure(text='Player: engine not built', foreground='#9a6700')
            self._hook_register_monitor()

    def choose_rhythm_rom(self):
        initial = self.cfg.get('rhythm_rom') or ''
        initialdir = os.path.dirname(initial) if initial else None
        path = filedialog.askopenfilename(
            title='Locate YM2608 ADPCM-A rhythm ROM',
            initialdir=initialdir or None,
            filetypes=[('YM2608 rhythm ROM', 'ym2608_adpcm_rom.bin'), ('Binary files', '*.bin'), ('All files', '*.*')])
        if not path:
            return
        try:
            if not self.player.available:
                self._probe_embedded_player()
            if not self.player.available:
                raise RuntimeError(self.player.last_error or 'Native player engine is not available.')
            if not self.player.set_drum_rom_path(path):
                raise RuntimeError('The selected file could not be loaded. Check that it is the YM2608 rhythm ROM and has the expected size.')
            self.cfg['rhythm_rom'] = os.path.abspath(path)
            self.store()
            self._update_player_resource_status(playing=self.player.is_playing())
            self.log('YM2608 ADPCM-A rhythm ROM loaded: ' + os.path.abspath(path))
        except Exception as exc:
            messagebox.showerror('Rhythm ROM', str(exc))

    def open_find(self):
        """Open a small VS Code-style find bar for the MML source editor."""
        if self._find_dialog is not None and self._find_dialog.winfo_exists():
            self._find_dialog.deiconify()
            self._find_dialog.lift()
            self._find_entry.focus_set()
            self._find_entry.selection_range(0, 'end')
            return
        win = tk.Toplevel(self)
        self._find_dialog = win
        win.title('Find in MML')
        win.transient(self)
        win.resizable(False, False)
        win.protocol('WM_DELETE_WINDOW', self.close_find)
        row = ttk.Frame(win, padding=8)
        row.pack(fill='x')
        ttk.Label(row, text='Find').pack(side='left', padx=(0, 6))
        self._find_entry = ttk.Entry(row, textvariable=self._find_var, width=34)
        self._find_entry.pack(side='left', fill='x', expand=True)
        self._find_entry.bind('<KeyRelease>', lambda _e: self.refresh_find())
        self._find_entry.bind('<Return>', lambda _e: self.find_next())
        self._find_entry.bind('<Shift-Return>', lambda _e: self.find_previous())
        ttk.Button(row, text='↑', width=3, command=self.find_previous).pack(side='left', padx=(6, 2))
        ttk.Button(row, text='↓', width=3, command=self.find_next).pack(side='left', padx=2)
        ttk.Button(row, text='×', width=3, command=self.close_find).pack(side='left', padx=(2, 0))
        self._find_status = ttk.Label(win, text='Type to search', padding=(8, 0, 8, 8))
        self._find_status.pack(anchor='w')
        self._find_entry.focus_set()
        self.refresh_find()

    def close_find(self):
        self.ed.tag_remove('find_match', '1.0', 'end')
        self.ed.tag_remove('find_current', '1.0', 'end')
        if self._find_dialog is not None and self._find_dialog.winfo_exists():
            self._find_dialog.destroy()
        self._find_dialog = None
        self.ed.focus_set()

    def refresh_find(self):
        query = self._find_var.get()
        self.ed.tag_remove('find_match', '1.0', 'end')
        self.ed.tag_remove('find_current', '1.0', 'end')
        self._find_matches = []
        self._find_index = -1
        if not query:
            if self._find_dialog is not None and self._find_dialog.winfo_exists():
                self._find_status.configure(text='Type to search')
            return
        pos = '1.0'
        while True:
            hit = self.ed.search(query, pos, stopindex='end', nocase=True)
            if not hit:
                break
            end = f'{hit}+{len(query)}c'
            self._find_matches.append((hit, end))
            self.ed.tag_add('find_match', hit, end)
            pos = end
        if self._find_matches:
            self._find_index = 0
            self._show_find_match()
            status = f'{len(self._find_matches)} match(es)'
        else:
            status = 'No results'
        if self._find_dialog is not None and self._find_dialog.winfo_exists():
            self._find_status.configure(text=status)

    def _show_find_match(self):
        if not self._find_matches:
            return
        start, end = self._find_matches[self._find_index]
        self.ed.tag_remove('find_current', '1.0', 'end')
        self.ed.tag_add('find_current', start, end)
        self.ed.mark_set('insert', end)
        self.ed.see(start)
        if self._find_dialog is not None and self._find_dialog.winfo_exists():
            self._find_status.configure(
                text=f'{self._find_index + 1} of {len(self._find_matches)}'
            )

    def find_next(self):
        if not self._find_var.get():
            self.open_find()
            return
        if not self._find_matches:
            self.refresh_find()
        elif self._find_matches:
            self._find_index = (self._find_index + 1) % len(self._find_matches)
            self._show_find_match()

    def find_previous(self):
        if not self._find_var.get():
            self.open_find()
            return
        if not self._find_matches:
            self.refresh_find()
        elif self._find_matches:
            self._find_index = (self._find_index - 1) % len(self._find_matches)
            self._show_find_match()

    def do_play(self):
        if self.busy:
            messagebox.showinfo('PMD Studio', 'Please let the current compile finish before starting playback.')
            return
        self.pending_play = True
        # Play uses a content-addressed cache: unchanged MML + compiler + assets
        # starts the existing .M/.M2 output without invoking MC.EXE again.
        self.do_compile(saved=False, use_cache=bool(self.cfg.get('compiled_cache', True)))

    def do_pause(self):
        if not self.player.available:
            messagebox.showinfo('Built-in player', 'Build the native engine first using native\\build_windows.bat.')
            return
        self._player_paused = not self._player_paused
        self.player.pause(self._player_paused)
        self.transport_pause_btn.configure(text='▶ Resume' if self._player_paused else 'Ⅱ Pause')
        self.status.config(text='playback paused' if self._player_paused else 'playback resumed')

    def do_stop(self):
        if self.player.available:
            self.player.stop()
            self.seek_var.set(0.0)
            self._last_absolute_clock = 0
            self._last_loop_clock = 0
            self._last_loop_count = 0
            self._update_transport(0, 0)
            self.transport_pause_btn.configure(text='Ⅱ Pause')
            self.roll.clear_play(); self.ed.tag_remove('playnow', '1.0', 'end'); self._play_keys = None
            self._player_paused = True
            if self.registers is not None:
                self.registers.set_playback_context([])
            self.status.config(text='playback stopped')

    def close_app(self):
        try:
            self.pending_play = False
            self.scope.shutdown(); self.tones.shutdown()
            if getattr(self, 'registers', None) is not None:
                self.registers.shutdown()
            if getattr(self, 'register_win', None) is not None:
                self.register_win.destroy()
                self.register_win = None
            self.player.close()
        except Exception:
            pass
        self.destroy()

    # ---- compile (background thread so the window stays responsive)
    def do_compile(self, saved=False, use_cache=False):
        if self.busy: return
        self.refresh()
        loop_issues = loop_bracket_diagnostics(self.doc) if self.doc else []
        allow_invalid_loops = False
        if loop_issues:
            self._apply_loop_error_highlights()
            loop_key = compile_warning_fingerprint('loop-preflight', self.text(), loop_issues)
            if loop_key not in self._accepted_compile_warning_hashes:
                preview = '\n'.join(f'[{x["part"]}] line {x["line"] + 1 if x["line"] >= 0 else "?"}: {x["message"]}'
                                      for x in loop_issues[:10])
                if len(loop_issues) > 10:
                    preview += f'\n… and {len(loop_issues) - 10} more'
                question = ('PMD Studio found invalid loop brackets. MC.EXE may stop with its own syntax error, '
                            'and no automatic bracket repair will be made.\n\n' + preview +
                            '\n\nRun MC.EXE anyway with the original MML unchanged?')
                if not messagebox.askyesno('Bypass loop preflight?', question, parent=self):
                    self.pending_play = False
                    self.status.config(text='compile cancelled — loop bracket errors remain highlighted')
                    self.console(); self.clear()
                    for x in loop_issues:
                        self.log(f'[{x["part"]}] line {x["line"] + 1 if x["line"] >= 0 else "?"}, column {x["col"] + 1}: {x["message"]}')
                    return
                self._accepted_compile_warning_hashes.add(loop_key)
                self.store()
            allow_invalid_loops = True
        warnings = self.doc.warnings() if self.doc else []
        if allow_invalid_loops:
            # The bracket issue was already shown and explicitly accepted above.
            warnings = [(pid, msg) for pid, msg in warnings
                        if 'unmatched' not in msg.lower() and 'unclosed' not in msg.lower()]
        self._compile_warning_count = len(warnings)
        self._compile_warnings_ignored = bool(warnings and self.ignore_export_warnings.get())
        if warnings and not self.ignore_export_warnings.get():
            warning_key = compile_warning_fingerprint('document-export', self.text(), warnings)
            if warning_key not in self._accepted_compile_warning_hashes:
                preview = '\n'.join(f'[{pid}] {message}' for pid, message in warnings[:8])
                if len(warnings) > 8:
                    preview += f'\n… and {len(warnings) - 8} more'
                question = (f'The document has {len(warnings)} non-fatal export warning(s):\n\n'
                            f'{preview}\n\nContinue compiling anyway?')
                if not messagebox.askyesno('Export warnings', question, parent=self):
                    self.pending_play = False
                    self.status.config(text='compile cancelled — export warnings not accepted')
                    return
                self._accepted_compile_warning_hashes.add(warning_key)
                self.store()
        if saved:
            if not self.path:
                self.pending_play = False
                self.status.config(text='Save the MML file before compiling the manually saved source')
                return
            compile_path = self.path
        else:
            compile_path = self._working_mml_path()
            if not compile_path:
                self.pending_play = False
                return
        self.console(); self.clear()
        box = export.find_emulator(self.cfg['dosbox'])
        if not box and not self.cfg['dosbox'] and sys.platform != 'win32':
            self.log(export.DOS_HELP); return
        self.log((f'checking precompiled cache with {export.find_mc(self.cfg["mc"])}' if use_cache else
                  f'compiling with {export.find_mc(self.cfg["mc"])}\nvia {box or "direct run"} ...'))
        self.busy = True; self.cbtn.state(['disabled']); self.status.config(text='compiling ...')
        args = dict(mc=self.cfg['mc'] or None, dosbox=self.cfg['dosbox'] or None, options=self.cfg['mc_options'] or '/C',
                    text=self.text(), encoding=self.enc, allow_invalid_loops=allow_invalid_loops)
        if use_cache:
            args['cache_root'] = self._cache_root_for_path(compile_path, self.cfg.get('cache_folder', ''))
        path = compile_path
        self.log(f'build source: {os.path.basename(path)} (original MML is not overwritten)')
        def work():
            try:
                compiler = export.compile_cached if use_cache else export.compile_full
                self.q.put(('done', compiler(path, **args)))
            except Exception as e:
                self.q.put(('error', e))
        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == 'seek_done':
                    self._seek_in_progress = False
                    if isinstance(val, (tuple, list)) and len(val) == 3:
                        self._last_absolute_clock, self._last_loop_clock, self._last_loop_count = map(int, val)
                        visible_ticks = self._slider_ticks_for_position(
                            self._last_absolute_clock, self._last_loop_clock, self._last_loop_count)
                        self._update_transport(visible_ticks, self._last_loop_count)
                    self.status.config(text=f'seek complete at pass {self._last_loop_count + 1}, tick {self._last_loop_clock}')
                    continue
                if kind == 'seek_error':
                    self._seek_in_progress = False
                    self.status.config(text=f'seek failed: {val}')
                    continue
                self.busy = False; self.cbtn.state(['!disabled'])
                if kind == 'error':
                    self.pending_play = False
                    self.log(f'error: {val}'); self.status.config(text='compile failed'); continue
                self._compiled(val)
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _highlight_compiler_errors(self, log):
        """Highlight physical MML lines named by MC.EXE diagnostics."""
        self.ed.tag_remove('compiler_error', '1.0', 'end')
        hits = []
        for match in re.finditer(r'[^\s()]+\.MML\((\d+)\)\s*:\s*Error\s*(\d+)', log or '', re.I):
            line = int(match.group(1))
            if line < 1:
                continue
            start, end = f'{line}.0', f'{line}.end'
            self.ed.tag_add('compiler_error', start, end)
            hits.append((line, match.group(2)))
        if hits:
            self.ed.tag_raise('compiler_error')
            self.ed.see(f'{hits[0][0]}.0')
        return hits

    def _compiled(self, r):
        self.clear()
        if getattr(self, '_compile_warnings_ignored', False):
            self.log(f'Ignored {self._compile_warning_count} non-fatal analysis warning(s); compiler errors remain active.')
        self.log(('CACHE HIT: MC.EXE skipped.\n' if getattr(r, 'cached', False) else '') +
                 (r.log.strip() or '(no compiler output)'))
        compiler_errors = self._highlight_compiler_errors(r.log)
        if compiler_errors:
            self.status.config(text=f'MC reported {len(compiler_errors)} error(s); source lines highlighted')
        if r.ok:
            self._last_compiled_file = next((p for p in r.made if os.path.splitext(p)[1].lower() in ('.m2', '.m')), None)
            self.log('\nOK  ->  ' + ', '.join(f'{p}  ({os.path.getsize(p)} bytes)' for p in r.made))
            bad = export.compare_lengths(self.doc, r.lengths) if r.lengths else []
            if r.lengths and not bad: self.log('simulator check: every part length matches the real compiler')
            for p, mcv, mine in bad: self.log(f'simulator check: part {p}: MC says {mcv}, simulator says {mine}')
            self.status.config(text='compiled: ' + ', '.join(os.path.basename(p) for p in r.made))
            if self.pending_play:
                self.pending_play = False
                playable = next((p for p in r.made if os.path.splitext(p)[1].lower() == '.m2'), None)
                if playable is None:
                    playable = next((p for p in r.made if os.path.splitext(p)[1].lower() == '.m'), None)
                if not playable:
                    messagebox.showerror('Built-in player', 'Compilation succeeded but did not produce an .M or .M2 file.')
                else:
                    try:
                        if not self.player.available:
                            self._probe_embedded_player()
                        self.player.play(playable)
                        self._player_paused = False
                        self.transport_pause_btn.configure(text='Ⅱ Pause')
                        self.status.config(text='playing: ' + os.path.basename(playable))
                        if self.scope_win is None: self.nb.select(self.scope)
                        self._update_player_resource_status(playing=True)
                    except Exception as exc:
                        self.player_label.configure(text='Player: unavailable', foreground='#cf222e')
                        messagebox.showerror('Built-in player', str(exc))
        else:
            self.pending_play = False
            self.status.config(text='compile failed')
            if 'DOS program' in r.log and messagebox.askyesno('DOS emulator needed', r.log + '\n\nLocate MS-DOS Player or DOSBox now?'):
                p = filedialog.askopenfilename(title='Select msdos.exe or DOSBox executable')
                if p: self.cfg['dosbox'] = p; self.store(); self.do_compile(saved=False)


if __name__ == '__main__':
    App(sys.argv[1] if len(sys.argv) > 1 else None).mainloop()
