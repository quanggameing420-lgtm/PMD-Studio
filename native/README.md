# PMD Studio native 98FMPlayer engine (first integration stage)

This directory builds a Windows x64 DLL from the upstream **98FMPlayer** source.
PMD Studio's Python/Tkinter application calls a small C ABI adapter; audio is
rendered by upstream `fmdriver`, `libopna` and `ppz8` code, not by a Python
reimplementation. The standalone 98fmplayer GUI is not embedded.

## Build

Requirements:

- Windows 10/11 x64
- Visual Studio C/C++ build tools with the x64 MSVC compiler (v143 or newer)
- CMake 3.20 or newer
- Git for Windows and an internet connection for CMake FetchContent

Run `build_windows.bat`. CMake fetches the pinned upstream 98FMPlayer revision
`7105157f7c76a8286baf8f5fc30fa30c4355ee4f` into its build directory and compiles the engine adapter.
A small Windows-only `compat/leveldata/leveldata.h` shim implements upstream level meters with
Win32 interlocked operations because MSVC C-mode support for `<stdatomic.h>` is incomplete. The resulting DLL
is `native/build/Release/pmdstudio_engine.dll`.

Install Python output dependencies once:

```bat
python -m pip install -r requirements-player.txt
```

Then launch `python pmd_simple.py`, compile a song and press **Play (F5)**.
The app compiles the open MML with the existing MC.EXE pipeline, opens the
resulting `.M2`/`.M` file through the native driver and streams audio inside
PMD Studio. The **Piano roll** tab remains intact; **Oscilloscope** is a new
tab with nine true waveforms (FM1-FM6 and SSG1-SSG3) plus meters for BD, SD, TOP, HH, TOM, RIM and ADPCM.

Place `ym2608_adpcm_rom.bin` beside `pmdstudio_engine.dll` for rhythm sample
playback. The adapter's ROM loader checks the DLL folder first, then the
process working directory. FM/SSG playback can still run without the rhythm ROM.

## Current integration scope / limitations

- Playback, pause/resume, stop, stereo audio, nine libopna waveform feeds and seven
  rhythm/ADPCM level meters are available through the native bridge.
- PMD Studio's channel list controls per-channel mute/solo through the exported
  `pmdstudio_set_channel_mask` API. The app maps FM1-6, SSG1-3, the six rhythm
  voices and ADPCM-B/J to upstream `LIBOPNA_CHAN_*` bits.
- The waveform view reads six FM and three SSG `oscillodata` buffers. Rhythm and
  ADPCM expose `leveldata`, so the UI shows meters instead of fabricated waveforms.
- Seeking, loop position, piano-roll note-follow and editor highlighting are handled
  by the Python/Tkinter UI.
- 98FMPlayer's README describes PMD support for FM, SSG, Rhythm and ADPCM,
  partial PPZ8, and notes limitations including unsupported PPS/P86,
  SSGEG/hardware LFO and inaccurate ADPCM emulation.

## Upstream source and license

- Project: https://github.com/myon98/98fmplayer
- License: BSD-2-Clause (see `THIRD_PARTY_NOTICES.md`)
- CMake fetches upstream source at build time; the upstream files are not
  duplicated in this PMD Studio source archive.

## v20c native source changes — rebuild required

The v20c source adds loop-relative seek reconstruction with 32-sample replay steps,
resets the loop-off stop flag on file open, and reattaches the YM2608 rhythm ROM after
reinitializing the OPNA on seek. These C changes are source-only in this archive:
the bundled `native/build/Release/pmdstudio_engine.dll` has not been rebuilt here.
Run `native\\build_windows.bat` on Windows to replace it before testing the v20c
audio-seek and drum/octave fixes.

## Register monitor, stereo pan and seeking APIs (v19 source update)

The current adapter source adds three exports for the Tkinter frontend:

- `pmdstudio_get_register_snapshot(handle, port, values, sequence, count)` copies
  the last byte written to one of the YM2608's two 256-address register banks,
  together with a per-address write sequence number. The UI uses the sequence
  values to flash recently written cells. This is a write-side snapshot, not a
  direct electrical read of the chip and not the host computer's CPU counter.
- `pmdstudio_get_pan_state(handle, channel)` returns the FM1-FM6 left/right
  output selection bits from libopna. SSG lanes are shown as centered because
  this bridge does not currently expose independent SSG pan controls.
- `pmdstudio_seek_clock(handle, target, reached)` reloads the current PMD driver
  and silently runs it from the beginning to the requested Timer-B clock. It
  preserves the paused/running state and mute mask. This is deterministic
  replay-based seeking, not an instantaneous save-state jump; long seeks can
  take noticeable time.

**Rebuild required:** the archive's prebuilt `bin/pmdstudio_engine.dll` predates
these exports. Build a fresh x64 DLL on Windows using `native\build_windows.bat`.
Copy `native\build\Release\pmdstudio_engine.dll` over the old DLL in
`bin\` (or put the new DLL in `native\\build\\Release\\` and let PMD Studio
load it from there). Until rebuilt, audio from the older DLL may work, but the
new register snapshot, pan and seek interfaces will report as unavailable.

The register callback wraps the upstream driver's `work.opna_writereg` callback
and forwards each write to `opna_timer_writereg` before recording it. See the
pinned upstream 98FMPlayer source for the driver callback and timer implementation:
https://github.com/myon98/98fmplayer

## v21 piano-roll update

v21 adds Python/Tkinter piano-roll note editing and MML write-back. No native C ABI
exports were added for this update, so the v21 note-editing feature does not require
a new DLL. The pre-existing `NATIVE_REBUILD_REQUIRED.txt` notice still applies to
the v20c loop-relative seek and rhythm-ROM restoration source changes: rebuild the
DLL on Windows before relying on those audio corrections.
