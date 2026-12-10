# PMD Studio — Current update: v21d full MML workspace view

PMD Studio is an editor, analyser, formatter, piano-roll note editor and debugger for PMD MML targeting YM2608/YM2612 systems. v21 adds the first real piano-roll-to-MML editing path for supported FM/SSG parts, a Sekaiju-inspired Track View, full-range pitch scrolling, operator envelope and software-LFO configuration dialogs, and the stacked Port 0 + Port 1 register matrix layout.

The piano roll writes changes into the MML editor buffer as one undoable operation. Generated parts now place tick-zero channel setup (instrument and settings) on an upper line and the timed note/event stream on a lower line with the same channel ID. Redundant initial octave commands are collapsed, unchanged octave commands are removed, and natural notes use readable note names unless a key signature requires an explicit natural sign. It does not auto-save: Save writes the source after overwrite confirmation, while Compile/Play use the sibling `_edit.mml` build copy. Macro-generated notes, infinite loops, portamento, slur articulation, rhythm K/R and ADPCM-B/J remain protected/read-only in this first editing milestone. Live tone preview is intentionally deferred to the next update.

The register monitor now opens in **Port 0 + 1 / Stacked Grid** mode: two normal 16×16 hexadecimal banks, Port 0 above Port 1. The 256-row Vertical List and Side-by-side Grid remain optional layouts. Earlier releases add the transport, compile cache, audio settings, oscilloscope/mixer and tone editor. The full history is in [`CHANGELOG.md`](CHANGELOG.md); architecture and open-source preparation are documented in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) and [`docs/OPEN_SOURCE_RELEASE_CHECKLIST.md`](docs/OPEN_SOURCE_RELEASE_CHECKLIST.md).

## v21d — Full MML workspace view

Both main workspace front ends now include a **Full MML View**: a tab in the Tkinter right-side notebook and a dockable pane in the PySide6 application. It mirrors the entire current editor buffer in a read-only pane with independent vertical/horizontal scrolling, a live line/character count, **Copy all**, and **Save Copy As…** actions. It refreshes with editor changes, undo/redo, and document loads. The normal editor remains editable and remains the source used by Compile/Play; saving a preview copy does not change the active source path.

For compiled-binary recovery, use the PMD Decompiler's **Full Reconstructed MML** workspace tab, then open that exported `.MML` in PMD Studio. PMD Studio's v21d tab is a full-document source view, not a binary decompiler.

# PMD Studio

Editor, analyser, formatter, piano roll and debugger for PMD (YM2608/YM2612) MML.
.M/.M2 export is done by the **official, bundled MC.EXE 4.8** (`pmdstudio/bundle/MC`).

The v21c parser compatibility details are in [`docs/UPDATE_v21c_pmd_lfo_lexer.md`](docs/UPDATE_v21c_pmd_lfo_lexer.md). Developer documentation: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) explains the parser/simulator, piano-roll-to-MML path, playback engine and module boundaries. [`docs/OPEN_SOURCE_RELEASE_CHECKLIST.md`](docs/OPEN_SOURCE_RELEASE_CHECKLIST.md) tracks licensing and packaging work before a public release. All historical release notes are consolidated in [`CHANGELOG.md`](CHANGELOG.md).

    python pmd_simple.py song.mml          # simple GUI (Tkinter, nothing to install)
    pip install PySide6 && python run_gui.py song.mml    # Qt GUI (LFO / SSG / PCM panels)
    python -m pmdstudio info|trace|loops|fold|fmt|export|view song.mml     # command line

## Compiling with MC.EXE
MC.EXE is a 16-bit MS-DOS program. On 64-bit Windows, PMD Studio first looks for the bundled
**MS-DOS Player** at `pmdstudio/bundle/msdos.exe` and runs it with `MC.EXE` as the command file.
This avoids sending DOSBox-specific options to MS-DOS Player. You can also select a separate
`msdos.exe` or **DOSBox / DOSBox-X** executable under *Settings*; an explicitly selected DOSBox
continues to use the DOSBox launch path.

PMD Studio writes the editor buffer to a sibling build copy before compiling (e.g.
`my song.mml` -> `my song_edit.mml` -> `my song_edit.m2`). Compile/Play do not overwrite
the original source. The explicit **Save** button (Ctrl+S) is the operation that writes back
to the original MML, with overwrite confirmation. Tick **Autorun MC on save** to compile the
manually saved original; F9 compiles the current editor buffer's `_edit.mml` copy. MC's own part
lengths (`/C`) are compared with the built-in simulator and any difference is reported.


## Built-in playback with 98FMPlayer
PMD Studio now has a first-stage **in-process** playback integration built from selected upstream
98FMPlayer source files. The application does not launch `98fmplayer.exe`: CMake fetches the pinned
upstream source revision and builds `native/build/Release/pmdstudio_engine.dll`. See
[`native/README.md`](native/README.md) for Windows build steps. Install `requirements-player.txt`,
run `native\build_windows.bat`, then press **Play (F5)**. **F7** pauses/resumes and **Stop** halts
audio. The Piano roll remains the first tab and supports note editing for the safe FM/SSG subset. The Oscilloscope tab displays six
FM and three SSG waveforms; each channel has its own rolling note grid with the live green waveform
trace overlaid on the notes. FM3's roll combines parts C and X because they share the FM3 output.

The YM2608 rhythm ROM `ym2608_adpcm_rom.bin` is required for the six OPNA rhythm voices (ADPCM-A:
BD/SD/TOP/HH/TOM/RIM). This release includes the original 8 KB ROM and rhythm source WAV assets in
`bin/`. Use the **Rhythm ROM…** button to choose a different ROM; PMD Studio remembers the selected
path and also searches beside the DLL, in its `bin`/application folders, and in the working directory.

The oscilloscope's six drum meters are the ADPCM-A rhythm voices. The separate **ADPCM-B / J part**
meter is for the single PCM/ADPCM-B channel and remains idle in songs without a J part and an
associated `#PCMFile` / `#PPCFile` sidecar. Those are different YM2608 data paths. The upstream
98FMPlayer `fmplayer_file_load` reports a missing J-part `.PPC` separately from the rhythm ROM.
The upstream project is
[98FMPlayer](https://github.com/myon98/98fmplayer), licensed under BSD-2-Clause; see
[`native/THIRD_PARTY_NOTICES.md`](native/THIRD_PARTY_NOTICES.md).

## Piano roll / channels
The MML editor displays line numbers in a gutter that stays synchronized with vertical scrolling. The
left channel list keeps visual show/hide separate from audio mixing. Normal click selects a part;
click the first checkbox column to show/hide it. **Ctrl+left-click** any other cell in a channel row
toggles actual audio mute, while **Ctrl+Shift+left-click** solos that part (repeat to clear solo).
The Audio column shows ON / MUTE / SOLO, and **Audio reset** restores the full mix. The Oscilloscope
also has a small **MUTE / MUTED** badge on every FM/SSG waveform card, plus K (all six ADPCM-A/RSS voices)
and J (ADPCM-B) controls in the meter header. Scope controls share the same mixer state as the left
channel list. This uses 98FMPlayer/libopna's hardware-channel mask bits rather than simply hiding notes.

The piano roll edits supported pitched FM/SSG parts A-I. In Piano Roll view, choose Draw, Select, Paint or Erase; drag empty space to create a note, drag a note to move it, drag its right edge to resize, and right-click/Delete to remove it. Snap and note-length selectors, horizontal time zoom, pitch-row height, Follow Playback and a full scrollable 0-127 pitch range are available. Track View provides Sekaiju-inspired horizontal part lanes as a read-only arrangement overview. Each accepted gesture writes MML back to the editor buffer as one undoable operation. K expands R-pattern calls into
individual named hits on six physical OPNA RSS lanes: Bass Drum, Snare, Tom, Hi-Hat, Cymbal and Rim
Shot. The individual labels distinguish Bass Drum, Snare 1/2, Low/Middle/High Tom, Closed/Open
Hi-Hat, Crash and Ride. The J part has its own **ADPCM-B / J** sample-trigger lane, separate from the
six ADPCM-A rhythm voices. The **Drum row height** control resizes all percussion/ADPCM lanes
together. The Open Hi-Hat (`@256`) shares the Cymbal RSS lane alongside Crash (`@512`) and Ride
(`@1024`). Combined values such as `@130` become simultaneous hits on separate lanes; variants on
the same physical lane are combined and described in hover details.

Direct RSS commands from any part are also drawn: `\b`, `\s`, `\t`, `\h`, `\c`, `\i` trigger
on the next note/rest; the `p` suffix creates a cut marker; `\vb` / `\vs` / etc. create per-drum
volume markers; `\V` creates a global RSS volume marker; and `\l`, `\m`, `\r` prefixes create
panning markers. Basic macro definitions containing these RSS commands are expanded for the drum display (e.g. `!h \h\cp`).
Macro calls may be immediately followed by note text (e.g. `!bc` = macro `!b` plus note `c`); the parser
resolves the longest defined macro prefix so those note events and their rhythm triggers are timed correctly.
Click a hit or marker to jump to its source MML. The red line follows the editor cursor. Playback
is provided by the 98FMPlayer integration above.

## FM and SSG channel tools
The Tk desktop window has **FM tools** and **SSG tools** buttons beside Info.

* **FM tools** generates the OPN/OPNA 42-value instrument format (algorithm, feedback, and four
  operator rows: AR, DR, SR, RR, SL, TL, KS, ML, DT, AMS). It also generates operator-mask `s`,
  operator TL `O`, feedback `FB`, operator input delay `sk`, hard pan `p1/p2/p3`, pitch slide `MP`,
  the FM mixer command `DF`, hardware LFO (`#1,freq` + `H`), and software LFO (`M/MA/MB`, `MW`,
  `*`, and `MM`). It also inserts an FM-drum macro example using `MP`, `Q`, and RSS triggers;
  replace its sample instrument numbers with your own FM drum patches. OPM/DT2 instrument
  definitions are not generated by this OPN editor.
* **SSG tools** generates channel volume `v`, mode `P0`–`P3`, shared noise frequency `w`, preset
  envelopes `@0`–`@9`, both software envelope formats (`E<AR,DR,SR,RR,SL[,AL]>` and
  `E<AL,DD,SR,RR>`), `EX1/EX0` envelope clock selection, software LFO A/B settings, `MW`, `*`,
  pitch slide `MP`, Timer A LFO selection (`MX1/MX0`), and the SSG mixer command `DS`. It can also
  insert the global `#EnvelopeSpeed Extend` header.

The tools generate MML snippets and insert them at the editor cursor; they do not silently alter
existing channel text. Preview the generated commands before inserting. The SSG noise frequency
`w` is shared by all SSG channels, and PMD's SSG envelope is software-generated rather than the
chip's native envelope generator.

## Editing shortcuts
**Ctrl+Z** undoes the previous editor change (including a Space notes / Align + space / Fold loops
transformation or piano-roll edit); **Ctrl+Y** or **Ctrl+Shift+Z** redoes it. Each whole-document formatting/folding
operation and each applied piano-roll gesture is grouped as one undo step. Opening another file resets the previous file's undo history.

## Layout / spacing / loops
*Space notes*: one space between every token (`a b+ c e4 f1`). *Align + space*: part id + settings on the
upper line, notes below, bars in columns aligned across parts (`;|` ruler). Only whitespace changes.
*Fold loops*: repeated runs -> `[..]n`, applied only if a full re-simulation gives identical results
(loops restore octave and `l` on every repeat, so e.g. `cdef gab>c cdef gab>c` is NOT folded).

## Verified against the real MC.EXE
Part lengths of the sample (A 3246, B 2640, C 2640, D 3368, E-H 2304, K 2316) and the octave bytes of
nested loops are asserted in `tests/` (run `python -m pytest tests`).

## Licence note
MC.EXE and the .DOC/.MAN/README.1ST files are (c) M.Kajihara (KAJA); unmodified copies, see
`pmdstudio/bundle/MC/README.1ST` and `BUNDLE-NOTE.txt`. Keep them together if you pass this folder on.

## Not covered
General macro expansion in the simulator (only simple RSS-command macro bodies are expanded for drum visualization), `#include` expansion, OPM/DT2 editing, and some FM3Extend/PPZ-specific behavior.

PMD command reference used for these channel tools and drum lanes: https://mml-guide.readthedocs.io/

## Rhythm ROM from WAV files
No ym2608_adpcm_rom.bin? Build an approximation from your six drum WAVs (names containing BD, SD, TOP, HH, TOM, RIM):

    python tools/make_adpcm_rom.py path\to\wavs -o bin\ym2608_adpcm_rom.bin

Then copy the result next to pmdstudio_engine.dll (bin\ and native\build\Release\) and restart.

### Playback position and channel synchronization

The piano-roll playhead uses the native PMD driver's monotonic timer count for note
activity and the driver's loop-local timer/count pair to return the global ruler to
the selected reference part's `L` marker when the song loops. The audio render-ahead
buffer stores both clock values at each audio checkpoint so the visual position is
interpolated at the audible point, including a loop boundary inside a rendered block.

The Tone Viewer and Oscilloscope share FM1-FM6 selection: selecting a voice in either
view focuses the matching oscilloscope trace and marks the corresponding Tone Viewer
voice. Selecting SSG1-SSG3 focuses its matching oscilloscope trace; those channels do
not have an FM tone-editor pane.

## Playback tracking
While playing, the piano roll shows a playhead and highlights every sounding event. The corresponding
MML token receives a tinted highlight derived from that event's channel color (FM/SSG/Rhythm/ADPCM),
so simultaneous parts remain distinguishable instead of all turning the same green. "Follow playback"
keeps the playhead in view. Select a part in the Channels list to also keep its current note visible in the editor.

## Oscilloscope
The scope uses the compact v6 waveform renderer. Each visible FM/SSG channel owns its own rolling piano
roll and source-note navigation; the live phosphor-green trace is drawn above that channel's note grid,
matching the supplied reference. FM3 combines C and X. The timer updates existing waveform trace items
in place, without a full-canvas redraw. **FPS 15/30/60**, Gain, Auto scaling, Blocks/Lanes layout, and the
scope's **Piano-roll + trace overlay** toggle remain available. Detach/re-dock preserves FPS and overlay
state.

Clicking a channel focuses it. Focused FM1–FM6 restores the v14 live PMD tone-register view beside the
trace/roll; the Tone Viewer selection stays synchronized. SSG channels have no FM register panel.
Clicking a mini note jumps to its original MML token. Hidden channels remain part of the playback
timeline and loop reference; hiding a lane does not change timing.

## Export warnings
The **Ignore export warnings** option suppresses the confirmation for non-fatal analysis warnings,
such as mismatched part lengths. It does not suppress structural preflight checks, invalid loop
brackets, or errors reported by MC.EXE. The preference is saved between sessions in both desktop GUIs.

## Tone viewer
The "Tone viewer" tab shows the FM voice of FM1-FM6 rebuilt from the live OPNA registers (PMD / FMP / VOPM
text, optional TL normalisation), updating by itself while the song plays. Copy = clipboard, Insert = MML editor.

### Meters (six rhythm ADPCM-A voices + ADPCM-B/J)
The six RSS meters map to the physical YM2608 ADPCM-A voices in order: BD, SD, TOP, HH, TOM and RIM.
The separate ADPCM-B meter is the J-part PCM channel. Peaks are sampled with each rendered audio block
and displayed when that block is actually heard. Bars and labels use the engine's 48 dB scale (full scale
= 16384); silence is shown as `-inf dB`. The oscilloscope also inspects loaded MML RSS commands and
summarizes expected hits above the meters, so an unused voice or absent J part is identifiable.

### Aligned layout
"Align + space" now keeps every line at the left margin; rows that start on the same bar share column widths
(the old absolute-bar mode drifted right by one bar-pair per row and produced 3000-character lines).

## Loop folding safety and bracket validation
`Fold loops` now folds only self-contained physical part lines. If a `[` loop or portamento
expression spans continuation lines, that section is left unchanged; the fold pass never writes
a synthetic `]1` back into the MML. Parts with unmatched loop brackets are skipped and reported
with source line numbers. Before starting MC.EXE, the compiler checks the expanded logical part
streams for unmatched `]` / unclosed `[` and displays the offending part and line, rather than
leaving users with only MC's generic Error 23. This check does not rewrite or auto-correct source
music: the author must choose the intended loop boundaries.


## Channel-colored playback and oscilloscope selection
The MML editor's playback tracker highlights each sounding token using a tinted version of that
part's channel-list color; overlapping channels remain visually distinguishable. The oscilloscope
uses the channel palette for FM1-FM6 (A-F), SSG1-SSG3 (G-I), Rhythm (K) and ADPCM-B (J). Selecting a
channel in the Channels list or focusing a scope trace keeps the Tone Viewer selection synchronized.
Each oscilloscope channel's waveform is layered over that channel's own note events; the separate main
Piano roll contains no waveform overlay.

## v17 editor, scope mixer and performance update
- Added a line-number gutter to the Tk MML editor; it follows vertical scrolling, highlights the caret line, and adjusts for larger files.
- Added direct mute badges to each FM1-FM6 and SSG1-SSG3 oscilloscope card. Added shared K/Rhythm and J/ADPCM-B mute toggles alongside the level meters. These controls use the same mixer state and native mask as the Channels list.
- Fixed the loop-fold/space bug for PMD loops spanning physical continuation lines. `space_document()` now joins the original token stream instead of rebuilding a separate AST per line (which had manufactured a synthetic `]1` before the true `]4`).
- `Align + space` falls back to safe token-preserving spacing whenever a part has a loop/portamento expression crossing line boundaries.
- Loop folding is transactional: it snapshots part tokens, rechecks bracket structure and compares simulated note timelines, then rolls back if validation changes. The `PC-98 Adventuring with Oneesan.mml` regression fixture now tests fold → space → reparse.
- Debounced Canvas Configure events in the Oscilloscope and main Piano roll. During resize, scope note lanes pause their heavier coordinate updates while the live trace can continue. Hidden Oscilloscope Notebook tabs stop polling the native audio engine until visible again.



## v18: source diagnostics, trace labels, and FM register spacing

- **Check errors** highlights unmatched PMD loop brackets in the MML editor. MC.EXE diagnostics that include `SONG.MML(line)` also highlight the reported source line.
- When invalid loop brackets are detected, Compile asks whether to run MC.EXE anyway. This is a preflight bypass only: it does not repair or rewrite brackets, and MC.EXE can still report a syntax error. The command-line equivalent is `python -m pmdstudio export song.mml --allow-invalid-loops`.
- Saving an existing MML file asks for overwrite confirmation. Compile/play run preflight before requesting the save.
- **Space notes** formats compact FM register definitions as `@ instrument algorithm feedback` followed by four aligned operator rows. Both 10- and 11-register-per-operator definitions are supported.
- Trace now describes PMD commands by name (for example volume, detune, LFO setting/waveform, pitch slide, SSG mode, chip mixer attenuation, RSS triggers and envelopes). The Trace options can omit notes/rests or octave commands; CLI flags are `--no-notes` and `--no-octave`.

## v19 register monitor and transport update

The current source tree includes a two-bank YM2608 hexadecimal register monitor,
FM stereo-pan indicators, focused-channel LFO command inspection, a main seek
slider with time/bar/beat display, and audio output settings. See
[`docs/UPDATE_v19_register_transport.md`](docs/UPDATE_v19_register_transport.md)
for implementation details, limitations and the required Windows native rebuild.

Compile/Play work from a sibling `*_edit.mml` build copy; the original MML is
changed only by the explicit Save action.
