"""PySide6 front end: editor + parts table + debug console + LFO / SSG / PCM panels."""
import os as _os, sys as _sys
if not __package__:      # started as a plain script (e.g. F5 in an IDE): make the package importable
    _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
    __package__ = 'pmdstudio'
    __import__('pmdstudio')
import os, re, sys
from fractions import Fraction as F
from PySide6.QtCore import Qt, QTimer, QRectF, QPointF, QSettings
from PySide6.QtGui import (QAction, QColor, QFont, QFontDatabase, QPainter, QPainterPath, QPen,
                           QSyntaxHighlighter, QTextCharFormat, QKeySequence, QTextCursor)
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDockWidget, QFileDialog, QFormLayout,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox,
                               QPlainTextEdit, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
                               QTabWidget, QVBoxLayout, QWidget, QHeaderView, QRadioButton, QToolBar)
from . import cli, export
from .document import Document, PART_RX, split_ids
from .layout import format_document, space_document
from .fold import fold_document
from .lexer import tokenize
from .player import PlayerBridge, find_player


# ---------------------------------------------------------------- highlighting
class Highlighter(QSyntaxHighlighter):
    COL = dict(comment='#7a8a7a', note='#1f6feb', rest='#8b949e', cmd='#b35900', loop='#c2185b',
               octave='#2e7d32', deflen='#6a1b9a', part='#000000', head='#8250df')

    def __init__(self, doc, dark):
        super().__init__(doc)
        self.fm = {}
        for k, v in self.COL.items():
            f = QTextCharFormat(); c = QColor(v)
            if dark and k != 'part': c = c.lighter(150)
            if dark and k == 'part': c = QColor('#e6edf3')
            f.setForeground(c)
            if k in ('part', 'loop'): f.setFontWeight(QFont.Bold)
            self.fm[k] = f

    def highlightBlock(self, text):
        s = text.lstrip()
        if s.startswith(';') or s.startswith('#'):
            self.setFormat(0, len(text), self.fm['comment' if s.startswith(';') else 'head']); return
        m = PART_RX.match(text.rstrip())
        if not m:
            return
        self.setFormat(0, len(m.group(1)), self.fm['part'])
        if m.group(2) is None:
            return
        off = m.start(2)
        # re-lex with positions
        from .lexer import _RX, _PATTERNS, _WS
        i, body = 0, m.group(2)
        while i < len(body):
            w = _WS.match(body, i)
            if w: i = w.end(); continue
            r = _RX.match(body, i)
            if not r: i += 1; continue
            kind = _PATTERNS[int(r.lastgroup[1:])][0]
            key = {'comment': 'comment', 'note': 'note', 'ext': 'note', 'rest': 'rest', 'lplus': 'deflen',
                   'deflen': 'deflen', 'octave': 'octave', 'octsh': 'octave', 'loop_open': 'loop',
                   'loop_close': 'loop', 'loop_exit': 'loop', 'gloop': 'loop', 'cmd': 'cmd',
                   'tie': 'note', 'shot': 'cmd', 'macro': 'cmd'}.get(kind)
            if key: self.setFormat(off + i, r.end() - i, self.fm[key])
            i = r.end()


# ---------------------------------------------------------------- small plot widgets
class Plot(QWidget):
    def __init__(self):
        super().__init__(); self.setMinimumHeight(110); self.pts = []; self.msg = ''

    def set_points(self, pts, msg=''):
        self.pts, self.msg = pts, msg; self.update()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        pal = self.palette(); p.fillRect(self.rect(), pal.base())
        r = self.rect().adjusted(6, 6, -6, -6)
        p.setPen(QPen(pal.mid().color(), 1, Qt.DotLine)); p.drawLine(r.left(), r.center().y(), r.right(), r.center().y())
        if self.pts:
            path = QPainterPath()
            for i, (x, y) in enumerate(self.pts):
                q = QPointF(r.left() + x * r.width(), r.bottom() - y * r.height())
                path.moveTo(q) if i == 0 else path.lineTo(q)
            p.setPen(QPen(pal.highlight().color(), 2)); p.drawPath(path)
        if self.msg:
            p.setPen(pal.text().color()); p.drawText(r, Qt.AlignBottom | Qt.AlignRight, self.msg)


def spin(lo, hi, val=0, w=64):
    s = QSpinBox(); s.setRange(lo, hi); s.setValue(val); s.setFixedWidth(w); return s


class SnippetPanel(QWidget):
    """Base: shows generated MML and inserts it at the editor cursor."""
    def __init__(self, win):
        super().__init__(); self.win = win
        self.out = QLineEdit(); self.out.setReadOnly(True)
        self.out.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.btn = QPushButton('Insert at cursor'); self.btn.clicked.connect(lambda: win.insert(self.out.text()))
        self.lay = QVBoxLayout(self)

    def finish(self):
        row = QHBoxLayout(); row.addWidget(self.out, 1); row.addWidget(self.btn); self.lay.addLayout(row)
        self.lay.addStretch(1)


class LFOPanel(SnippetPanel):
    def __init__(self, win):
        super().__init__(win)
        g = QGroupBox('Software LFO  (M delay,speed,depthA,depthB)'); f = QFormLayout(g)
        self.slot = QComboBox(); self.slot.addItems(['M  (LFO 1)', 'MA (LFO 2)', 'MB (LFO 3)'])
        self.delay, self.speed = spin(0, 255, 10), spin(0, 255, 4)
        self.da, self.db = spin(-128, 127, 6), spin(0, 255, 3)
        self.wave = spin(0, 6, 0); self.sw = spin(0, 7, 1); self.mx = QCheckBox('MX: speed independent of tempo')
        for lab, w in (('Slot', self.slot), ('Delay', self.delay), ('Speed', self.speed), ('Depth A', self.da),
                       ('Depth B', self.db), ('Waveform MW', self.wave), ('Switch *  (0-7)', self.sw)):
            f.addRow(lab, w)
        f.addRow(self.mx)
        self.lay.addWidget(g)
        h = QGroupBox('Depth change (MD) / hardware LFO (OPNA #)'); f2 = QFormLayout(h)
        self.use_md = QCheckBox('add MD'); self.md_s, self.md_d, self.md_r = spin(0, 255, 3), spin(-128, 127, 2), spin(0, 255, 4)
        self.use_hw = QCheckBox('add # hardware LFO'); self.hw_on, self.hw_d = spin(0, 1, 1), spin(0, 7, 3)
        f2.addRow(self.use_md); f2.addRow('MD speed', self.md_s); f2.addRow('MD depth change', self.md_d)
        f2.addRow('MD repeat (0=inf)', self.md_r); f2.addRow(self.use_hw); f2.addRow('# on/off', self.hw_on); f2.addRow('# depth', self.hw_d)
        self.lay.addWidget(h)
        self.plot = Plot(); self.lay.addWidget(self.plot)
        self.finish()
        for w in self.findChildren(QSpinBox): w.valueChanged.connect(self.update_out)
        for w in self.findChildren(QCheckBox): w.toggled.connect(self.update_out)
        self.slot.currentIndexChanged.connect(self.update_out); self.update_out()

    def update_out(self):
        sl = ['M', 'MA', 'MB'][self.slot.currentIndex()]
        parts = [f'{sl}{self.delay.value()},{self.speed.value()},{self.da.value()},{self.db.value()}',
                 f'MW{self.wave.value()}' if self.slot.currentIndex() == 0 else f'MW{["", "A", "B"][self.slot.currentIndex()]}{self.wave.value()}']
        if self.mx.isChecked(): parts.append('MX1' if self.slot.currentIndex() == 0 else f'MX{sl[1]}1')
        parts.append(f'*{self.sw.value()}')
        if self.use_md.isChecked(): parts.append(f'MD{self.md_s.value()},{self.md_d.value()},{self.md_r.value()}')
        if self.use_hw.isChecked(): parts.append(f'#{self.hw_on.value()},{self.hw_d.value()}')
        self.out.setText(' '.join(parts))
        import random
        w, n, rnd = self.wave.value(), 200, random.Random(1)
        tri = lambda ph: 4 * ph if ph < .25 else 2 - 4 * ph if ph < .75 else 4 * ph - 4
        shape = {0: tri, 1: lambda ph: 2 * ph - 1, 2: lambda ph: 1 if ph < .5 else -1}
        pts, held = [], 0
        for i in range(n):
            if w == 3 and i % 25 == 0: held = rnd.uniform(-1, 1)
            y = held if w == 3 else shape[w]((i / n * 3) % 1) if w in shape else 0
            pts.append((i / n, 0.5 + 0.45 * y))
        self.plot.set_points(pts if w <= 3 else [], 'preview shape (waveform only)' if w <= 3 else 'no preview for MW4-6')


class SSGPanel(SnippetPanel):
    def __init__(self, win):
        super().__init__(win)
        g = QGroupBox('Software envelope  E'); f = QFormLayout(g)
        self.fmt = QComboBox(); self.fmt.addItems(['Format 1: AL,DD,SR,RR', 'Format 2: AR,DR,SR,RR,SL[,AL]'])
        self.a, self.b, self.c, self.d, self.e, self.al = spin(0, 255, 31), spin(-15, 31, 5), spin(0, 255, 2), spin(0, 255, 7), spin(0, 15, 8), spin(0, 15, 15)
        self.rows = {}
        for k, w in (('a', self.a), ('b', self.b), ('c', self.c), ('d', self.d), ('e', self.e), ('al', self.al)):
            lab = QLabel(); self.rows[k] = lab; f.addRow(lab, w)
        f.insertRow(0, 'Format', self.fmt)
        self.ex = QCheckBox('EX1: envelope speed fixed (not tempo-linked)'); f.addRow(self.ex)
        self.lay.addWidget(g)
        h = QGroupBox('Tone / noise'); f2 = QFormLayout(h)
        self.preset = QCheckBox('use preset @n (0-9)'); self.pn = spin(0, 9, 0)
        self.mix = QComboBox(); self.mix.addItems(['(none)', 'P1  tone', 'P2  noise', 'P3  tone + noise'])
        self.noise = spin(0, 31, 8); self.use_w = QCheckBox('w noise frequency')
        f2.addRow(self.preset, self.pn); f2.addRow('Mixer', self.mix); f2.addRow(self.use_w, self.noise)
        self.lay.addWidget(h)
        self.plot = Plot(); self.lay.addWidget(self.plot); self.finish()
        for w in self.findChildren(QSpinBox): w.valueChanged.connect(self.update_out)
        for w in self.findChildren(QCheckBox): w.toggled.connect(self.update_out)
        self.fmt.currentIndexChanged.connect(self.update_out); self.mix.currentIndexChanged.connect(self.update_out); self.update_out()

    def update_out(self):
        f2 = self.fmt.currentIndex() == 1
        names = ['AR', 'DR', 'SR', 'RR', 'SL', 'AL'] if f2 else ['AL', 'DD', 'SR', 'RR', '', '']
        for (k, lab), n in zip(self.rows.items(), names):
            lab.setText(n or '-')
        for w, n in zip((self.a, self.b, self.c, self.d, self.e, self.al), names):
            w.setEnabled(bool(n))
        ranges = ([(0, 255), (-15, 15), (0, 255), (0, 255)] if not f2 else [(0, 31), (0, 31), (0, 31), (0, 15), (0, 15), (0, 15)])
        for w, (lo, hi) in zip((self.a, self.b, self.c, self.d, self.e, self.al), ranges): w.setRange(lo, hi)
        v = [self.a.value(), self.b.value(), self.c.value(), self.d.value(), self.e.value(), self.al.value()]
        parts = []
        if self.preset.isChecked(): parts.append(f'@{self.pn.value()}')
        else: parts.append('E' + ','.join(map(str, v[:5] if f2 else v[:4])))
        if f2 and not self.preset.isChecked() and v[5] != 15: parts[-1] += f',{v[5]}'
        if self.ex.isChecked(): parts.append('EX1')
        if self.mix.currentIndex(): parts.append(f'P{self.mix.currentIndex()}')
        if self.use_w.isChecked(): parts.append(f'w{self.noise.value()}')
        self.out.setText(' '.join(parts))
        if f2:   # schematic envelope: AR rise, DR fall to SL, SR slow fall, RR release
            ar, dr, sr, rr, sl = v[:5]
            peak = v[5] / 15 if v[5] else 1
            t1 = 0.05 + 0.2 * (1 - ar / 31); sus = peak * (1 - sl / 15 * .9)
            t2 = t1 + 0.05 + 0.2 * (1 - dr / 31); t3 = 0.7; end = max(0, sus * (1 - sr / 31 * .8))
            t4 = t3 + 0.05 + 0.25 * (1 - rr / 15)
            self.plot.set_points([(0, 0), (t1, peak), (t2, sus), (t3, end), (min(t4, 1), 0)], 'schematic only')
        else:
            self.plot.set_points([(0, 0), (.1, v[0] / 255), (.5, v[0] / 255 * .6), (.7, v[0] / 255 * .5), (.95, 0)], 'schematic only')


class PCMPanel(SnippetPanel):
    def __init__(self, win):
        super().__init__(win)
        g = QGroupBox('ADPCM / PCM part (J)'); f = QFormLayout(g)
        self.num = spin(0, 255, 0); self.use_rep = QCheckBox('loop points'); self.rs, self.re, self.rel = spin(0, 65535, 0, 80), spin(0, 65535, 0, 80), spin(-32768, 32767, 0, 80)
        self.vol = spin(0, 255, 128); self.pan = QComboBox(); self.pan.addItems(['p3 center', 'p1 right', 'p2 left'])
        f.addRow('Sample @', self.num); f.addRow(self.use_rep); f.addRow('repeat start', self.rs); f.addRow('repeat end', self.re)
        f.addRow('release', self.rel); f.addRow('Volume V (0-255)', self.vol); f.addRow('Pan (OPNA)', self.pan)
        self.lay.addWidget(g)
        r = QGroupBox('SSG rhythm (K part) shots'); rl = QVBoxLayout(r)
        row = QHBoxLayout()
        for n, s in (('bass', 'b'), ('snare', 's'), ('cymbal', 'c'), ('hi-hat', 'h'), ('tom', 't'), ('rim', 'i')):
            b = QPushButton(n); b.clicked.connect(lambda _=0, s=s: win.insert('\\' + s)); row.addWidget(b)
        rl.addLayout(row)
        row2 = QHBoxLayout(); row2.addWidget(QLabel('\\V master (0-63)')); self.mv = spin(0, 63, 48)
        bv = QPushButton('Insert'); bv.clicked.connect(lambda: win.insert(f'\\V{self.mv.value()}')); row2.addWidget(self.mv); row2.addWidget(bv)
        rl.addLayout(row2); self.lay.addWidget(r); self.finish()
        for w in self.findChildren(QSpinBox): w.valueChanged.connect(self.update_out)
        self.use_rep.toggled.connect(self.update_out); self.pan.currentIndexChanged.connect(self.update_out); self.update_out()

    def update_out(self):
        s = f'@{self.num.value()}'
        if self.use_rep.isChecked(): s += f',{self.rs.value()},{self.re.value()},{self.rel.value()}'
        self.out.setText(f'{s} V{self.vol.value()} p{[3, 1, 2][self.pan.currentIndex()]}')


# ---------------------------------------------------------------- main window
class Main(QMainWindow):
    def __init__(self, path=None):
        super().__init__()
        self.path, self.enc, self.mc, self.lplus, self.align = None, 'utf-8', None, 'ext', 'abs'
        self.doc = None
        self.settings = QSettings('PMDStudio', 'PMDStudio')
        self.ignore_export_warnings = self.settings.value('export/ignore_warnings', False, type=bool)
        self.player_exe = self.settings.value('player/98fmplayer_exe', '', type=str)
        self.player = PlayerBridge()
        self.setWindowTitle('PMD Studio v21d'); self.resize(1500, 900)
        pal = QApplication.palette(); self.dark = pal.window().color().lightness() < 128
        fixed = QFontDatabase.systemFont(QFontDatabase.FixedFont); fixed.setPointSize(11)
        self.ed = QPlainTextEdit(); self.ed.setFont(fixed); self.ed.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.ed.setTabStopDistance(32); self.setCentralWidget(self.ed)
        self.hl = Highlighter(self.ed.document(), self.dark)
        self.timer = QTimer(self, singleShot=True, interval=250, timeout=self.reparse)
        self.ed.textChanged.connect(self.timer.start)
        self.ed.cursorPositionChanged.connect(self.on_cursor)

        # parts dock
        self.tbl = QTableWidget(0, 5); self.tbl.setHorizontalHeaderLabels(['Part', 'Bars', 'Ticks', 'Loops', 'Issues'])
        self.tbl.verticalHeader().hide(); self.tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl.setSelectionBehavior(QTableWidget.SelectRows); self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tbl.cellClicked.connect(self.on_part_click)
        self.dock('Parts', self.tbl, Qt.LeftDockWidgetArea)

        # console dock (command-line view)
        box = QWidget(); v = QVBoxLayout(box); v.setContentsMargins(0, 0, 0, 0)
        self.con = QPlainTextEdit(); self.con.setReadOnly(True); self.con.setFont(fixed); self.con.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.cmd = QLineEdit(); self.cmd.setPlaceholderText('info | parts | trace A [from to] | loops | fold | fmt | export | clear')
        self.cmd.setFont(fixed); self.cmd.returnPressed.connect(self.run_cmd)
        v.addWidget(self.con, 1); v.addWidget(self.cmd)
        self.dock('Console  (command-line view)', box, Qt.BottomDockWidgetArea)

        # inspector dock
        tabs = QTabWidget()
        self.lfo, self.ssg, self.pcm = LFOPanel(self), SSGPanel(self), PCMPanel(self)
        tabs.addTab(self.lfo, 'LFO'); tabs.addTab(self.ssg, 'SSG'); tabs.addTab(self.pcm, 'PCM / Rhythm')
        self.dock('Inspector', tabs, Qt.RightDockWidgetArea)

        # Full-document read-only view, kept in sync with the editable source pane.
        full_box = QWidget(); full_layout = QVBoxLayout(full_box)
        full_layout.setContentsMargins(4, 4, 4, 4)
        full_toolbar = QHBoxLayout()
        self.full_mml_summary = QLabel('Live view of the complete MML editor buffer.')
        self.full_mml_summary.setWordWrap(True)
        full_toolbar.addWidget(self.full_mml_summary, 1)
        copy_full_btn = QPushButton('Copy all')
        copy_full_btn.clicked.connect(self.copy_full_mml_view)
        save_full_btn = QPushButton('Save Copy As…')
        save_full_btn.clicked.connect(self.save_full_mml_view)
        full_toolbar.addWidget(copy_full_btn); full_toolbar.addWidget(save_full_btn)
        full_layout.addLayout(full_toolbar)
        self.full_mml_text = QPlainTextEdit()
        self.full_mml_text.setReadOnly(True)
        self.full_mml_text.setFont(fixed)
        self.full_mml_text.setLineWrapMode(QPlainTextEdit.NoWrap)
        full_layout.addWidget(self.full_mml_text, 1)
        self.dock('Full MML View', full_box, Qt.RightDockWidgetArea)

        self.resizeDocks([d for d in self.findChildren(QDockWidget) if d.objectName() in ('Parts', 'Inspector', 'Full')], [230, 340, 380], Qt.Horizontal)
        self.resizeDocks([d for d in self.findChildren(QDockWidget) if d.objectName() == 'Console'], [230], Qt.Vertical)
        self.build_menu()
        self.status = QLabel('—'); self.statusBar().addPermanentWidget(self.status)
        ready_player = find_player(self.player_exe, os.path.dirname(os.path.abspath(__file__)))
        if ready_player:
            self.player_exe = ready_player
        self.player_status = QLabel('Player: 98FMPlayer ready' if ready_player else 'Player: 98FMPlayer not configured')
        self.statusBar().addPermanentWidget(self.player_status)
        self.build_playback_toolbar()
        if path: self.open_file(path)
        else: self.ed.setPlainText('#Title\t\tuntitled\n#Tempo\t\t120\n#Filename\t.M2\n\nA @000 o4 l4 V12\nA  cdef gab>c\n')

    def dock(self, title, w, area):
        d = QDockWidget(title, self); d.setObjectName(title.split()[0]); d.setWidget(w); self.addDockWidget(area, d); return d

    # --- menu
    def build_menu(self):
        m = self.menuBar(); f = m.addMenu('&File')
        def act(menu, text, fn, key=None, checkable=False):
            a = QAction(text, self); a.triggered.connect(fn)
            if key: a.setShortcut(QKeySequence(key))
            if checkable: a.setCheckable(True)
            menu.addAction(a); return a
        act(f, '&Open…', lambda: self.open_dialog(), 'Ctrl+O'); act(f, '&Save', self.save, 'Ctrl+S')
        act(f, 'Save &As…', self.save_as, 'Ctrl+Shift+S'); f.addSeparator(); act(f, '&Quit', self.close, 'Ctrl+Q')
        t = m.addMenu('&Tools')
        act(t, '&Format (aligned columns)', self.do_format, 'Ctrl+Shift+F')
        act(t, 'Detect && fold &loops', self.do_fold, 'Ctrl+L')
        t.addSeparator()
        b = act(t, 'Align columns by absolute bar (uncheck: per line)', self.set_align, checkable=True); b.setChecked(True)
        e = m.addMenu('&Export')
        act(e, 'Compile to .M / .M2 with official MC…', self.do_export, 'F9')
        act(e, 'Set MC.EXE path…', self.set_mc)
        e.addSeparator()
        self.ignore_warnings_action = act(e, 'Ignore export warnings', self.set_ignore_export_warnings,
                                          checkable=True)
        self.ignore_warnings_action.setChecked(self.ignore_export_warnings)
        p = m.addMenu('&Playback')
        act(p, '&Play current MML', self.play_current, 'F5')
        act(p, 'Pause / &Resume  (98FMPlayer F7)', self.pause_player, 'F7')
        act(p, '&Stop 98FMPlayer', self.stop_player, 'Shift+F5')
        p.addSeparator(); act(p, 'Set 98FMPlayer executable…', self.set_player)

    def build_playback_toolbar(self):
        tb = QToolBar('Playback', self); tb.setObjectName('PlaybackToolbar'); tb.setMovable(False)
        self.addToolBar(tb)
        a = QAction('▶ Play', self); a.triggered.connect(self.play_current); tb.addAction(a)
        a = QAction('Ⅱ Pause / Resume', self); a.triggered.connect(self.pause_player); tb.addAction(a)
        a = QAction('■ Stop', self); a.triggered.connect(self.stop_player); tb.addAction(a)
        tb.addSeparator()
        cfg = QAction('98FMPlayer…', self); cfg.triggered.connect(self.set_player); tb.addAction(cfg)

    def set_player(self):
        p, _ = QFileDialog.getOpenFileName(self, 'Locate 98FMPlayer', self.player_exe or '',
                                           '98FMPlayer (98fmplayer.exe);;Executable files (*.exe);;All files (*)')
        if not p:
            return
        found = find_player(p)
        if not found:
            QMessageBox.warning(self, 'Invalid player', 'Please select an existing 98fmplayer executable.')
            return
        self.player_exe = found
        self.settings.setValue('player/98fmplayer_exe', found)
        self.player_status.setText('Player: 98FMPlayer ready')
        self.log(f'98FMPlayer: {found}')

    def play_current(self):
        if not self.path and not self.save_as():
            return
        if not self.save():
            return
        exe = find_player(self.player_exe, os.path.dirname(os.path.abspath(__file__)))
        if not exe:
            QMessageBox.information(
                self, '98FMPlayer not configured',
                'Locate 98fmplayer.exe first using Playback → Set 98FMPlayer executable.\n\n'
                'PMD Studio uses 98FMPlayer to render the compiled .M/.M2 song.'
            )
            return
        self.player_exe = exe
        self.settings.setValue('player/98fmplayer_exe', exe)
        self.reparse()
        result = export.compile_full(self.path, mc=self.mc, options='/C')
        self.log(result.log.strip() or 'MC compiler produced no diagnostic output.')
        if not result.ok:
            QMessageBox.warning(
                self, 'Cannot play this MML',
                'PMD Studio could not compile the current MML to a .M/.M2 file.\n\n'
                'Check the MC.EXE / DOSBox setup (F9 uses the same compiler).'
            )
            self.player_status.setText('Player: compile failed')
            return
        outputs = [p for p in result.made if os.path.splitext(p)[1].lower() in ('.m2', '.m')]
        if not outputs:
            QMessageBox.warning(self, 'No PMD output', 'MC.EXE completed without producing a .M or .M2 file.')
            return
        # Prefer .M2 when the compiler emitted both formats.
        song = next((p for p in outputs if p.lower().endswith('.m2')), outputs[0])
        try:
            msg = self.player.start(exe, song)
            self.player_status.setText('Player: ' + os.path.basename(song))
            self.log(msg)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, '98FMPlayer launch failed', str(exc))
            self.player_status.setText('Player: launch failed')

    def pause_player(self):
        if self.player.pause_resume():
            self.player_status.setText('Player: pause toggled')
        else:
            self.log('Pause unavailable: open a song in 98FMPlayer first (Windows build required).')

    def stop_player(self):
        if self.player.stop():
            self.player_status.setText('Player: stop requested')
        else:
            self.player_status.setText('Player: not running')

    def set_align(self, on): self.align = 'abs' if on else 'rel'

    # --- files
    def open_dialog(self):
        p, _ = QFileDialog.getOpenFileName(self, 'Open MML', '', 'MML (*.mml *.mm *.txt);;All files (*)')
        if p: self.open_file(p)

    def open_file(self, p):
        text, self.enc = export.read_text(p); self.path = p
        self.ed.setPlainText(text); self.setWindowTitle(f'PMD Studio v21d — {os.path.basename(p)}'); self.reparse()
        self.log(f'opened {p}  ({self.enc})'); cli.cmd_info(self.doc, self.log)

    def save(self):
        if not self.path: return self.save_as()
        export.write_text(self.path, self.ed.toPlainText(), 'utf-8' if self.enc == 'utf-8' else 'cp932'); self.log(f'saved {self.path}'); return True

    def save_as(self):
        p, _ = QFileDialog.getSaveFileName(self, 'Save MML', self.path or '', 'MML (*.mml)')
        if p: self.path = p; self.setWindowTitle(f'PMD Studio v21d — {os.path.basename(p)}'); return self.save()

    def _update_full_mml_view(self):
        source = self.ed.toPlainText()
        if self.full_mml_text.toPlainText() != source:
            bar = self.full_mml_text.verticalScrollBar()
            old_value = bar.value()
            self.full_mml_text.setPlainText(source)
            bar.setValue(old_value)
        lines = max(1, source.count('\n') + 1)
        self.full_mml_summary.setText(
            f'Complete editor source · {lines:,} lines · {len(source):,} characters · live read-only view'
        )

    def copy_full_mml_view(self):
        source = self.ed.toPlainText()
        QApplication.clipboard().setText(source)
        self.status.setText(f'Copied full MML source ({len(source):,} characters).')

    def save_full_mml_view(self):
        if self.path:
            base, _ext = os.path.splitext(os.path.basename(self.path))
            initial = os.path.join(os.path.dirname(os.path.abspath(self.path)), base + '_full.mml')
        else:
            initial = 'full_source.mml'
        target, _ = QFileDialog.getSaveFileName(
            self, 'Save complete MML source copy', initial, 'PMD MML (*.mml *.mm);;Text (*.txt);;All files (*)'
        )
        if not target:
            return False
        try:
            export.write_text(target, self.ed.toPlainText() + '\n',
                              'utf-8' if self.enc == 'utf-8' else 'cp932')
        except (OSError, UnicodeError) as exc:
            QMessageBox.critical(self, 'Could not save MML copy', str(exc))
            return False
        self.status.setText(f'Saved full MML copy: {target}')
        return True

    # --- analysis
    def reparse(self):
        self.doc = Document(self.ed.toPlainText(), lplus=self.lplus)
        self._update_full_mml_view()
        warn = {}
        for p, msg in self.doc.warnings(): warn.setdefault(p, []).append(msg)
        self.tbl.setRowCount(0)
        for pid, r in self.doc.results.items():
            row = self.tbl.rowCount(); self.tbl.insertRow(row)
            iss = warn.get(pid, [])
            vals = [pid, f'{float(r.ticks) / self.doc.bar_ticks:.3f}', cli.fmt_ticks(r.ticks),
                    str(sum(1 for x in r.log if x.tok.kind == 'loop_open')), str(len(iss)) if iss else '']
            for c, t in enumerate(vals):
                it = QTableWidgetItem(t)
                if c == 4 and iss: it.setToolTip('\n'.join(iss)); it.setForeground(QColor('#d97706'))
                if c in (1, 2, 3): it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.tbl.setItem(row, c, it)
        self.on_cursor()

    def on_part_click(self, row, _):
        pid = self.tbl.item(row, 0).text()
        for l in self.doc.lines:
            if l.kind == 'part' and pid in split_ids(l.block.ids):
                c = QTextCursor(self.ed.document().findBlockByNumber(l.lineno)); self.ed.setTextCursor(c); self.ed.setFocus(); break
        self.run_cmd(f'trace {pid} 0 400')

    def on_cursor(self):
        if not self.doc: return
        c = self.ed.textCursor(); ln, col = c.blockNumber(), c.positionInBlock()
        for l in self.doc.lines:
            if l.kind == 'part' and l.lineno == ln:
                b, r = l.block, self.doc.result_of(l.block)
                n = len(tokenize(self.ed.document().findBlockByNumber(ln).text()[l.body_col:max(l.body_col, col)]))
                n = min(n, len(b.tokens))
                rec = r.first.get(id(b.tokens[n - 1])) if n else (r.first.get(id(b.tokens[0])) if b.tokens else None)
                if rec:
                    self.status.setText(f'part {b.ids}   bar {cli.bars(self.doc, rec.tick).strip()}   tick {cli.fmt_ticks(rec.tick)}   '
                                        f'o{rec.oct}  default len {cli.fmt_ticks(rec.deflen)}')
                    return
        self.status.setText(f'line {ln + 1}')

    # --- console
    def log(self, s=''): self.con.appendPlainText(str(s))

    def run_cmd(self, text=None):
        t = (text if isinstance(text, str) else self.cmd.text()).strip()
        if not isinstance(text, str): self.cmd.clear()
        if not t: return
        self.log(f'> {t}'); a = t.split(); k = a[0].lower()
        if not self.doc: self.reparse()
        try:
            if k == 'info': cli.cmd_info(self.doc, self.log)
            elif k == 'parts': self.log(' '.join(self.doc.results))
            elif k == 'loops': cli.cmd_loops(self.doc, self.log)
            elif k == 'trace' and len(a) > 1:
                cli.cmd_trace(self.doc, a[1], int(a[2]) if len(a) > 2 else 0, int(a[3]) if len(a) > 3 else None, 400, out=self.log)
            elif k == 'fold': self.do_fold()
            elif k == 'fmt': self.do_format()
            elif k == 'export': self.do_export()
            elif k == 'clear': self.con.clear()
            else: self.log('commands: info | parts | trace PART [from to] | loops | fold | fmt | export | clear')
        except Exception as e:
            self.log(f'error: {e}')

    # --- editing actions
    def insert(self, s):
        if s: self.ed.textCursor().insertText(s + ' '); self.ed.setFocus()

    def _replace_all(self, text):
        c = self.ed.textCursor(); c.beginEditBlock(); c.select(QTextCursor.Document); c.insertText(text); c.endEditBlock()

    def do_format(self):
        self.reparse(); self._replace_all(format_document(self.doc, align=self.align)); self.log('formatted (tokens unchanged)')

    def do_fold(self):
        self.reparse(); rep = fold_document(self.doc)
        for pid, m in rep: self.log(f'  [{pid}] {m}')
        folded = sum(1 for _pid, msg in rep if not msg.startswith('skipped folding:'))
        self.log(f'{folded} change(s); timing verified identical by simulation' if folded else 'nothing safely foldable')
        # Keep compact one-token-per-space layout only after a real fold.
        if folded: self._replace_all(space_document(self.doc))

    def set_mc(self):
        p, _ = QFileDialog.getOpenFileName(self, 'Locate MC.EXE', '', 'Compiler (MC.EXE MC.COM);;All files (*)')
        if p: self.mc = p; self.log(f'MC compiler: {p}')

    def set_ignore_export_warnings(self, checked=False):
        self.ignore_export_warnings = bool(checked)
        self.settings.setValue('export/ignore_warnings', self.ignore_export_warnings)

    def do_export(self):
        self.reparse()
        warnings = self.doc.warnings() if self.doc else []
        if warnings and not self.ignore_export_warnings:
            preview = '\n'.join(f'[{pid}] {message}' for pid, message in warnings[:8])
            if len(warnings) > 8:
                preview += f'\n… and {len(warnings) - 8} more'
            answer = QMessageBox.question(
                self, 'Export warnings',
                f'The document has {len(warnings)} non-fatal export warning(s):\n\n'
                f'{preview}\n\nContinue compiling anyway?',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                self.log('export cancelled — warnings were not accepted')
                return
        elif warnings:
            self.log(f'Ignoring {len(warnings)} non-fatal export warning(s); compiler errors remain active.')
        if not self.path and not self.save_as(): return
        if not self.save(): return
        ok, msg, made = export.compile_mml(self.path, self.mc)
        self.log(msg.strip()); self.log('OK: ' + ', '.join(made) if ok else 'export failed')
        if not ok and not export.find_mc(self.mc):
            QMessageBox.information(self, 'Compiler needed', msg)


def run(argv):
    app = QApplication(sys.argv[:1]); app.setStyle('Fusion')
    w = Main(argv[0] if argv else None); w.show(); sys.exit(app.exec())


if __name__ == '__main__':
    run(sys.argv[1:])
