"""Integrated YM2608/OPNA FM tone editor workspace.

The parameter workflow follows the feature layout documented by the upstream
YM2608 Tone Editor (instrument list, algorithm/feedback, four operator rows,
PMD text import/export). This is a fresh Tkinter implementation; it does not
embed or copy the upstream application's GPL source or audio engine.
"""
from __future__ import annotations

import os
import re
import tkinter as tk
from dataclasses import dataclass, field
from tkinter import filedialog, messagebox, ttk
from typing import Callable, Iterable, Optional

from .toneviewer import ToneViewer

OP_FIELDS = (
    ('AR', 0, 31), ('DR', 0, 31), ('SR', 0, 31), ('RR', 0, 15),
    ('SL', 0, 15), ('TL', 0, 127), ('KS', 0, 3), ('ML', 0, 15),
    ('DT', 0, 7), ('AMS', 0, 1),
)
DEFAULT_ROWS = (
    [31, 4, 3, 8, 10, 24, 0, 1, 2, 0],
    [31, 4, 3, 8, 10, 0, 0, 1, 3, 0],
    [31, 1, 1, 1, 5, 18, 0, 1, 6, 0],
    [31, 4, 3, 8, 10, 4, 0, 1, 5, 0],
)
HEADER_RX = re.compile(r'^\s*@\s*(\d{1,3})\s+(-?\d+)\s+(-?\d+)\s*(?:;.*)?$')


@dataclass
class FMInstrument:
    number: int
    algorithm: int = 4
    feedback: int = 5
    operators: list[list[int]] = field(default_factory=lambda: [row[:] for row in DEFAULT_ROWS])
    name: str = ''

    def validate(self):
        self.number = max(0, min(255, int(self.number)))
        self.algorithm = max(0, min(7, int(self.algorithm)))
        self.feedback = max(0, min(7, int(self.feedback)))
        if len(self.operators) != 4:
            raise ValueError('An FM tone must have exactly four operator rows.')
        for row in self.operators:
            if len(row) != len(OP_FIELDS):
                raise ValueError('Each FM operator must contain ten parameters.')
            for i, (_name, lo, hi) in enumerate(OP_FIELDS):
                row[i] = max(lo, min(hi, int(row[i])))
        return self


def render_pmd_tone(instrument: FMInstrument) -> str:
    instrument.validate()
    lines = []
    if instrument.name.strip():
        lines.append('; ' + instrument.name.strip().replace('\n', ' '))
    lines.append(f'@ {instrument.number:03d} {instrument.algorithm:1d} {instrument.feedback:1d}')
    for row in instrument.operators:
        lines.append(' '.join(f'{int(value):02d}' for value in row))
    return '\n'.join(lines)


def parse_pmd_tones(text: str) -> list[FMInstrument]:
    """Read standard PMD @n/ALG/FB header plus four 10-value operator rows."""
    lines = str(text or '').replace('\r', '').split('\n')
    result = []
    i = 0
    while i < len(lines):
        match = HEADER_RX.match(lines[i])
        if not match:
            i += 1
            continue
        number, algorithm, feedback = map(int, match.groups())
        operators = []
        j = i + 1
        while j < len(lines) and len(operators) < 4:
            line = lines[j].split(';', 1)[0].strip()
            if not line:
                j += 1
                continue
            # The PMD tone rows are numeric lists; accept spaces and commas.
            values = re.findall(r'(?<![A-Za-z])[-+]?\d+', line)
            if len(values) < 10:
                break
            operators.append([int(v) for v in values[:10]])
            j += 1
        if len(operators) == 4:
            previous = lines[i - 1].strip() if i else ''
            name = previous.lstrip(';').strip() if previous.startswith(';') else ''
            try:
                result.append(FMInstrument(number, algorithm, feedback, operators, name).validate())
                i = j
                continue
            except (TypeError, ValueError):
                pass
        i += 1
    return result


class ToneEditorPanel(ttk.Frame):
    def __init__(self, master, get_source: Callable[[], str], on_apply: Callable[[int, str], None],
                 get_live_tone: Optional[Callable[[int, str, bool], str]] = None):
        super().__init__(master)
        self.get_source = get_source
        self.on_apply = on_apply
        self.get_live_tone = get_live_tone
        self.instruments: list[FMInstrument] = []
        self.selected_index = -1
        self._loading = False
        self.number = tk.IntVar(value=0)
        self.algorithm = tk.IntVar(value=4)
        self.feedback = tk.IntVar(value=5)
        self.vars: list[list[tk.IntVar]] = []
        self.live_channel = tk.StringVar(value='FM1')
        self.status_var = tk.StringVar(value='Load tone definitions from the current MML or capture a live FM voice.')

        tools = ttk.Frame(self, padding=(8, 7))
        tools.pack(fill='x')
        ttk.Button(tools, text='Read current MML', command=self.read_current).pack(side='left')
        ttk.Button(tools, text='Open MML…', command=self.open_mml).pack(side='left', padx=4)
        ttk.Button(tools, text='Save selected…', command=self.save_selected).pack(side='left')
        ttk.Separator(tools, orient='vertical').pack(side='left', fill='y', padx=8)
        ttk.Label(tools, text='Capture live:').pack(side='left')
        ttk.Combobox(tools, textvariable=self.live_channel, values=('FM1', 'FM2', 'FM3', 'FM4', 'FM5', 'FM6'),
                     state='readonly', width=6).pack(side='left', padx=4)
        ttk.Button(tools, text='Capture voice', command=self.capture_live).pack(side='left')

        body = ttk.Panedwindow(self, orient='horizontal')
        body.pack(fill='both', expand=True, padx=8, pady=(0, 6))
        left = ttk.Frame(body, padding=4)
        right = ttk.Frame(body, padding=4)
        body.add(left, weight=1); body.add(right, weight=4)
        ttk.Label(left, text='TONE BANK', font=('Segoe UI', 9, 'bold')).pack(anchor='w', pady=(0, 4))
        self.listbox = tk.Listbox(left, width=25, exportselection=False, font=('Consolas', 10))
        self.listbox.pack(fill='both', expand=True)
        self.listbox.bind('<<ListboxSelect>>', self._select_from_list)
        controls = ttk.Frame(left); controls.pack(fill='x', pady=5)
        ttk.Button(controls, text='New', command=self.new_tone).pack(side='left', fill='x', expand=True)
        ttk.Button(controls, text='Remove', command=self.remove_tone).pack(side='left', fill='x', expand=True, padx=(4, 0))

        head = ttk.LabelFrame(right, text='Instrument')
        head.pack(fill='x')
        self._spin(head, 'Tone number @', self.number, 0, 255, 0)
        self._spin(head, 'Algorithm', self.algorithm, 0, 7, 1)
        self._spin(head, 'Feedback', self.feedback, 0, 7, 2)

        grid = ttk.LabelFrame(right, text='Operator parameters · four operators')
        grid.pack(fill='x', pady=7)
        ttk.Label(grid, text='OP', width=5).grid(row=0, column=0, padx=3, pady=3)
        for col, (name, _lo, _hi) in enumerate(OP_FIELDS, 1):
            ttk.Label(grid, text=name, width=5, anchor='center').grid(row=0, column=col, padx=1, pady=3)
        for op in range(4):
            ttk.Label(grid, text=f'OP{op + 1}', width=5).grid(row=op + 1, column=0, padx=3, pady=3)
            row_vars = []
            for col, ((name, lo, hi), value) in enumerate(zip(OP_FIELDS, DEFAULT_ROWS[op]), 1):
                var = tk.IntVar(value=value)
                ttk.Spinbox(grid, from_=lo, to=hi, width=5, textvariable=var,
                            command=self._mark_dirty).grid(row=op + 1, column=col, padx=1, pady=3)
                var.trace_add('write', lambda *_: self._mark_dirty())
                row_vars.append(var)
            self.vars.append(row_vars)
        for var in (self.number, self.algorithm, self.feedback):
            var.trace_add('write', lambda *_: self._mark_dirty())

        ttk.Label(right, text='PMD tone text preview', font=('Segoe UI', 9, 'bold')).pack(anchor='w', pady=(2, 3))
        self.preview = tk.Text(right, height=7, wrap='none', font=('Consolas', 10), undo=False)
        self.preview.pack(fill='both', expand=True)
        buttons = ttk.Frame(right); buttons.pack(fill='x', pady=(6, 2))
        ttk.Button(buttons, text='Update / Insert in MML', command=self.apply).pack(side='left')
        ttk.Button(buttons, text='Copy PMD text', command=self.copy_text).pack(side='left', padx=5)
        ttk.Label(buttons, text='Edits are MML-side; direct live register editing is a future engine feature.',
                  foreground='#687586').pack(side='right')
        ttk.Label(self, textvariable=self.status_var, anchor='w', padding=(8, 4)).pack(fill='x')
        self._write_preview()

    @staticmethod
    def _spin(parent, label, variable, lo, hi, column):
        ttk.Label(parent, text=label).grid(row=0, column=column * 2, padx=(8, 2), pady=5, sticky='w')
        ttk.Spinbox(parent, from_=lo, to=hi, width=7, textvariable=variable,
                    command=lambda: None).grid(row=0, column=column * 2 + 1, padx=(0, 8), pady=5, sticky='w')

    def _current(self):
        rows = [[v.get() for v in row] for row in self.vars]
        return FMInstrument(self.number.get(), self.algorithm.get(), self.feedback.get(), rows).validate()

    def _load_instrument(self, instrument: FMInstrument):
        self._loading = True
        try:
            self.number.set(instrument.number)
            self.algorithm.set(instrument.algorithm)
            self.feedback.set(instrument.feedback)
            for row_vars, row in zip(self.vars, instrument.operators):
                for var, value in zip(row_vars, row):
                    var.set(value)
        finally:
            self._loading = False
        self._write_preview()

    def _mark_dirty(self):
        if not self._loading:
            self._write_preview()

    def _write_preview(self):
        try:
            text = render_pmd_tone(self._current())
        except (tk.TclError, ValueError):
            return
        if not self.winfo_exists():
            return
        self.preview.delete('1.0', 'end')
        self.preview.insert('1.0', text)

    def _refresh_list(self, select_index=0):
        self.listbox.delete(0, 'end')
        for inst in self.instruments:
            label = f'@{inst.number:03d}' + (f'  {inst.name}' if inst.name else '')
            self.listbox.insert('end', label)
        if self.instruments:
            select_index = max(0, min(int(select_index), len(self.instruments) - 1))
            self.listbox.selection_clear(0, 'end')
            self.listbox.selection_set(select_index)
            self.listbox.see(select_index)
            self.selected_index = select_index
            self._load_instrument(self.instruments[select_index])
        else:
            self.selected_index = -1

    def _select_from_list(self, _event=None):
        selected = self.listbox.curselection()
        if not selected:
            return
        self._commit_selected()
        self.selected_index = int(selected[0])
        self._load_instrument(self.instruments[self.selected_index])

    def _commit_selected(self):
        if 0 <= self.selected_index < len(self.instruments):
            try:
                inst = self._current()
                old = self.instruments[self.selected_index]
                inst.name = old.name
                self.instruments[self.selected_index] = inst
            except (tk.TclError, ValueError):
                pass

    def read_current(self):
        self.load_text(self.get_source(), 'current MML editor')

    def open_mml(self):
        path = filedialog.askopenfilename(parent=self, title='Open PMD MML tone definitions',
                                          filetypes=[('MML / text', '*.mml *.txt *.mm'), ('All files', '*.*')])
        if not path:
            return
        for encoding in ('utf-8', 'cp932'):
            try:
                with open(path, 'r', encoding=encoding) as stream:
                    text = stream.read()
                break
            except UnicodeDecodeError:
                continue
        else:
            with open(path, 'r', encoding='cp932', errors='replace') as stream:
                text = stream.read()
        self.load_text(text, os.path.basename(path))

    def load_text(self, text, source='MML'):
        self.instruments = parse_pmd_tones(text)
        self._refresh_list(0)
        if self.instruments:
            self.status_var.set(f'Loaded {len(self.instruments)} PMD FM tone definition(s) from {source}.')
        else:
            self.status_var.set(f'No complete four-operator PMD tone definitions found in {source}.')

    def capture_live(self):
        if not self.get_live_tone:
            self.status_var.set('Live capture is unavailable until the native player is loaded.')
            return
        channel = max(0, min(5, ('FM1', 'FM2', 'FM3', 'FM4', 'FM5', 'FM6').index(self.live_channel.get())))
        text = self.get_live_tone(channel, 'PMD', False) or ''
        found = parse_pmd_tones(text)
        if not found:
            self.status_var.set('No live FM tone is currently available on ' + self.live_channel.get() + '.')
            return
        inst = found[0]
        self._commit_selected()
        existing = next((i for i, row in enumerate(self.instruments) if row.number == inst.number), None)
        if existing is None:
            self.instruments.append(inst)
            existing = len(self.instruments) - 1
        else:
            self.instruments[existing] = inst
        self._refresh_list(existing)
        self.status_var.set(f'Captured {self.live_channel.get()} as tone @{inst.number:03d}.')

    def new_tone(self):
        used = {inst.number for inst in self.instruments}
        number = next((value for value in range(256) if value not in used), 0)
        self._commit_selected()
        inst = FMInstrument(number)
        self.instruments.append(inst)
        self._refresh_list(len(self.instruments) - 1)
        self.status_var.set(f'Created new tone @{number:03d}.')

    def remove_tone(self):
        if not (0 <= self.selected_index < len(self.instruments)):
            return
        del self.instruments[self.selected_index]
        self._refresh_list(max(0, self.selected_index - 1))
        self.status_var.set('Removed tone from the editor bank (the MML source is unchanged).')

    def apply(self):
        try:
            inst = self._current()
            self._commit_selected()
            text = render_pmd_tone(inst)
            self.on_apply(inst.number, text)
            if self.selected_index >= 0:
                self.instruments[self.selected_index] = inst
            self.status_var.set(f'Tone @{inst.number:03d} written to the MML editor. Press Play to compile/play the updated song.')
        except (tk.TclError, ValueError) as exc:
            messagebox.showerror('Tone editor', str(exc), parent=self)

    def copy_text(self):
        try:
            text = render_pmd_tone(self._current())
            self.clipboard_clear(); self.clipboard_append(text)
            self.status_var.set('PMD tone definition copied to clipboard.')
        except (tk.TclError, ValueError) as exc:
            self.status_var.set(str(exc))

    def save_selected(self):
        try:
            text = render_pmd_tone(self._current()) + '\n'
        except (tk.TclError, ValueError) as exc:
            messagebox.showerror('Tone editor', str(exc), parent=self)
            return
        path = filedialog.asksaveasfilename(parent=self, title='Save PMD tone definition',
                                            defaultextension='.mml',
                                            filetypes=[('PMD MML', '*.mml'), ('Text', '*.txt')])
        if not path:
            return
        with open(path, 'w', encoding='utf-8', newline='\n') as stream:
            stream.write(text)
        self.status_var.set('Saved ' + os.path.basename(path))


class ToneEditorWorkspace(ttk.Frame):
    """Combines the live register-derived voice viewer and editable tone bank."""
    def __init__(self, master, get_source, on_apply, on_channel_select=None):
        super().__init__(master)
        self.pages = ttk.Notebook(self)
        self.pages.pack(fill='both', expand=True)
        self.live = ToneViewer(self.pages, on_channel_select=on_channel_select)
        self.editor = ToneEditorPanel(self.pages, get_source=get_source, on_apply=on_apply)
        self.pages.add(self.live, text='Live voices')
        self.pages.add(self.editor, text='Instrument editor')

    def set_source(self, get_text):
        self.live.set_source(get_text)
        self.editor.get_live_tone = get_text

    def set_live_tone_provider(self, provider):
        self.editor.get_live_tone = provider

    def select_channel(self, channel, notify=True):
        self.live.select_channel(channel, notify=notify)

    def shutdown(self):
        self.live.shutdown()
