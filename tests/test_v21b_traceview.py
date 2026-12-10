import tkinter as tk
import pytest
from pmdstudio.document import Document
from pmdstudio.traceview import TraceWindow


def test_trace_rows_click_jump():
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip('no display')
    doc = Document('A o4 l8 c d e\nA f g\n')
    seen = []
    win = TraceWindow(root, doc, 'A', lambda rec, activate: seen.append((rec.tok.line, rec.tok.col, activate)))
    root.update()
    kids = win.tree.get_children()
    assert len(kids) >= 5
    win.tree.selection_set(kids[3]); root.update()
    win._jump(True)
    assert seen and seen[0][0] in (0, 1) and seen[0][1] >= 0
    win.filter_var.set('f'); root.update()
    assert 0 < len(win.tree.get_children()) < len(kids)
    root.destroy()
