import threading
from collections import deque

from pmdstudio.embedded_player import EmbeddedPlayer, SAMPLE_RATE
from pmdstudio.pianoroll import PianoRoll


class _Roll:
    """Piano-roll position helpers only need the parsed part spans."""
    _part_pos = PianoRoll._part_pos
    _playhead_part_pos = PianoRoll._playhead_part_pos
    _choose_reference_part = staticmethod(PianoRoll._choose_reference_part)

    def __init__(self, span):
        self.part_span = span


def test_part_runs_once_without_loop_then_stops():
    r = _Roll({'A': (None, 192.0)})
    assert r._part_pos('A', 100) == 100
    assert r._part_pos('A', 192) is None


def test_part_wraps_to_its_own_loop_point():
    r = _Roll({'A': (48.0, 192.0)})          # L at tick 48, ends at 192 -> loop length 144
    assert r._part_pos('A', 191) == 191
    assert r._part_pos('A', 192) == 48
    assert r._part_pos('A', 192 + 144 + 10) == 58


def test_clock_is_interpolated_and_compensates_latency():
    p = EmbeddedPlayer()
    p.dll, p.handle = object(), 1             # "available"
    marks = deque([(0, 0), (SAMPLE_RATE, 48)])  # 1 s of audio = 48 driver clocks
    state = {'r': SAMPLE_RATE // 2 + SAMPLE_RATE // 10, 'w': SAMPLE_RATE}
    p._clock = (state, marks, threading.Lock(), lambda: 0.1)   # 100 ms output latency
    assert abs(p.get_clock() - 24.0) < 0.01   # heard = 0.5 s -> 24 clocks


def test_infinite_loop_repeats_its_body_forever():
    r = _Roll({'A': (None, 96.0, (48.0, 96.0))})   # body of one pass = 96 ticks starting at tick 48
    assert r._part_pos('A', 100) == 100
    assert r._part_pos('A', 144) == 48              # first pass over -> back to the loop start
    assert r._part_pos('A', 144 + 96 + 5) == 53


def test_sim_reports_infinite_loop_pass_length_including_the_colon_part():
    from pmdstudio.document import Document
    d = Document("#Tempo 120\nA o4 l4 c d [e f : g a]\nB o4 l4 L c d [e f]\n")
    assert (d.results['A'].inf_start, d.results['A'].inf_len) == (48, 96)   # e f g a
    assert (d.results['B'].inf_start, d.results['B'].inf_len) == (48, 48)


def test_driver_loop_reset_is_interpolated_without_clock_jump():
    # The audio block straddles a real PMD loop. timerb_cnt stays monotonic while
    # timerb_cnt_loop resets from 8 to 0 and loop_cnt increments.
    points = [(0, 0, 0, 4), (10, 10, 2, 5)]
    before = EmbeddedPlayer._interpolate_position(points, 5)
    after = EmbeddedPlayer._interpolate_position(points, 9)
    assert before == (5.0, 5.0, 4)
    assert after == (9.0, 1.0, 5)


def test_plain_asia_playhead_returns_to_k_rhythm_loop_marker():
    # Spans measured from the uploaded Plain Asia.mml: K is the longest
    # looping part and its L marker is at tick 48 (end at tick 20664).
    roll = _Roll({'A': (96.0, 3576.0, None), 'K': (48.0, 20664.0, None)})
    assert roll._playhead_part_pos('K', 20650.0, loop_clock=0, loop_count=0) == 20650.0
    # Once the native driver reports the global loop, its loop-local clock is
    # mapped back to K's actual L marker rather than continuing off the canvas.
    assert roll._playhead_part_pos('K', 20670.0, loop_clock=12.0, loop_count=1) == 60.0


def test_scope_and_tone_viewer_share_fm_channel_order():
    from pmdstudio.toneviewer import NAMES as TONE_NAMES
    from pmdstudio.oscilloscope import WAVEFORM_CHANNELS as SCOPE_NAMES
    assert TONE_NAMES == SCOPE_NAMES[:6]


def test_plain_asia_uses_longest_looping_k_track_as_ruler_even_if_hidden():
    # Timeline spans are retained for hidden tracks. Plain Asia's K part is the
    # longest loop-capable part, so it anchors the shared song-loop playhead.
    spans = {'A': (96.0, 3576.0, None), 'C': (96.0, 6432.0, None),
             'K': (48.0, 20664.0, None)}
    assert _Roll._choose_reference_part(spans) == 'K'
