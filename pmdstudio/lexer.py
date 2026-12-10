"""Tokenizer for PMD (Professional Music Driver) MML part bodies."""
import re
from dataclasses import dataclass

LEN = r'(?:%\d+|\d+)?\.*'
_PATTERNS = [
    ('comment',    r';.*'),
    ('comment',    r'`[^`]*`'),
    ('keysig',     r'_\{[+\-=][a-gA-G]*\}'),       # _{+ad} _{-eab} _{=ad}: automatic sharps/flats/naturals (not a note!)
    ('note',       r'[a-gx][+\-=]?' + LEN),
    ('rest',       r'r' + LEN),
    ('loop_open',  r'\['),
    ('loop_close', r'\]\d*'),
    ('loop_exit',  r':'),
    ('tie',        r'&&?(?:%\d+|\d+)?\.*'),
    ('ext',        r'\^' + LEN),
    ('octsh',      r'[<>]'),
    ('lplus',      r'(?:l[+\-=^]|[+\-=])(?:%\d+|\d+)\.*'),     # l+ l- l= l^ (modify the previous note's length)
    ('deflen',     r'l(?:%\d+|\d+)\.*'),
    ('octave',     r'o[+\-]?\d+'),
    ('gloop',      r'L(?![A-Za-z0-9])'),
    ('shot',       r'\\[A-Za-z]+[+\-]?\d*'),
    ('macro',      r'![A-Za-z0-9_]+'),
    ('port_open',  r'\{'),
    ('port_close', r'\}(?:%\d+|\d+)?\.*(?:,[+\-]?\d+)?'),
    ('cmd',        r'@@?[+\-]?\d+(?:,[+\-]?\d+)*'
                   r'|\*[AB][+\-]?\d+(?:,[AB]?[+\-]?\d+)*'
                   r'|(?:MPA|MPB|MMA|MMB|MP|MM|sk|MXA|MXB|MDA|MDB|MWA|MWB|MA|MB|MD|MW|MX|FB|DD|DX|DM|DF|DS|DP|DR|EX|px|sdd|sd)'
                   r'[+\-]?\d*(?:,[+\-]?\d+)*'
                   r'|(?:_M|__|_|[*#])[+\-]?\d+(?:,[+\-]?\d+)*'
                   r'|[A-Za-z]%?[+\-]?\d+(?:,[+\-]?\d+)*'
                   r'|[()]%?\d*'
                   r'|[A-Za-z]'),
]
_RX = re.compile('|'.join(f'(?P<k{i}>{p})' for i, (_, p) in enumerate(_PATTERNS)))
_WS = re.compile(r'\s+')


@dataclass(eq=False)
class Token:
    kind: str
    text: str
    line: int = -1          # source line / column (set by Document for part lines)
    col: int = 0
    span: int = None        # length of the source text this token stands for (macro expansions: the whole call)

    def __repr__(self):
        return f'{self.kind}:{self.text}'


def tokenize(s: str):
    out, i = [], 0
    while i < len(s):
        m = _WS.match(s, i)
        if m:
            i = m.end(); continue
        m = _RX.match(s, i)
        if not m:
            out.append(Token('raw', s[i], col=i)); i += 1; continue
        kind = _PATTERNS[int(m.lastgroup[1:])][0]
        out.append(Token(kind, m.group(), col=i))
        i = m.end()
    return out
