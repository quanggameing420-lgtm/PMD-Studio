"""Command-line front end / debug view:  python -m pmdstudio <command> file.mml"""
import os as _os, sys as _sys
if not __package__:      # started as a plain script (e.g. F5 in an IDE): make the package importable
    _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
    __package__ = 'pmdstudio'
    __import__('pmdstudio')
import argparse, cmd as _cmd, os, re, sys
from fractions import Fraction as F
from .document import Document, split_ids
from .layout import format_document
from .fold import fold_document
from . import export


def load(path, **kw):
    text, enc = export.read_text(path)
    return Document(text, **kw), text, enc


def bars(doc, t):
    B, beat = doc.bar_ticks, F(doc.zen, 4)
    t = F(t)
    return f'{int(t // B) + 1:>3}:{int((t % B) // beat) + 1}+{float(t % beat):<5g}'


def fmt_ticks(x):
    x = F(x)
    return str(int(x)) if x.denominator == 1 else f'{float(x):.2f}'


def cmd_info(doc, out=print):
    out(f'{"part":<5}{"ticks":>8}{"bars":>9}  {"L-point":>8}  loops   notes  info')
    for pid, r in doc.results.items():
        nn = sum(1 for x in r.log if x.tok.kind == 'note')
        nl = sum(1 for x in r.log if x.tok.kind == 'loop_open')
        lp = fmt_ticks(r.loop_tick) if r.loop_tick is not None else '-'
        flag = 'infinite loop' if r.infinite else ''
        out(f'{pid:<5}{fmt_ticks(r.ticks):>8}{float(r.ticks) / doc.bar_ticks:>9.3f}  {lp:>8}  {nl:>5}  {nn:>5}  {flag}')
    w = doc.warnings()
    if w:
        out('')
        for p, m in w:
            out(f'  warning [{p}] {m}')
    else:
        out('\nno warnings')


def effect_name(tok, pid=''):
    """Human-readable PMD command name for the Trace effect column."""
    x, k = tok.text, tok.kind
    if k == 'cmd':
        u = x.upper()
        if re.fullmatch(r'@\d+', x):
            if pid.startswith('R'): return 'rhythm sample / voice select (@)'
            if pid in ('G', 'H', 'I'): return 'SSG preset envelope select (@)'
            if pid == 'J': return 'ADPCM sample select (@)'
            return 'FM instrument select (@)'
        if u.startswith('MP'): return 'pitch slide (MP)'
        if u.startswith('MM'): return 'LFO operator mask (MM)'
        if u.startswith('MW'): return 'LFO waveform (MW)'
        if u.startswith('MA') or u.startswith('MB'): return 'LFO setting A/B (' + u[:2] + ')'
        if u.startswith('MX'): return 'LFO Timer A speed select (MX)'
        if u.startswith('MD'): return 'LFO depth / waveform control (MD)'
        if u.startswith('M'): return 'LFO setting (M)'
        if u.startswith('DD'): return 'relative detune (DD)'
        if u.startswith(('DF', 'DS', 'DP', 'DR')):
            return {'DF': 'FM chip-part mixer attenuation (DF)', 'DS': 'SSG chip-part mixer attenuation (DS)',
                    'DP': 'ADPCM chip-part mixer attenuation (DP)', 'DR': 'rhythm chip-part mixer attenuation (DR)'}[u[:2]]
        if u.startswith('D'): return 'detune (D)'
        if u.startswith('I'): return 'bend-range detune (I)'
        if u.startswith('EX'): return 'envelope speed mode (EX)'
        if u.startswith('E'): return 'software volume envelope (E)'
        if u.startswith('FB'): return 'FM feedback level (FB)'
        if u.startswith('SK'): return 'FM operator key-on delay (sk)'
        if u.startswith('O') and len(x) > 1: return 'FM operator total level (O)'
        if x.startswith('s') and len(x) > 1: return 'FM operator flag (s)'
        if u.startswith('H'): return 'hardware LFO pitch/amplitude depth (H)'
        if x.startswith('#'): return 'hardware LFO activation/frequency (#)'
        if u.startswith('PX'): return 'extended panning (px)'
        if x.startswith('_M'): return 'global transpose (_M)'
        if x.startswith('__'): return 'relative transpose (__)'
        if x.startswith('_'): return 'transpose (_)'
        if x.startswith('*'): return 'LFO enable/disable (*)'
        if x.startswith('V'): return 'absolute volume (V)'
        if x.startswith('v'): return 'relative volume (v)'
        if x.startswith('('): return 'volume decrease ('
        if x.startswith(')'): return 'volume increase )'
        if x.startswith('Q'): return 'coarse quantization (Q)'
        if x.startswith('q'): return 'key-off / quantization (q)'
        if x.startswith('P'): return 'SSG channel mode (P)'
        if x.startswith('w'): return 'SSG noise frequency (w)'
        if x.startswith('p'): return 'panning (p)'
        if x.startswith('t'): return 'tempo (t)'
        if u.startswith('C'): return 'clock / zenlen (C)'
        if u.startswith('R'): return 'rhythm pattern call (R)'
        if x.startswith('S'): return 'loop control (S)'
        if x.startswith('B'): return 'pitch bend range (B)'
        if x.startswith('F'): return 'FM feedback / setting (F)'
        if x.startswith('X'): return 'octave direction toggle (X)'
        return f'PMD command {x}'
    names = {
        'keysig': 'key signature', 'deflen': 'default note length (l)',
        'octave': 'set octave (o)', 'octsh': 'relative octave shift (< / >)',
        'loop_open': 'loop start ([)', 'loop_close': 'loop end (])',
        'loop_exit': 'loop break (:)', 'gloop': 'global channel loop (L)',
        'rest': 'rest (r)', 'note': 'note', 'tie': 'tie / slur (& / &&)',
        'ext': 'extend previous note (^)', 'lplus': 'modify previous note length (l+ / l- / l= / l^)',
        'shot': 'rhythm trigger / RSS control (\\)', 'macro': 'sequence macro call (!)',
        'port_open': 'portamento start ({)', 'port_close': 'portamento end (})',
        'comment': 'comment', 'raw': 'unrecognized token',
    }
    if k == 'shot':
        # RSS global/per-drum volume, drum triggers, and pan prefixes.
        if x.startswith('\\V'): return 'RSS global volume (\\V)'
        if x.startswith('\\v'): return 'RSS per-drum volume (\\v)'
        low = x.lower()
        drum = {
            '\\b': 'bass drum trigger (\\b)',
            '\\s': 'snare trigger (\\s)',
            '\\t': 'tom trigger (\\t)',
            '\\h': 'hi-hat trigger (\\h)',
            '\\c': 'cymbal trigger (\\c)',
            '\\i': 'rim-shot trigger (\\i)',
        }
        for command, label in drum.items():
            if low.startswith(command):
                return label
        if low.startswith(('\\r', '\\l', '\\m')):
            return 'RSS panning control (right / left / center)'
        return 'RSS rhythm command (' + x + ')'
    return names.get(k, k)


def trace_rows(doc, pid, start=0, end=None, limit=200, first=False, include_notes=True, include_octave=True):
    """Structured trace for one part: a list of dicts (also used by the clickable Trace window)."""
    if pid not in doc.results:
        return []
    rows, seen = [], set()
    for rec in doc.results[pid].log:
        if rec.tick < start or (end is not None and rec.tick >= end):
            continue
        if not include_notes and rec.tok.kind in ('note', 'rest', 'tie', 'ext', 'lplus'):
            continue
        if not include_octave and (rec.tok.kind in ('octave', 'octsh') or rec.tok.text.upper() == 'X'):
            continue
        if first:
            if id(rec.tok) in seen:
                continue
            seen.add(id(rec.tok))
        effect = effect_name(rec.tok, pid)
        detail = rec.note if rec.note and rec.note not in ('cmd', 'shot', effect) and not rec.tok.text.startswith('@') else ''
        extra = f' len={fmt_ticks(rec.dur)}' if rec.tok.kind in ('note', 'rest', 'ext') else ''
        rows.append({'rec': rec, 'tick': rec.tick, 'bar': bars(doc, rec.tick).strip(), 'oct': rec.oct,
                     'deflen': fmt_ticks(rec.deflen), 'token': rec.tok.text, 'effect': effect,
                     'detail': (detail + extra).strip(), 'iter': rec.ctx or '',
                     'line': rec.tok.line, 'col': rec.tok.col})
        if len(rows) >= limit:
            break
    return rows


def cmd_trace(doc, pid, start=0, end=None, limit=200, first=False, include_notes=True, include_octave=True, out=print):
    if pid not in doc.results:
        out(f'no such part {pid!r}; parts: {" ".join(doc.results)}'); return
    r = doc.results[pid]
    out(f'part {pid}   tick  bar:beat+tick  state        token            effect')
    n = 0
    seen = set()
    for rec in r.log:
        if rec.tick < start or (end is not None and rec.tick >= end):
            continue
        if not include_notes and rec.tok.kind in ('note', 'rest', 'tie', 'ext', 'lplus'):
            continue
        if not include_octave and (rec.tok.kind in ('octave', 'octsh') or rec.tok.text.upper() == 'X'):
            continue
        if first:
            if id(rec.tok) in seen: continue
            seen.add(id(rec.tok))
        extra = f' len={fmt_ticks(rec.dur)}' if rec.tok.kind in ('note', 'rest', 'ext') else ''
        effect = effect_name(rec.tok, pid)
        detail = rec.note if rec.note and rec.note not in ('cmd', 'shot', effect) and not rec.tok.text.startswith('@') else ''
        out(f'{fmt_ticks(rec.tick):>9}  {bars(doc, rec.tick)}  o{rec.oct} l={fmt_ticks(rec.deflen):<4} '
            f'{rec.tok.text:<14} {effect:<34} {detail}{extra}  {("iter " + rec.ctx) if rec.ctx else ""}')
        n += 1
        if n >= limit:
            out(f'... stopped after {limit} rows (use --limit)'); break
    if r.truncated:
        out('(simulation log truncated)')


def cmd_loops(doc, out=print):
    out('loop structure per part:')
    for pid in doc.results:
        for rec in doc.results[pid].log:
            if rec.tok.kind == 'loop_open' and not rec.ctx:
                out(f'  {pid}: {rec.note:<10} starts at bar {bars(doc, rec.tick).strip()}')


def cmd_fold(doc, out=print, **kw):
    rep = fold_document(doc, **kw)
    for pid, m in rep:
        out(f'  [{pid}] {m}')
    folded = sum(1 for _pid, msg in rep if not msg.startswith('skipped folding:'))
    out(f'{folded} change(s); timing verified identical by simulation' if folded else 'nothing safely foldable')


def main(argv=None):
    ap = argparse.ArgumentParser(prog='pmdstudio', description='PMD MML analyser / formatter / debugger')
    sub = ap.add_subparsers(dest='cmd', required=True)

    def common(p):
        p.add_argument('file')
        p.add_argument('--bar', type=int, help='ticks per bar (default: zenlen)')
    for n, h in (('info', 'per-part length table + warnings'), ('loops', 'show loop structure'),
                 ('trace', 'event-by-event debug listing'), ('fmt', 'rewrite with aligned columns'),
                 ('fold', 'detect repeats and fold into [..]n'), ('export', 'compile with the official MC'),
                 ('view', 'interactive debug console')):
        p = sub.add_parser(n, help=h); common(p)
        if n == 'trace':
            p.add_argument('part'); p.add_argument('--from', dest='frm', type=int, default=0)
            p.add_argument('--to', type=int); p.add_argument('--limit', type=int, default=200)
            p.add_argument('--first', action='store_true', help='source order, first visit only')
            p.add_argument('--no-notes', action='store_true', help='omit notes/rests from trace')
            p.add_argument('--no-octave', action='store_true', help='omit octave-setting and octave-shift commands')
        if n in ('fmt', 'fold'):
            p.add_argument('-o', '--output'); p.add_argument('-i', '--in-place', action='store_true')
            p.add_argument('--align', choices=['abs', 'rel'], default='abs')
            p.add_argument('--no-ruler', action='store_true')
        if n == 'fold':
            p.add_argument('--min-saving', type=int, default=2)
            p.add_argument('--max-len', type=int, default=48)
        if n == 'export':
            p.add_argument('--mc'); p.add_argument('--no-format', action='store_true')
            p.add_argument('--allow-invalid-loops', action='store_true', help='run MC despite PMD Studio loop-bracket preflight errors')
    a = ap.parse_args(argv)
    doc, text, enc = load(a.file, bar=a.bar)
    if a.cmd == 'info': cmd_info(doc)
    elif a.cmd == 'loops': cmd_loops(doc)
    elif a.cmd == 'trace': cmd_trace(doc, a.part, a.frm, a.to, a.limit, a.first,
                                      include_notes=not a.no_notes, include_octave=not a.no_octave)
    elif a.cmd in ('fmt', 'fold'):
        if a.cmd == 'fold':
            cmd_fold(doc, max_len=a.max_len, min_saving=a.min_saving) if False else \
                cmd_fold(doc, maxlen=a.max_len, min_saving=a.min_saving)
        res = format_document(doc, align=a.align, ruler=not a.no_ruler)
        if a.in_place: export.write_text(a.file, res, enc if enc != 'utf-8' else 'utf-8')
        elif a.output: export.write_text(a.output, res, 'utf-8' if enc == 'utf-8' else 'cp932')
        else: sys.stdout.write(res)
    elif a.cmd == 'export':
        path = a.file
        if not a.no_format and not a.allow_invalid_loops:
            res = format_document(doc)
            path = os.path.splitext(a.file)[0] + '.formatted.mml'
            export.write_text(path, res)
        r = export.compile_full(path, mc=a.mc, options='/C', allow_invalid_loops=a.allow_invalid_loops)
        ok, msg, made = r.ok, r.log, [os.path.basename(x) for x in r.made]
        print(msg.strip()); print('OK: ' + ', '.join(made) if ok else 'FAILED')
        sys.exit(0 if ok else 1)
    elif a.cmd == 'view': Console(doc, a.file).cmdloop()


class Console(_cmd.Cmd):
    """Interactive debug view of the active MML file."""
    intro = 'PMD Studio console. Type help.   parts | info | trace A [from to] | loops | fold | fmt | reload | quit'
    prompt = 'pmd> '

    def __init__(self, doc, path):
        super().__init__(); self.doc, self.path = doc, path

    def do_info(self, _): cmd_info(self.doc)
    def do_parts(self, _): print(' '.join(self.doc.results))
    def do_loops(self, _): cmd_loops(self.doc)
    def do_fold(self, _): cmd_fold(self.doc)
    def do_fmt(self, _): print(format_document(self.doc))
    def do_trace(self, arg):
        a = arg.split()
        if not a: print('usage: trace PART [from_tick [to_tick]]'); return
        cmd_trace(self.doc, a[0], int(a[1]) if len(a) > 1 else 0, int(a[2]) if len(a) > 2 else None)
    def do_reload(self, _):
        self.doc, _t, _e = load(self.path); print('reloaded')
    def do_quit(self, _): return True
    do_exit = do_EOF = do_quit


if __name__ == '__main__':
    main()
