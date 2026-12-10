from pmdstudio.embedded_player import WAVEFORM_CHANNELS, LEVEL_CHANNELS
from pmdstudio.oscilloscope import WAVEFORM_CHANNELS as UI_WAVEFORMS
from pmdstudio.oscilloscope import LEVEL_CHANNELS as UI_LEVELS


def test_scope_waveforms_match_libopna_feed_layout():
    assert WAVEFORM_CHANNELS == 9
    assert UI_WAVEFORMS == (
        'FM1', 'FM2', 'FM3', 'FM4', 'FM5', 'FM6',
        'SSG1', 'SSG2', 'SSG3',
    )


def test_rhythm_and_adpcm_are_level_meters_not_fake_waveforms():
    assert LEVEL_CHANNELS == 7
    assert UI_LEVELS == (
        'BD / Kick · ADPCM-A 1', 'SD / Snare · ADPCM-A 2',
        'TOP / Cymbal · ADPCM-A 3', 'HH · ADPCM-A 4',
        'TOM · ADPCM-A 5', 'RIM · ADPCM-A 6', 'ADPCM-B · J part',
    )


def test_native_build_pins_upstream_and_uses_msvc_leveldata_compat():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    cmake = (root / 'native' / 'CMakeLists.txt').read_text(encoding='utf-8')
    compat = root / 'native' / 'compat' / 'leveldata' / 'leveldata.h'
    assert '7105157f7c76a8286baf8f5fc30fa30c4355ee4f' in cmake
    assert 'target_include_directories(pmdstudio_engine BEFORE PRIVATE' in cmake
    assert compat.is_file()
    assert 'InterlockedExchange' in compat.read_text(encoding='utf-8')


def test_meter_labels_distinguish_six_adpcm_a_rss_voices_from_adpcm_b():
    from pmdstudio.oscilloscope import LEVEL_CHANNELS
    assert all('ADPCM-A' in name for name in LEVEL_CHANNELS[:6])
    assert LEVEL_CHANNELS[6] == 'ADPCM-B · J part'


def test_configured_rhythm_rom_path_is_searched_first(tmp_path):
    from pmdstudio.embedded_player import EmbeddedPlayer
    rom = tmp_path / 'external-player' / 'ym2608_adpcm_rom.bin'
    rom.parent.mkdir()
    player = EmbeddedPlayer(str(tmp_path / 'app'))
    candidates = player.rom_candidates(str(tmp_path / 'app' / 'engine.dll'), str(rom))
    assert candidates[0] == rom


def test_meters_use_a_db_scale_so_typical_drum_hits_are_visible():
    from pmdstudio.embedded_player import EmbeddedPlayer
    f = EmbeddedPlayer.meter_fraction
    assert f(0) == 0.0
    assert f(16384) == 1.0 and f(99999) == 1.0
    assert abs(f(8192) - (1 - 6.02 / 48)) < 0.01        # -6 dB
    assert f(2000) > 0.5                                  # a typical rhythm hit used to show as ~6 %
    assert f(30) < 0.05                                   # near silence stays near empty


def test_level_follows_the_audible_block_not_the_render_ahead_block():
    import threading
    from collections import deque
    from pmdstudio.embedded_player import EmbeddedPlayer, SAMPLE_RATE
    player = EmbeddedPlayer()
    player.dll, player.handle = object(), 1
    marks = deque([(2048, (5000,) * 7), (4096, (0,) * 7), (6144, (0,) * 7), (8192, (0,) * 7)])
    state = {'r': 2048 + 100, 'w': 8192}
    player._levels = (state, marks, threading.Lock(), lambda: 0.0, 2048)
    player.stream = type('S', (), {'active': True})()
    assert player.get_level_raw(0) == 5000                # the hit is being heard now
    state['r'] = 8192
    assert player.get_level_raw(0) == 0                   # ...and has passed


def test_native_adapter_exposes_distinct_rom_and_j_pcm_status():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    source = (root / 'native' / 'pmdstudio_engine.c').read_text(encoding='utf-8')
    assert 'pmdstudio_apply_drum_rom' in source
    assert 'pmdstudio_get_pcm_status' in source
    assert 'e->file->driver.pmd.ppcfile[0]' in source
    assert 'e->file->pmd_ppc_err' in source



def test_scope_meter_display_formats_source_levels_on_a_48_db_scale():
    from pmdstudio.oscilloscope import OscilloscopeView
    assert OscilloscopeView._level_db_text(0.0) == ' -inf dB'
    assert OscilloscopeView._level_db_text(1.0) == '   0 dB'
    assert OscilloscopeView._level_db_text(0.5) == ' -24 dB'


def test_adpcm_a_rom_and_original_rhythm_samples_are_packaged():
    from pathlib import Path
    import hashlib
    root = Path(__file__).resolve().parents[1]
    rom = root / 'bin' / 'ym2608_adpcm_rom.bin'
    assert rom.is_file() and rom.stat().st_size == 8192
    digest = hashlib.sha256(rom.read_bytes()).hexdigest()
    assert digest == 'a6bf67e97327e212df53b210a78783ef73a28c8429209ab21d45fe0b38186b4f'
    for name in ('2608_bd.wav', '2608_sd.wav', '2608_top.wav', '2608_hh.wav', '2608_tom.wav', '2608_rim.wav'):
        assert (root / 'bin' / name).is_file()


def test_mml_prefix_macro_suffix_is_expanded_into_notes_and_rss_hits():
    from pmdstudio.document import Document
    from pmdstudio.pianoroll import drum_events
    source = '#Tempo 120\n!b @1 \\b\\h\n!h @5 \\h\nB !bc!hc\n'
    doc = Document(source)
    notes = [r for r in doc.results['B'].log if r.tok.kind == 'note' and r.pitch is not None]
    assert len(notes) == 2
    hits = [h for h in drum_events(doc) if h.action == 'hit']
    assert sum(h.lane == 'bass' for h in hits) == 1
    assert sum(h.lane == 'hat' for h in hits) == 2
