# PMD Studio v19 — Register Monitor and Transport Update

## Implemented in this source update

### YM2608 hexadecimal register monitor

- Added a **Registers** notebook tab with Port 0 / Port 1 selection.
- Displays two 16×16 tables of last-written register values.
- Values that have received a new write flash briefly; selecting a cell shows
  its address, decimal/hex value, last-write sequence and a conservative label.
- Native adapter wraps the 98FMPlayer `fmdriver_work.opna_writereg` callback,
  forwards the write to `opna_timer_writereg`, then records the address/value.
- The UI reads a thread-safe snapshot from the native adapter. The audio path
  does not call Tkinter or wait for a GUI callback.

The monitor is a write-side register view: it shows what the emulated PMD driver
has most recently written. It is not a hardware readback port or a host CPU
usage panel. Unwritten register cells display zero until the driver writes them.

### Oscilloscope additions

- Focused FM view retains the live PMD tone text and now displays an **LFO
  CONFIG · MML COMMANDS** section underneath it.
- The LFO section extracts recognized commands from the selected MML channel
  (such as `M`, `MW`, `*`, `#` and `H`) and intentionally excludes pitch slide
  `MP`.
- FM1–FM6 show the current left/right panning bits reported by libopna.
- SSG1–SSG3 are labelled `N/A`; independent SSG pan is not exposed by this
  native interface.
- Pan reads are cached for 125 ms rather than querying all six FM voices on
  every waveform frame.

### Transport and player settings

- Added a master timeline slider, playback time / duration, and bar/beat/loop
  display.
- Seeking replays the loaded PMD driver silently from the start to the chosen
  Timer-B clock, then flushes queued audio so the playback resumes at the target.
- Added audio output-device selection, low/high sounddevice latency selection,
  and master volume in Settings.
- Applying new output settings pauses playback and takes effect on the next Play.

### Safe edit/build-file behavior

- Compile and Play write the current editor buffer to `NAME_edit.mml` beside
  the original MML file. They do not overwrite the original source.
- The manually-triggered Save button remains the only operation that writes
  back to the original file, and it asks for overwrite confirmation.

## Build and compatibility caveat

The Python UI changes compile and the automated test suite passes, but the
native source has not been built into a new Windows DLL in this environment.
The bundled `bin/pmdstudio_engine.dll` is an older binary and does not contain
all the new exports. Rebuild on Windows using:

```bat
cd native
build_windows.bat
```

Then copy `native\build\Release\pmdstudio_engine.dll` into `bin\` (or leave it
in the build output location so the application can load it first). The GUI
will otherwise show a rebuild notice for register snapshots and seeking.

## Oscilloscope GPU assessment

The main interface is Tkinter and the oscilloscope is drawn with `tk.Canvas`.
That renderer has no direct GPU/OpenGL drawing API, so this update does not
claim GPU acceleration. It retains existing line objects and updates their
coordinates rather than recreating the whole canvas, coalesces resize redraws,
limits the rolling piano-roll redraw rate, skips hidden notebook tabs, and
caches pan queries. These are software-side optimizations that reduce GUI work.

A genuine GPU renderer would be a separate backend (for example a Qt
`QOpenGLWidget` drawing waveform vertices) and would require migrating the
oscilloscope away from the Tkinter window or bridging a separate native child
window. The repository's optional PySide6 GUI is a separate front end and is
not currently connected to the embedded playback engine, so this was left as a
planned architecture change rather than mixing incompatible UI toolkits.

## v2.0 register editor / YM2608 Tone Editor study

The upstream YM2608 Tone Editor is an archived standalone application. Its
README says it reads PMD `.m`/`.m2` songs, imports/exports tone and bank formats,
and converts tone parameters into configurable text output; it does not claim
to be a pluggable live playback-engine API. Its source is GPL-2.0-or-later.

For v2.0, prefer a separate instrument-editor module with a clean parameter
model and an adapter for importing/exporting PMD `@` tone definitions and `.ff`
banks. A possible external-tool bridge can launch the standalone editor and
import its converted PMD text, without embedding or copying its GPL source.
Before directly reusing its source, review whether applying GPL-2.0-or-later to
that derivative is acceptable for PMD Studio's distribution.

The longer-term live-note workflow should be a native sequencer/driver API:
piano-roll edits should send note-on/note-off, instrument, volume and controller
changes to a live PMD playback instance. That is separate from the current
MC.EXE whole-song compile pipeline. The 98FMPlayer README also documents
emulation limitations (including unsupported SSG-EG/hardware LFO and inaccurate
ADPCM), so the future editor should distinguish UI parameter editing from what
its playback engine can accurately reproduce.

## Current limitations to keep in mind

- Replay-based seeking can be slower for long tracks and currently uses the
  driver clock rather than a saved emulator state.
- Time display derives from the document's initial tempo; songs with in-song
  tempo changes may need a tempo-map implementation for exact elapsed time.
- Panning readout is implemented for FM1–FM6; SSG shows center, and the
  rhythm/ADPCM level meters do not yet expose per-voice pan state.
- The native Windows DLL must be rebuilt before the new low-level APIs work.

## v19c register monitor refinements

The hexadecimal monitor now supports Port 0, Port 1, and a side-by-side Port 0 + 1 view. Register ownership is decoded from the YM2608 bank/address fields and uses the same channel palette as the channel list, oscilloscope and piano roll. FM instrument/operator, pitch, algorithm, pan/AMS/PMS, SSG, rhythm, ADPCM-B, LFO, timer and mode regions have distinct semantic highlighting. Currently selected and currently sounding channels use a stronger channel tint; recently written values still flash amber.

Active MML LFO commands add a violet source-context accent to the affected channel's pitch/sensitivity registers. Macro calls add a dashed orange source-context outline to the corresponding channel's register group. This is intentionally not represented as a dedicated macro address range: an MML macro is a driver/source construct, not a distinct YM2608 hardware register category. The view legend and selected-register detail identify that distinction.

The Registers tab has an Undock button. In a detached window it becomes Dock into main window; closing the detached window also docks it. Port mode, freeze state, selected address and focused MML part are preserved across the move. Register snapshots are still read from the native engine using the existing port 0/1 API; no native ABI changes are required for this UI-only update.


### v19c validation

- `python -m py_compile pmd_simple.py pmdstudio/*.py tests/*.py`: passed.
- `pytest -q`: 106 passed, 1 skipped.
- Tkinter smoke test passed for combined two-bank view, single-bank switching, and register snapshot rendering.
- Main-window smoke test passed for undock, combined view while detached, and re-docking into the Registers notebook position.
- No native ABI or DLL rebuild is required for these monitor UI changes; the existing v19 register snapshot API is reused.
