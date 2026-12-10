"""Parse a PMD .MML file into lines/blocks/parts and analyse timing."""
import re
from dataclasses import dataclass, field
from fractions import Fraction as F
from .lexer import Token, tokenize
from .sim import Sim, Result

PART_RX = re.compile(r'^([A-Z]+\d*)(?:[ \t]+(.*))?$')
NUMLINE = re.compile(r'^\s*[-+]?\d+(?:\s+[-+]?\d+)*\s*$')
INSTHDR = re.compile(r'^@\s*\d+(?:\s+\d+)*(?:\s*;.*)?$')


@dataclass(eq=False)
class Block:
    ids: str                      # e.g. "A", "AC", "R0"
    tokens: list
    comment: str = ''             # trailing ';' comment (kept verbatim)


@dataclass(eq=False)
class Line:
    kind: str                     # blank | comment | directive | instdef | raw | part
    text: str = ''
    block: Block = None
    lineno: int = 0               # 0-based physical line in the source
    body_col: int = 0             # column where the part body starts


def split_ids(ids):
    return [ids] if re.match(r'^[A-Z]\d+$', ids) else list(ids)


class Document:
    def __init__(self, text='', lplus='ext', restore_l=True, bar=None, zen=None):
        self.lplus, self.restore_l = lplus, restore_l
        self.lines, self.meta, self.macros = [], {}, {}
        self.zen = zen or 96
        self.octave_reverse = False
        self.bar_override = bar
        self.parse(text)

    # ---- parsing ------------------------------------------------------
    def parse(self, text):
        raw = text.splitlines()
        self.raw_lines = raw
        i = 0
        while i < len(raw):
            n0 = len(self.lines)
            ln = raw[i]
            s = ln.strip()
            if not s:
                self.lines.append(Line('blank'))
            elif s.startswith(';'):
                self.lines.append(Line('comment', ln))
            elif ln.startswith('#'):
                self._directive(ln); self.lines.append(Line('directive', ln))
            elif re.match(r'^\s*![A-Za-z0-9_]+(?:\s|$)', ln):
                macro = re.match(r'^\s*!([A-Za-z0-9_]+)(?:\s+(.*))?$', ln)
                if macro:
                    self.macros[macro.group(1)] = tokenize(macro.group(2) or '')
                self.lines.append(Line('macrodef', ln))
            elif INSTHDR.match(ln):
                buf = [ln]
                while i + 1 < len(raw) and NUMLINE.match(raw[i + 1]) and len(buf) < 9:
                    i += 1; buf.append(raw[i])
                self.lines.append(Line('instdef', '\n'.join(buf)))
            else:
                m = PART_RX.match(ln.rstrip())
                if m:
                    body = m.group(2) or ''
                    cm = ''
                    toks = tokenize(body)
                    for t in toks:
                        t.line, t.col = i, t.col + m.start(2)
                    if toks and toks[-1].kind == 'comment' and toks[-1].text.startswith(';'):
                        cm = toks.pop().text
                    blk = Block(m.group(1), toks, cm)
                    self.lines.append(Line('part', block=blk))
                else:
                    self.lines.append(Line('raw', ln))
            self.lines[n0].lineno = i
            if self.lines[n0].kind == 'part':
                self.lines[n0].body_col = m.start(2) if m and m.group(2) is not None else len(ln)
            i += 1
        self.analyse()

    def _directive(self, ln):
        m = re.match(r'#\s*(\w+)\s*(.*)', ln)
        if m:
            k, v = m.group(1).lower(), m.group(2).strip()
            self.meta[k] = v
            if k == 'zenlen' and v.isdigit():
                self.zen = int(v)
            if k == 'octave' and v.lower().startswith('rev'):
                self.octave_reverse = True

    # ---- analysis -----------------------------------------------------
    @property
    def blocks(self):
        return [l.block for l in self.lines if l.kind == 'part']

    def part_ids(self):
        seen = []
        for b in self.blocks:
            for p in split_ids(b.ids):
                if p not in seen:
                    seen.append(p)
        return seen

    def part_tokens(self, pid):
        out = []
        for b in self.blocks:
            if pid in split_ids(b.ids):
                out += self.expand_macros(b.tokens)
        return out

    def expand_macros(self, tokens, depth=0):
        """Expand PMD prefix macros while preserving source locations.

        PMD permits a macro call to run directly into the following MML text
        (for example ``!bc`` means macro ``!b`` followed by note ``c``).  The
        lexer naturally groups that spelling into one macro token, so resolve
        the longest defined macro prefix and then tokenize its remaining
        suffix as ordinary MML.  RSS shot commands stay in the macro table for
        the rhythm-meter view, which interprets their trigger timing itself.
        """
        out = []
        for token in tokens:
            if token.kind != 'macro' or depth >= 8:
                out.append(token)
                continue

            name = token.text[1:]
            macro_name = name if name in self.macros else None
            if macro_name is None:
                matches = [key for key in self.macros if name.startswith(key)]
                if matches:
                    macro_name = max(matches, key=len)
            if macro_name is None:
                out.append(token)
                continue

            marker = Token('macro', '!' + macro_name, token.line, token.col)
            marker.span = 1 + len(macro_name)
            out.append(marker)

            body = self.macros.get(macro_name, ())
            for expanded in self.expand_macros(body, depth + 1):
                if expanded.kind == 'shot':
                    continue
                mapped = Token(expanded.kind, expanded.text, token.line, token.col)
                mapped.span = marker.span
                out.append(mapped)

            suffix = name[len(macro_name):]
            if suffix:
                from .lexer import tokenize
                suffix_tokens = tokenize(suffix)
                for suffix_token in suffix_tokens:
                    suffix_token.line = token.line
                    suffix_token.col += token.col + marker.span
                out.extend(self.expand_macros(suffix_tokens, depth))

        # A macro call may be followed immediately by a clock-length suffix,
        # e.g. !kickc%12. The lexer initially sees the macro token and the
        # standalone '%' / digits separately because it cannot know the macro
        # prefix at lex time. After macro expansion the trailing note is a real
        # token, so attach the suffix to it before simulation.
        merged = []
        i = 0
        while i < len(out):
            token = out[i]
            if (token.kind == 'raw' and token.text == '%' and merged and
                    merged[-1].kind in ('note', 'rest')):
                j = i + 1
                digits = []
                while j < len(out) and out[j].kind == 'raw' and out[j].text.isdigit():
                    digits.append(out[j].text); j += 1
                dots = []
                while j < len(out) and out[j].kind == 'raw' and out[j].text == '.':
                    dots.append('.'); j += 1
                if digits:
                    previous = merged[-1]
                    suffix = '%' + ''.join(digits) + ''.join(dots)
                    previous.text += suffix
                    previous.span = (previous.span or len(previous.text) - len(suffix)) + len(suffix)
                    i = j
                    continue
            merged.append(token)
            i += 1
        return merged

    def sim(self, **kw):
        a = dict(zen=self.zen, octave_reverse=self.octave_reverse, lplus=self.lplus,
                 restore_l=self.restore_l, loop_default=int(self.meta.get('loopdefault', 0) or 0)
                 if str(self.meta.get('loopdefault', '0')).isdigit() else 0)
        a.update(kw)
        return Sim(**a)

    def analyse(self):
        self.results = {}
        rl = {}
        carry = None            # MC keeps the default length (l) from one R pattern to the next
        for pid in self.part_ids():
            if re.match(r'^R\d+$', pid):
                r = self.sim().run(self.part_tokens(pid), init_deflen=carry)
                carry = r.end_deflen
                self.results[pid] = r; rl[int(pid[1:])] = r.ticks
        for pid in self.part_ids():
            if pid not in self.results:
                self.results[pid] = self.sim(rhythm_len=rl).run(self.part_tokens(pid))
        self.rhythm_len = rl

    @property
    def bar_ticks(self):
        return self.bar_override or self.zen

    def result_of(self, block):
        return self.results[split_ids(block.ids)[0]]

    def warnings(self):
        w = []
        for pid, r in self.results.items():
            for x in r.warns:
                w.append((pid, x))
        for p, r in self.results.items():
            if re.match(r'^R\d+$', p) and r.ticks and r.ticks % self.bar_ticks:
                w.append((p, f'rhythm pattern is {float(r.ticks / self.bar_ticks):g} bars '
                             f'(not a whole number of bars)'))
        main = {p: r for p, r in self.results.items()
                if not re.match(r'^R\d+$', p) and p != 'K' and not r.infinite and r.ticks}
        if main:
            top = max(r.ticks for r in main.values())
            for p, r in main.items():
                if r.ticks != top:
                    w.append((p, f'length {float(r.ticks):g} ticks differs from longest part '
                                 f'({float(top):g}): off by {float(top - r.ticks):g}'))
        return w
