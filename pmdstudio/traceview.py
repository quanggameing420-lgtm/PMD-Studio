"""Clickable trace window: every row jumps to its source position in the editor."""
import tkinter as tk
from tkinter import ttk

from . import cli

COLUMNS = (('tick', 'Tick', 70, 'e'), ('bar', 'Bar:beat+tick', 95, 'w'), ('state', 'State', 90, 'w'),
           ('token', 'Token', 110, 'w'), ('effect', 'Effect', 230, 'w'), ('detail', 'Detail', 200, 'w'),
           ('iter', 'Loop pass', 70, 'w'))


class TraceWindow(tk.Toplevel):
    """`on_jump(rec, activate)` is called when a row is selected (activate=True on double click/Enter)."""

    def __init__(self, master, doc, pid, on_jump, include_notes=True, include_octave=True, limit=5000):
        super().__init__(master)
        self.title(f'Trace - part {pid}')
        self.geometry('980x520')
        self.doc, self.pid, self.on_jump = doc, pid, on_jump
        self.rows = cli.trace_rows(doc, pid, limit=limit, include_notes=include_notes,
                                   include_octave=include_octave)
        top = ttk.Frame(self, padding=(8, 6))
        top.pack(fill='x')
        ttk.Label(top, text=f'Part {pid}: {len(self.rows)} events.  Click a row to jump to its source; '
                            'double-click to focus the editor.').pack(side='left')
        ttk.Button(top, text='Copy as text', command=self.copy_text).pack(side='right')
        self.filter_var = tk.StringVar()
        entry = ttk.Entry(top, textvariable=self.filter_var, width=18)
        entry.pack(side='right', padx=6)
        ttk.Label(top, text='Filter').pack(side='right')
        self.filter_var.trace_add('write', lambda *_: self._fill())
        frame = ttk.Frame(self)
        frame.pack(fill='both', expand=True)
        self.tree = ttk.Treeview(frame, columns=[c[0] for c in COLUMNS], show='headings', selectmode='browse')
        for key, title, width, anchor in COLUMNS:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, anchor=anchor, stretch=key in ('effect', 'detail'))
        ys = ttk.Scrollbar(frame, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.pack(side='left', fill='both', expand=True)
        ys.pack(side='right', fill='y')
        self.tree.tag_configure('nosrc', foreground='#8a8f98')
        self.tree.bind('<<TreeviewSelect>>', lambda _e: self._jump(False))
        self.tree.bind('<Double-1>', lambda _e: self._jump(True))
        self.tree.bind('<Return>', lambda _e: self._jump(True))
        self._items = {}
        self._fill()

    def _fill(self):
        needle = self.filter_var.get().strip().lower()
        self.tree.delete(*self.tree.get_children())
        self._items.clear()
        for index, row in enumerate(self.rows):
            hay = f"{row['token']} {row['effect']} {row['detail']}".lower()
            if needle and needle not in hay:
                continue
            state = f"o{row['oct']} l={row['deflen']}"
            item = self.tree.insert('', 'end', values=(cli.fmt_ticks(row['tick']), row['bar'], state, row['token'],
                                                        row['effect'], row['detail'], row['iter']),
                                    tags=(() if row['line'] >= 0 else ('nosrc',)))
            self._items[item] = row

    def _jump(self, activate):
        sel = self.tree.selection()
        if not sel:
            return
        row = self._items.get(sel[0])
        if row:
            self.on_jump(row['rec'], activate)

    def copy_text(self):
        lines = [f"{cli.fmt_ticks(r['tick']):>9}  {r['bar']}  o{r['oct']} l={r['deflen']:<4} {r['token']:<14} "
                 f"{r['effect']:<34} {r['detail']}" for r in self.rows]
        self.clipboard_clear()
        self.clipboard_append('\n'.join(lines))
