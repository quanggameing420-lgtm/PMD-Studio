from pathlib import Path

from pmdstudio.document import Document
from pmdstudio.fold import loop_bracket_diagnostics
from pmdstudio.layout import space_document
from pmdstudio.lexer import tokenize
from pmdstudio import cli, export


def test_space_notes_expands_fm_register_dump_to_header_and_four_operator_rows():
    voice = "@23 4 7 28 0 8 0 3 32 2 12 3 0 26 10 7 6 2 0 1 4 3 0 28 0 8 0 3 30 2 12 7 0 26 10 7 6 2 0 1 4 7 0"
    output = space_document(Document(voice + "\n"))
    lines = output.splitlines()
    assert lines[0] == '@ 23 4 7'
    assert lines[1:] == [
        ' 28  0  8  0  3 32  2 12  3  0',
        ' 26 10  7  6  2  0  1  4  3  0',
        ' 28  0  8  0  3 30  2 12  7  0',
        ' 26 10  7  6  2  0  1  4  7  0',
    ]
    reparsed = Document(output)
    assert len(reparsed.lines) == 1
    assert reparsed.lines[0].kind == 'instdef'


def test_space_notes_keeps_nonstandard_instrument_definitions_lossless():
    source = '@9 1 2 3 4\n'
    assert space_document(Document(source)) == source


def test_loop_bracket_diagnostics_return_exact_source_coordinates():
    doc = Document('A [ c\nA d ]2 ]4\nB [ e\n')
    issues = loop_bracket_diagnostics(doc)
    assert [(x['part'], x['kind'], x['line'], x['col'], x['message']) for x in issues] == [
        ('A', 'unmatched_close', 1, 7, "unmatched ']4'"),
        ('B', 'unclosed_open', 2, 2, "unclosed '['"),
    ]


def test_trace_effect_column_uses_pmd_command_names_and_filters():
    doc = Document('A @23 V118 q0 o4 > X c MP-80 MW1 M12,1,4,2\n')
    rows = []
    cli.cmd_trace(doc, 'A', limit=100, include_notes=False, include_octave=False, out=rows.append)
    joined = '\n'.join(rows)
    assert 'FM instrument select (@)' in joined
    assert 'absolute volume (V)' in joined
    assert 'pitch slide (MP)' in joined
    assert 'LFO waveform (MW)' in joined
    assert 'LFO setting (M)' in joined
    assert 'note' not in joined
    assert 'relative octave shift' not in joined
    assert 'octave direction toggle' not in joined


def test_compile_preflight_can_be_bypassed_only_when_explicit(monkeypatch, tmp_path):
    source = tmp_path / 'invalid.mml'
    source.write_text('A ]2 c\n', encoding='utf-8')
    normal = export.compile_full(str(source), text=source.read_text(), outdir=str(tmp_path))
    assert 'preflight: invalid loop bracket structure' in normal.log
    monkeypatch.setattr(export, 'find_mc', lambda _mc=None: None)
    bypass = export.compile_full(str(source), text=source.read_text(), outdir=str(tmp_path), allow_invalid_loops=True)
    assert 'preflight: invalid loop bracket structure' not in bypass.log
    assert 'MC.EXE not found' in bypass.log


def test_gui_has_explicit_overwrite_confirmation_and_error_highlight():
    source = (Path(__file__).parents[1] / 'pmd_simple.py').read_text(encoding='utf-8')
    assert 'Overwrite original MML?' in source
    assert 'def check_errors(self)' in source
    assert "tag_configure('loop_error'" in source
    assert 'Run MC.EXE anyway with the original MML unchanged?' in source


def test_space_notes_supports_opna_11_registers_per_operator():
    voice = "@23 4 7 25 0 0 2 0 30 3 4 3 0 0 23 2 0 7 3 0 0 4 3 0 0 25 0 0 2 0 31 3 2 7 0 0 22 2 0 7 3 0 0 4 3 0 0"
    output = space_document(Document(voice + "\n"))
    lines = output.splitlines()
    assert lines[0] == '@ 23 4 7'
    assert len(lines) == 5
    assert all(len(line.split()) == 11 for line in lines[1:])
    reparsed = Document(output)
    assert reparsed.lines[0].kind == 'instdef'
    assert sum(len(line.split()) for line in reparsed.lines[0].text.splitlines()) == 48


def test_space_notes_formats_solar_song_style_instrument_with_trailing_part_comment():
    voice = "@23 4 7 25 0 0 2 0 30 3 4 3 0 0 23 2 0 7 3 0 0 4 3 0 0 25 0 0 2 0 31 3 2 7 0 0 22 2 0 7 3 0 0 4 3 0 0 ; A"
    doc = Document(voice + "\n")
    assert doc.lines[0].kind == 'instdef'
    output = space_document(doc)
    lines = output.splitlines()
    assert lines[0] == '@ 23 4 7  ; A'
    assert len(lines) == 5
    assert all(len(line.split()) == 11 for line in lines[1:])
    assert Document(output).lines[0].kind == 'instdef'


def test_trace_labels_commands_from_solar_sect_setup_and_rhythm_excerpt():
    source = (
        "A @23 V118 q0 D0 _{+ad} px1 MW0 M12,1,4,2 *1\n"
        "R1 \\V52 l16 @515 c r @3 c\n"
        "G @101 V14 q4 E1,1,15,5 _{+ad}\n"
    )
    doc = Document(source)
    rows = []
    cli.cmd_trace(doc, 'A', out=rows.append)
    cli.cmd_trace(doc, 'R1', out=rows.append)
    cli.cmd_trace(doc, 'G', out=rows.append)
    joined = '\n'.join(rows)
    for label in ('FM instrument select (@)', 'absolute volume (V)', 'key-off / quantization (q)',
                  'detune (D)', 'extended panning (px)', 'LFO waveform (MW)',
                  'LFO setting (M)', 'LFO enable/disable (*)', 'RSS global volume (\\V)',
                  'rhythm sample / voice select (@)', 'SSG preset envelope select (@)',
                  'software volume envelope (E)'):
        assert label in joined


def test_compiler_error_lines_are_highlighted_from_mc_diagnostics():
    source = (Path(__file__).parents[1] / 'pmd_simple.py').read_text(encoding='utf-8')
    assert 'def _highlight_compiler_errors(self, log)' in source
    assert r'\.MML\((\d+)\)' in source
    assert "tag_add('compiler_error'" in source


def test_trace_names_chip_mixer_and_operator_controls():
    doc = Document('A DF18 DS18 DP8 DR4 FB3 s15 O1,25 sk12,3 H7,0 #1,7 MX1\n')
    rows = []
    cli.cmd_trace(doc, 'A', out=rows.append)
    joined = '\n'.join(rows)
    for label in ('FM chip-part mixer attenuation (DF)', 'SSG chip-part mixer attenuation (DS)',
                  'ADPCM chip-part mixer attenuation (DP)', 'rhythm chip-part mixer attenuation (DR)',
                  'FM feedback level (FB)', 'FM operator flag (s)', 'FM operator total level (O)',
                  'FM operator key-on delay (sk)', 'hardware LFO pitch/amplitude depth (H)',
                  'hardware LFO activation/frequency (#)', 'LFO Timer A speed select (MX)'):
        assert label in joined
