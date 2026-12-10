"""Tkinter widgets: channel list (show/hide/solo) and a piano roll drawn from the simulator."""
import re, tkinter as tk
from dataclasses import dataclass
from tkinter import ttk

NOTE = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
BLACK = {1, 3, 6, 8, 10}
PALETTE = ['#e6194b', '#3cb44b', '#4363d8', '#f58231', '#911eb4', '#0aa3a3', '#b59b00', '#f032e6',
           '#00796b', '#9a6324', '#800000', '#3f51b5']
KINDS = {'A': 'FM 1', 'B': 'FM 2', 'C': 'FM 3', 'D': 'FM 4', 'E': 'FM 5', 'F': 'FM 6', 'G': 'SSG 1', 'H': 'SSG 2',
         'I': 'SSG 3', 'J': 'ADPCM', 'K': 'Rhythm', 'X': 'FM3 ext', 'Y': 'FM3 ext', 'Z': 'FM3 ext'}

# PMD guide: K/R definitions and direct OPNA Rhythm Sound Source controls.
# The display uses the six physical RSS lanes; individual K/R sample variants
# (open/closed hats, crash/ride, tom heights, snare 1/2) are named on each hit.
RHYTHM_INSTRUMENTS = (
    (1, 'bass', 'Kick / Bass Drum'),
    (2, 'snare', 'Snare Drum 1'),
    (4, 'tom', 'Low Tom'),
    (8, 'tom', 'Middle Tom'),
    (16, 'tom', 'High Tom'),
    (32, 'rim', 'Rim Shot'),
    (64, 'snare', 'Snare Drum 2'),
    (128, 'hat', 'Hi-Hat Closed'),
    (256, 'cymbal', 'Hi-Hat Open'),
    (512, 'cymbal', 'Crash Cymbal'),
    (1024, 'cymbal', 'Ride Cymbal'),
)
SHOT_INSTRUMENTS = {
    'b': ('bass', 'Kick / Bass Drum'),
    's': ('snare', 'Snare'),
    't': ('tom', 'Tom'),
    'h': ('hat', 'Hi-Hat'),
    'c': ('cymbal', 'Cymbal'),
    'i': ('rim', 'Rim Shot'),
}
RHYTHM_LANE_ORDER = ['bass', 'snare', 'tom', 'hat', 'cymbal', 'rim', 'rss-master', 'adpcm-b']
RHYTHM_LANE_LABELS = {
    'bass': 'Kick / Bass Drum', 'snare': 'Snare', 'tom': 'Tom',
    'hat': 'Hi-Hat', 'cymbal': 'Cymbal / Open Hat', 'rim': 'Rim Shot',
    'rss-master': 'RSS Master Volume', 'adpcm-b': 'ADPCM-B / J',
}


@dataclass
class DrumHit:
    part: str
    lane: str
    tick: object
    tok: object
    note: str
    dur: object = 0
    ctx: str = ''
    instrument: int = None
    pitch: int = None
    action: str = 'hit'       # hit | stop | volume | pan | master-volume
    value: object = None
    pan: str = None
    volume: object = None
    detail: str = ''


def part_kind(pid):
    return 'Rhythm pattern' if re.match(r'^R\d+$', pid) else KINDS.get(pid[0], 'Part')


def pitched(pid):
    return not re.match(r'^R\d+$', pid) and pid != 'K'


def rhythm_events(doc, hidden=()):
    """Return the K-part R-pattern calls (kept for clip/timing inspection)."""
    if 'K' in hidden or 'K' not in doc.results:
        return []
    return [rec for rec in doc.results['K'].log
            if rec.tok.kind == 'cmd' and re.fullmatch(r'R\d+', rec.tok.text)]


def _instrument_names(value):
    """Decode an R-part @n bitmask into per-RSS-lane sound descriptions.

    Multiple variants that share one physical RSS channel are represented by
    one hit on that lane.  The PMD guide notes that the lowest variant is the
    SSG voice and the highest variant determines the RSS pan for tom/cymbal
    groups, so both are kept in the event detail.
    """
    if value is None:
        return []
    value = int(value)
    grouped = {}
    for bit, lane, label in RHYTHM_INSTRUMENTS:
        if value & bit:
            grouped.setdefault(lane, []).append((bit, label))
    hits = []
    for lane, variants in grouped.items():
        variants.sort(key=lambda item: item[0])
        _bit, label = variants[0]
        detail = ''
        if len(variants) > 1:
            names = ' + '.join(name for _b, name in variants)
            detail = f'combined @ mask: {names}; SSG voice: {variants[0][1]}, RSS pan source: {variants[-1][1]}'
            label = names
        hits.append((lane, label, detail))
    known = sum(bit for bit, _lane, _label in RHYTHM_INSTRUMENTS)
    extra = value & ~known
    if extra:
        hits.append((f'unknown:{extra}', f'Other rhythm ({extra})', f'Unknown rhythm mask bits: {extra}'))
    if not hits:
        hits.append((f'unknown:{value}', f'Unmapped rhythm (@{value})', f'Unmapped rhythm value @{value}'))
    return hits


def _parse_rss_command(tok):
    """Decode a guide-documented OPNA RSS command token.

    Returns (kind, lane, value), where kind is hit/stop/pan/volume/master-volume.
    RSS trigger commands are pending until the next note or rest.
    """
    text = tok.text
    m = re.fullmatch(r'\\([bsthci])([pP]?)', text, re.IGNORECASE)
    if m:
        lane, _label = SHOT_INSTRUMENTS[m.group(1).lower()]
        return ('stop' if m.group(2) else 'hit', lane, None)
    m = re.fullmatch(r'\\([rlm])([bsthci])', text, re.IGNORECASE)
    if m:
        lane, _label = SHOT_INSTRUMENTS[m.group(2).lower()]
        return ('pan', lane, {'l': 'L', 'm': 'C', 'r': 'R'}[m.group(1).lower()])
    m = re.fullmatch(r'\\v([bsthci])([+-]?\d+)', text, re.IGNORECASE)
    if m:
        lane, _label = SHOT_INSTRUMENTS[m.group(1).lower()]
        return ('volume', lane, m.group(2))
    m = re.fullmatch(r'\\V([+-]?\d+)', text)
    if m:
        return ('master-volume', 'rss-master', m.group(1))
    return None


def _rss_events(result, part, offset=0, prefix='', macros=None):
    """Expand RSS commands in a part, respecting 'next note/rest' triggering."""
    out = []
    pending = []
    macros = macros or {}
    pan_state = {entry[0]: None for entry in SHOT_INSTRUMENTS.values()}
    volume_state = {}
    master_volume = 48  # documented PMD driver default

    for rec in result.log:
        command_tokens = []
        if rec.tok.kind == 'shot':
            command_tokens = [rec.tok]
        elif rec.tok.kind == 'macro':
            # PMD macros commonly package RSS commands (e.g. !h \h\cp).
            # Expand only their zero-time RSS commands for the drum display;
            # the simulator still owns the actual musical timing.
            command_tokens = [t for t in macros.get(rec.tok.text[1:], ()) if t.kind == 'shot']

        for command_tok in command_tokens:
            parsed = _parse_rss_command(command_tok)
            if not parsed:
                continue
            action, lane, value = parsed
            source_detail = (f'macro {rec.tok.text} expands to {command_tok.text}; '
                             if rec.tok.kind == 'macro' else '')
            if action in ('hit', 'stop'):
                pending.append((action, lane, rec, source_detail))
            elif action == 'pan':
                pan_state[lane] = value
                out.append(DrumHit(part, lane, offset + rec.tick, rec.tok,
                                   f'Pan {value}', 0, rec.ctx, action='pan', value=value,
                                   pan=value, volume=volume_state.get(lane), detail=source_detail))
            elif action == 'volume':
                if isinstance(value, str) and value[:1] in '+-':
                    base = volume_state.get(lane)
                    resolved = (base + int(value)) if base is not None else value
                else:
                    resolved = int(value)
                volume_state[lane] = resolved if isinstance(resolved, int) else None
                out.append(DrumHit(part, lane, offset + rec.tick, rec.tok,
                                   f'Volume {value}', 0, rec.ctx, action='volume', value=value,
                                   pan=pan_state.get(lane), volume=resolved, detail=source_detail))
            elif action == 'master-volume':
                if value[:1] in '+-':
                    master_volume += int(value)
                else:
                    master_volume = int(value)
                out.append(DrumHit(part, 'rss-master', offset + rec.tick, rec.tok,
                                   f'RSS master volume {master_volume}', 0, rec.ctx,
                                   action='master-volume', value=master_volume, detail=source_detail))

        if command_tokens:
            continue
        if rec.tok.kind not in ('note', 'rest') or not pending:
            continue
        for action, lane, source, source_detail in pending:
            label = SHOT_INSTRUMENTS[next(k for k, v in SHOT_INSTRUMENTS.items() if v[0] == lane)][1]
            note = f'Stop {label}' if action == 'stop' else label
            out.append(DrumHit(part, lane, offset + rec.tick, source.tok, note, 0,
                               source.ctx or rec.ctx, action=action,
                               pan=pan_state.get(lane), volume=volume_state.get(lane),
                               detail=source_detail + f'triggered by next {rec.tok.kind} {rec.tok.text}'))
        pending.clear()
    return out


def drum_events(doc, hidden=()):
    """Expand PMD K/R drums and all RSS hits/controls onto named drum lanes.

    K/R @ masks are expanded into named sample hits.  Direct RSS triggers are
    queued until the next note/rest, while pan and volume commands appear as
    automation markers.  R definitions are projected at each K invocation.
    """
    hidden = set(hidden)
    out = []

    # RSS commands are legal in ordinary parts and in R-pattern definitions.
    # Direct ordinary parts keep their own timeline.
    for part, result in doc.results.items():
        if re.fullmatch(r'R\d+', part) or part in hidden or part == 'K':
            continue
        out.extend(_rss_events(result, part, macros=doc.macros))

    # K schedules R0, R1, ... .  Expand pattern notes and its RSS commands for
    # every scheduled invocation so loops and repeated calls line up correctly.
    if 'K' not in hidden and 'K' in doc.results:
        for call in doc.results['K'].log:
            if call.tok.kind != 'cmd':
                continue
            match = re.fullmatch(r'R(\d+)', call.tok.text)
            if not match:
                continue
            pattern = 'R' + match.group(1)
            if pattern in hidden:
                continue
            result = doc.results.get(pattern)
            if result is None:
                continue
            out.extend(_rss_events(result, pattern, offset=call.tick,
                                   prefix=f'{call.ctx}{pattern} ', macros=doc.macros))
            for rec in result.log:
                if rec.tok.kind == 'note' and rec.dur > 0:
                    ctx = f'{call.ctx}{pattern} {rec.ctx}'.strip()
                    for lane, label, detail in _instrument_names(rec.instrument):
                        out.append(DrumHit(pattern, lane, call.tick + rec.tick, rec.tok,
                                           label, rec.dur, ctx, rec.instrument, detail=detail))

    # PMD J is the separate ADPCM-B sample channel. Render its note-on events
    # as sample-trigger blocks in their own lane, not as pitched keyboard notes.
    if 'J' not in hidden and 'J' in doc.results:
        for rec in doc.results['J'].log:
            if rec.tok.kind != 'note' or rec.dur <= 0:
                continue
            sample = rec.instrument
            sample_label = f'ADPCM sample @{sample}' if sample is not None else 'ADPCM sample'
            pitch_label = ''
            if rec.pitch is not None:
                pitch_label = f'J note pitch {rec.pitch}'
            detail = ', '.join(x for x in (pitch_label, f'duration {rec.dur} ticks') if x)
            out.append(DrumHit('J', 'adpcm-b', rec.tick, rec.tok, sample_label,
                                rec.dur, rec.ctx, sample, rec.pitch, action='adpcm', detail=detail))

    lane_order = {lane: i for i, lane in enumerate(RHYTHM_LANE_ORDER)}
    out.sort(key=lambda hit: (hit.tick, lane_order.get(hit.lane, 999),
                              {'pan': 0, 'volume': 1, 'master-volume': 1, 'stop': 2, 'hit': 3}.get(hit.action, 4),
                              hit.part))
    return out


def blend(hexcol, k):
    r, g, b = (int(hexcol[i:i + 2], 16) for i in (1, 3, 5))
    f = lambda c: int(c + (255 - c) * k)
    return '#%02x%02x%02x' % (f(r), f(g), f(b))


def darker(hexcol, k=.65):
    r, g, b = (int(hexcol[i:i + 2], 16) for i in (1, 3, 5))
    return '#%02x%02x%02x' % (int(r * k), int(g * k), int(b * k))


class ChannelPanel(ttk.Frame):
    """Part list with independent visibility and native-audio mute/solo controls.

    Normal click selects. Click the first column to show/hide. Ctrl+left-click
    toggles audio mute; Ctrl+Shift+left-click solos (or clears solo) the row.
    """
    def __init__(self, master, on_change, on_select, on_audio_change=None):
        super().__init__(master)
        self.on_change, self.on_select = on_change, on_select
        self.on_audio_change = on_audio_change or (lambda muted, solo: None)
        self.hidden, self.colors, self.selected = set(), {}, None
        self.audio_muted = set()
        self.audio_solo = None
        ttk.Label(self, text='Channels', font=('TkDefaultFont', 10, 'bold')).pack(anchor='w', padx=4, pady=(4, 2))
        self.tree = ttk.Treeview(self, columns=('show', 'part', 'kind', 'bars', 'audio'),
                                 show='headings', height=14, selectmode='browse')
        for c, t, w in (('show', '', 28), ('part', 'Part', 44), ('kind', 'Type', 88),
                        ('bars', 'Bars', 52), ('audio', 'Audio', 54)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor='w' if c in ('part', 'kind') else 'center', stretch=False)
        self.tree.pack(fill='both', expand=True, padx=4)
        row = ttk.Frame(self); row.pack(fill='x', padx=4, pady=4)
        for t, f in (('All', self.show_all), ('View solo', self.solo), ('Hide', self.hide_sel),
                     ('Audio reset', self.reset_audio)):
            ttk.Button(row, text=t, width=9 if t == 'Audio reset' else 7, command=f).pack(side='left', padx=1)
        ttk.Label(self, text='Ctrl+click: mute  |  Ctrl+Shift+click: solo',
                  foreground='#666666').pack(anchor='w', padx=5, pady=(0, 4))
        self.tree.bind('<Button-1>', self._click)
        self.tree.bind('<<TreeviewSelect>>', self._select)

    def set_parts(self, parts):
        """parts: list of (pid, kind, bars)."""
        sel = self.selected
        ids = [p[0] for p in parts]
        old_audio_state = (frozenset(self.audio_muted), self.audio_solo)
        self.audio_muted.intersection_update(ids)
        if self.audio_solo not in ids:
            self.audio_solo = None
        self.tree.delete(*self.tree.get_children())
        self.colors = {}
        for i, (pid, kind, bars) in enumerate(parts):
            col = PALETTE[i % len(PALETTE)]; self.colors[pid] = col
            self.tree.tag_configure(pid, foreground=darker(col, .85))
            audio = 'SOLO' if self.audio_solo == pid else ('MUTE' if pid in self.audio_muted else 'ON')
            self.tree.insert('', 'end', iid=pid, tags=(pid,),
                             values=('☑' if pid not in self.hidden else '☐', pid, kind, f'{bars:.2f}', audio))
        if sel in ids:
            self.tree.selection_set(sel)
        if old_audio_state != (frozenset(self.audio_muted), self.audio_solo):
            self._refresh_audio()

    def _refresh_boxes(self):
        for iid in self.tree.get_children():
            self.tree.set(iid, 'show', '☐' if iid in self.hidden else '☑')

    def audio_state(self, pid):
        if self.audio_solo == pid:
            return 'SOLO'
        if self.audio_solo is not None and self.audio_solo != pid:
            return 'CUT'
        return 'MUTE' if pid in self.audio_muted else 'ON'

    def toggle_audio(self, pid, solo=False):
        """Public mute/solo action shared by the channel list and oscilloscope badges."""
        if not pid:
            return
        if solo:
            if self.audio_solo == pid:
                self.audio_solo = None
            else:
                self.audio_solo = pid
                self.audio_muted.discard(pid)
        else:
            # Clicking a CUT badge exits the previous solo first, then mutes the chosen part.
            if self.audio_solo is not None and self.audio_solo != pid:
                self.audio_solo = None
            if pid in self.audio_muted:
                self.audio_muted.remove(pid)
            else:
                self.audio_muted.add(pid)
            if self.audio_solo == pid:
                self.audio_solo = None
        self._refresh_audio()

    def _refresh_audio(self):
        for iid in self.tree.get_children():
            self.tree.set(iid, 'audio', self.audio_state(iid))
        self.on_audio_change(set(self.audio_muted), self.audio_solo)

    def _click(self, e):
        if self.tree.identify_region(e.x, e.y) != 'cell':
            return
        iid = self.tree.identify_row(e.y)
        col = self.tree.identify_column(e.x)
        if not iid:
            return
        # Preserve the checkbox's independent show/hide action. Ctrl-click any
        # other cell in the row controls actual OPNA audio masking.
        if (e.state & 0x4) and col != '#1':
            self.selected = iid
            self.tree.selection_set(iid)
            self.tree.focus(iid)
            self.on_select(iid)
            self.toggle_audio(iid, solo=bool(e.state & 0x1))
            return 'break'
        if col == '#1':
            self.hidden ^= {iid}; self._refresh_boxes(); self.on_change(); return 'break'

    def _select(self, _):
        s = self.tree.selection()
        self.selected = s[0] if s else None
        self.on_select(self.selected)

    def show_all(self): self.hidden.clear(); self._refresh_boxes(); self.on_change()

    def solo(self):
        """Solo the selected row visually in the piano roll (not the audio mix)."""
        if self.selected:
            self.hidden = {i for i in self.tree.get_children() if i != self.selected}
            self._refresh_boxes(); self.on_change()

    def hide_sel(self):
        if self.selected: self.hidden.add(self.selected); self._refresh_boxes(); self.on_change()

    def reset_audio(self):
        self.audio_muted.clear(); self.audio_solo = None; self._refresh_audio()


import bisect


class PianoRoll(ttk.Frame):
    KEYW, RULER, DEFAULT_DRUM_H = 122, 20, 22

    def __init__(self, master, on_note=None, on_edit=None, source_provider=None):
        super().__init__(master)
        self.on_note, self.on_edit, self.source_provider = on_note, on_edit, source_provider
        self.doc, self.colors = None, {}
        self.hidden, self.selected, self.items = set(), None, {}
        self.cursor_tick = None
        self.play_idx, self.part_span, self.ref_part, self._starts = {}, {}, None, {}
        self.play_clock, self._active, self._play_x = None, {}, None
        self.follow = tk.BooleanVar(value=True)
        self.drum_height = tk.IntVar(value=self.DEFAULT_DRUM_H)
        self.tool = tk.StringVar(value='Draw')
        self.snap = tk.StringVar(value='1/16')
        self.note_length = tk.StringVar(value='1/8')
        self.view_mode = tk.StringVar(value='Piano Roll')
        self.edit_status = tk.StringVar(value='Select an FM/SSG channel to enter notes.')
        self._edit_events = []
        self._event_items = {}
        self._drag = None
        self._preview_item = None
        self._editable_reason = ''
        self._pitch_low, self._pitch_high, self._pitch_height = 48, 72, 11
        bar = ttk.Frame(self); bar.pack(fill='x')
        self.zx = tk.DoubleVar(value=1.0); self.zy = tk.IntVar(value=11)
        ttk.Label(bar, text='Time zoom').pack(side='left', padx=(6, 2))
        ttk.Scale(bar, from_=0.15, to=6, variable=self.zx, length=120, command=lambda _: self._zoom()).pack(side='left')
        ttk.Label(bar, text='Row height').pack(side='left', padx=(10, 2))
        ttk.Scale(bar, from_=6, to=20, variable=self.zy, length=80, command=lambda _: self._zoom()).pack(side='left')
        ttk.Checkbutton(bar, text='Follow playback', variable=self.follow).pack(side='left', padx=(10, 0))
        ttk.Separator(bar, orient='vertical').pack(side='left', fill='y', padx=6)
        ttk.Label(bar, text='Tool').pack(side='left')
        tool_box = ttk.Combobox(bar, textvariable=self.tool, values=('Draw', 'Select', 'Paint', 'Erase'),
                                state='readonly', width=7)
        tool_box.pack(side='left', padx=3)
        tool_box.bind('<<ComboboxSelected>>', lambda _e: self._tool_changed())
        ttk.Label(bar, text='Snap').pack(side='left')
        snap_box = ttk.Combobox(bar, textvariable=self.snap,
                                values=('1/4', '1/8', '1/16', '1/32', '1/64', 'Off'),
                                state='readonly', width=6)
        snap_box.pack(side='left', padx=3)
        ttk.Label(bar, text='Length').pack(side='left')
        ttk.Combobox(bar, textvariable=self.note_length,
                     values=('1/1', '1/2', '1/4', '1/8', '1/16', '1/32', '1/64'),
                     state='readonly', width=6).pack(side='left', padx=3)
        ttk.Label(bar, text='View').pack(side='left')
        view_box = ttk.Combobox(bar, textvariable=self.view_mode,
                                values=('Piano Roll', 'Track View'), state='readonly', width=10)
        view_box.pack(side='left', padx=3)
        view_box.bind('<<ComboboxSelected>>', self._view_changed)
        ttk.Label(bar, text='Drum row height').pack(side='left', padx=(8, 2))
        ttk.Scale(bar, from_=12, to=42, variable=self.drum_height, length=100,
                  command=lambda _v: self._zoom()).pack(side='left')
        self.info = tk.StringVar(value='Draw: click/drag empty grid · drag notes to move · drag right edge to resize · right-click to delete')
        ttk.Label(bar, textvariable=self.info).pack(side='left', padx=8)
        ttk.Label(self, textvariable=self.edit_status, anchor='w', foreground='#526579', padding=(7, 2)).pack(fill='x')
        g = ttk.Frame(self); g.pack(fill='both', expand=True)
        g.columnconfigure(1, weight=1); g.rowconfigure(1, weight=1)
        self.ruler = tk.Canvas(g, height=self.RULER, bg='#eeeeee', highlightthickness=0)
        self.keys = tk.Canvas(g, width=self.KEYW, bg='white', highlightthickness=0)
        self.cv = tk.Canvas(g, bg='white', highlightthickness=0)
        self.vs = ttk.Scrollbar(g, orient='vertical', command=self._yview)
        self.hs = ttk.Scrollbar(g, orient='horizontal', command=self._xview)
        self.ruler.grid(row=0, column=1, sticky='ew'); self.keys.grid(row=1, column=0, sticky='ns')
        self.cv.grid(row=1, column=1, sticky='nsew'); self.vs.grid(row=1, column=2, sticky='ns'); self.hs.grid(row=2, column=1, sticky='ew')
        self.cv.configure(xscrollcommand=self.hs.set, yscrollcommand=self.vs.set)
        self.cv.bind('<MouseWheel>', self._wheel); self.cv.bind('<Button-4>', self._wheel); self.cv.bind('<Button-5>', self._wheel)
        self._resize_draw_job = None
        self.cv.bind('<Configure>', self._on_canvas_configure)
        self.cv.bind('<Destroy>', self._on_canvas_destroy, add='+')
        self.cv.bind('<ButtonPress-1>', self._pointer_down)
        self.cv.bind('<B1-Motion>', self._pointer_move)
        self.cv.bind('<ButtonRelease-1>', self._pointer_up)
        self.cv.bind('<Button-3>', self._right_click)
        self.cv.bind('<Delete>', self._delete_selected)
        self.cv.bind('<BackSpace>', self._delete_selected)
        self.cv.bind('<Enter>', lambda _e: self.cv.focus_set(), add='+')
        self._job = None
        self._recenter = True

    # --- scrolling
    def _on_canvas_configure(self, _event=None):
        """Debounce expensive note-grid rebuilds during interactive window resizing."""
        if self._resize_draw_job is not None:
            try:
                self.after_cancel(self._resize_draw_job)
            except tk.TclError:
                pass
        self._resize_draw_job = self.after(120, self._finish_canvas_resize)

    def _finish_canvas_resize(self):
        self._resize_draw_job = None
        self.draw()

    def _on_canvas_destroy(self, event=None):
        if event is not None and event.widget is not self.cv:
            return
        for attr in ('_resize_draw_job', '_job'):
            job = getattr(self, attr, None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
                setattr(self, attr, None)

    def _xview(self, *a):
        self.cv.xview(*a); self.ruler.xview(*a)

    def _yview(self, *a):
        self.cv.yview(*a); self.keys.yview(*a)

    def _wheel(self, e):
        d = 1 if (getattr(e, 'num', 0) == 5 or getattr(e, 'delta', 0) < 0) else -1
        if e.state & 0x4:
            self.zx.set(max(.15, min(6, self.zx.get() * (1 / 1.15 if d > 0 else 1.15)))); self._zoom()
        elif e.state & 0x1:
            self._xview('scroll', d * 3, 'units')
        else:
            self._yview('scroll', d * 3, 'units')
        return 'break'

    def _zoom(self):
        if self._job: self.after_cancel(self._job)
        self._job = self.after(40, self.draw)

    # --- data
    def set_data(self, doc, colors, hidden, selected, recenter=False):
        self.doc, self.colors, self.hidden, self.selected = doc, colors, set(hidden), selected
        self._recenter = self._recenter or recenter
        self._update_edit_status()
        self.draw()

    def draw(self):
        cv, doc = self.cv, self.doc
        cv.delete('all'); self.keys.delete('all'); self.ruler.delete('all'); self.items = {}
        self.play_idx, self.part_span, self._active, self._play_x = {}, {}, {}, None
        if not doc: return
        zx, zy = self.zx.get(), int(self.zy.get())
        notes, cap = [], 40000
        loops = []
        for pid, r in doc.results.items():
            if (not pitched(pid) and pid != 'K') or pid in self.hidden:
                continue
            if r.loop_tick is not None: loops.append((pid, r.loop_tick))
            if not pitched(pid) or pid == 'J':
                continue
            for rec in r.log:
                if rec.tok.kind == 'note' and rec.pitch is not None and rec.dur > 0:
                    notes.append((pid, rec))
                    if len(notes) >= cap: break
        drums = drum_events(doc, self.hidden)
        drum_lanes = []
        seen_lanes = {hit.lane for hit in drums}
        if 'J' in doc.results and 'J' not in self.hidden:
            seen_lanes.add('adpcm-b')
        drum_lanes = [(lane, RHYTHM_LANE_LABELS.get(lane, lane))
                      for lane in RHYTHM_LANE_ORDER if lane in seen_lanes]
        for lane in sorted(seen_lanes - set(RHYTHM_LANE_ORDER)):
            drum_lanes.append((lane, RHYTHM_LANE_LABELS.get(lane, lane)))
        # Hidden channels are omitted from drawing, not from the song clock. Keep their
        # spans in the ruler calculation so hiding K (the longest track in Plain Asia)
        # cannot shorten the timeline or make the playhead lose its global loop anchor.
        timeline_parts = [p for p in doc.results if pitched(p) or p == 'K']
        visible_parts = [p for p in timeline_parts if p not in self.hidden]
        total = max([float(doc.results[p].ticks) for p in timeline_parts] or [doc.bar_ticks])
        B = doc.bar_ticks
        W = max(int(total * zx) + 40, 400)
        # Fill the visible canvas: a short song or a tall window must not leave a blank area
        # to the right of / below the grid.
        view_w = self.cv.winfo_width()
        if view_w > 100:
            W = max(W, view_w)
        if self.view_mode.get() == 'Track View':
            self._draw_track_view(doc, notes, drums, total, W, zx, B)
            return
        # Keep the full MIDI-like pitch domain available for note entry. A
        # range derived only from existing notes made it impossible to draw
        # outside the current composition's pitch extremes. Vertical scrolling
        # now exposes all PMD note pitches (0..127), while initial recentering
        # keeps the existing music in view.
        lo, hi = 0, 127
        show_drums = (bool(drums) or ('K' in doc.results and 'K' not in self.hidden)
                      or ('J' in doc.results and 'J' not in self.hidden))
        if show_drums and not drum_lanes:
            drum_lanes = [('empty', 'Drums (no hits)')]
        drum_row_h = int(self.drum_height.get())
        drum_h = len(drum_lanes) * drum_row_h if show_drums else 0
        view_h = self.cv.winfo_height()
        if view_h > 100 and (hi - lo + 1) * zy + drum_h < view_h:
            # the whole 0..127 pitch range is shorter than the window: grow the rows to fill it
            zy = max(zy, -(-(view_h - drum_h) // (hi - lo + 1)))
        self._pitch_low, self._pitch_high, self._pitch_height = lo, hi, zy
        pitch_h = (hi - lo + 1) * zy
        H = pitch_h + drum_h
        cv.configure(scrollregion=(0, 0, W, H)); self.ruler.configure(scrollregion=(0, 0, W, self.RULER))
        self.keys.configure(scrollregion=(0, 0, self.KEYW, H))
        for p in range(lo, hi + 1):
            y = (hi - p) * zy
            blk = p % 12 in BLACK
            cv.create_rectangle(0, y, W, y + zy, fill='#f1f1f1' if blk else 'white', outline='#e4e4e4')
            self.keys.create_rectangle(0, y, self.KEYW, y + zy, fill='#2b2b2b' if blk else 'white', outline='#999')
            if p % 12 == 0:
                cv.create_line(0, y + zy, W, y + zy, fill='#b8b8b8')
                self.keys.create_text(self.KEYW - 4, y + zy / 2, text=f'C{p // 12}', anchor='e', font=('TkDefaultFont', 8))
        lane_y = {}
        if drum_h:
            for i, (lane, label) in enumerate(drum_lanes):
                y0 = pitch_h + i * drum_row_h
                y1 = y0 + drum_row_h
                lane_y[lane] = y0
                bg = '#f4f1e8' if i % 2 == 0 else '#eee9dc'
                cv.create_rectangle(0, y0, W, y1, fill=bg, outline='#d3c9b7')
                self.keys.create_rectangle(0, y0, self.KEYW, y1,
                                           fill='#e5dcc8' if i % 2 == 0 else '#ddd2bd', outline='#c9c1ad')
                self.keys.create_text(self.KEYW - 7, y0 + drum_row_h / 2, text=label,
                                      anchor='e', font=('TkDefaultFont', 8, 'bold'))
        beat = doc.zen / 4
        if beat * zx >= 7:
            t = 0.0
            while t * zx <= W:
                cv.create_line(t * zx, 0, t * zx, H, fill='#ececec'); t += beat
        nb, step = max(int(total // B) + 2, int(W / max(1.0, B * zx)) + 1), 1
        while B * zx * step < 30: step *= 2
        for b in range(0, nb):
            x = b * B * zx
            cv.create_line(x, 0, x, H, fill='#9a9a9a')
            if b % step == 0:
                self.ruler.create_text(x + 3, self.RULER / 2, text=str(b + 1), anchor='w', font=('TkDefaultFont', 8))
                self.ruler.create_line(x, 0, x, self.RULER, fill='#888')
        # Keep playback spans for hidden parts too: visibility is only a drawing filter.
        for pid in timeline_parts:
            r = doc.results[pid]
            inf = (float(r.inf_start), float(r.inf_len)) if r.inf_start is not None else None
            self.part_span[pid] = (None if r.loop_tick is None else float(r.loop_tick), float(r.ticks), inf)
        # The playhead follows the longest part that keeps looping (an L marker or an infinite
        # [ ] loop); hidden parts still participate in this choice because they still play.
        self.ref_part = self._choose_reference_part(self.part_span)
        for pid, t in loops:
            x = float(t) * zx
            cv.create_line(x, 0, x, H, fill=self.colors.get(pid, '#c00'), dash=(5, 3), width=2)
        self._edit_events = []
        self._event_items = {}
        macro_positions = set()
        if self.selected and self.doc:
            for line in self.doc.lines:
                if line.kind == 'part' and self.selected in line.block.ids:
                    macro_positions.update((tok.line, tok.col) for tok in line.block.tokens
                                           if tok.kind == 'macro')
        for pid, rec in notes:
            col = self.colors.get(pid, '#4363d8')
            fill = col if (self.selected in (None, pid)) else blend(col, .65)
            x0, x1 = float(rec.tick) * zx, float(rec.tick + rec.dur) * zx
            y0 = (hi - rec.pitch) * zy
            is_edit_target = (pid == self.selected and pid in 'ABCDEFGHI' and
                              (rec.tok.line, rec.tok.col) not in macro_positions)
            is_macro_note = pid == self.selected and (rec.tok.line, rec.tok.col) in macro_positions
            outline = '#d97706' if is_macro_note else ('#222222' if is_edit_target else darker(col))
            width = 2 if (is_edit_target or is_macro_note) else 1
            it = cv.create_rectangle(x0, y0 + 1, max(x1 - 1, x0 + 2), y0 + zy - 1,
                                     fill=fill, outline=outline, width=width, tags=('note',))
            self.items[it] = (pid, rec)
            if is_edit_target:
                event = {'start': float(rec.tick), 'pitch': int(rec.pitch),
                         'duration': float(rec.dur), 'source': rec}
                self._edit_events.append(event)
                self._event_items[it] = event
            self.play_idx.setdefault(pid, []).append((float(rec.tick), float(rec.tick + rec.dur), it, rec))
        lane_index = {lane: i for i, (lane, _label) in enumerate(drum_lanes)}
        for hit in drums:
            if hit.lane not in lane_index:
                continue
            y0 = pitch_h + lane_index[hit.lane] * drum_row_h
            col = self.colors.get(hit.part, self.colors.get('K', '#b36b24'))
            fill = col if self.selected in (None, hit.part, 'K') else blend(col, .65)
            x0 = float(hit.tick) * zx
            cy = y0 + drum_row_h / 2
            if hit.action == 'stop':
                # A p-suffixed RSS command cuts the currently sounding drum
                # on the next note/rest; use a clear X marker.
                r = 5
                cv.create_line(x0-r, cy-r, x0+r, cy+r, fill='#b00020', width=2)
                it = cv.create_line(x0-r, cy+r, x0+r, cy-r, fill='#b00020', width=2,
                                    tags=('note', 'drum'))
            elif hit.action in ('pan', 'volume', 'master-volume'):
                label = (str(hit.value) if hit.action == 'pan' else
                         f'V{hit.value}' if hit.action == 'volume' else f'RSS V{hit.value}')
                width = max(16, min(70, 7 * len(label) + 8))
                fill_marker = '#e8eef7' if hit.action == 'pan' else '#fff0d6'
                cv.create_rectangle(x0, y0 + 4, x0 + width, y0 + drum_row_h - 4,
                                     fill=fill_marker, outline=darker(col))
                it = cv.create_text(x0 + width / 2, cy, text=label, fill='#333333',
                                    font=('TkDefaultFont', 7, 'bold'), tags=('note', 'drum'))
            else:
                # R-note lengths are spacing until the next hit; J/ADPCM-B
                # notes are sample triggers and are shown in their own lane.
                # sustained keyboard gate. Show an onset marker and a short
                # name label when zoom permits.
                width = max(8, min(24, float(hit.dur) * zx * .35 if hit.dur else 10))
                it = cv.create_rectangle(x0, y0 + 3, x0 + width, y0 + drum_row_h - 3,
                                         fill=fill, outline=darker(col), tags=('note', 'drum'))
                # Compact codes make the actual sound visible even when a row
                # contains several variants (e.g. low/mid/high tom or crash/ride).
                if hit.action == 'adpcm':
                    short = f'@{hit.instrument}' if hit.instrument is not None else 'PCM'
                elif ' + ' in hit.note:
                    short = 'MIX'
                else:
                    short = {
                        'Kick / Bass Drum': 'BD', 'Snare Drum 1': 'SN1', 'Snare Drum 2': 'SN2',
                        'Low Tom': 'LT', 'Middle Tom': 'MT', 'High Tom': 'HT', 'Rim Shot': 'RIM',
                        'Hi-Hat Closed': 'HC', 'Hi-Hat Open': 'HO', 'Crash Cymbal': 'CR',
                        'Ride Cymbal': 'RD', 'Snare': 'SN', 'Tom': 'TOM', 'Hi-Hat': 'HH',
                        'Cymbal': 'CYM',
                    }.get(hit.note, hit.note[:4].upper())
                if zx >= .75:
                    cv.create_text(x0 + 2, cy, text=short, anchor='w', fill='white',
                                   font=('TkDefaultFont', 6, 'bold'))
            self.items[it] = (hit.part, hit)
            if hit.action not in ('stop', 'pan', 'volume', 'master-volume'):
                clock_part = 'K' if re.fullmatch(r'R\d+', hit.part) else hit.part
                if clock_part not in self.part_span:
                    clock_part = hit.part
                if clock_part in self.part_span:
                    self.play_idx.setdefault(clock_part, []).append(
                        (float(hit.tick), float(hit.tick) + max(4.0, min(float(hit.dur or 0), 12.0)), it, hit))
        if len(notes) >= cap:
            self.info.set(f'showing first {cap} notes')
        if self._recenter and notes and self.cv.winfo_height() > 60:     # open centred on the music
            mid = sorted(r.pitch for _, r in notes)[len(notes) // 2]
            self._yview('moveto', max(0.0, ((hi - mid) * zy - self.cv.winfo_height() / 2) / H))
            self._recenter = False
        for lst in self.play_idx.values():
            lst.sort(key=lambda e: e[0])
        self._starts = {pid: [e[0] for e in lst] for pid, lst in self.play_idx.items()}
        self._draw_cursor()
        if self.play_clock is not None:
            self.set_play_clock(self.play_clock)

    def _snap_ticks(self):
        if not self.doc:
            return 1
        value = self.snap.get()
        if value == 'Off':
            return 1
        try:
            denominator = int(value.split('/')[1])
            return max(1, int(round(self.doc.zen / denominator)))
        except Exception:
            return max(1, int(self.doc.zen / 16))

    def _default_note_ticks(self):
        if not self.doc:
            return 6
        try:
            denominator = int(self.note_length.get().split('/')[1])
            return max(1, int(round(self.doc.zen / denominator)))
        except Exception:
            return max(1, int(self.doc.zen / 8))

    def _snap_tick(self, tick):
        step = self._snap_ticks()
        return max(0, int(round(float(tick) / step)) * step)

    def _view_changed(self, _event=None):
        self._update_edit_status()
        self.draw()

    def _update_edit_status(self):
        if self.view_mode.get() == 'Track View':
            self._editable_reason = 'Track View is a read-only arrangement overview; switch to Piano Roll to edit notes.'
        elif not self.selected:
            self._editable_reason = 'Select an FM/SSG channel to enter notes.'
        elif self.selected not in 'ABCDEF GHI'.replace(' ', ''):
            self._editable_reason = 'Piano-roll note input currently targets pitched FM/SSG parts; rhythm and ADPCM lanes remain visible but read-only.'
        elif self.doc is None or self.source_provider is None:
            self._editable_reason = 'MML source is unavailable; note editing is disabled.'
        else:
            try:
                from .pianoedit import inspect_editable_part
                snapshot = inspect_editable_part(self.doc, self.source_provider(), self.selected)
                self._editable_reason = ('Editable: changes are written back to MML as one undoable operation.' +
                                         (' Macro notes remain protected and their source calls are preserved.' if snapshot.requires_macro_preserve else ''))
            except Exception as exc:
                self._editable_reason = str(exc)
        self.edit_status.set(self._editable_reason)

    def _tool_changed(self):
        self.info.set({'Draw': 'Draw: click/drag empty grid · drag notes to move · drag right edge to resize',
                       'Select': 'Select: click notes · drag to move · drag the right edge to resize',
                       'Paint': 'Paint: drag horizontally to enter repeated notes',
                       'Erase': 'Erase: click notes to delete'} .get(self.tool.get(), ''))

    def _can_edit(self):
        return bool(self.view_mode.get() == 'Piano Roll' and self.selected and
                    self.selected in 'ABCDEFGHI' and self._editable_reason.startswith('Editable:'))

    def _point_to_tick_pitch(self, event):
        x = self.cv.canvasx(event.x)
        y = self.cv.canvasy(event.y)
        tick = self._snap_tick(x / max(.001, self.zx.get()))
        pitch = self._pitch_high - int(y // max(1, self._pitch_height))
        return tick, max(0, min(127, pitch)), x, y

    def _pointer_down(self, event):
        self.cv.focus_set()
        item = self._note_item_at(event)
        if not self._can_edit() or self.view_mode.get() != 'Piano Roll':
            if item is not None:
                self._click_item(item)
            return
        tick, pitch, x, y = self._point_to_tick_pitch(event)
        mode = self.tool.get()
        if mode == 'Erase':
            if item in self._event_items:
                self._edit_events.remove(self._event_items[item])
                self._commit_piano_edit()
            elif item is not None:
                self._click_item(item)
            return 'break'
        if item in self._event_items:
            data = self._event_items[item]
            if mode == 'Paint':
                self._drag = {'mode': 'paint', 'start_tick': tick, 'pitch': pitch,
                              'last_tick': tick, 'added': []}
                self._paint_at(tick, pitch)
                return 'break'
            edge = abs(x - (data['start'] + data['duration']) * self.zx.get()) <= 7
            self._drag = {'mode': 'resize' if edge else 'move', 'event': data,
                          'start_tick': tick, 'start_pitch': pitch,
                          'orig_start': data['start'], 'orig_pitch': data['pitch'],
                          'orig_duration': data['duration']}
            self._selected_event = data
            self._redraw_note_selection()
            return 'break'
        if item is not None:
            self._click_item(item)
            return 'break'
        if mode in ('Draw', 'Paint'):
            self._drag = {'mode': 'draw' if mode == 'Draw' else 'paint',
                          'start_tick': tick, 'pitch': pitch, 'last_tick': tick,
                          'added': []}
            if mode == 'Paint':
                self._paint_at(tick, pitch)
            else:
                self._preview_note(tick, pitch, self._default_note_ticks())
            return 'break'
        self._selected_event = None
        self._redraw_note_selection()
        return 'break'

    def _preview_note(self, start, pitch, duration):
        if self._preview_item is not None:
            try: self.cv.delete(self._preview_item)
            except tk.TclError: pass
        zx, zy = self.zx.get(), self._pitch_height
        x0, x1 = start * zx, (start + duration) * zx
        y0 = (self._pitch_high - pitch) * zy
        self._preview_item = self.cv.create_rectangle(x0, y0 + 1, max(x0 + 3, x1 - 1),
                                                       y0 + zy - 1, fill='#8ab4f8',
                                                       stipple='gray25', outline='#1a73e8',
                                                       dash=(3, 2), tags=('edit-preview',))

    def _paint_at(self, tick, pitch):
        drag = self._drag
        if drag is None:
            return
        step = self._snap_ticks()
        start = self._snap_tick(tick)
        if drag['added'] and start <= drag['last_tick']:
            return
        data = {'start': float(start), 'pitch': int(pitch),
                'duration': float(min(self._default_note_ticks(), step)), 'source': None}
        self._edit_events.append(data)
        drag['added'].append(data)
        drag['last_tick'] = start
        self._preview_note(start, pitch, data['duration'])

    def _pointer_move(self, event):
        drag = self._drag
        if not drag or not self._can_edit():
            return
        tick, pitch, _x, _y = self._point_to_tick_pitch(event)
        if drag['mode'] == 'draw':
            duration = max(self._snap_ticks(), tick - drag['start_tick'])
            self._preview_note(drag['start_tick'], drag['pitch'], duration)
        elif drag['mode'] == 'paint':
            self._paint_at(tick, pitch if (event.state & 0x1) else drag['pitch'])
        elif drag['mode'] == 'move':
            data = drag['event']
            delta = tick - drag['start_tick']
            data['start'] = max(0, self._snap_tick(drag['orig_start'] + delta))
            data['pitch'] = max(0, min(127, drag['orig_pitch'] + (pitch - drag['start_pitch'])))
            self._move_preview_item(data)
        elif drag['mode'] == 'resize':
            data = drag['event']
            end = self._snap_tick(drag['orig_start'] + drag['orig_duration'] + (tick - drag['start_tick']))
            data['duration'] = max(self._snap_ticks(), end - drag['orig_start'])
            self._move_preview_item(data)
        return 'break'

    def _move_preview_item(self, data):
        for item, event in self._event_items.items():
            if event is data:
                zx, zy = self.zx.get(), self._pitch_height
                x0, x1 = data['start'] * zx, (data['start'] + data['duration']) * zx
                y0 = (self._pitch_high - data['pitch']) * zy
                try: self.cv.coords(item, x0, y0 + 1, max(x0 + 3, x1 - 1), y0 + zy - 1)
                except tk.TclError: pass
                break

    def _pointer_up(self, _event):
        drag, self._drag = self._drag, None
        if not drag:
            return
        if self._preview_item is not None:
            try: self.cv.delete(self._preview_item)
            except tk.TclError: pass
            self._preview_item = None
        if drag['mode'] == 'draw':
            end_tick, _pitch, _x, _y = self._point_to_tick_pitch(_event)
            duration = max(self._snap_ticks(), end_tick - drag['start_tick'])
            self._edit_events.append({'start': float(drag['start_tick']), 'pitch': drag['pitch'],
                                      'duration': float(duration), 'source': None})
            self._commit_piano_edit()
        elif drag['mode'] in ('move', 'resize', 'paint'):
            self._commit_piano_edit()
        return 'break'

    def _right_click(self, event):
        item = self._note_item_at(event)
        if item in self._event_items and self._can_edit():
            self._edit_events.remove(self._event_items[item])
            self._commit_piano_edit()
            return 'break'
        self._selected_event = None
        self._redraw_note_selection()
        return 'break'

    def _delete_selected(self, _event=None):
        if not self._can_edit():
            return 'break'
        selected = getattr(self, '_selected_event', None)
        if selected in self._edit_events:
            self._edit_events.remove(selected)
            self._selected_event = None
            self._commit_piano_edit()
        return 'break'

    def _redraw_note_selection(self):
        for item, data in self._event_items.items():
            try:
                col = self.colors.get(self.selected, '#4363d8')
                self.cv.itemconfigure(item, outline='#111111' if data is getattr(self, '_selected_event', None)
                                      else darker(col), width=2 if data is getattr(self, '_selected_event', None) else 1)
            except tk.TclError:
                pass

    def _commit_piano_edit(self):
        if not self.on_edit or not self.selected:
            return
        events = [(event['start'], event['pitch'], event['duration']) for event in self._edit_events]
        try:
            result = self.on_edit(self.selected, events)
        except Exception as exc:
            result = (False, str(exc))
        if isinstance(result, tuple):
            ok, message = result
        else:
            ok, message = bool(result), ''
        if not ok:
            self.edit_status.set(message or 'Could not apply piano-roll edit.')
            self.draw()

    def _click_item(self, item):
        if item in self.items and self.on_note:
            self.on_note(*self.items[item])

    def _draw_track_view(self, doc, notes, drums, total, width, zx, bar_ticks):
        """Sekaiju-inspired horizontal part lanes with compact note/event blocks."""
        cv = self.cv
        tracks = [pid for pid in doc.results
                  if (pitched(pid) and not re.fullmatch(r'R\d+', pid)) or pid in ('K', 'J')]
        tracks = [pid for pid in tracks if pid not in self.hidden]
        if not tracks:
            tracks = [self.selected] if self.selected else ['(no visible tracks)']
        row_h = 42
        height = len(tracks) * row_h
        cv.configure(scrollregion=(0, 0, width, height))
        self.keys.configure(scrollregion=(0, 0, self.KEYW, height))
        self.ruler.configure(scrollregion=(0, 0, width, self.RULER))
        for index, pid in enumerate(tracks):
            y0, y1 = index * row_h, (index + 1) * row_h
            color = '#f5f7fa' if index % 2 == 0 else '#edf1f5'
            cv.create_rectangle(0, y0, width, y1, fill=color, outline='#d3d9e0')
            key_fill = '#dbe7f4' if pid == self.selected else '#e8edf2'
            self.keys.create_rectangle(0, y0, self.KEYW, y1, fill=key_fill, outline='#c8d0d8')
            label = {'K': 'YM2608 Rhythm', 'J': 'ADPCM-B'}.get(pid, part_kind(pid))
            self.keys.create_text(7, y0 + row_h / 2, text=f'{pid}  {label}', anchor='w',
                                  font=('TkDefaultFont', 8, 'bold'))
        beat = doc.zen / 4
        if beat * zx >= 7:
            t = 0
            while t <= total + beat:
                x = t * zx
                cv.create_line(x, 0, x, height, fill='#e2e6eb')
                t += beat
        bars = int(total // bar_ticks) + 2
        for b in range(bars):
            x = b * bar_ticks * zx
            cv.create_line(x, 0, x, height, fill='#8793a0', width=1)
            self.ruler.create_line(x, 0, x, self.RULER, fill='#8793a0')
            self.ruler.create_text(x + 3, self.RULER / 2, text=str(b + 1), anchor='w',
                                   font=('TkDefaultFont', 8))
        row_index = {pid: i for i, pid in enumerate(tracks)}
        self.play_idx, self.part_span, self._active = {}, {}, {}
        self._play_x = None
        for pid, result in doc.results.items():
            if pitched(pid) or pid == 'K':
                inf = (float(result.inf_start), float(result.inf_len)) if result.inf_start is not None else None
                self.part_span[pid] = (None if result.loop_tick is None else float(result.loop_tick),
                                       float(result.ticks), inf)
        self.ref_part = self._choose_reference_part(self.part_span)
        for pid, rec in notes:
            if pid not in row_index:
                continue
            i = row_index[pid]; y0 = i * row_h
            color = self.colors.get(pid, '#4363d8')
            fill = color if self.selected in (None, pid) else blend(color, .55)
            x0 = float(rec.tick) * zx; x1 = float(rec.tick + rec.dur) * zx
            it = cv.create_rectangle(x0, y0 + 8, max(x0 + 4, x1 - 1), y0 + 31,
                                     fill=fill, outline=darker(color), tags=('note',))
            if zx >= .45:
                name = NOTE[rec.pitch % 12] + str(rec.pitch // 12)
                cv.create_text(x0 + 3, y0 + 19, text=name, anchor='w', fill='white',
                               font=('TkDefaultFont', 7, 'bold'), tags=('note-label',))
            self.items[it] = (pid, rec)
            self.play_idx.setdefault(pid, []).append((float(rec.tick), float(rec.tick + rec.dur), it, rec))
        for hit in drums:
            target = 'K' if re.fullmatch(r'R\d+', hit.part) else hit.part
            if target not in row_index:
                continue
            i = row_index[target]; y0 = i * row_h
            x0 = float(hit.tick) * zx
            color = self.colors.get(target, '#c17a2b')
            label = hit.note[:7]
            it = cv.create_rectangle(x0, y0 + 4, x0 + 12, y0 + row_h - 4,
                                     fill=color, outline=darker(color), tags=('note', 'drum'))
            if zx >= .65:
                cv.create_text(x0 + 14, y0 + 20, text=label, anchor='w', fill='#333',
                               font=('TkDefaultFont', 7))
            self.items[it] = (hit.part, hit)
            clock_part = 'K' if re.fullmatch(r'R\d+', hit.part) else hit.part
            if clock_part in self.part_span:
                self.play_idx.setdefault(clock_part, []).append(
                    (float(hit.tick), float(hit.tick) + 5.0, it, hit))
        for pid, entries in self.play_idx.items():
            entries.sort(key=lambda item: item[0])
        self._starts = {pid: [entry[0] for entry in entries] for pid, entries in self.play_idx.items()}
        if self._recenter:
            selected_index = row_index.get(self.selected, 0)
            if self.cv.winfo_height() > 60:
                self._yview('moveto', max(0, (selected_index * row_h) / max(1, height)))
            self._recenter = False
        self._draw_cursor()
        if self.play_clock is not None:
            self.set_play_clock(self.play_clock)

    def _note_item_at(self, event):
        x, y = self.cv.canvasx(event.x), self.cv.canvasy(event.y)
        for item in reversed(self.cv.find_overlapping(x - 2, y - 2, x + 2, y + 2)):
            if item in self.items:
                return item
        return None

    # --- interaction
    def _show_item_info(self, item):
        if item not in self.items:
            return
        pid, rec = self.items[item]
        from .cli import bars, fmt_ticks
        n = (NOTE[rec.pitch % 12] + str(rec.pitch // 12)) if rec.pitch is not None else rec.note
        extra = ''
        if isinstance(rec, DrumHit):
            extra = f'   {rec.action}'
            if rec.pan: extra += f'   pan {rec.pan}'
            if rec.volume is not None: extra += f'   volume {rec.volume}'
            if rec.detail: extra += f'   {rec.detail}'
        self.info.set(f'part {pid}   {n}   bar {bars(self.doc, rec.tick).strip()}   tick {fmt_ticks(rec.tick)}   length {fmt_ticks(rec.dur)}   ({rec.tok.text})'
                      + extra + (f'   loop pass {rec.ctx.strip()}' if rec.ctx else ''))

    def _hover(self, _):
        it = self.cv.find_withtag('current')
        if it:
            self._show_item_info(it[0])

    def _click(self, _):
        it = self.cv.find_withtag('current')
        if it and it[0] in self.items and self.on_note:
            self.on_note(*self.items[it[0]])

    def set_cursor(self, tick):
        self.cursor_tick = tick; self._draw_cursor(scroll=True)

    def _draw_cursor(self, scroll=False):
        self.cv.delete('cursor')
        if self.cursor_tick is None or not self.doc: return
        x = float(self.cursor_tick) * self.zx.get()
        h = int(self.cv.cget('scrollregion').split()[3]) if self.cv.cget('scrollregion') else 400
        self.cv.create_line(x, 0, x, h, fill='#d00000', width=2, tags='cursor')
        if scroll:
            x0, x1 = self.cv.canvasx(0), self.cv.canvasx(self.cv.winfo_width())
            if x < x0 or x > x1 - 20:
                W = float(self.cv.cget('scrollregion').split()[2])
                self._xview('moveto', max(0, (x - 60) / W))

    # --- playback tracking -------------------------------------------------
    HILITE = '#fff27a'

    @staticmethod
    def _choose_reference_part(part_span):
        """Choose the longest looping part as the shared piano-roll time ruler."""
        def span_len(pid):
            loop, total, inf = part_span[pid]
            return inf[0] + inf[1] if inf else total
        loopers = [pid for pid, span in part_span.items() if span[0] is not None or span[2]]
        pool = loopers or list(part_span)
        return max(pool, key=span_len) if pool else None

    def _part_pos(self, pid, clk):
        """Where a part is, in its own ticks, after `clk` driver clocks. The driver runs every part
        on its own: it plays to the end of the data, then jumps to that part's `L` mark (or stops
        if it has none); a bare `]` (infinite loop) repeats its body for ever and never reaches
        what follows."""
        span = self.part_span.get(pid)
        if not span:
            return None
        loop, total = span[0], span[1]
        inf = span[2] if len(span) > 2 else None
        if inf:
            start, length = inf
            if clk < start + length:
                return clk
            return start + (clk - start) % length
        if clk < total:
            return clk
        if loop is None or total - loop <= 0:
            return None             # the part has played to its end and stopped
        return loop + (clk - loop) % (total - loop)

    def _playhead_part_pos(self, pid, absolute_clock, loop_clock=None, loop_count=0):
        """Map the global player loop clock onto this part's visual L marker.

        The longest looping part is used as the song ruler. For Plain Asia.mml this is
        the K rhythm track (L=48, end=20664), which reaches its loop boundary last and
        therefore lines up with PMD's global loop event. The native driver clock is
        monotonic, while timerb_cnt_loop resets at that event.
        """
        span = self.part_span.get(pid)
        if loop_count and loop_clock is not None and span:
            inf = span[2] if len(span) > 2 else None
            if span[0] is not None:
                absolute_clock = float(span[0]) + float(loop_clock)
            elif inf:
                absolute_clock = float(inf[0]) + float(loop_clock)
        return self._part_pos(pid, float(absolute_clock))

    def set_play_clock(self, clk, loop_clock=None, loop_count=0):
        """Highlight notes at the monotonic driver clock and move the playhead.

        Note highlighting follows each part's own independently simulated loop. The
        global playhead follows the longest looping part, then jumps to that part's L
        marker when the native PMD driver reports its whole-song loop boundary.
        """
        self.play_clock = clk
        self.play_loop_clock = loop_clock
        self.play_loop_count = loop_count
        if clk is None or not self.doc:
            self.clear_play()
            return []
        zx = self.zx.get()
        now, active = {}, []
        for pid, lst in self.play_idx.items():
            pos = self._part_pos(pid, clk)
            if pos is None:
                continue
            starts = self._starts[pid]
            i = bisect.bisect_right(starts, pos) - 1
            for j in range(i, max(-1, i - 8), -1):          # drum hits can share a start tick
                st, en, it, rec = lst[j]
                if st <= pos < en:
                    now[it] = (pid, rec)
        for it in list(self._active):
            if it not in now:
                fill, outline, width = self._active.pop(it)
                try: self.cv.itemconfigure(it, fill=fill, outline=outline, width=width)
                except tk.TclError: pass
        for it, (pid, rec) in now.items():
            if it not in self._active:
                self._active[it] = (self.cv.itemcget(it, 'fill'), self.cv.itemcget(it, 'outline'),
                                    float(self.cv.itemcget(it, 'width') or 1))
                self.cv.itemconfigure(it, fill=self.HILITE, outline='#000000', width=2)
                self.cv.tag_raise(it)
            active.append((pid, rec))
        pos = (self._playhead_part_pos(self.ref_part, clk, loop_clock, loop_count)
               if self.ref_part else None)
        if pos is None and self.ref_part:
            pos = self.part_span[self.ref_part][1]      # ended for good: park at its end
        if pos is not None:
            x = float(pos) * zx
            h = int(float(self.cv.cget('scrollregion').split()[3])) if self.cv.cget('scrollregion') else 400
            self.cv.delete('play')
            self.cv.create_line(x, 0, x, h, fill='#0a9d57', width=2, tags='play')
            self.cv.tag_raise('play')
            if self.follow.get() and self.cv.winfo_viewable():
                x0, x1 = self.cv.canvasx(0), self.cv.canvasx(self.cv.winfo_width())
                if x < x0 or x > x1 - 30:
                    W = float(self.cv.cget('scrollregion').split()[2])
                    self._xview('moveto', max(0.0, (x - (x1 - x0) * 0.15) / W))
        return active

    def clear_play(self):
        self.play_clock = None
        for it, (fill, outline, width) in list(self._active.items()):
            try: self.cv.itemconfigure(it, fill=fill, outline=outline, width=width)
            except tk.TclError: pass
        self._active = {}
        self.cv.delete('play')
