from pathlib import Path

import pytest

from pmdstudio.document import Document
from pmdstudio.pianoedit import (
    PianoEditError,
    build_pmd_software_lfo,
    inspect_editable_part,
    rewrite_part_with_notes,
)

FIXTURE = Path(__file__).parent / 'fixtures' / 'pc98_adventuring_with_oneesan.mml'


def note_events(doc, pid):
    return [(int(rec.tick), int(rec.pitch), int(rec.dur))
            for rec in doc.results[pid].log
            if rec.tok.kind == 'note' and rec.pitch is not None and rec.dur > 0]


def test_finite_loops_round_trip_as_equivalent_linear_note_events():
    source = 'A o4 l8 [c d e f]2 g4\n'
    doc = Document(source)
    part = inspect_editable_part(doc, source, 'A')
    rewritten = rewrite_part_with_notes(doc, source, 'A',
                                         [(n.start, n.pitch, n.duration) for n in part.notes])
    result = Document(rewritten)
    assert result.results['A'].ticks == doc.results['A'].ticks
    assert note_events(result, 'A') == note_events(doc, 'A')
    assert '[' not in rewritten and ']' not in rewritten


def test_infinite_loops_are_explicitly_protected():
    source = 'A o4 l8 [c d e f]\n'
    doc = Document(source)
    with pytest.raises(PianoEditError, match='infinite loop'):
        inspect_editable_part(doc, source, 'A')


def test_transposition_and_key_signature_are_not_applied_twice():
    source = 'A _{+fc} _+3 _M+2 o4 l8 c d= f+ g\n'
    doc = Document(source)
    part = inspect_editable_part(doc, source, 'A')
    rewritten = rewrite_part_with_notes(doc, source, 'A',
                                         [(n.start, n.pitch, n.duration) for n in part.notes])
    result = Document(rewritten)
    assert result.results['A'].ticks == doc.results['A'].ticks
    assert note_events(result, 'A') == note_events(doc, 'A')


def test_tie_length_extension_is_folded_into_the_note_duration():
    source = 'A o4 l8 c&8 d e\n'
    doc = Document(source)
    part = inspect_editable_part(doc, source, 'A')
    rewritten = rewrite_part_with_notes(doc, source, 'A',
                                         [(n.start, n.pitch, n.duration) for n in part.notes])
    result = Document(rewritten)
    assert note_events(result, 'A') == note_events(doc, 'A')


def test_bare_slur_marker_remains_protected():
    source = 'A o4 l8 c&d e\n'
    doc = Document(source)
    with pytest.raises(PianoEditError, match='tie syntax'):
        inspect_editable_part(doc, source, 'A')


def test_macro_suffix_note_and_clock_length_are_not_duplicated():
    source = '!kick @1 v10 \\b\nA l8 !kickc%2 d\n'
    doc = Document(source)
    # Parser now binds %2 to the note suffix produced by macro-prefix expansion.
    notes = note_events(doc, 'A')
    assert notes[0][2] == 2
    part = inspect_editable_part(doc, source, 'A')
    rewritten = rewrite_part_with_notes(doc, source, 'A',
                                         [(n.start, n.pitch, n.duration) for n in part.notes])
    result = Document(rewritten)
    assert result.results['A'].ticks == doc.results['A'].ticks
    assert note_events(result, 'A') == notes
    assert '!kick ' in rewritten


def test_shared_part_headers_split_only_the_edited_channel():
    source = 'AB l4 c d e f\n'
    doc = Document(source)
    part = inspect_editable_part(doc, source, 'A')
    rewritten = rewrite_part_with_notes(doc, source, 'A',
                                         [(n.start, n.pitch, n.duration) for n in part.notes])
    result = Document(rewritten)
    assert 'A ' in rewritten
    assert 'B l4 c d e f' in rewritten
    assert note_events(result, 'A') == note_events(doc, 'A')
    assert note_events(result, 'B') == note_events(doc, 'B')


def test_multiline_finite_loop_macro_fixture_round_trips_all_supported_parts():
    source = FIXTURE.read_text(encoding='utf-8')
    doc = Document(source)
    for pid in 'ABCEFGHI':
        part = inspect_editable_part(doc, source, pid)
        rewritten = rewrite_part_with_notes(doc, source, pid,
                                             [(n.start, n.pitch, n.duration) for n in part.notes])
        result = Document(rewritten)
        assert result.results[pid].ticks == doc.results[pid].ticks, pid
        assert note_events(result, pid) == note_events(doc, pid), pid


def test_piano_edit_refuses_overlapping_polyphonic_notes_on_one_pmd_part():
    source = 'A o4 l4 c d e\n'
    doc = Document(source)
    with pytest.raises(PianoEditError, match='monophonic'):
        rewrite_part_with_notes(doc, source, 'A', [(0, 48, 24), (12, 52, 24)])


def test_lfo_command_builder_matches_pmd_software_lfo_syntax():
    assert build_pmd_software_lfo(0, 24, 1, 8, 255, 1, 'pitch') == 'MW0 M24,1,8,255 *1'
    assert build_pmd_software_lfo(2, 12, 4, -5, 128, 2, 'both') == 'MWB2 MB12,4,-5,128 *B3'
    with pytest.raises(PianoEditError, match='waveform'):
        build_pmd_software_lfo(waveform=7)


def test_piano_roll_inserted_note_is_written_to_mml_at_exact_tick():
    source = 'A o4 l4 c d\n'
    doc = Document(source)
    part = inspect_editable_part(doc, source, 'A')
    events = [(n.start, n.pitch, n.duration) for n in part.notes]
    events.append((48, 60, 12))
    rewritten = rewrite_part_with_notes(doc, source, 'A', events)
    result = Document(rewritten)
    assert note_events(result, 'A') == [(0, 48, 24), (24, 50, 24), (48, 60, 12)]


def test_piano_roll_move_and_resize_write_the_updated_note_geometry():
    source = 'A o4 l4 c d e\n'
    doc = Document(source)
    # Move C up one octave and shorten it, leaving a rest before D.
    events = [(0, 60, 12), (24, 50, 24), (48, 52, 24)]
    rewritten = rewrite_part_with_notes(doc, source, 'A', events)
    result = Document(rewritten)
    assert note_events(result, 'A') == events


def test_piano_roll_delete_keeps_timeline_length_with_rest():
    source = 'A o4 l4 c d e\n'
    doc = Document(source)
    part = inspect_editable_part(doc, source, 'A')
    events = [(n.start, n.pitch, n.duration) for n in part.notes[1:]]
    rewritten = rewrite_part_with_notes(doc, source, 'A', events)
    result = Document(rewritten)
    assert note_events(result, 'A') == [(24, 50, 24), (48, 52, 24)]
    assert result.results['A'].ticks == doc.results['A'].ticks


def test_slur_note_articulation_remains_protected():
    source = 'A o4 l8 c&&%8 d\n'
    doc = Document(source)
    with pytest.raises(PianoEditError, match='slur-note syntax'):
        inspect_editable_part(doc, source, 'A')


def test_track_view_is_explicitly_read_only_for_note_editing():
    from types import SimpleNamespace
    from pmdstudio.pianoroll import PianoRoll

    roll = PianoRoll.__new__(PianoRoll)
    roll.view_mode = SimpleNamespace(get=lambda: 'Track View')
    roll.selected = 'A'
    roll._editable_reason = 'Editable: supported part.'
    assert not roll._can_edit()


def test_rewrite_places_channel_setup_on_upper_line_and_notes_below():
    source = 'A @000 o4 o4 o4 l4 V12 r%6 c=%90 o4 o4 d=%96 o4 e=%96\n'
    doc = Document(source)
    part = inspect_editable_part(doc, source, 'A')
    rewritten = rewrite_part_with_notes(
        doc, source, 'A', [(n.start, n.pitch, n.duration) for n in part.notes]
    )
    lines = [line for line in rewritten.splitlines() if line.strip()]

    assert lines[0] == "A @000 o4 l1 V12"
    assert lines[1].startswith('A     ')
    assert lines[1].split(None, 1)[1].split() == ['r16', 'c%90', 'd', 'e']   # l1 default; %90 has no compact form
    assert lines[1].count('o4') == 0

    result = Document(rewritten)
    assert result.results['A'].ticks == doc.results['A'].ticks
    assert note_events(result, 'A') == note_events(doc, 'A')


def test_rewrite_uses_octave_commands_only_when_the_octave_changes():
    source = 'A @23 o4 l4 c > c < c\n'
    doc = Document(source)
    part = inspect_editable_part(doc, source, 'A')
    rewritten = rewrite_part_with_notes(
        doc, source, 'A', [(n.start, n.pitch, n.duration) for n in part.notes]
    )
    lines = rewritten.splitlines()
    assert lines[0] == 'A @23 o4 l4'
    assert lines[1].count('>') == 1
    assert lines[1].count('<') == 1
    assert 'o4 o4' not in lines[1]
    result = Document(rewritten)
    assert note_events(result, 'A') == note_events(doc, 'A')
