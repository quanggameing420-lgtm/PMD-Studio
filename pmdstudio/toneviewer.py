"""Live FM tone viewer (the equivalent of 98FMPlayer's "Tone Viewer").

The voice of FM1-FM6 is rebuilt by the native engine from the actual OPNA registers (so it shows
what the chip is playing right now, including TL/FB/ALG changes made by the driver) and written in
PMD / FMP / VOPM text. It refreshes by itself while the song plays. "Copy" puts the voice on the
clipboard; "Insert" pastes it into the MML editor at the cursor.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional

FORMATS = ('PMD', 'FMP', 'VOPM')
REFRESH_MS = 100
NAMES = ('FM1', 'FM2', 'FM3', 'FM4', 'FM5', 'FM6')


class ToneViewer(ttk.Frame):
    def __init__(self, master, get_text: Optional[Callable[[int, str, bool], str]] = None,
                 on_insert: Optional[Callable[[str], None]] = None,
                 on_channel_select: Optional[Callable[[int], None]] = None):
        super().__init__(master)
        self.get_text, self.on_insert = get_text, on_insert
        self.on_channel_select = on_channel_select
        self.selected_channel = None
        self.cells = []
        self.fmt = tk.StringVar(value='PMD')
        self.normalize = tk.BooleanVar(value=True)
        self.auto = tk.BooleanVar(value=True)
        self._last = [None] * 6
        self._running = True

        top = ttk.Frame(self, padding=(8, 6)); top.pack(fill='x')
        box = ttk.Combobox(top, textvariable=self.fmt, values=FORMATS, width=7, state='readonly')
        box.pack(side='left')
        box.bind('<<ComboboxSelected>>', lambda _e: self.refresh(force=True))
        ttk.Checkbutton(top, text='Normalize (TL)', variable=self.normalize,
                        command=lambda: self.refresh(force=True)).pack(side='left', padx=10)
        ttk.Checkbutton(top, text='Auto update', variable=self.auto).pack(side='left')
        self.status = ttk.Label(top, text='', foreground='#9a6700'); self.status.pack(side='right')

        grid = ttk.Frame(self, padding=(8, 0, 8, 8)); grid.pack(fill='both', expand=True)
        self.texts = []
        for i, name in enumerate(NAMES):
            cell = ttk.LabelFrame(grid, text=name)
            cell.grid(row=i // 2, column=i % 2, sticky='nsew', padx=4, pady=3)
            cell.bind('<Button-1>', lambda _e, n=i: self.select_channel(n))
            grid.columnconfigure(i % 2, weight=1); grid.rowconfigure(i // 2, weight=1)
            t = tk.Text(cell, width=44, height=5, font=('Consolas', 10), wrap='none', relief='flat',
                        background='#f6f8fa', state='disabled')
            t.pack(side='left', fill='both', expand=True, padx=(4, 2), pady=3)
            t.bind('<Button-1>', lambda _e, n=i: self.select_channel(n), add='+')
            col = ttk.Frame(cell); col.pack(side='right', fill='y', padx=3, pady=3)
            ttk.Button(col, text=f'Copy ({i + 1})', command=lambda n=i: self.copy(n)).pack(fill='x', expand=True)
            ttk.Button(col, text='Insert', command=lambda n=i: self.insert(n)).pack(fill='x', expand=True, pady=(3, 0))
            self.texts.append(t)
            self.cells.append(cell)
        self.after(REFRESH_MS, self._tick)

    def set_source(self, get_text):
        self.get_text = get_text
        self.refresh(force=True)

    def select_channel(self, channel: int, notify=True):
        """Select an FM voice and optionally synchronize the oscilloscope focus."""
        if not 0 <= int(channel) < len(NAMES):
            return
        channel = int(channel)
        self.selected_channel = channel
        for i, cell in enumerate(self.cells):
            cell.configure(text=f'{NAMES[i]}  •' if i == channel else NAMES[i])
        if notify and self.on_channel_select:
            self.on_channel_select(channel)

    def _tick(self):
        if not self._running or not self.winfo_exists():
            return
        try:
            if self.auto.get() and self.winfo_viewable():       # no work while the tab is hidden
                self.refresh()
        except Exception as exc:
            self.status.configure(text=f'tone read error: {exc}', foreground='#cf222e')
        self.after(REFRESH_MS, self._tick)

    def refresh(self, force=False):
        if not self.get_text:
            self.status.configure(text='Start playback to see the voices', foreground='#9a6700')
            return
        shown = 0
        for i, t in enumerate(self.texts):
            txt = self.get_text(i, self.fmt.get(), self.normalize.get()) or ''
            if txt:
                shown += 1
            if force or txt != self._last[i]:
                self._last[i] = txt
                t.configure(state='normal'); t.delete('1.0', 'end'); t.insert('1.0', txt.rstrip('\n'))
                t.configure(state='disabled')
        self.status.configure(text='' if shown else 'Start playback to see the voices',
                              foreground='#9a6700')

    def text_of(self, n):
        return (self._last[n] or '').strip('\n')

    def copy(self, n):
        txt = self.text_of(n)
        if txt:
            self.clipboard_clear(); self.clipboard_append(txt + '\n')

    def insert(self, n):
        txt = self.text_of(n)
        if txt and self.on_insert:
            self.on_insert(txt)

    def shutdown(self):
        self._running = False
