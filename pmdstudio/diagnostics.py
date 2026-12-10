"""Token-level diagnostics: characters and calls that PMD's MC.EXE would reject.

Each issue is a dict shaped like :func:`pmdstudio.fold.loop_bracket_diagnostics` entries
(`part`, `kind`, `line`, `col`, `length`, `message`) plus `severity` and an optional `hint`, so the
editor can underline it and the console can list it with a suggested fix."""
import re
import unicodedata

_LOOKALIKES = {
    '‘': "'", '’': "'", '“': '"', '”': '"', '–': '-', '—': '-',
    '−': '-', ' ': ' ', '　': ' ', '、': ',', '。': '.',
}


def _describe_raw(text: str):
    """(message, hint) for a character the lexer could not classify."""
    ch = text
    name = unicodedata.name(ch, 'UNKNOWN CHARACTER')
    code = f'U+{ord(ch):04X}'
    ascii_form = _LOOKALIKES.get(ch) or unicodedata.normalize('NFKC', ch)
    if ord(ch) > 127 and ascii_form != ch and ascii_form.isascii() and ascii_form.strip():
        return (f"unrecognized character {ch!r} ({code} {name.title()}): looks like ASCII {ascii_form!r}",
                f"replace it with {ascii_form!r}")
    if ord(ch) > 127:
        return (f"unrecognized non-ASCII character {ch!r} ({code}); MML commands must be ASCII",
                'put text in a ; comment or remove it')
    if ch == '%':
        return ("stray '%': a tick length needs digits after it (for example c%12)", 'write %<ticks> right after a note or rest')
    if ch == '.':
        return ("stray '.': a dot must directly follow a note, rest or length", 'attach it to the length (c4.)')
    if ch.isdigit():
        return (f"number {ch!r} without a command in front of it", 'put a note, rest or command before the number')
    if ch in '"\'`':
        return (f"unexpected quote {ch!r}", 'only ; comments and `...` comments are allowed')
    if ch.isalpha():
        return (f"unrecognized command {ch!r}", None)
    return (f"{ch!r} is not an MML command", 'remove it or move it into a ; comment')


def token_diagnostics(doc):
    """Unrecognized tokens, undefined macro calls and undefined R-pattern calls for every part."""
    found, seen = [], set()
    defined_parts = set(doc.part_ids())

    def add(pid, tok, kind, message, hint=None, severity='error', length=None):
        line, col = getattr(tok, 'line', -1), getattr(tok, 'col', -1)
        key = (line, col, kind)
        if key in seen:
            return
        seen.add(key)
        found.append({'part': pid, 'kind': kind, 'token': tok, 'line': line, 'col': col,
                      'length': length or getattr(tok, 'span', None) or max(1, len(tok.text)),
                      'message': message, 'hint': hint, 'severity': severity})

    for pid in doc.part_ids():
        for tok in doc.part_tokens(pid):
            if tok.kind == 'raw':
                message, hint = _describe_raw(tok.text)
                add(pid, tok, 'unrecognized', message, hint)
            elif tok.kind == 'macro' and tok.text[1:] not in doc.macros:
                add(pid, tok, 'undefined_macro', f"macro {tok.text!r} is not defined",
                    'define it with a line such as  !name  <mml>', 'error')
            elif tok.kind == 'cmd' and re.fullmatch(r'R\d+', tok.text) and pid.startswith('K') \
                    and tok.text not in defined_parts:
                add(pid, tok, 'undefined_pattern', f"rhythm pattern {tok.text} is not defined",
                    f"add a line starting with  {tok.text}  that defines it", 'error')
    # Whitespace the tokenizer silently skips but MC.EXE (a DOS tool) does not understand.
    class _Pos:
        def __init__(self, line, col):
            self.line, self.col, self.text, self.span = line, col, ' ', 1
    for line in doc.lines:
        if line.kind != 'part' or line.block is None:
            continue
        raw = doc.raw_lines[line.lineno] if line.lineno < len(doc.raw_lines) else ''
        body = raw[line.body_col:].split(';', 1)[0]
        for offset, ch in enumerate(body):
            if ch in ('\u3000', '\u00a0'):
                label = 'ideographic (full-width) space' if ch == '\u3000' else 'no-break space'
                add(line.block.ids, _Pos(line.lineno, line.body_col + offset), 'unrecognized',
                    f"unrecognized character U+{ord(ch):04X} ({label}): looks like ASCII ' '",
                    "replace it with a normal space")
    found.sort(key=lambda d: (d['line'] if d['line'] >= 0 else 1 << 30, d['col']))
    return found
