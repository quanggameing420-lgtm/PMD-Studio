"""Python controller for the in-process 98FMPlayer engine DLL.

The DLL ABI is implemented in ../native/pmdstudio_engine.c and is built against
upstream myon98/98fmplayer sources. Audio output uses sounddevice only when the
user presses Play; the rest of PMD Studio remains standard-library Tkinter.
"""
from __future__ import annotations

import ctypes
import math
import os
from pathlib import Path
from typing import Optional

SAMPLE_RATE = 55467
WAVEFORM_CHANNELS = 9
LEVEL_CHANNELS = 7
SCOPE_SAMPLES = 256


def candidate_dlls(app_dir: Optional[str] = None):
    root = Path(app_dir or Path(__file__).resolve().parents[1])
    return [
        root / 'native' / 'build' / 'Release' / 'pmdstudio_engine.dll',
        root / 'native' / 'build' / 'pmdstudio_engine.dll',
        root / 'bin' / 'pmdstudio_engine.dll',
        root / 'pmdstudio_engine.dll',
    ]


class EmbeddedPlayer:
    def __init__(self, app_dir: Optional[str] = None):
        self.app_dir = Path(app_dir or Path(__file__).resolve().parents[1])
        self.dll = None
        self.handle = None
        self.stream = None
        self.np = None
        self.sd = None
        self.volume = 0.8
        self.output_device = None  # None means the system default; otherwise a device name/index
        self.latency = 'high'
        self.buffer_frames = 2048
        self.buffer_seconds = 0.5
        self.last_error = ''
        # Last successfully opened MML/compiled song. The Tk UI and stop()
        # consult this before a song has necessarily been loaded.
        self.last_song = None
        self.paused = True
        self.rom_path = None
        self.channel_mask = 0
        self._clock = None
        self._transport_lock = None
        self.loop_enabled = True

    def rom_candidates(self, dll_path, configured_path=None):
        names = 'ym2608_adpcm_rom.bin'
        dirs = [Path(dll_path).parent, self.app_dir / 'bin', self.app_dir,
                self.app_dir / 'native' / 'build' / 'Release', self.app_dir / 'native' / 'build',
                self.app_dir / 'bundle' / '98fmplayer', self.app_dir / '98fmplayer',
                Path.cwd()]
        # The user may keep the ROM beside the standalone 98FMPlayer executable.
        # The embedded engine is separate, so search that executable's directory too.
        import shutil
        for exe_name in ('98fmplayer.exe', '98fmplayer'):
            exe = shutil.which(exe_name)
            if exe:
                dirs.append(Path(exe).resolve().parent)
        env_rom = os.environ.get('PMDSTUDIO_RHYTHM_ROM')
        candidates = []
        if configured_path:
            configured = Path(configured_path).expanduser()
            candidates.append(configured)
        if env_rom:
            candidates.append(Path(env_rom).expanduser())
        seen = set()
        for d in dirs:
            try:
                resolved = d.resolve()
            except OSError:
                resolved = d
            if resolved not in seen:
                seen.add(resolved)
                candidates.append(resolved / names)
        # Deduplicate exact paths while preserving search order.
        result = []
        seen_paths = set()
        for candidate in candidates:
            try:
                key = str(candidate.resolve())
            except OSError:
                key = str(candidate)
            if key not in seen_paths:
                seen_paths.add(key)
                result.append(candidate)
        return result

    @property
    def available(self) -> bool:
        return self.dll is not None and bool(self.handle)

    def load(self, dll_path: Optional[str] = None, rhythm_rom_path: Optional[str] = None):
        if dll_path:
            paths = [Path(dll_path)]
        else:
            # Several copies of the DLL can exist (bin/, native/build/Release/...). A stale one
            # earlier in the list used to shadow a freshly rebuilt engine, so try the newest first.
            paths = sorted((q for q in candidate_dlls(str(self.app_dir)) if q.is_file()),
                           key=lambda q: q.stat().st_mtime, reverse=True)
        errors = []
        for path in paths:
            if not path.is_file():
                continue
            try:
                lib = ctypes.WinDLL(str(path)) if os.name == 'nt' else ctypes.CDLL(str(path))
                lib.pmdstudio_create.restype = ctypes.c_void_p
                lib.pmdstudio_destroy.argtypes = [ctypes.c_void_p]
                lib.pmdstudio_open.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
                lib.pmdstudio_open.restype = ctypes.c_int
                lib.pmdstudio_render.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int16), ctypes.c_uint]
                lib.pmdstudio_render.restype = ctypes.c_int
                lib.pmdstudio_get_scope.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_int16), ctypes.c_uint]
                lib.pmdstudio_get_scope.restype = ctypes.c_int
                lib.pmdstudio_get_level.argtypes = [ctypes.c_void_p, ctypes.c_uint]
                lib.pmdstudio_get_level.restype = ctypes.c_uint
                if hasattr(lib, 'pmdstudio_set_channel_mask'):
                    lib.pmdstudio_set_channel_mask.argtypes = [ctypes.c_void_p, ctypes.c_uint]
                    lib.pmdstudio_set_channel_mask.restype = None
                if hasattr(lib, 'pmdstudio_get_channel_mask'):
                    lib.pmdstudio_get_channel_mask.argtypes = [ctypes.c_void_p]
                    lib.pmdstudio_get_channel_mask.restype = ctypes.c_uint
                lib.pmdstudio_set_paused.argtypes = [ctypes.c_void_p, ctypes.c_int]
                lib.pmdstudio_is_playing.argtypes = [ctypes.c_void_p]
                lib.pmdstudio_is_playing.restype = ctypes.c_int
                lib.pmdstudio_last_error.argtypes = [ctypes.c_void_p]
                lib.pmdstudio_last_error.restype = ctypes.c_char_p
                lib.pmdstudio_drum_rom_loaded.argtypes = []
                lib.pmdstudio_drum_rom_loaded.restype = ctypes.c_int
                if hasattr(lib, 'pmdstudio_apply_drum_rom'):
                    lib.pmdstudio_apply_drum_rom.argtypes = [ctypes.c_void_p]
                    lib.pmdstudio_apply_drum_rom.restype = ctypes.c_int
                if hasattr(lib, 'pmdstudio_get_pcm_status'):
                    lib.pmdstudio_get_pcm_status.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
                    lib.pmdstudio_get_pcm_status.restype = ctypes.c_int
                if hasattr(lib, 'pmdstudio_get_position'):
                    u32 = ctypes.POINTER(ctypes.c_uint32)
                    lib.pmdstudio_get_position.argtypes = [ctypes.c_void_p, u32, u32, u32]
                    lib.pmdstudio_get_position.restype = ctypes.c_int
                if hasattr(lib, 'pmdstudio_get_register_snapshot'):
                    u8p = ctypes.POINTER(ctypes.c_uint8)
                    u32p = ctypes.POINTER(ctypes.c_uint32)
                    lib.pmdstudio_get_register_snapshot.argtypes = [ctypes.c_void_p, ctypes.c_uint, u8p, u32p, ctypes.c_uint]
                    lib.pmdstudio_get_register_snapshot.restype = ctypes.c_int
                if hasattr(lib, 'pmdstudio_get_pan_state'):
                    lib.pmdstudio_get_pan_state.argtypes = [ctypes.c_void_p, ctypes.c_uint]
                    lib.pmdstudio_get_pan_state.restype = ctypes.c_int
                if hasattr(lib, 'pmdstudio_seek_clock'):
                    lib.pmdstudio_seek_clock.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
                    lib.pmdstudio_seek_clock.restype = ctypes.c_int
                if hasattr(lib, 'pmdstudio_seek_position'):
                    u32p = ctypes.POINTER(ctypes.c_uint32)
                    lib.pmdstudio_seek_position.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, u32p, u32p, u32p]
                    lib.pmdstudio_seek_position.restype = ctypes.c_int
                if hasattr(lib, 'pmdstudio_get_loop_length'):
                    lib.pmdstudio_get_loop_length.argtypes = [ctypes.c_void_p]
                    lib.pmdstudio_get_loop_length.restype = ctypes.c_uint32
                if hasattr(lib, 'pmdstudio_set_engine_config'):
                    lib.pmdstudio_set_engine_config.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                                                ctypes.c_int, ctypes.c_uint32, ctypes.c_int]
                    lib.pmdstudio_set_engine_config.restype = ctypes.c_int
                if hasattr(lib, 'pmdstudio_set_loop_enabled'):
                    lib.pmdstudio_set_loop_enabled.argtypes = [ctypes.c_void_p, ctypes.c_int]
                    lib.pmdstudio_set_loop_enabled.restype = None
                if hasattr(lib, 'pmdstudio_get_tone_text'):
                    lib.pmdstudio_get_tone_text.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                                            ctypes.c_uint, ctypes.c_char_p, ctypes.c_uint]
                    lib.pmdstudio_get_tone_text.restype = ctypes.c_int
                if hasattr(lib, 'pmdstudio_get_track'):
                    lib.pmdstudio_get_track.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_int)]
                    lib.pmdstudio_get_track.restype = ctypes.c_int
                if hasattr(lib, 'pmdstudio_set_drum_rom_path'):
                    lib.pmdstudio_set_drum_rom_path.argtypes = [ctypes.c_wchar_p]
                    lib.pmdstudio_set_drum_rom_path.restype = ctypes.c_int
                    # The engine only looks for the ROM beside the DLL it was loaded from, but
                    # the DLL is often in native/build/Release while the ROM is in bin/.
                    for rom in self.rom_candidates(path, rhythm_rom_path):
                        if rom.is_file() and lib.pmdstudio_set_drum_rom_path(str(rom)):
                            self.rom_path = rom.resolve()
                            break
                handle = lib.pmdstudio_create()
                if not handle:
                    raise RuntimeError('native engine could not allocate its state')
                self.dll, self.handle = lib, handle
                self.dll_path = path
                if hasattr(lib, 'pmdstudio_set_channel_mask'):
                    lib.pmdstudio_set_channel_mask(handle, ctypes.c_uint(self.channel_mask))
                if hasattr(lib, 'pmdstudio_set_loop_enabled'):
                    lib.pmdstudio_set_loop_enabled(handle, int(self.loop_enabled))
                self._apply_engine_config()
                return True
            except Exception as exc:
                errors.append(f'{path}: {exc}')
        self.last_error = '\n'.join(errors) or 'pmdstudio_engine.dll was not found. Build it from native/build_windows.bat.'
        return False

    def set_channel_mask(self, mask: int) -> bool:
        """Mute channels using libopna's 16-bit channel mask; persists across song loads."""
        self.channel_mask = int(mask) & 0xffff
        if not self.available or not hasattr(self.dll, 'pmdstudio_set_channel_mask'):
            return False
        self.dll.pmdstudio_set_channel_mask(self.handle, ctypes.c_uint(self.channel_mask))
        return True

    def get_channel_mask(self) -> int:
        if self.available and hasattr(self.dll, 'pmdstudio_get_channel_mask'):
            return int(self.dll.pmdstudio_get_channel_mask(self.handle))
        return int(self.channel_mask)

    def open(self, song_path: str):
        if not self.available and not self.load():
            raise RuntimeError(self.last_error)
        result = self.dll.pmdstudio_open(self.handle, os.path.abspath(song_path))
        if result != 0:
            error = self.dll.pmdstudio_last_error(self.handle)
            detail = error.decode('utf-8', 'replace') if error else f'engine error {result}'
            raise RuntimeError(detail)
        self.last_song = os.path.abspath(song_path)
        if hasattr(self.dll, 'pmdstudio_set_loop_enabled'):
            self.dll.pmdstudio_set_loop_enabled(self.handle, int(self.loop_enabled))

    def set_drum_rom_path(self, path: str) -> bool:
        """Load the YM2608 ADPCM-A rhythm ROM into the embedded engine."""
        if not self.available:
            self.rom_path = Path(path).expanduser().resolve()
            return self.load(rhythm_rom_path=str(self.rom_path))
        selected = Path(path).expanduser().resolve()
        ok = bool(self.dll.pmdstudio_set_drum_rom_path(str(selected)))
        if not ok:
            return False
        self.rom_path = selected
        # New adapter builds can apply the ROM to the live OPNA instance. Older
        # adapter DLLs need a song reopen to run fmplayer_init_work_opna again.
        applied = False
        if hasattr(self.dll, 'pmdstudio_apply_drum_rom'):
            applied = bool(self.dll.pmdstudio_apply_drum_rom(self.handle))
        if not applied and self.last_song and os.path.isfile(self.last_song):
            self.open(self.last_song)
        return self.drum_rom_loaded()

    def get_pcm_status(self):
        """Return (has_external_J_PPC, missing_or_invalid) when the DLL supports it."""
        if not self.available or not hasattr(self.dll, 'pmdstudio_get_pcm_status'):
            return None
        out = (ctypes.c_int * 2)()
        if self.dll.pmdstudio_get_pcm_status(self.handle, out) != 0:
            return None
        return bool(out[0]), bool(out[1])

    def get_register_snapshot(self, port: int):
        """Return (values[256], last_write_sequence[256]) for YM2608 port 0 or 1."""
        if not self.available or not hasattr(self.dll, 'pmdstudio_get_register_snapshot'):
            return None
        if int(port) not in (0, 1):
            raise ValueError('YM2608 port must be 0 or 1')
        values = (ctypes.c_uint8 * 256)()
        sequence = (ctypes.c_uint32 * 256)()
        got = self.dll.pmdstudio_get_register_snapshot(self.handle, int(port), values, sequence, 256)
        if got < 0:
            return None
        return list(values), list(sequence)

    def get_pan_state(self, channel: int):
        """Return FM channel pan bits: 1=left, 2=right, 3=stereo; None if unavailable."""
        if not self.available or not hasattr(self.dll, 'pmdstudio_get_pan_state'):
            return None
        value = int(self.dll.pmdstudio_get_pan_state(self.handle, int(channel)))
        return value if value >= 0 else None

    PPZ8_INTERP = {'none': 0, 'linear': 1, 'sinc': 2}

    def set_engine_config(self, fm_hires_env=False, fm_hires_sin=False, ssg_ymf288=False,
                          ssg_mix_percent=100, ppz8_interp='sinc'):
        """98FMPlayer chip options (same set as its own configuration dialog). Remembered here and
        re-sent whenever an engine is loaded; the DLL keeps them across seeks and re-opens."""
        self.engine_config = (bool(fm_hires_env), bool(fm_hires_sin), bool(ssg_ymf288),
                              max(0, min(400, int(ssg_mix_percent))), str(ppz8_interp).lower())
        return self._apply_engine_config()

    def _apply_engine_config(self):
        config = getattr(self, 'engine_config', None)
        if config is None or not self.available or not hasattr(self.dll, 'pmdstudio_set_engine_config'):
            return False
        env, sin, ymf, mix, interp = config
        result = self.dll.pmdstudio_set_engine_config(
            self.handle, int(env), int(sin), int(ymf), int(round(mix * 0x10000 / 100)),
            self.PPZ8_INTERP.get(interp, 2))
        return result == 0

    def set_loop_enabled(self, enabled: bool):
        self.loop_enabled = bool(enabled)
        if self.available and hasattr(self.dll, 'pmdstudio_set_loop_enabled'):
            self.dll.pmdstudio_set_loop_enabled(self.handle, int(self.loop_enabled))
        return self.loop_enabled

    def get_loop_length(self) -> int:
        if self.available and hasattr(self.dll, 'pmdstudio_get_loop_length'):
            return int(self.dll.pmdstudio_get_loop_length(self.handle))
        return 0

    def seek_loop_position(self, loop_count: int, loop_clock: int):
        """Reconstruct complete emulator state at a loop-relative driver position.

        The producer lock makes the native state rebuild and audio-ring flush atomic:
        the render-ahead worker cannot queue a block from the pre-seek or half-reset state.
        """
        if not self.available or not hasattr(self.dll, 'pmdstudio_seek_position'):
            raise RuntimeError('Loop-relative seeking requires the updated native engine. Rebuild with native\\build_windows.bat.')
        import threading
        lock = self._transport_lock or threading.RLock()
        with lock:
            absolute = ctypes.c_uint32()
            local = ctypes.c_uint32()
            loop = ctypes.c_uint32()
            result = self.dll.pmdstudio_seek_position(
                self.handle, max(0, int(loop_count)), max(0, int(loop_clock)),
                ctypes.byref(absolute), ctypes.byref(local), ctypes.byref(loop))
            if getattr(self, '_flush', None):
                self._flush()
        if result < 0:
            raise RuntimeError('The native player could not seek because no song is loaded.')
        if result > 0:
            raise RuntimeError('The requested loop-relative position is beyond the playable song.')
        return int(absolute.value), int(local.value), int(loop.value)

    def seek_clock(self, target: int):
        """Compatibility seek for older integrations using the monotonic driver clock."""
        if not self.available or not hasattr(self.dll, 'pmdstudio_seek_clock'):
            raise RuntimeError('Seeking requires the updated native engine. Rebuild with native\\build_windows.bat.')
        import threading
        lock = self._transport_lock or threading.RLock()
        with lock:
            reached = ctypes.c_uint32()
            result = self.dll.pmdstudio_seek_clock(self.handle, max(0, int(target)), ctypes.byref(reached))
            if getattr(self, '_flush', None):
                self._flush()
        if result < 0:
            raise RuntimeError('The native player could not seek because no song is loaded.')
        return int(reached.value)
    @staticmethod
    def list_output_devices():
        """Return [(display_name, device_index)] for sounddevice output devices.

        The host API is included in the label because the same physical device can
        appear through WASAPI, DirectSound, MME, or another PortAudio backend.
        """
        try:
            import sounddevice as sd
        except ImportError:
            return [('System default (sounddevice not installed)', None)]
        rows = [('System default', None)]
        try:
            hostapis = sd.query_hostapis()
            for index, device in enumerate(sd.query_devices()):
                if int(device.get('max_output_channels', 0)) > 0:
                    name = str(device.get('name', f'Output {index}'))
                    host_index = int(device.get('hostapi', -1))
                    host_name = (str(hostapis[host_index].get('name', 'Audio API'))
                                 if 0 <= host_index < len(hostapis) else 'Audio API')
                    rows.append((f'{index}: {host_name} / {name}', index))
        except Exception:
            pass
        return rows

    def configure_output(self, device=None, latency='high', volume=80,
                         buffer_frames=2048, buffer_seconds=0.5):
        """Apply output settings safely; close/recreate the PortAudio stream if needed.

        The OPNA engine renders at SAMPLE_RATE. buffer_frames controls the producer
        chunk size; buffer_seconds controls how much audio is rendered ahead.
        """
        if self.available and not self.paused:
            self.pause(True)
        self.output_device = device
        self.latency = latency if latency in ('low', 'high') else 'high'
        self.volume = max(0.0, min(1.0, float(volume) / 100.0))
        allowed_frames = (256, 512, 1024, 2048, 4096, 8192)
        try:
            requested_frames = int(buffer_frames)
        except (TypeError, ValueError):
            requested_frames = 2048
        self.buffer_frames = min(allowed_frames, key=lambda value: abs(value - requested_frames))
        try:
            requested_seconds = float(buffer_seconds)
        except (TypeError, ValueError):
            requested_seconds = 0.5
        self.buffer_seconds = max(0.10, min(1.0, requested_seconds))
        stop = getattr(self, '_stop_evt', None)
        if stop is not None:
            stop.set()
        if self.stream is not None:
            try:
                if self.stream.active:
                    self.stream.stop()
            except Exception:
                pass
            try:
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        producer = getattr(self, '_producer', None)
        if producer is not None and producer.is_alive():
            producer.join(timeout=1.0)
        self._stop_evt = None
        self._producer = None
        self._clock = None
        self._levels = None

    def start_audio(self):
        if self.stream:
            if not self.stream.active:
                self.stream.start()
            return
        try:
            import numpy as np
            import sounddevice as sd
        except ImportError as exc:
            raise RuntimeError('Built-in audio needs NumPy and sounddevice. Run: python -m pip install -r requirements-player.txt') from exc
        self.np, self.sd = np, sd
        import threading
        # The Python audio callback must never call into the emulator itself:
        # Tk redraws hold the GIL and cause underruns (= glitches). A worker
        # thread renders ahead into a ring buffer; the callback only copies.
        CHUNK = int(self.buffer_frames)
        RING = SAMPLE_RATE * 2          # ~2 s of stereo frames
        ring = np.zeros((RING, 2), dtype=np.int16)
        state = {'r': 0, 'w': 0}        # monotonically increasing frame counters
        from collections import deque
        # Each checkpoint stores (audio frame, absolute driver clock, clock since
        # the PMD driver's whole-song loop, loop count). Keep the loop fields: the
        # renderer resets timerb_cnt_loop at the real song loop, while timerb_cnt
        # remains monotonic for per-part note highlighting.
        marks = deque(maxlen=RING // CHUNK + 8)
        # Meter peaks (rhythm x6 + ADPCM) are sampled right after each rendered block and kept
        # with the audio frame they belong to, so the meters follow what is HEARD instead of the
        # ~0.5 s of audio the render-ahead thread has already produced.
        level_marks = deque(maxlen=RING // CHUNK + 8)
        have_level = hasattr(self.dll, 'pmdstudio_get_level')
        have_pos = hasattr(self.dll, 'pmdstudio_get_position')

        def read_position():
            if not have_pos:
                return None
            a, b, c = ctypes.c_uint32(), ctypes.c_uint32(), ctypes.c_uint32()
            self.dll.pmdstudio_get_position(self.handle, ctypes.byref(a), ctypes.byref(b), ctypes.byref(c))
            return (a.value, b.value, c.value)

        initial_position = read_position() or (0, 0, 0)
        marks.append((0, *initial_position))
        lock = threading.Lock()
        transport_lock = threading.RLock()
        self._transport_lock = transport_lock
        stop = threading.Event()
        self._stop_evt = stop

        def flush():
            with lock:
                state['r'] = state['w']
                marks.clear(); level_marks.clear()
                position = read_position() if have_pos and self.available else None
                marks.append((state['w'], *(position or (0, 0, 0))))
                ring.fill(0)
        self._flush = flush

        def producer():
            block = np.empty((CHUNK, 2), dtype=np.int16)
            ptr = block.ctypes.data_as(ctypes.POINTER(ctypes.c_int16))
            target = max(CHUNK * 2, int(SAMPLE_RATE * self.buffer_seconds))
            while not stop.is_set():
                with lock:
                    fill = state['w'] - state['r']
                if fill >= target or not self.available:
                    stop.wait(0.005)
                    continue
                # Keep native state -> output block -> ring write indivisible with
                # respect to a seek/reset operation.
                with transport_lock:
                    block.fill(0)
                    if self.dll.pmdstudio_render(self.handle, ptr, CHUNK) < 0:
                        block.fill(0)
                    if self.volume != 1.0:
                        out = (block.astype(np.float32) * self.volume).astype(np.int16)
                    else:
                        out = block
                    w = state['w'] % RING
                    n1 = min(CHUNK, RING - w)
                    ring[w:w + n1] = out[:n1]
                    if n1 < CHUNK:
                        ring[:CHUNK - n1] = out[n1:]
                    position = read_position() if have_pos else None
                    peaks = tuple(int(self.dll.pmdstudio_get_level(self.handle, i))
                                  for i in range(LEVEL_CHANNELS)) if have_level else None
                    with lock:
                        state['w'] += CHUNK
                        if position is not None:
                            marks.append((state['w'], *position))
                        if peaks is not None:
                            level_marks.append((state['w'], peaks))

        def callback(outdata, frames, time_info, status):
            # Hold the ring lock through the copy. A seek flush can then never
            # race a callback that has captured a pre-seek read pointer but has
            # not copied its stale samples yet.
            with lock:
                avail = state['w'] - state['r']
                r = state['r']
                n = min(frames, avail)
                if n:
                    s0 = r % RING
                    n1 = min(n, RING - s0)
                    outdata[:n1] = ring[s0:s0 + n1]
                    if n1 < n:
                        outdata[n1:n] = ring[:n - n1]
                if n < frames:
                    outdata[n:] = 0
                state['r'] += n

        self._producer = threading.Thread(target=producer, daemon=True)
        self._producer.start()
        device = self.output_device
        if isinstance(device, str):
            matches = []
            try:
                for index, info in enumerate(sd.query_devices()):
                    if int(info.get('max_output_channels', 0)) > 0 and info.get('name') == device:
                        matches.append(index)
            except Exception:
                matches = []
            device = matches[0] if matches else None
        self.stream = sd.OutputStream(samplerate=SAMPLE_RATE, channels=2, dtype='int16',
                                      device=device, blocksize=0, latency=self.latency, callback=callback)
        self.stream.start()
        latency = lambda: float(getattr(self.stream, 'latency', 0.1) or 0.0)
        self._clock = (state, marks, lock, latency)
        self._levels = (state, level_marks, lock, latency, CHUNK)

    def play(self, song_path: str):
        self.open(song_path)
        if getattr(self, '_flush', None):
            self._flush()
        self.start_audio()
        self.pause(False)

    def pause(self, paused: bool = True):
        self.paused = bool(paused)
        if self.available:
            self.dll.pmdstudio_set_paused(self.handle, int(self.paused))

    def stop(self):
        """Pause and rewind the loaded song, keeping the output stream reusable."""
        self.pause(True)
        if self.available and self.last_song and os.path.isfile(self.last_song):
            if hasattr(self.dll, 'pmdstudio_seek_clock'):
                self.seek_clock(0)
            else:
                # Older adapter builds have no seek export; reopening is the
                # compatibility fallback. MC.EXE is not involved in either path.
                self.open(self.last_song)
                if getattr(self, '_flush', None):
                    self._flush()
        elif getattr(self, '_flush', None):
            self._flush()

    def is_playing(self):
        return bool(self.available and self.dll.pmdstudio_is_playing(self.handle))

    def drum_rom_loaded(self):
        return bool(self.available and self.dll.pmdstudio_drum_rom_loaded())

    def get_scope(self, channel: int, count: int = SCOPE_SAMPLES):
        if not self.available or not 0 <= channel < WAVEFORM_CHANNELS:
            return []
        count = max(16, min(1024, int(count)))
        data = (ctypes.c_int16 * count)()
        got = self.dll.pmdstudio_get_scope(self.handle, channel, data, count)
        if got <= 0:
            return []
        return [max(-1.0, min(1.0, int(data[i]) / 16384.0)) for i in range(got)]

    # fmdriver track numbers for the nine scope channels (FM1-3, FM4-6, SSG1-3)
    SCOPE_TRACKS = (0, 1, 2, 6, 7, 8, 9, 10, 11)

    def get_track(self, scope_channel: int):
        """dict(playing, key, tone, volume, gate, ticks_left) for a scope channel, or None."""
        if not self.available or not hasattr(self.dll, 'pmdstudio_get_track'):
            return None
        out = (ctypes.c_int * 6)()
        if self.dll.pmdstudio_get_track(self.handle, self.SCOPE_TRACKS[scope_channel], out) != 0:
            return None
        return dict(playing=bool(out[0]), key=out[1], tone=out[2], volume=out[3], gate=out[4], ticks_left=out[5])

    TONE_FORMATS = ('PMD', 'FMP', 'VOPM')

    def get_tone_text(self, fm_channel: int, fmt: str = 'PMD', normalize: bool = True):
        """FM voice currently loaded in FM1-6 (0-5) as @-text, rebuilt from the OPNA registers."""
        if not self.available or not hasattr(self.dll, 'pmdstudio_get_tone_text'):
            return ''
        buf = ctypes.create_string_buffer(256)
        n = self.dll.pmdstudio_get_tone_text(self.handle, self.TONE_FORMATS.index(fmt), int(bool(normalize)),
                                             fm_channel, buf, 256)
        return buf.value.decode('ascii', 'replace') if n > 0 else ''

    @staticmethod
    def _interpolate_position(points, heard):
        """Interpolate (absolute clock, loop clock, loop count) at an audible frame.

        Older tests/embedders may still supply the previous (frame, clock) checkpoints;
        those are treated as a non-looping clock. When a checkpoint pair straddles the
        driver's loop reset, use the absolute clock to locate the exact side of the reset
        rather than interpolating across the discontinuity in timerb_cnt_loop.
        """
        if not points:
            return None

        def unpack(point):
            if len(point) >= 4:
                return point[0], point[1], point[2], point[3]
            return point[0], point[1], point[1], 0

        pts = [unpack(p) for p in points]
        if len(pts) < 2:
            _frame, absolute, loop_clock, loop_count = pts[-1]
            return float(absolute), float(loop_clock), int(loop_count)
        if heard <= pts[0][0]:
            _frame, absolute, loop_clock, loop_count = pts[0]
            return float(absolute), float(loop_clock), int(loop_count)

        for left, right in zip(pts, pts[1:]):
            f0, c0, l0, n0 = left
            f1, c1, l1, n1 = right
            if f0 <= heard <= f1:
                frac = (heard - f0) / max(1, f1 - f0)
                absolute = c0 + (c1 - c0) * frac
                if n0 == n1:
                    loop_clock = l0 + (l1 - l0) * frac
                    loop_count = n1
                else:
                    # timerb_cnt_loop is zeroed at the loop boundary. Since the
                    # absolute timer is continuous, boundary = total - local.
                    boundary = c1 - l1
                    if absolute >= boundary:
                        loop_clock = max(0.0, absolute - boundary)
                        loop_count = n1
                    else:
                        loop_clock = max(0.0, l0 + (absolute - c0))
                        loop_count = n0
                return float(absolute), float(loop_clock), int(loop_count)

        _frame, absolute, loop_clock, loop_count = pts[-1]
        # The consumer normally stays behind the producer. If latency estimation
        # puts it just beyond the newest mark, extrapolate using the last clock slope.
        f0, c0, l0, n0 = pts[-2]
        f1, c1, l1, n1 = pts[-1]
        if f1 > f0 and heard > f1:
            delta_frames = heard - f1
            frames_per_tick = (f1 - f0) / max(1.0, c1 - c0)
            ticks = delta_frames / max(1.0, frames_per_tick)
            absolute = c1 + ticks
            if n0 == n1:
                loop_clock = l1 + ticks
                loop_count = n1
            else:
                loop_clock = l1 + ticks
                loop_count = n1
        return float(absolute), float(loop_clock), int(loop_count)

    def get_playback_position(self):
        """Return (absolute_clock, clock_since_song_loop, loop_count) for audible audio."""
        info = self._clock
        if not info or not self.available:
            return None
        state, marks, lock, latency = info
        with lock:
            heard = state['r'] - int(latency() * SAMPLE_RATE)
            pts = list(marks)
        return self._interpolate_position(pts, heard)

    def get_clock(self):
        """Backward-compatible absolute driver clock for audible audio."""
        position = self.get_playback_position()
        return position[0] if position else None

    # Peak level that maps to a full meter. libopna reports |sample| after the channel's own
    # volume: ADPCM-B/J is abs(out >> 1) (max 16384); a rhythm drum tops out near 15 000
    # (12-bit sample x 15 >> 1). Typical drum hits only reach 1 000-4 000, which is why a linear
    # 0..1 meter looked dead, so meters are drawn on a dB scale.
    METER_FULL_SCALE = 16384.0
    METER_RANGE_DB = 48.0

    @classmethod
    def meter_fraction(cls, raw: float) -> float:
        """Raw libopna peak -> 0..1 on a 48 dB scale (0 = silence, 1 = full scale)."""
        if raw <= 0:
            return 0.0
        db = 20.0 * math.log10(min(raw, cls.METER_FULL_SCALE) / cls.METER_FULL_SCALE)
        return max(0.0, min(1.0, 1.0 + db / cls.METER_RANGE_DB))

    def get_level_raw(self, channel: int) -> int:
        """Peak of the audio being HEARD for channel 0-5 (rhythm) / 6 (ADPCM-B), raw libopna units."""
        if not self.available or not 0 <= channel < LEVEL_CHANNELS:
            return 0
        info = getattr(self, '_levels', None)
        if info:
            state, level_marks, lock, latency, chunk = info
            with lock:
                heard = state['r'] - int(latency() * SAMPLE_RATE)
                near = [m for f, m in level_marks if heard - chunk < f <= heard + chunk]
            if near:
                return max(m[channel] for m in near)
            if self.paused or not (self.stream and self.stream.active):
                return 0
        return int(self.dll.pmdstudio_get_level(self.handle, channel))   # no audio stream: live value

    def get_level(self, channel: int):
        """Meter position 0..1 (dB scale) for rhythm channels 0-5 and ADPCM-B/J channel 6."""
        return self.meter_fraction(float(self.get_level_raw(channel)))

    def close(self):
        try:
            if self.available and not self.paused:
                self.pause(True)
            stop = getattr(self, '_stop_evt', None)
            if stop is not None:
                stop.set()
            if self.stream:
                try:
                    if self.stream.active:
                        self.stream.stop()
                finally:
                    self.stream.close()
                    self.stream = None
            producer = getattr(self, '_producer', None)
            if producer is not None and producer.is_alive():
                producer.join(timeout=2.0)
        finally:
            if self.handle and self.dll:
                self.dll.pmdstudio_destroy(self.handle)
            self.handle = None
            self.dll = None
            self._stop_evt = None
            self._producer = None
            self._clock = None
            self._transport_lock = None
            self._levels = None
