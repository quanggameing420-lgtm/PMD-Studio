import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from pmd_simple import App
from pmdstudio.document import Document
from pmdstudio.pianoroll import drum_events, RHYTHM_LANE_LABELS
from pmdstudio.embedded_player import EmbeddedPlayer


def test_part_audio_mask_matches_opna_channel_bits():
    assert App._part_audio_mask('A') == 0x0001
    assert App._part_audio_mask('F') == 0x0020
    assert App._part_audio_mask('G') == 0x0040
    assert App._part_audio_mask('I') == 0x0100
    assert App._part_audio_mask('J') == 0x8000
    assert App._part_audio_mask('K') == 0x7E00
    assert App._part_audio_mask('R12') == 0x7E00
    assert App._part_audio_mask('X') == 0x0004
    assert App._part_audio_mask('AB') == 0x0003


def test_j_part_is_rendered_as_adpcm_b_sample_track():
    src = '#Title ADPCM test\nJ @12 l8 c d r e\nA l4 c d\n'
    doc = Document(src)
    hits = [h for h in drum_events(doc) if h.part == 'J']
    assert [h.lane for h in hits] == ['adpcm-b', 'adpcm-b', 'adpcm-b']
    assert [h.note for h in hits] == ['ADPCM sample @12'] * 3
    assert all(h.action == 'adpcm' for h in hits)
    assert RHYTHM_LANE_LABELS['adpcm-b'] == 'ADPCM-B / J'


def test_native_channel_mask_is_remembered_before_dll_load():
    player = EmbeddedPlayer()
    assert player.set_channel_mask(0xFFFF) is False
    assert player.channel_mask == 0xFFFF
    assert player.get_channel_mask() == 0xFFFF


def test_native_channel_mask_calls_export_when_available():
    class FakeDLL:
        def __init__(self): self.value = None
        def pmdstudio_set_channel_mask(self, handle, mask):
            self.value = int(mask.value if hasattr(mask, 'value') else mask)
        def pmdstudio_get_channel_mask(self, handle): return self.value
    player = EmbeddedPlayer()
    player.dll, player.handle = FakeDLL(), 123
    assert player.set_channel_mask(0x10001) is True
    assert player.channel_mask == 1
    assert player.get_channel_mask() == 1
