"""Loop detection: fold repeated token runs into [ ... ]n and verify by simulation."""
from fractions import Fraction as F
from .lexer import Token
from .sim import Loop, build_tree, flatten, node_text, signature, notes_only

BAD = {'comment', 'gloop', 'loop_exit', 'raw', 'loop_open', 'loop_close'}


def _foldable(n):
    if isinstance(n, Loop):
        return True
    return n.kind not in BAD


def _balanced(seg):
    d = 0
    for n in seg:
        if not isinstance(n, Loop):
            if n.kind == 'port_open': d += 1
            if n.kind == 'port_close': d -= 1
            if d < 0: return False
    return d == 0


def _block_is_self_contained(tokens):
    """Only fold a physical line when its loop/portamento delimiters balance locally.

    PMD part bodies may continue across multiple physical lines. Building an AST for one
    such line in isolation would synthesize a closing ]1 for an open '[' and can corrupt
    the original song when the tree is flattened again. Cross-line structures are left
    untouched rather than guessed at.
    """
    loops = ports = 0
    for t in tokens:
        if t.kind == 'loop_open':
            loops += 1
        elif t.kind == 'loop_close':
            if loops == 0:
                return False
            loops -= 1
        elif t.kind == 'port_open':
            ports += 1
        elif t.kind == 'port_close':
            if ports == 0:
                return False
            ports -= 1
    return loops == 0 and ports == 0


def _part_loop_issues(doc):
    """Return structural bracket errors per logical PMD part, with source line numbers.

    Use the expanded token stream because PMD macros are textual substitutions and can
    legitimately contribute loop delimiters to their call site.
    """
    issues = {}
    for pid in doc.part_ids():
        depth = 0
        found = []
        for tok in doc.part_tokens(pid):
            if tok.kind == 'loop_open':
                depth += 1
            elif tok.kind == 'loop_close':
                if depth == 0:
                    line = f' at line {tok.line + 1}' if getattr(tok, 'line', -1) >= 0 else ''
                    found.append(f"unmatched {tok.text!r}{line}")
                else:
                    depth -= 1
        if depth:
            found.append(f"{depth} unclosed '[' loop(s) at end of part")
        if found:
            issues[pid] = found
    return issues



def loop_bracket_diagnostics(doc):
    """Return precise source locations for unmatched loop brackets.

    Diagnostics follow logical part streams (including macro expansion), but retain
    the physical line/column of the source token so the editor can highlight it.
    """
    found = []
    seen = set()
    for pid in doc.part_ids():
        stack = []
        for tok in doc.part_tokens(pid):
            if tok.kind == 'loop_open':
                stack.append(tok)
            elif tok.kind == 'loop_close':
                if stack:
                    stack.pop()
                else:
                    key = (getattr(tok, 'line', -1), getattr(tok, 'col', -1), tok.text, 'close')
                    if key not in seen:
                        seen.add(key)
                        found.append({'part': pid, 'kind': 'unmatched_close', 'token': tok,
                                      'line': getattr(tok, 'line', -1), 'col': getattr(tok, 'col', -1),
                                      'length': getattr(tok, 'span', None) or len(tok.text),
                                      'message': f"unmatched {tok.text!r}"})
        for tok in stack:
            key = (getattr(tok, 'line', -1), getattr(tok, 'col', -1), tok.text, 'open')
            if key not in seen:
                seen.add(key)
                found.append({'part': pid, 'kind': 'unclosed_open', 'token': tok,
                              'line': getattr(tok, 'line', -1), 'col': getattr(tok, 'col', -1),
                              'length': getattr(tok, 'span', None) or len(tok.text),
                              'message': "unclosed '['"})
    return found

def _candidates(nodes, maxlen):
    keys = [node_text(n) if _foldable(n) else None for n in nodes]
    out, n = [], len(nodes)
    for L in range(1, min(maxlen, n // 2) + 1):
        i = 0
        while i + 2 * L <= n:
            seg = keys[i:i + L]
            if None in seg or keys[i + L:i + 2 * L] != seg:
                i += 1; continue
            k = 2
            while i + (k + 1) * L <= n and keys[i + k * L:i + (k + 1) * L] == seg and k < 255:
                k += 1
            if _balanced(nodes[i:i + L]):
                chars = sum(len(x) + 1 for x in seg)
                saved = chars * (k - 1) - 4
                if saved > 0:
                    out.append((saved, i, L, k))
            i += 1
    out.sort(key=lambda c: (-c[0], c[1]))
    return out


def _lists(nodes):
    """Yield every node list (top-level and loop bodies) for in-place folding."""
    yield nodes
    for n in nodes:
        if isinstance(n, Loop):
            yield from _lists(n.body_a)
            if n.body_b is not None:
                yield from _lists(n.body_b)


def fold_block(doc, block, maxlen=48, min_saving=2):
    """Fold repeated runs inside one self-contained physical part line.

    A PMD part can be continued on later lines. If delimiters cross a line boundary,
    leave that block intact: build_tree() intentionally recovers malformed input by
    inserting a synthetic close token, which must never be written back to the source.
    """
    if not _block_is_self_contained(block.tokens):
        return []
    pid = block.ids[0] if not block.ids[1:].isdigit() else block.ids
    notes = []
    base = doc.sim().run(doc.part_tokens(pid))
    want = signature(base)

    def verify():
        # retokenize the flattened tree so the document sees the new structure
        block.tokens[:] = flatten(tree)
        r = doc.sim(rhythm_len=doc.rhythm_len).run(doc.part_tokens(pid))
        return signature(r) == want

    tree = build_tree(block.tokens)
    progress = True
    while progress:
        progress = False
        for lst in list(_lists(tree)):
            for saved, i, L, k in _candidates(lst, maxlen):
                if saved < min_saving:
                    continue
                old = lst[i:i + L * k]
                body = lst[i:i + L]
                loop = Loop(Token('loop_open', '['), body, None, k, Token('loop_close', f']{k}'))
                lst[i:i + L * k] = [loop]
                if verify():
                    notes.append(f'folded {k}x "{node_text(loop)}" (saves {saved} chars)')
                    progress = True
                    break
                lst[i:i + 1] = old
            if progress:
                break
    _hoist(doc, block, tree, pid, notes)
    block.tokens[:] = flatten(tree)
    return notes


def _hoist(doc, block, tree, pid, notes):
    """[l4 X]n -> l4 [X]n when the rendered note timeline is unchanged."""
    base = notes_only(doc.sim().run(doc.part_tokens(pid)))
    for lst in list(_lists(tree)):
        j = 0
        while j < len(lst):
            n = lst[j]
            if isinstance(n, Loop) and n.body_a and not isinstance(n.body_a[0], Loop) \
                    and n.body_a[0].kind == 'deflen' and n.body_a[0].text[1:].isdigit():
                head = n.body_a.pop(0)
                lst.insert(j, head)
                block.tokens[:] = flatten(tree)
                if notes_only(doc.sim(rhythm_len=doc.rhythm_len).run(doc.part_tokens(pid))) == base:
                    notes.append(f'hoisted {head.text} out of loop')
                    j += 1
                else:
                    lst.pop(j); n.body_a.insert(0, head)
                    block.tokens[:] = flatten(tree)
            j += 1


def fold_document(doc, **kw):
    """Fold safe physical blocks transactionally.

    Parts with pre-existing structural errors are left untouched. Cross-line loop/portamento
    constructs are also left untouched at the block level. Finally, the complete document is
    re-analysed and the fold is rolled back if any bracket issue appears or any part's complete
    simulated event signature changes.
    """
    report = []
    issues = _part_loop_issues(doc)
    invalid_parts = set(issues)
    reported = set()

    # Keep the user's exact token objects/text so an unsafe fold can be rolled back byte-for-byte
    # at the logical token level (line formatting is handled by layout.space_document).
    snapshot = [(blk, list(blk.tokens)) for blk in doc.blocks]
    before_signatures = {
        pid: notes_only(doc.sim(rhythm_len=doc.rhythm_len).run(doc.part_tokens(pid)))
        for pid in doc.part_ids()
    }

    from .document import split_ids
    for blk in doc.blocks:
        pids = split_ids(blk.ids)
        bad = [pid for pid in pids if pid in invalid_parts]
        if bad:
            for pid in bad:
                if pid not in reported:
                    report.append((pid, 'skipped folding: ' + '; '.join(issues[pid])))
                    reported.add(pid)
            continue
        if not _block_is_self_contained(blk.tokens):
            key = ','.join(pids)
            if key not in reported:
                report.append((blk.ids, 'skipped folding: loop/portamento expression spans continuation lines'))
                reported.add(key)
            continue
        for msg in fold_block(doc, blk, **kw):
            report.append((blk.ids, msg))

    doc.analyse()
    after_issues = _part_loop_issues(doc)
    after_signatures = {
        pid: notes_only(doc.sim(rhythm_len=doc.rhythm_len).run(doc.part_tokens(pid)))
        for pid in doc.part_ids()
    }
    changed = [pid for pid, sig in before_signatures.items() if after_signatures.get(pid) != sig]
    if after_issues or changed:
        for blk, tokens in snapshot:
            blk.tokens[:] = tokens
        doc.analyse()
        details = []
        if after_issues:
            details.append('new loop bracket issue detected')
        if changed:
            details.append('simulation mismatch in ' + ', '.join(changed))
        report.append(('ALL', 'rolled back unsafe folding: ' + '; '.join(details)))
    return report
