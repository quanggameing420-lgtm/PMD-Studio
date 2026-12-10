from pmdstudio.document import Document
from pmdstudio.diagnostics import token_diagnostics


def test_unrecognized_characters_are_located_and_explained():
    doc = Document('A o4 l8 c d　e $ f ?\n')
    issues = token_diagnostics(doc)
    msgs = {i['message'].split(':')[0] for i in issues}
    assert len(issues) == 3
    assert any('U+3000' in i['message'] and 'looks like ASCII' in i['message'] for i in issues)
    assert any("'$'" in i['message'] for i in issues)
    assert all(i['line'] == 0 and i['col'] >= 0 for i in issues)


def test_full_width_letters_suggest_ascii():
    issues = token_diagnostics(Document('A o4 ｃ d\n'))
    assert issues and issues[0]['hint'] == "replace it with 'c'"


def test_undefined_macro_and_rhythm_pattern():
    doc = Document('!k c4\nA !k !zzz c\nK R0 R7\nR0 l8 @1c\n')
    kinds = sorted(i['kind'] for i in token_diagnostics(doc))
    assert 'undefined_macro' in kinds and 'undefined_pattern' in kinds


def test_clean_source_has_no_diagnostics():
    assert token_diagnostics(Document('A o4 l8 c d e f g a b >c ; fine\n')) == []


def test_documented_pmd_software_lfo_switches_are_single_valid_tokens():
    from pmdstudio.lexer import tokenize
    tokens = tokenize('*A1 *B0 *A1,B2')
    assert [token.text for token in tokens] == ['*A1', '*B0', '*A1,B2']
    assert all(token.kind == 'cmd' for token in tokens)
    assert token_diagnostics(Document('A o4 l8 *A1 *B0 c4\n')) == []
