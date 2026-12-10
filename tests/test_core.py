import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from fractions import Fraction as F
from pmdstudio.document import Document
from pmdstudio.layout import format_document
from pmdstudio.fold import fold_document
from pmdstudio.lexer import tokenize
from pmdstudio.pianoroll import rhythm_events, drum_events

SAMPLE = os.path.join(os.path.dirname(__file__), 'sample.mml')


def ticks(src, part='A', **kw):
    return Document(src, **kw).results[part].ticks


def test_note_lengths_and_dots():
    assert ticks('A o4 l4 c d e f') == 96
    assert ticks("A c4. c8") == 36 + 12 and ticks("A c4.. ") == 54 and ticks('A c%10 r%5') == 15


def test_loops_and_exit():
    assert ticks('A l4 [c]4') == 96
    assert ticks('A l4 [cde : fga]2 b') == 24 * 10        # cde fga cde b
    assert ticks('A l4 [c : d]3') == 24 * (1 + 1 + 1 + 1 + 1)   # c d c d c


def test_lplus_modifies_previous_note():           # manual 4-9: l+ adds to the previous note's length
    assert ticks('A l1 f l+1') == 192
    assert ticks('A l1 f l+1 c') == 288
    assert ticks('A l4 a8&2 a8 l+2 a8 &&2') == 60 + 60 + 12 + 48      # &N == l+N ; &&N = new note
    assert ticks('A l4 c l=2') == 48 and ticks('A l4 c l^3') == 72 and ticks('A l4 c l-8') == 12


def test_loops_restore_octave_and_l():            # manual 10-1 examples
    pitches = lambda s: [r.pitch for r in Document(s).results['A'].log if r.tok.kind == 'note']
    assert pitches('A o4[cdefgab>]2cde') == [48, 50, 52, 53, 55, 57, 59] * 2 + [60, 62, 64]
    assert pitches('A o4 [ c : >c ]2 d') == [48, 60, 48, 62]
    assert ticks('A o4l8 [ c o5l4c ]2') == 2 * (12 + 24)
    assert pitches('A o4[cdefgab__12]2__-24cde')[:7] == [48, 50, 52, 53, 55, 57, 59]


def test_bare_close_bracket_is_infinite_loopdefault():
    assert Document('A l4 [c]').results['A'].infinite
    assert not Document('#LoopDefault 2\nA l4 [c]').results['A'].infinite and ticks('#LoopDefault 2\nA l4 [c]') == 48


def test_infinite_and_L():
    d = Document('A l4 c L d [e]0'); r = d.results['A']
    assert r.loop_tick == 24 and r.infinite


def test_fold_user_example():
    # body returns to its starting octave (`<`) and re-sets l4 -> safe to fold and hoist l4
    d = Document('A o4 l4\nA l4 cdef l8 gab>c< l4 cdef l8 gab>c<\n'); before = d.results['A'].ticks
    fold_document(d)
    txt = format_document(d, ruler=False)
    assert 'A  l4' in txt and '[c d e f l8 g a b > c <]2' in txt
    assert d.results['A'].ticks == before


def test_fold_refuses_octave_drift():
    # unfolded, pass 2 starts an octave higher; a loop would restore the octave -> different music
    d = Document('A o4 l4\nA l4 cdef l8 gab>c l4 cdef l8 gab>c\n'); fold_document(d)
    assert '[' not in format_document(d, ruler=False)


def test_fold_refuses_unsafe():
    # unfolded, the 2nd `c` is still l4; inside a loop `l` is restored to l8 each pass -> not equivalent
    d = Document('A o4 l8\nA c l4 d c l4 d\n'); fold_document(d)
    assert '[' not in ' '.join(t.text for t in d.part_tokens('A'))


def test_format_roundtrip_and_idempotent():
    src = open(SAMPLE, encoding='utf-8').read()
    d = Document(src); out = format_document(d); d2 = Document(out)
    assert [[t.text for t in b.tokens] for b in d.blocks] == [[t.text for t in b.tokens] for b in d2.blocks]
    assert {k: v.ticks for k, v in d.results.items()} == {k: v.ticks for k, v in d2.results.items()}
    assert format_document(d2) == out


def test_sample_parts_sync_under_ext_mode():
    d = Document(open(SAMPLE, encoding='utf-8').read())
    assert d.results['E'].ticks == d.results['F'].ticks == d.results['G'].ticks == 24 * 96


def test_piano_roll_exposes_k_channel_rhythm_pattern_clips():
    d = Document(open(SAMPLE, encoding='utf-8').read())
    events = rhythm_events(d)
    assert [e.tok.text for e in events] == ['R0', 'R1']
    assert [(int(e.tick), int(e.dur)) for e in events] == [(0, 1548), (1548, 768)]
    assert rhythm_events(d, hidden={'K'}) == []


def test_piano_roll_expands_rhythm_patterns_into_named_drum_hits():
    d = Document('K R0\nR0 l8 @258c @129d\n')
    hits = drum_events(d)
    at_zero = {(h.lane, h.note) for h in hits if int(h.tick) == 0}
    at_next = {(h.lane, h.note) for h in hits if int(h.tick) == 12}
    assert at_zero == {('snare', 'Snare Drum 1'), ('cymbal', 'Hi-Hat Open')}
    assert at_next == {('bass', 'Kick / Bass Drum'), ('hat', 'Hi-Hat Closed')}
    assert all(h.tok.text in ('c', 'd') for h in hits)


def test_piano_roll_rss_shots_trigger_on_the_next_note_or_rest():
    d = Document(r'A \b\s\c\h\t\i r4\n')
    hits = [h for h in drum_events(d) if h.action == 'hit']
    assert [h.lane for h in hits] == ['bass', 'snare', 'tom', 'hat', 'cymbal', 'rim']
    assert all(int(h.tick) == 0 for h in hits)
    assert all(h.tok.text in (r'\b', r'\s', r'\c', r'\h', r'\t', r'\i') for h in hits)


def test_piano_roll_rss_stop_command_is_shown_on_next_note_or_rest():
    d = Document(r'A \b c \bp r4\n')
    hits = drum_events(d)
    assert [(h.action, h.lane, int(h.tick)) for h in hits] == [
        ('hit', 'bass', 0), ('stop', 'bass', 24)
    ]

def test_piano_roll_expands_rss_commands_inside_simple_macros():
    d = Document('!hat \\h\\cp\nA !hat r4\n')
    hits = drum_events(d)
    assert [(h.action, h.lane, int(h.tick)) for h in hits] == [
        ('hit', 'hat', 0), ('stop', 'cymbal', 0)
    ]
    assert 'macro !hat' in hits[0].detail


def test_piano_roll_rss_volume_master_volume_and_panning_controls():
    d = Document(r'A \lc\vb20\b r4 \V63\n')
    hits = drum_events(d)
    kick = next(h for h in hits if h.action == 'hit')
    pan = next(h for h in hits if h.action == 'pan')
    volume = next(h for h in hits if h.action == 'volume')
    master = next(h for h in hits if h.action == 'master-volume')
    assert (kick.lane, kick.pan, kick.volume, int(kick.tick)) == ('bass', None, 20, 0)
    assert (pan.lane, pan.value) == ('cymbal', 'L')
    assert (volume.lane, volume.value) == ('bass', '20')
    assert (master.lane, master.value, int(master.tick)) == ('rss-master', 63, 24)


def test_piano_roll_decodes_crash_ride_and_snare_2():
    d = Document('K R0\nR0 l8 @512c @1024d @64e\n')
    hits = drum_events(d)
    assert [h.note for h in hits] == ['Crash Cymbal', 'Ride Cymbal', 'Snare Drum 2']

def test_piano_roll_open_hat_crash_and_ride_share_cymbal_lane():
    d = Document('K R0\nR0 l8 @256c @512d @1024e\n')
    hits = drum_events(d)
    assert [(h.lane, h.note) for h in hits] == [
        ('cymbal', 'Hi-Hat Open'), ('cymbal', 'Crash Cymbal'), ('cymbal', 'Ride Cymbal')]


def test_piano_roll_expands_repeated_k_pattern_calls_and_hides_r_pattern():
    d = Document('K [R0]2\nR0 l4 @1c\n')
    hits = drum_events(d)
    assert [int(h.tick) for h in hits] == [0, 24]
    assert drum_events(d, hidden={'R0'}) == []


def test_sample_rhythm_pattern_creates_individual_hits_not_pattern_clips():
    d = Document(open(SAMPLE, encoding='utf-8').read())
    hits = drum_events(d)
    names = {h.note for h in hits}
    assert {'Kick / Bass Drum', 'Snare Drum 1', 'Hi-Hat Closed', 'Hi-Hat Open'} <= names
    assert len(hits) > len(rhythm_events(d))


# Part lengths printed by the REAL MC.EXE 4.8 (/C) for tests/sample.mml, run under DOSBox
MC_LENGTHS = {'A': 3246, 'B': 2640, 'C': 2640, 'D': 3368, 'E': 2304, 'F': 2304, 'G': 2304, 'H': 2304, 'K': 2316}


def test_simulator_matches_real_mc():
    d = Document(open(SAMPLE, encoding='utf-8').read())
    assert {p: int(d.results[p].ticks) for p in MC_LENGTHS} == MC_LENGTHS


def test_real_mc_compile_if_dosbox_available(tmp_path):
    import shutil
    from pmdstudio import export
    if not export.find_dosbox():
        import pytest; pytest.skip('no DOSBox installed')
    shutil.copy(SAMPLE, tmp_path / 'my song.mml')
    r = export.compile_full(str(tmp_path / 'my song.mml'))
    assert r.ok and (tmp_path / 'my song.m2').stat().st_size > 500 and r.lengths['A'] == [3246]
    assert export.compare_lengths(Document(open(SAMPLE, encoding='utf-8').read()), r.lengths) == []


def test_octave_semantics_match_real_mc_bytes():
    """Note bytes the real MC.EXE 4.8 emitted (high nibble = octave-1, low = note), in text order, for
    A @0 o3 l16 [[a+ > c f]3 a+8 > c f <[a+ > c f]2 c a+ f]2 c"""
    mc = [0x2a, 0x30, 0x35, 0x3a, 0x40, 0x45, 0x3a, 0x40, 0x45, 0x40, 0x4a, 0x45, 0x40]
    d = Document('A @0 o3 l16 [[a+ > c f]3 a+8 > c f <[a+ > c f]2 c a+ f]2 c')
    r = d.results['A']
    first = {}
    for rec in r.log:                      # first visit of each note token, in text order
        if rec.tok.kind == 'note' and id(rec.tok) not in first:
            first[id(rec.tok)] = rec
    got = [((x.pitch // 12 - 1) << 4) | (x.pitch % 12) for x in first.values()]
    assert got == mc


def test_find_98fmplayer_explicit_path(tmp_path):
    from pmdstudio.player import find_player
    exe = tmp_path / '98fmplayer.exe'
    exe.write_bytes(b'not-a-real-executable')
    assert find_player(str(exe)) == str(exe.resolve())


def test_find_98fmplayer_rejects_missing_path(tmp_path):
    from pmdstudio.player import find_player
    assert find_player(str(tmp_path / 'missing.exe')) is None

def test_msdos_player_is_invoked_with_dos_command_file_first(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from pmdstudio import export
    player = tmp_path / 'msdos.exe'
    player.write_bytes(b'placeholder')
    seen = {}

    def fake_run(args, **kwargs):
        seen['args'] = args
        seen['cwd'] = kwargs['cwd']
        return SimpleNamespace(returncode=0, stdout=b'MC compiler output', stderr=b'')

    monkeypatch.setattr(export.subprocess, 'run', fake_run)
    log, diagnostics = export._run_msdos_player(str(player), str(tmp_path), '/C')
    assert seen['args'] == [str(player), 'MC.EXE', '/C', 'SONG.MML']
    assert seen['cwd'] == str(tmp_path)
    assert log == 'MC compiler output'
    assert 'MS-DOS Player exit code: 0' in diagnostics



def test_bundled_msdos_player_is_detected_on_windows(monkeypatch):
    from pmdstudio import export
    monkeypatch.setattr(export.sys, 'platform', 'win32')
    monkeypatch.setattr(export.shutil, 'which', lambda _name: None)
    assert export.find_msdos_player() == os.path.abspath(export.BUNDLED_MSDOS)
    assert export.find_emulator() == os.path.abspath(export.BUNDLED_MSDOS)



def test_lexer_recognizes_fm_and_ssg_guide_commands():
    toks = tokenize('MP-80 MPB-6,24 MMB5 sk12,3 MX1 EX0 DS20 DF10')
    assert [t.text for t in toks] == ['MP-80', 'MPB-6,24', 'MMB5', 'sk12,3', 'MX1', 'EX0', 'DS20', 'DF10']
    assert all(t.kind == 'cmd' for t in toks)
