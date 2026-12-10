# PMD Studio v20c — Loop-aware seeking, register views and oscilloscope controls

## Included in this update

### Register monitor
- Keeps the compact Grid, Vertical (address/value list) and HOOT Big Hex layouts.
- Supports Port 0, Port 1 and a combined Port 0 + 1 display.
- Refresh selector supports 30, 60 and 90 FPS; rendering avoids recomputing the same style/font work for every cell.
- Color/category highlighting, selected register details, freeze and detached-window behavior are preserved.
- HOOT-inspired large hex layout is an inspection view of the YM2608 register writes, not a CPU instruction/register debugger.

### Oscilloscope
- Waveform and meter rows each retain separate Check all / Uncheck all controls.
- The controls only affect visibility; they do not mute or disable the audio channels.

### Compile cache
- The cache lives in `.pmdstudio-cache` beside the MML file by default.
- Settings can select a different cache folder and open that folder.
- Cache fingerprints include the edited MML source, MC executable, DOS runner/options and referenced companion assets. A cache hit uses the existing `.M`/`.M2` output without launching MC.EXE.
- The source still builds an `_edit.mml` sibling and does not overwrite the original until Save is used.

## Playback and seeking correction

98FMPlayer exposes both a monotonic Timer-B count (`timerb_cnt`) and a loop-relative count (`timerb_cnt_loop`). The latter is reset at the PMD whole-song loop boundary, while the absolute counter continues increasing. The loop count uses zero for the first pass and increments on subsequent passes. The slider now uses the loop-relative count for the visible timeline and the loop index separately for seeking. This prevents the slider from drifting after repeated playback. See the upstream 98FMPlayer driver/work definitions and PMD driver loop handling.

- For songs with an MML loop point, the visible repeat region begins at that point; after the first pass the slider is displayed as `loop_start + loop_relative_clock`.
- For songs without an MML loop point, the entire song repeats from tick zero; the loop marker now marks the full timeline rather than incorrectly placing a marker only at the end.
- Disabling Loop stops at the next whole-song boundary. Seeking while Loop is disabled targets the first pass.
- After seek, the player reconstructs the YM2608/driver state by replaying from the start, rather than merely changing the clock. This restores prior note, octave, instrument, macro and effect command state.
- The native seek replay advances in 32-sample blocks to reduce overshoot at the target.
- The seek reset reattaches the global YM2608 rhythm ROM to the new OPNA instance; the Python transport then flushes pre-seek samples from its audio ring under the transport lock.
- When Loop is disabled and the driver reaches the end, the UI continues reading the ring-buffered audible position instead of snapping the slider to zero as soon as the native `playing` flag clears.

## Test with the supplied Higan Retour MML

The supplied `Higan Retour PMD.mml` was parsed locally using the project's PMD MML parser (file encoding CP932). The parser reported:
- Title: `Higan Retour ~ Riverside View`
- Tempo: 77
- Main-part lengths: A/B/C/D/E/F/K = 20,688 ticks; G/H = 20,682 ticks.
- No explicit per-part MML `L` loop point was detected. Accordingly, v20c treats it as a whole-song loop from tick zero.
- Existing parser warnings retained: R11 and R14 are 0.75 bars; G and H are each 6 ticks shorter than the longest part.

The loop-relative mapping was tested against this 20,688-tick length, including positions after the loop counter increments. The app does not silently turn the song's monotonic Timer-B counter into the slider's displayed position.

## Verification and limitations

- Python test suite: **129 passed, 1 skipped**.
- Tkinter register-monitor smoke test under a virtual X display: Grid, Vertical and HOOT Big Hex layouts; Port 0, Port 1 and combined view; 90 FPS refresh all opened and updated.
- The supplied MML was parsed and its loop metadata/lengths were checked.
- The Windows native DLL was **not built or audio-tested in this environment**. The C source changes therefore require a Windows rebuild before the fixes to the embedded audio engine take effect. From the project folder on Windows run:

```bat
native\build_windows.bat
```

Then launch the Tkinter frontend:

```bat
py pmd_simple.py
```

`run_gui.py` (the separate PySide6 frontend) is not updated with these Tkinter-specific monitor/transport UI changes.

## Important technical note

The seek repair is deterministic replay-based reconstruction, not a save-state jump. It replays driver commands and chip writes from the beginning until the requested `(loop_index, loop_relative_clock)` is reached. The Python producer lock and ring flush prevent old pre-seek samples from being queued or heard after the reset. The native engine must be rebuilt for these C-level changes; the previously bundled DLL cannot be assumed to contain them.

## Native rebuild note (MinGW-w64)

The engine was rebuilt with MinGW-w64 (`native/build_mingw.sh`). While verifying the seek fix
against a straight-through playback, the replay still differed from live playback in ~125 YM2608
registers (stale pre-seek octave/tone/volume, drums). Cause: 98FMPlayer keeps the live PMD driver
state inside the `fmplayer_file` object, so calling `fmplayer_file_load()` again on an already-played
file restarts from that dirty state. Seeks (and the first open) now read the song again to get a
pristine driver (`pmdstudio_reload_pristine`). After the fix, seek-to-clock N and straight playback to
clock N give identical register contents, and `loop_timerb_cnt` is stable between seeks.
