"""Safe, loss-aware piano-roll <-> PMD MML editing.

Edited parts use a readable two-line form: channel setup on the first line and
the note/event stream on a second line carrying the same channel ID. Finite
loops are expanded to their exact simulated event timeline; macro calls are
preserved as protected blocks. Infinite loops, portamento and shared part
definitions remain protected rather than flattened or silently damaged.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import re


@dataclass(frozen=True)
class EditablePart:
    pid: str
    line_index: int
    body_col: int
    prefix: str
    comment: str
    controls: tuple
    notes: tuple
    total_ticks: int
    zen: int
    macro_positions: frozenset = frozenset()
    requires_macro_preserve: bool = False
    trailing_lines: tuple = ()
    insert_after_first: str = None


@dataclass(frozen=True)
class NoteEvent:
    start: int
    pitch: int
    duration: int


class PianoEditError(ValueError):
    pass


_FORBIDDEN = {
    'port_open': 'portamento blocks need dedicated editing',
    'port_close': 'portamento blocks need dedicated editing',
}


def _as_int(value, name):
    try:
        number = Fraction(value)
    except Exception as exc:
        raise PianoEditError(f'{name} must be a numeric tick value') from exc
    if number.denominator != 1:
        raise PianoEditError(f'{name} must resolve to whole PMD ticks')
    return int(number)



def token_text(token):
    """Return the original source macro invocation without mutating its token."""
    return str(getattr(token, 'text', ''))

def inspect_editable_part(doc, source_text: str, pid: str) -> EditablePart:
    """Return an editable part snapshot or raise a useful reason.

    Finite loops are flattened using the simulator's event log. Infinite loops
    and constructs that cannot be round-tripped without changing playback are
    intentionally refused.
    """
    from .document import split_ids

    matches = [line for line in doc.lines
               if line.kind == 'part' and pid in split_ids(line.block.ids)]
    if not matches:
        raise PianoEditError(f'Part {pid} does not have a source definition.')
    lines_for_part = matches
    line = lines_for_part[0]
    block = line.block
    # Editing one member of a shared part definition first splits the header
    # into separate channel definitions, so the other channels keep their
    # original source and only the selected channel receives edited notes.
    source_lines = source_text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    shared_replacements = []
    first_remainder = None
    for part_index, part_line in enumerate(lines_for_part):
        raw_part = source_lines[part_line.lineno]
        ids = split_ids(part_line.block.ids)
        remaining = ''.join(value for value in ids if value != pid)
        leading = len(raw_part) - len(raw_part.lstrip())
        ids_end = leading + len(part_line.block.ids)
        separator = raw_part[ids_end:part_line.body_col]
        remainder_text = (raw_part[:leading] + remaining + separator + raw_part[part_line.body_col:]) if remaining else (part_line.block.comment or '')
        if part_index == 0:
            first_remainder = remainder_text if remaining else None
        else:
            shared_replacements.append((part_line.lineno, remainder_text))

    all_tokens = []
    for part_line in lines_for_part:
        all_tokens.extend(doc.expand_macros(part_line.block.tokens))

    macro_source_tokens = {}
    for part_line in lines_for_part:
        for source_token in part_line.block.tokens:
            if source_token.kind != 'macro':
                continue
            pos = (source_token.line, source_token.col)
            macro_source_tokens[pos] = source_token

    macro_positions = frozenset(macro_source_tokens)
    for token in all_tokens:
        pos = (token.line, token.col)
        # Macro expansions are retained as source calls. Their internal
        # commands may include constructs this direct editor does not rewrite.
        if pos in macro_positions and token.kind != 'macro':
            continue
        reason = _FORBIDDEN.get(token.kind)
        if reason:
            raise PianoEditError(f'Part {pid} is read-only in piano-roll mode: {reason}.')
        if token.kind not in {'note', 'rest', 'cmd', 'octave', 'octsh', 'deflen', 'keysig', 'shot', 'macro', 'loop_open', 'loop_close', 'loop_exit', 'gloop', 'tie', 'lplus', 'ext'}:
            raise PianoEditError(f'Part {pid} contains unsupported token {token.text!r}; edit it in MML for now.')
        if token.kind == 'cmd' and re.fullmatch(r'R\d+', token.text):
            raise PianoEditError(f'Part {pid} calls a rhythm pattern. Its timing is protected from piano-roll rewriting.')

    result = doc.results.get(pid)
    if result is None or result.truncated:
        raise PianoEditError(f'Part {pid} could not be fully simulated; piano-roll editing is disabled.')

    if result.infinite:
        raise PianoEditError(
            f'Part {pid} contains an infinite loop. Infinite-loop editing is protected for now; '
            'convert it to a finite section or edit its MML loop directly.'
        )

    # Finite PMD loops are already expanded by the simulator into their exact
    # playback timeline. We serialize that timeline as a linear part, while
    # retaining each macro invocation as an opaque source command.
    macro_tokens = {pos: token for pos, token in macro_source_tokens.items()}
    macro_texts = {}
    for pos, token in macro_tokens.items():
        text = token.text
        # When a macro has no suffix note, a trailing %N extends its last note;
        # keep that suffix attached to the opaque macro call during rewriting.
        name = text[1:]
        macro_name = name if name in doc.macros else None
        if macro_name is None:
            choices = [key for key in doc.macros if name.startswith(key)]
            if choices:
                macro_name = max(choices, key=len)
        suffix = name[len(macro_name):] if macro_name else name
        if macro_name:
            text = '!' + macro_name
        if macro_name and not suffix and 0 <= token.line < len(source_lines):
            raw = source_lines[token.line]
            at = token.col + len(token.text)
            match = re.match(r'%\d+\.*', raw[at:])
            if match:
                text += match.group(0)
        macro_texts[pos] = text
    macro_positions = frozenset(macro_tokens)
    macro_instances = {}
    for order, rec in enumerate(result.log):
        pos = (rec.tok.line, rec.tok.col)
        if pos not in macro_positions:
            continue
        key = (pos, rec.ctx)
        entry = macro_instances.setdefault(key, [int(rec.tick), order, macro_texts[pos], int(rec.tick)])
        if rec.dur > 0:
            entry[3] = max(entry[3], _as_int(rec.tick + rec.dur, 'macro end'))

    controls = []
    notes = []
    transpose_track = 0
    transpose_master = 0
    for order, rec in enumerate(result.log):
        token = rec.tok
        pos = (token.line, token.col)
        if token.kind in ('loop_open', 'loop_close', 'loop_exit'):
            # Finite loop delimiters have done their job in the simulator; the
            # repeated note/control events below represent their exact result.
            continue

        # Maintain driver transposition state even for expanded macro commands.
        # The macro source call itself is retained as a control event below.
        if token.kind == 'cmd':
            match = re.fullmatch(r'(_M|__|_)([+\-]?\d+)', token.text)
            if match:
                value = int(match.group(2))
                if match.group(1) == '_M':
                    transpose_master = value
                elif match.group(1) == '_':
                    transpose_track = value
                else:
                    transpose_track += value

        if pos in macro_positions:
            continue
        if token.kind == 'note':
            if token.text.startswith('x'):
                raise PianoEditError(
                    f'Part {pid} uses repeat-note token {token.text!r}; edit it in MML for now.'
                )
            if rec.pitch is not None and rec.dur > 0:
                # Rec.pitch includes _ / __ / _M transposition. Preserve those
                # commands in the rewritten source and subtract their current
                # effect so the generated absolute note does not transpose twice.
                pitch = int(rec.pitch) - transpose_track - transpose_master
                notes.append(NoteEvent(_as_int(rec.tick, 'note start'), pitch,
                                       _as_int(rec.dur, 'note duration')))
        elif token.kind in ('rest', 'lplus', 'ext', 'comment'):
            # Rests are reconstructed from timing gaps; length modifiers have
            # already adjusted their preceding Rec.dur in the simulator.
            continue
        elif token.kind == 'tie':
            # &N extends the preceding gate and the simulator has folded that
            # extension into Rec.dur. Slur-note syntax (&&...) can alter key-on
            # articulation, so it remains protected until a dedicated legato
            # event model can preserve that behavior.
            if token.text.startswith('&&'):
                raise PianoEditError(
                    f'Part {pid} uses slur-note syntax {token.text!r}; legato articulation is protected for now.'
                )
            if re.fullmatch(r'&(?:%?\d+\.*)', token.text):
                continue
            raise PianoEditError(f'Part {pid} uses unsupported tie syntax {token.text!r}; edit it in MML for now.')
        elif token.kind in ('port_open', 'port_close'):
            raise PianoEditError(f'Part {pid} contains portamento. These need dedicated note-chain editing.')
        elif token.kind == 'macro':
            continue
        elif token.kind in {'cmd', 'octave', 'octsh', 'deflen', 'keysig', 'shot', 'gloop'}:
            controls.append((_as_int(rec.tick, 'command position'), order, token.text,
                             _as_int(rec.dur, 'command duration') if rec.dur > 0 else 0,
                             token.kind))

    for (pos, ctx), entry in macro_instances.items():
        start_tick, order, text, end_tick = entry
        controls.append((start_tick, order, text, max(0, end_tick - start_tick), 'macro'))

    if line.lineno >= len(source_lines):
        raise PianoEditError('Source line mapping is stale. Refresh the document and try again.')
    raw = source_lines[line.lineno]
    leading = len(raw) - len(raw.lstrip())
    ids_end = leading + len(block.ids)
    separator = raw[ids_end:line.body_col]
    prefix = raw[:leading] + pid + separator
    comment = '' if first_remainder else block.comment
    return EditablePart(pid, line.lineno, line.body_col, prefix, comment,
                        tuple(controls), tuple(notes), _as_int(result.ticks, 'part length'),
                        int(doc.zen), macro_positions, bool(macro_positions),
                        tuple(shared_replacements), first_remainder)


def build_pmd_software_lfo(waveform=0, delay=0, speed=2, depth_a=3,
                           depth_b=255, bank=1, destination='pitch') -> str:
    """Build a PMD 4.8 software-LFO command using documented value ranges."""
    waveform, delay, speed = int(waveform), int(delay), int(speed)
    depth_a, depth_b, bank = int(depth_a), int(depth_b), int(bank)
    if not 0 <= waveform <= 6: raise PianoEditError('LFO waveform must be 0..6.')
    if not 0 <= delay <= 255: raise PianoEditError('LFO delay must be 0..255.')
    if not 0 <= speed <= 255: raise PianoEditError('LFO speed must be 0..255.')
    if not -128 <= depth_a <= 127: raise PianoEditError('LFO depth A must be -128..127.')
    if not 0 <= depth_b <= 255: raise PianoEditError('LFO depth B must be 0..255.')
    if bank not in (1, 2): raise PianoEditError('LFO bank must be 1 or 2.')
    switch = {'pitch': 1, 'volume': 2, 'both': 3}.get(str(destination).lower())
    if switch is None: raise PianoEditError('LFO destination must be pitch, volume or both.')
    if bank == 1:
        return f'MW{waveform} M{delay},{speed},{depth_a},{depth_b} *{switch}'
    return f'MWB{waveform} MB{delay},{speed},{depth_a},{depth_b} *B{switch}'


def _note_text(pitch: int, key_signature=None) -> str:
    """Return a PMD note spelling without a redundant octave command."""
    _octave, semitone = divmod(int(pitch), 12)
    names = ('c', 'c+', 'd', 'd+', 'e', 'f', 'f+', 'g', 'g+', 'a', 'a+', 'b')
    name = names[semitone]
    if len(name) == 1 and (key_signature or {}).get(name) in ('+', '-'):
        return name + '='
    return name


def _octave_after(text: str, current: int, reverse: bool = False) -> int:
    """Apply one PMD octave command to an octave state."""
    if text.startswith('o'):
        raw = text[1:]
        if raw.startswith(('+', '-')):
            return current + int(raw)
        return int(raw)
    if text == '>':
        return current + (-1 if reverse else 1)
    if text == '<':
        return current + (1 if reverse else -1)
    return current


def _apply_key_signature(text: str, state: dict) -> None:
    match = re.fullmatch(r'_\{([+\-=])([a-g]*)\}', text)
    if not match:
        return
    accidental, letters = match.groups()
    for letter in letters:
        state[letter] = accidental


def _validate_events(events):
    result = []
    for event in events:
        if isinstance(event, dict):
            start, pitch, duration = event['start'], event['pitch'], event['duration']
        else:
            start, pitch, duration = event
        start = _as_int(start, 'note start')
        pitch = int(pitch)
        duration = _as_int(duration, 'note duration')
        if start < 0:
            raise PianoEditError('Notes cannot start before tick zero.')
        if not 0 <= pitch <= 127:
            raise PianoEditError('Pitch must be between 0 and 127.')
        if duration <= 0:
            raise PianoEditError('Note duration must be at least one tick.')
        result.append(NoteEvent(start, pitch, duration))
    result.sort(key=lambda event: (event.start, event.pitch))
    previous_end = -1
    for event in result:
        if event.start < previous_end:
            raise PianoEditError('This PMD part is monophonic: notes on the same channel cannot overlap.')
        previous_end = event.start + event.duration
    return result


# PMD multiplies by 1.5 for EVERY dot (`4..` = 24 x 1.5 x 1.5 = 54 ticks), unlike standard notation.
_DOT_MULT = ((0, 1.0), (1, 1.5), (2, 2.25))


def length_text(duration: int, zen: int) -> str:
    """Shortest MML length for `duration` ticks: `4`, `8.`, `16`... when the value is exactly
    representable with up to two dots, otherwise the explicit tick form `%N`."""
    duration, zen = int(duration), int(zen) or 96
    for dots, mult in _DOT_MULT:
        base = duration / mult
        if base != int(base) or base <= 0:
            continue
        base = int(base)
        if zen % base == 0:
            return str(zen // base) + '.' * dots
    return f'%{duration}'


def length_ticks(text: str, zen: int):
    """Ticks for a default-length command text such as `l8`, `l4.` or `l%18`; None if unparseable."""
    m = re.fullmatch(r'l(%)?(\d+)(\.*)', text.strip())
    if not m:
        return None
    value = int(m.group(2))
    base = value if m.group(1) else (zen / value if value else None)
    if base is None:
        return None
    ticks = float(base)
    for _ in m.group(3):
        ticks *= 1.5
    return int(round(ticks))


def _with_length(head: str, duration: int, zen: int, default: int) -> str:
    """`head` plus its length: nothing when it equals the current `l`, `8.`/`16` when representable,
    otherwise the exact `%ticks` form (explicit tick lengths are always preserved)."""
    if default is not None and int(duration) == int(default):
        return head
    return head + length_text(duration, zen)


def _choose_default_length(durations, zen):
    """Most common duration that has a compact `lN` spelling (ties keep the earliest)."""
    counts = {}
    for d in durations:
        if not length_text(d, zen).startswith('%'):
            counts[d] = counts.get(d, 0) + 1
    if not counts:
        return None
    best = max(counts.values())
    for d in durations:
        if counts.get(d) == best:
            return d


def rewrite_part_with_notes(doc, source_text: str, pid: str, events) -> str:
    """Rewrite one supported FM/SSG part in a readable two-line format.

    Tick-zero setup (instrument, initial octave, default length, volume and
    other settings) is placed on the upper line. The note/event sequence is
    emitted on a second line with the same channel ID. PMD accepts repeated
    definitions of a channel in file order; using the channel ID in column one
    is safer than relying on an indented continuation line.
    """
    snapshot = inspect_editable_part(doc, source_text, pid)
    notes = _validate_events(events)

    # Move initial static setup to the header. Rhythm shots, macros and global
    # loop markers remain in the lower musical event stream.
    setup_kinds = {'cmd', 'deflen', 'keysig', 'octave', 'octsh'}
    setup_controls = [control for control in snapshot.controls
                      if control[0] == 0 and control[3] == 0 and control[4] in setup_kinds]
    setup_ids = {id(control) for control in setup_controls}

    initial_octave = 4
    has_initial_octave = False
    for _tick, _order, text, _duration, token_kind in sorted(setup_controls, key=lambda item: item[1]):
        if token_kind in ('octave', 'octsh'):
            initial_octave = _octave_after(text, initial_octave, doc.octave_reverse)
            has_initial_octave = True

    header_controls = []
    octave_inserted = False
    zen = snapshot.zen or 96
    first_deflen_order = None
    initial_default = zen // 4 or 1
    for _tick, order, text, _duration, token_kind in sorted(setup_controls, key=lambda item: item[1]):
        if token_kind == 'deflen':
            # replaced below by one `l` chosen from the notes that are actually written
            if first_deflen_order is None:
                first_deflen_order = order
            ticks = length_ticks(text, zen)
            if ticks:
                initial_default = ticks
            continue
        if token_kind in ('octave', 'octsh'):
            if not octave_inserted:
                header_controls.append((order, f'o{initial_octave}'))
                octave_inserted = True
        else:
            header_controls.append((order, text))

    ops = []
    for control in snapshot.controls:
        if id(control) in setup_ids:
            continue
        tick, order, text, duration, token_kind = control
        ops.append((tick, 0, order, 'control', (text, duration, token_kind)))
    for order, event in enumerate(notes):
        ops.append((event.start, 1, order, 'note', event))
    ops.sort(key=lambda item: (item[0], item[1], item[2]))

    # Pick the default length (`l4`, `l8`, `l16`...) from the notes and rests that will be written.
    durations, probe = [], 0
    for tick, _priority, _order, kind, value in ops:
        if tick > probe:
            durations.append(tick - probe)
            probe = tick
        if kind == 'control':
            if value[1]:
                probe = tick + value[1]
        else:
            durations.append(value.duration)
            probe = value.start + value.duration
    if snapshot.total_ticks > probe:
        durations.append(snapshot.total_ticks - probe)
    chosen = _choose_default_length(durations, zen)
    current_default = initial_default
    if chosen is not None:
        current_default = chosen
        header_controls.append((first_deflen_order if first_deflen_order is not None else -1,
                                'l' + length_text(chosen, zen)))
    elif first_deflen_order is not None:
        header_controls.append((first_deflen_order, 'l' + length_text(initial_default, zen)))

    header_body = ' '.join(text for _order, text in sorted(header_controls))
    header_line = snapshot.prefix.rstrip()
    if header_body:
        header_line += ' ' + header_body
    if snapshot.comment:
        header_line += ('  ' if header_body else ' ') + snapshot.comment

    output = []
    cursor = 0
    latest_end = snapshot.total_ticks
    current_octave = initial_octave if has_initial_octave else 4
    key_signature = {}
    for _order, text in sorted(header_controls):
        _apply_key_signature(text, key_signature)

    for tick, _priority, _order, kind, value in ops:
        if tick < cursor:
            if kind == 'control':
                raise PianoEditError(
                    f'An MML command at tick {tick} would fall inside an edited note. '
                    'Shorten or move that note so commands remain between notes.'
                )
            raise PianoEditError('Edited notes overlap; move or shorten them before applying.')
        if tick > cursor:
            output.append(_with_length('r', tick - cursor, zen, current_default))
            cursor = tick
        if kind == 'control':
            text, duration, token_kind = value
            if token_kind in ('octave', 'octsh'):
                next_octave = _octave_after(text, current_octave, doc.octave_reverse)
                # Redundant octave commands are common in generated MML after
                # a piano-roll edit; omit them without changing the driver state.
                if next_octave != current_octave:
                    output.append(text if text in ('>', '<') else f'o{next_octave}')
                    current_octave = next_octave
            elif token_kind == 'keysig':
                output.append(text)
                _apply_key_signature(text, key_signature)
            else:
                output.append(text)
                if token_kind == 'deflen':
                    ticks = length_ticks(text, zen)
                    current_default = ticks or None
                elif token_kind not in ('cmd', 'octave', 'octsh', 'keysig', 'shot', 'loop_open',
                                        'loop_close', 'loop_exit', 'gloop', 'comment'):
                    current_default = None     # a macro (or anything unknown) may change `l`
            if duration:
                cursor = tick + duration
                latest_end = max(latest_end, cursor)
            continue

        event = value
        target_octave = int(event.pitch) // 12
        if target_octave != current_octave:
            output.append(f'o{target_octave}')
            current_octave = target_octave
        output.append(_with_length(_note_text(event.pitch, key_signature), event.duration, zen, current_default))
        cursor = event.start + event.duration
        latest_end = max(latest_end, cursor)

    if latest_end > cursor:
        output.append(_with_length('r', latest_end - cursor, zen, current_default))

    body = ' '.join(part for part in output if part)
    # Repeat the channel ID on line two, then indent the musical data after it.
    note_line = (snapshot.prefix.rstrip() + '     ' + body) if body else None
    source_lines = source_text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    replacements = dict(snapshot.trailing_lines)
    output_lines = []
    for index, raw in enumerate(source_lines):
        if index == snapshot.line_index:
            output_lines.append(header_line.rstrip())
            if note_line:
                output_lines.append(note_line.rstrip())
            if snapshot.insert_after_first:
                output_lines.append(snapshot.insert_after_first.rstrip())
        elif index in replacements:
            output_lines.append(replacements[index])
        else:
            output_lines.append(raw)
    return '\n'.join(output_lines)
