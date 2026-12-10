"""Timing/state simulation of one PMD part: durations, loops, `L` point, event log."""
import re
from dataclasses import dataclass, field
from fractions import Fraction as F

SEMI = {'c': 0, 'd': 2, 'e': 4, 'f': 5, 'g': 7, 'a': 9, 'b': 11}
_LENRX = re.compile(r'^(?:%(\d+)|(\d+))?(\.*)$')


class Loop:
    """[ body_a : body_b ]count   (count 0 = infinite)."""
    def __init__(self, open_tok, body_a, body_b, count, close_tok):
        self.open, self.body_a, self.body_b = open_tok, body_a, body_b
        self.count, self.close = count, close_tok


def build_tree(tokens, warns=None, loop_default=0):
    """Flat token list -> nested list of Token | Loop."""
    warns = warns if warns is not None else []
    root = []; stack = []          # stack items: [open_tok, cur_list, a_list|None]
    cur = root
    for t in tokens:
        if t.kind == 'loop_open':
            stack.append([t, [], None, cur]); cur = stack[-1][1]
        elif t.kind == 'loop_exit' and stack:
            stack[-1][2] = stack[-1][1]; stack[-1][1] = []; cur = stack[-1][1]
        elif t.kind == 'loop_close':
            if not stack:
                warns.append(f"unmatched '{t.text}'"); cur.append(t); continue
            op, body, a, parent = stack.pop()
            n = int(t.text[1:]) if len(t.text) > 1 else loop_default
            node = Loop(op, a if a is not None else body, body if a is not None else None, n, t)
            parent.append(node); cur = parent
        else:
            cur.append(t)
    while stack:
        op, body, a, parent = stack.pop()
        warns.append("unclosed '['")
        parent.append(Loop(op, a if a is not None else body, body if a is not None else None, 1, None))
        cur = parent
    return root


def flatten(nodes):
    out = []
    for n in nodes:
        if isinstance(n, Loop):
            out.append(n.open); out += flatten(n.body_a)
            if n.body_b is not None:
                from .lexer import Token
                out.append(Token('loop_exit', ':')); out += flatten(n.body_b)
            from .lexer import Token
            out.append(n.close if n.close is not None else Token('loop_close', f']{n.count}'))
        else:
            out.append(n)
    return out


def node_text(n):
    if isinstance(n, Loop):
        s = '[' + ' '.join(node_text(x) for x in n.body_a)
        if n.body_b is not None:
            s += ' : ' + ' '.join(node_text(x) for x in n.body_b)
        return s + (n.close.text if n.close is not None else f']{n.count}')
    return n.text


@dataclass
class Rec:
    tick: F
    tok: object
    note: str = ''          # human-readable effect
    dur: F = F(0)
    pitch: int = None
    oct: int = 4
    deflen: F = F(24)
    ctx: str = ''           # loop iteration context
    instrument: int = None  # current @n instrument (used by SSG rhythm R-parts)


@dataclass
class Result:
    ticks: F = F(0)
    loop_tick: F = None
    infinite: bool = False
    end_deflen: F = None
    inf_start: F = None     # first infinite [ ] loop: where it starts ...
    inf_len: F = None       # ... and the length of ONE pass (A + B), the driver repeats it forever
    log: list = field(default_factory=list)
    first: dict = field(default_factory=dict)   # id(token) -> Rec (first visit)
    warns: list = field(default_factory=list)
    truncated: bool = False


class Sim:
    """Follows the PMD manual: loops restore octave and default length at each repeat and leave them at the
    end-of-body value afterwards; l+ l- l= l^ (and &N) modify the previous note's length."""
    def __init__(self, zen=96, octave_reverse=False, lplus='ext', restore_l=True,
                 rhythm_len=None, cap=300000, loop_default=0):
        self.zen, self.rev, self.lplus = zen, octave_reverse, lplus
        self.restore_l, self.rl, self.cap, self.ld = restore_l, rhythm_len or {}, cap, loop_default
        self.mute = 0

    def ticks(self, spec, default):
        m = _LENRX.match(spec)
        if not m:
            return default
        pct, div, dots = m.groups()
        if pct:   t = F(int(pct))
        elif div: t = F(self.zen, int(div)) if int(div) else default
        else:     t = default
        return t * F(3, 2) ** len(dots)        # each dot multiplies the length by 1.5 (manual 4-9)

    def run(self, tokens, init_deflen=None):
        r = Result(); self.r = r
        self.st = dict(oct=4, deflen=init_deflen if init_deflen is not None else F(self.zen, 4), tie=False, last=None, pitch=None, t=F(0), tr=0, mtr=0, instrument=None, ks={})
        self._nodes(build_tree(tokens, r.warns, self.ld), '')
        r.ticks = self.st['t']
        r.end_deflen = self.st['deflen']       # R patterns inherit it (the compiler keeps `l` across R definitions)
        return r

    # -- internals -------------------------------------------------
    def _warn(self, msg):
        if not self.mute:
            self.r.warns.append(msg)

    def _emit(self, tok, note='', dur=F(0), pitch=None, ctx=''):
        s, r = self.st, self.r
        rec = Rec(s['t'], tok, note, dur, pitch, s['oct'], s['deflen'], ctx, s.get('instrument'))
        if self.mute:
            return rec
        if id(tok) not in r.first:
            r.first[id(tok)] = rec
        if len(r.log) < self.cap:
            r.log.append(rec)
        else:
            r.truncated = True
        return rec

    def _nodes(self, nodes, ctx):
        for n in nodes:
            self._loop(n, ctx) if isinstance(n, Loop) else self._tok(n, ctx)

    def _loop(self, n, ctx):
        s, r = self.st, self.r
        if self.mute:                          # compile-time view: body once, in text order
            self._nodes(n.body_a, ctx)
            if n.body_b is not None: self._nodes(n.body_b, ctx)
            return
        self._emit(n.open, f'loop x{n.count or "inf"}', ctx=ctx)
        start = (s['oct'], s['deflen'])
        iters = n.count if n.count else 1
        t_open = s['t']
        if not n.count:
            r.infinite = True
        for it in range(iters):
            s['oct'], s['deflen'] = start      # restored every time the loop restarts
            c = f'{ctx}{it + 1}/{iters or "inf"} '
            self._nodes(n.body_a, c)
            if n.body_b is not None and it != iters - 1:
                self._nodes(n.body_b, c)
        # after the loop: values as they are at the `]` in the text (whole body, ':' ignored)
        keep = {k: s[k] for k in ('t', 'last', 'pitch', 'tie', 'tr', 'mtr')}
        s['oct'], s['deflen'] = start
        self.mute += 1
        self._nodes(n.body_a, ctx)
        if n.body_b is not None: self._nodes(n.body_b, ctx)
        self.mute -= 1
        end = (s['oct'], s['deflen'])
        if not n.count and r.inf_start is None:
            # the mute pass above advanced t over A and B: that is one real pass of the loop
            full = s['t'] - keep['t']      # the mute pass walked A (and B) once more from keep['t']
            if full > 0:
                r.inf_start, r.inf_len = t_open, full
        s.update(keep); s['oct'], s['deflen'] = end
        if n.close is not None:
            self._emit(n.close, 'loop end', ctx=ctx)

    def _modify_last(self, t, op, spec, ctx):
        s = self.st
        if self.mute:
            return
        rec = s['last']
        if rec is None:
            self._warn(f"'{t.text}' with no previous note"); self._emit(t, 'no previous note', ctx=ctx); return
        if op in '+-':
            d = self.ticks(spec, s['deflen']); new = rec.dur + (d if op == '+' else -d)
        elif op == '=':
            new = self.ticks(spec, s['deflen'])
        else:
            new = rec.dur * int(spec or 1)
        diff = new - rec.dur
        self._emit(t, f'previous length {float(rec.dur):g} -> {float(new):g}', diff, None, ctx)
        rec.dur = new; s['t'] += diff

    def _tok(self, t, ctx):
        s, k, x = self.st, t.kind, t.text
        if k == 'note':
            n, acc, ln = re.match(r'([a-gx])([+\-=]?)(.*)$', x).groups()
            d = self.ticks(ln, s['deflen'])
            semi = {'+': 1, '-': -1, '=': 0}[acc] if acc else s['ks'].get(n, 0)
            p = s['pitch'] if n == 'x' else \
                s['oct'] * 12 + SEMI[n] + semi + s['tr'] + s['mtr']
            s['pitch'] = p
            rec = self._emit(t, f'note {n}{acc} o{s["oct"]}', d, p, ctx)
            s['t'] += d; s['last'] = rec
        elif k == 'keysig':
            sign, names = x[2], x[3:-1].lower()
            for ch in names:
                if sign == '=':
                    s['ks'].pop(ch, None)
                else:
                    s['ks'][ch] = 1 if sign == '+' else -1
            self._emit(t, f'key signature {x[1:]}', ctx=ctx)
        elif k == 'rest':
            d = self.ticks(x[1:], s['deflen'])
            rec = self._emit(t, 'rest', d, None, ctx)
            s['t'] += d; s['last'] = rec
        elif k == 'ext':                                  # ^len (non-standard): same as l+
            self._modify_last(t, '+', x[1:], ctx)
        elif k == 'lplus':
            if self.lplus == 'default':                   # legacy reading: relative *default* length
                m = re.match(r'l?([+\-=^])(.*)$', x); op, spec = m.groups()
                d = self.ticks(spec, s['deflen'])
                s['deflen'] = s['deflen'] + d if op == '+' else s['deflen'] - d if op == '-' else d if op == '=' else s['deflen'] * int(spec)
                self._emit(t, f'deflen={float(s["deflen"]):g}', ctx=ctx)
            else:
                m = re.match(r'l?([+\-=^])(.*)$', x); self._modify_last(t, m.group(1), m.group(2), ctx)
        elif k == 'deflen':
            s['deflen'] = self.ticks(x[1:], s['deflen'])
            self._emit(t, f'deflen={float(s["deflen"]):g}', ctx=ctx)
        elif k == 'octave':
            v = int(x[1:]); s['oct'] = s['oct'] + v if x[1] in '+-' else v
            self._emit(t, f'octave={s["oct"]}', ctx=ctx)
        elif k == 'octsh':
            s['oct'] += 1 if (x == '>') != self.rev else -1
            self._emit(t, f'octave={s["oct"]}', ctx=ctx)
        elif k == 'gloop':
            if not self.mute: self.r.loop_tick = s['t']
            self._emit(t, 'global loop point', ctx=ctx)
        elif k == 'tie':
            amp, ln = re.match(r'(&&?)(.*)$', x).groups()
            if ln and amp == '&':                          # &N == l+N
                self._modify_last(t, '+', ln, ctx)
            elif ln:                                       # &&N: same pitch again, new key-on
                d = self.ticks(ln, s['deflen'])
                rec = self._emit(t, 'slur note', d, s['pitch'], ctx); s['t'] += d; s['last'] = rec
            else:
                s['tie'] = True; self._emit(t, 'tie' if amp == '&' else 'slur', ctx=ctx)
        elif k == 'cmd':
            # In an SSG rhythm-definition (R) part, @n selects the percussion
            # instrument used by the following note events. Keep it on Rec so
            # the piano roll can turn those timed notes into named drum hits.
            m = re.match(r'^@(\d+)$', x)
            if m:
                s['instrument'] = int(m.group(1))
                self._emit(t, f'rhythm instrument @{s["instrument"]}', ctx=ctx)
                return
            m = re.match(r'^R(\d+)$', x)
            if m:
                d = self.rl.get(int(m.group(1)))
                if d is None:
                    self._warn(f'rhythm pattern {x} is not defined'); d = F(0)
                self._emit(t, f'rhythm pattern {x}', d, None, ctx); s['t'] += d
                return
            m = re.match(r'^(_M|__|_)([+\-]?\d+)$', x)
            if m:
                v = int(m.group(2))
                if m.group(1) == '_M': s['mtr'] = v
                elif m.group(1) == '_': s['tr'] = v
                else: s['tr'] += v
                self._emit(t, f'transpose={s["tr"] + s["mtr"]}', ctx=ctx); return
            if re.match(r'^C\d+$', x):
                self.zen = int(x[1:]); s['deflen'] = F(self.zen, 4); self._emit(t, f'zenlen={self.zen}', ctx=ctx)
            else:
                self._emit(t, 'cmd', ctx=ctx)
        elif k == 'comment':
            pass
        else:
            self._emit(t, k, ctx=ctx)


def signature(res):
    """Comparable fingerprint of what a part does (used to verify loop folding)."""
    sig = []
    for rec in res.log:
        k = rec.tok.kind
        if k in ('loop_open', 'loop_close', 'loop_exit'):
            continue
        if k in ('note', 'rest', 'ext', 'lplus', 'tie'):
            sig.append((rec.tick, k, rec.pitch, rec.dur))
        else:
            sig.append((rec.tick, k, rec.tok.text, rec.deflen if k == 'deflen' else None))
    sig.append(('end', res.ticks, res.loop_tick))
    return sig


def notes_only(res):
    # note durations are final only after later extensions, which Rec.dur mutates
    return [(r.tick, r.tok.kind, r.pitch, r.dur) for r in res.log
            if r.tok.kind in ('note', 'rest')] + [('end', res.ticks, res.loop_tick)]
