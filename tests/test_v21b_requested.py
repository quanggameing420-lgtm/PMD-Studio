from pmdstudio.pianoedit import length_text, length_ticks, rewrite_part_with_notes, inspect_editable_part
from pmdstudio.document import Document


def test_length_text_prefers_compact_forms_and_keeps_ticks():
    assert length_text(24, 96) == '4'
    assert length_text(12, 96) == '8'
    assert length_text(36, 96) == '4.'
    assert length_text(54, 96) == '4..'      # PMD: every dot multiplies by 1.5
    assert length_text(90, 96) == '%90'      # not representable -> explicit ticks
    assert length_text(7, 96) == '%7'


def test_length_ticks_matches_pmd_dots():
    assert length_ticks('l8', 96) == 12
    assert length_ticks('l4..', 96) == 54
    assert length_ticks('l%18', 96) == 18


def test_rewrite_uses_default_length_and_roundtrips():
    src = 'A o4 l8 c d e f g a b >c\n'
    doc = Document(src)
    part = inspect_editable_part(doc, src, 'A')
    out = rewrite_part_with_notes(doc, src, 'A', [(n.start, n.pitch, n.duration) for n in part.notes])
    assert 'l8' in out.splitlines()[0] and '%' not in out
    assert Document(out).results['A'].ticks == doc.results['A'].ticks
