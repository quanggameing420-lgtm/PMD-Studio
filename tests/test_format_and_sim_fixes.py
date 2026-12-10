from pmdstudio.document import Document
from pmdstudio import layout
from pmdstudio.fold import fold_document


def test_key_signature_is_not_a_note_and_sharpens_notes():
    d = Document("A o4 l4 _{+c} c d _{=c} c\n")
    assert d.results['A'].ticks == 72                       # three quarter notes, `_{+c}` takes no time
    pitches = [r.pitch for r in d.results['A'].log if r.tok.kind == 'note']
    assert pitches[0] == pitches[2] + 1                      # first c is c#, after _{=c} it is natural


def test_macros_are_expanded_textually_including_loop_colon():
    d = Document("!m e f : g a\nA o4 l4 c [!m]2\n")
    # c + (e f g a) + (e f)  -> 1 + 4 + 2 quarter notes
    assert d.results['A'].ticks == 7 * 24


def test_rhythm_patterns_inherit_the_default_length_of_the_previous_pattern():
    d = Document("R0 l16 c\nR1 c c\nK R0 R1\n")
    assert d.results['R1'].ticks == 12                       # l16 carried over from R0
    assert d.results['K'].ticks == 6 + 12


def test_aligned_layout_does_not_drift_right_for_multi_row_parts():
    text = "A o4 l4 c d e f c d e f c d e f\nA c d e f c d e f c d e f\nA c d e f c d e f\n"
    out = layout.format_document(Document(text))
    assert max(len(l) for l in out.split('\n')) < 120       # the old 'abs' staircase grew with every row
    assert layout.format_document(Document(out)) == out    # idempotent


def test_fold_never_synthesizes_a_close_for_a_multiline_loop():
    # The first physical A line opens a loop that is closed on the next A line.
    # Folding one line at a time must not manufacture an extra ]1 at line end.
    src = 'A o4 l8 [c d e f\nA g a b > c]2 d e f\n'
    d = Document(src)
    before = [t.text for t in d.part_tokens('A')]
    report = fold_document(d)
    after = [t.text for t in d.part_tokens('A')]
    assert after == before
    assert any('spans continuation lines' in msg for _pid, msg in report)


def test_fold_skips_parts_with_preexisting_unmatched_closing_brackets():
    src = 'A l8 [c d]2\nA e f ]2\nA g a b c\n'
    d = Document(src)
    before = [t.text for t in d.part_tokens('A')]
    report = fold_document(d)
    after = [t.text for t in d.part_tokens('A')]
    assert after == before
    assert any("unmatched ']2' at line 2" in msg for _pid, msg in report)


def test_space_notes_preserves_loop_tokens_even_when_source_has_bad_closer():
    from pmdstudio.layout import space_document
    src = 'A l8 [c d]2\nA e f ]2\n'
    d = Document(src)
    out = space_document(d)
    d2 = Document(out)
    assert [t.text for t in d2.part_tokens('A')] == [t.text for t in d.part_tokens('A')]


def test_fold_reports_and_preserves_preexisting_unmatched_loops_in_song():
    src = ('A l8 [c d]2\n'
           'C _{+ad} l8 [c4 d4]1\n'
           'C e4 f4 g4 ]2\n')
    d = Document(src)
    before = {pid: [t.text for t in d.part_tokens(pid)] for pid in d.part_ids()}
    report = fold_document(d)
    after = {pid: [t.text for t in d.part_tokens(pid)] for pid in d.part_ids()}
    assert after == before
    assert any(pid == 'C' and "unmatched ']2' at line 3" in msg for pid, msg in report)


def test_compile_preflight_reports_unmatched_loop_before_running_mc(tmp_path, monkeypatch):
    from pmdstudio import export
    monkeypatch.setattr(export, 'find_mc', lambda _mc=None: (_ for _ in ()).throw(AssertionError('MC should not be queried')))
    source = tmp_path / 'bad.mml'
    source.write_text('A l8 [c d]2\nC e4 f4 ]2\n', encoding='utf-8')
    result = export.compile_full(str(source), text=source.read_text(encoding='utf-8'))
    assert not result.ok
    assert 'Part C: unmatched' in result.log
    assert 'line 2' in result.log
    assert 'MC compilation was not started' in result.log
