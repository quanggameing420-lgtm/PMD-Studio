"""Column-aligned MML writer.

For every part: an upper line with the part id + its setting commands, and a lower
line with the notes, split into bar cells that line up vertically across parts.
"""
import re
from fractions import Fraction as F
from .sim import node_text, build_tree, Loop
from .document import split_ids

SETTING_KINDS = {'cmd', 'deflen', 'octave', 'lplus_never'}
GAP = 2


def _is_setting(t):
    if t.kind == 'cmd' and re.match(r'^R\d+$', t.text):
        return False
    return t.kind in SETTING_KINDS


def _split_head(tokens):
    i = 0
    while i < len(tokens) and (_is_setting(tokens[i]) or tokens[i].kind == 'comment'):
        i += 1
    return tokens[:i], tokens[i:]


def _block_end(doc, blk):
    pid = split_ids(blk.ids)[0]
    res = doc.results[pid]
    seq = [b for b in doc.blocks if split_ids(b.ids)[0] == pid or pid in split_ids(b.ids)]
    k = next(i for i, b in enumerate(seq) if b is blk)
    for b in seq[k + 1:]:
        for t in b.tokens:
            if id(t) in res.first:
                return res.first[id(t)].tick
    return res.ticks


def _cells(doc, blk, body, origin):
    """Group top-level nodes of `body` into (bar, span, text) cells."""
    res = doc.result_of(blk)
    B = doc.bar_ticks
    nodes = build_tree(body)
    if not nodes:
        return []
    def first_tok(n):
        while isinstance(n, Loop):
            n = n.open
        return n
    starts = []
    for n in nodes:
        rec = res.first.get(id(first_tok(n)))
        starts.append(rec.tick if rec else None)
    # fill unknowns with previous
    last = F(0)
    for i, s in enumerate(starts):
        if s is None: starts[i] = last
        last = starts[i]
    ends = starts[1:] + [_block_end(doc, blk)]
    cells = []
    for n, s, e in zip(nodes, starts, ends):
        bar = int(s // B)
        if cells and cells[-1][0] == bar:
            cells[-1][2].append(node_text(n))
            cells[-1][3] = e
        elif cells and zero_len(cells[-1], s):
            cells[-1][2].append(node_text(n)); cells[-1][3] = e
        else:
            cells.append([bar, 1, [node_text(n)], e, s])
    out = []
    for idx, (bar, _, texts, e, s0) in enumerate(cells):
        e = e if e is not None else res.ticks
        last_bar = int((e - 1) // B) if e > s0 else bar
        span = max(1, last_bar - bar + 1)
        if idx + 1 < len(cells):
            span = max(1, min(span, cells[idx + 1][0] - bar))
        out.append((bar, span, ' '.join(texts)))
    return out


def zero_len(cell, s):
    return False


def format_document(doc, align='band', ruler=True):
    """Return re-laid-out MML without changing loops spanning physical continuation lines.

    The column formatter builds a loop tree per block. If a loop opens on one source line and
    closes on another, build_tree() would synthesize a ]1 on the first line and leave the real
    close unmatched. In that case use lossless one-space formatting instead of column alignment.
    """
    from .fold import _block_is_self_contained
    if any(line.kind == 'part' and not _block_is_self_contained(line.block.tokens)
           for line in doc.lines):
        return space_document(doc)
    out, i = [], 0
    L = [l for l in doc.lines if not (l.kind == 'comment' and l.text.startswith(';|'))]
    while i < len(L):
        if L[i].kind != 'part':
            out.append(L[i].text if L[i].kind != 'blank' else ''); i += 1; continue
        j, blocks, last = i, [], i
        while j < len(L) and L[j].kind in ('part', 'blank'):
            if L[j].kind == 'part':
                blocks.append(L[j].block); last = j
            j += 1
        out += _format_group(blocks, doc, align, ruler)
        out += [''] * (j - 1 - last)
        i = j
    return '\n'.join(out).rstrip('\n') + '\n'


def _widths(placed, ncol):
    """Column widths for (span, col, text) cells; spans wider than one bar borrow from their columns."""
    widths = [0] * (ncol + 1)
    for span, col, txt in sorted(placed, key=lambda x: x[0]):
        if span == 1:
            widths[col] = max(widths[col], len(txt))
        else:
            avail = sum(widths[col:col + span]) + GAP * (span - 1)
            if len(txt) > avail:
                widths[col + span - 1] += len(txt) - avail
    pos, x = [], 0
    for w in widths:
        pos.append(x); x += w + GAP
    return widths, pos


def _format_group(blocks, doc, align, ruler):
    items = []                                    # [block, head, cells, base]
    for b in blocks:
        head, body = _split_head(b.tokens)
        items.append([b, head, _cells(doc, b, body, 0)])
    first = [c[0][0] for _, _, c in items if c]
    for it in items:
        own = it[2][0][0] if it[2] else 0
        if align == 'abs':
            it.append(min(first, default=0))
        elif align == 'rel':
            it.append(own)
        else:
            it.append(own)                        # band: base = this row's first bar
    # a band = the rows that begin on the same bar (the same phrase of different parts)
    def band_of(it):
        return 0 if align in ('abs', 'rel') else it[3]
    bands = {}
    for it in items:
        bands.setdefault(band_of(it), []).append(it)
    layout = {}                                   # band -> (widths, pos, ncol)
    for key, its in bands.items():
        ncol = 1 + max((c[0] - it[3] + c[1] for it in its for c in it[2]), default=1)
        placed = [(span, bar - it[3], txt) for it in its for bar, span, txt in it[2]]
        w, pos = _widths(placed, ncol)
        layout[key] = (w, pos, ncol)
    pw = max(len(b.ids) for b in blocks) + 2

    def ruler_line(key, its):
        widths, pos, ncol = layout[key]
        base0 = min(it[3] for it in its)
        rl = ';|'.ljust(pw)
        last_end, labeled = 0, False
        for c in range(ncol):
            if widths[c] > 0 or any(cell[0] - it[3] == c for it in its for cell in it[2]):
                label = str(c + base0 + 1)
                at = pw + pos[c]
                if at >= last_end + (1 if labeled else 0):
                    rl = rl.ljust(at) + label; last_end = len(rl); labeled = True
        return rl.rstrip()

    lines, shown = [], set()
    if ruler and align in ('abs', 'rel') and items:
        lines.append(ruler_line(0, items))
        shown.add(0)
    prev = None
    for (b, head, cells, base) in items:
        key = band_of([b, head, cells, base])
        if prev is not None and prev != b.ids:
            lines.append('')
        prev = b.ids
        pid = b.ids.ljust(pw)
        if head:
            lines.append((pid + ' '.join(t.text for t in head)).rstrip())
        if ruler and align == 'band' and cells and key not in shown:
            lines.append(ruler_line(key, bands[key])); shown.add(key)
        row = pid
        _, pos, _ = layout[key]
        for bar, span, txt in cells:
            at = pw + pos[bar - base]
            row = row.ljust(at) if len(row) <= at else row + ' '
            row += txt
        if cells or not head:
            line = row.rstrip()
            if b.comment:
                line += '  ' + b.comment
            lines.append(line)
        elif b.comment:
            lines[-1] += '  ' + b.comment
    return lines


def _space_instrument_definition(text):
    """Expand a compact PMD FM voice into a header and four operator rows."""
    lines = text.splitlines()
    if not lines:
        return ['']
    first, _sep, first_comment = lines[0].partition(';')
    m = re.match(r'^\s*@\s*(\d+)(?:\s+(.*))?$', first)
    if not m:
        return [line.rstrip() for line in lines]
    values = (m.group(2) or '').split()
    for extra in lines[1:]:
        values.extend(extra.split())
    # Header: instrument number, algorithm, feedback. OPNA voices have 11
    # values per operator (including DT2); OPN-style definitions have 10.
    if len(values) not in (42, 46):
        return [line.rstrip() for line in lines]
    header = values[:2]
    operator_values = values[2:]
    per_operator = len(operator_values) // 4
    header_line = f'@ {int(m.group(1)):>2} ' + ' '.join(header)
    if first_comment.strip():
        header_line += '  ;' + first_comment
    out = [header_line]
    for i in range(0, len(operator_values), per_operator):
        out.append(' ' + ' '.join(f'{int(value):>2}' for value in operator_values[i:i + per_operator]))
    return out


def space_document(doc):
    """Simple mode: put exactly one space between every token (a b+ c e4 f1 ...), no column alignment.
    Part lines only; everything else is copied verbatim. Tokens are never changed."""
    out = []
    for l in doc.lines:
        if l.kind == 'blank':
            out.append('')
        elif l.kind == 'instdef':
            out.extend(_space_instrument_definition(l.text))
        elif l.kind == 'part':
            b = l.block
            # Join the original token stream, not a per-line AST. build_tree() repairs an
            # opening '[' at end-of-line by inventing a synthetic ]1; when the real close
            # appears on a later continuation line, that produces an unmatched close.
            # Tokens already contain the post-fold structure, so their text is lossless here.
            s = b.ids + ' ' + ' '.join(t.text for t in b.tokens)
            out.append((s.rstrip() + ('  ' + b.comment if b.comment else '')))
        elif l.kind == 'comment' and l.text.startswith(';|'):
            continue
        else:
            out.append(l.text)
    return '\n'.join(out).rstrip('\n') + '\n'
