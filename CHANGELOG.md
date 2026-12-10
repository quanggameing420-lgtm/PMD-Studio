## v21d — Full MML workspace view

- Added a live, read-only Full MML View tab to the Tkinter workspace and a dockable Full MML View pane to the PySide6 workspace.
- Added full-buffer copy and Save Copy As actions.
- Kept the normal editor as the authoritative editable buffer; the view updates after edits, undo/redo, formatting, and document loads.
- No change to compilation/playback input routing.

## v21c — PMD software-LFO lexer compatibility

- Recognize documented `*A...` / `*B...` software-LFO switch commands as valid tokens.
- Remove false-positive parser diagnostics for these commands.
- Stop unsafe UTF-8 fallback for the CP932-only MC.EXE compile path; show the exact unencodable character and location.

# PMD Studio — Complete Changelog

This file consolidates the historical per-version release notes. The latest v21d
section is at the top; earlier release notes follow in chronological order and retain their
original validation notes and limitations.

## v21a — Piano-roll MML line formatting and stacked register matrices

- Piano-roll MML write-back now puts tick-zero channel setup (instrument number,
  initial octave, default length, key signature, volume and other static controls)
  on an upper line, then writes the timed note/event stream on a lower line that
  repeats the same channel ID. Timed settings changes remain at their original
  tick in the lower stream so musical timing is not changed.
- Collapses redundant initial octave commands into one absolute octave setting;
  removes later octave commands that do not change the active octave; emits octave
  changes only when the generated note pitch crosses an octave.
- Uses readable natural-note spellings (`c d e f`) unless the active key signature
  changes that letter, in which case an explicit natural accidental is retained.
- Register monitor now defaults to Port 0 + 1 and **Stacked Grid**, showing two
  normal 16×16 hexadecimal matrices with Port 0 above Port 1.
- Keeps **Side-by-side Grid** and **Vertical List** as alternative layouts. Legacy
  saved `Grid` and HOOT Big Hex layouts migrate to Stacked Grid; legacy Vertical
  Grid migrates to Vertical List.
- Validation: 162 tests passed, 1 skipped. Tkinter/Xvfb smoke test verified 512
  register cells, Port 0 upper / Port 1 lower, and correct address selection in
  both banks. MML round-trip tests preserve simulated note pitch, timing and total
  part duration.

---

## v21 — First editable piano-roll input

- Added actual FM/SSG piano-roll note input for supported A-I parts: Draw, Select,
  Paint and Erase tools; drag-to-move; right-edge duration resize; right-click/Delete
  removal; snap grid, note-length selection, horizontal zoom and row-height control.
- Added full 0–127 pitch scrolling so notes can be entered outside the pitch range
  already present in a song; initial view recenters around the existing music.
- Added a Sekaiju-inspired horizontal Track View as an arrangement overview. The
  Track View is read-only in this release; note editing is performed in Piano Roll.
- Added MML write-back through the new `pmdstudio.pianoedit` event serializer.
  Edits become one undoable MML-buffer change; they do not auto-save the source file.
- Finite loops are flattened into an equivalent timed event sequence when editing a
  supported part. Macros remain opaque source calls and macro-generated notes are
  visually marked/protected. Shared channel headers split safely when editing one ID.
- Added guards for infinite loops, portamento, rhythm pattern calls, repeat-note
  tokens, unsupported tie/slur forms and monophonic overlaps. K/R rhythm and J/ADPCM-B
  lanes remain visible but read-only; FM3 extension X/Y/Z remain outside this editor.
- Added PMD software-LFO command configuration and per-operator AR/DR/SR/RR editing
  dialogs. Live tone preview/audition is deferred to the next update as requested.
- Updated combined Port 0 + Port 1 Vertical Grid to stack Port 0 above Port 1;
  compact Grid remains side-by-side.
- Retained Stop/rewind/audio-ring flush before opening a new file so buffered samples
  from the previous song cannot bleed into the newly opened document.
- Consolidated version notes into this root `CHANGELOG.md` and added
  `docs/ARCHITECTURE.md` plus `docs/OPEN_SOURCE_RELEASE_CHECKLIST.md`.
- Validation: 158 passed, 1 skipped; Tkinter piano-roll draw-to-MML smoke test and
  Port 1 stacked-grid selection smoke test passed under Xvfb. Native Windows audio
  playback and actual MC.EXE compilation still require Windows verification.

---

# PMD Studio v11 — Editor, mixer and piano-roll update

Built from the v10 loop-bracket-safety project.

## Editor
- Ctrl+Z undo and Ctrl+Y / Ctrl+Shift+Z redo.
- Full-document Space notes, Align + space and Fold loops operations are single undo steps.
- Opening a different file clears the previous file's undo history.
- Channel-colored MML row backgrounds; the selected channel receives a stronger tint.

## Channel mixer
- Normal click selects a channel; the first checkbox column remains show/hide only.
- Ctrl+left-click any other channel-row cell toggles native audio mute.
- Ctrl+Shift+left-click solos a channel; repeat to clear solo.
- Audio column shows ON / MUTE / SOLO; Audio reset restores all channels.
- The native adapter uses upstream libopna's channel-mask constants. Rebuild the DLL after updating:
  `native\\build_windows.bat`

## Piano roll
- Separate ADPCM-B / J sample-trigger lane, showing the active `@sample` number.
- Drum row height slider resizes every RSS and ADPCM lane together.
- ADPCM-B events are clocked against the J part; K/R rhythm-pattern events remain clocked against K.

## Verification
- Python test suite: 58 passed, 1 skipped.
- Tk GUI smoke test under Xvfb: undo/redo keyboard shortcuts, channel tint, Ctrl mute/solo,
  J-part ADPCM lane and adjustable drum height passed.
- The native Windows DLL was not built in this Linux environment. Build it on Windows using
  `native\\build_windows.bat` before using audio mute/solo with the embedded player.

---

# PMD Studio v12 — Channel-colored playback and oscilloscope piano roll

Built on the v11 editor/mixer/piano-roll project.

## Playback tracker in the MML editor
- Sounding MML tokens are highlighted with a tint derived from their actual channel-list color.
- Simultaneous channels retain separate channel-colored highlights.
- Rhythm pattern events use their R-part color (falling back to K when unavailable); J-part ADPCM uses J.
- Playback tag keys include the logical part ID to prevent collisions between same-position tokens.

## Oscilloscope colors
- FM1-FM6 map to A-F; SSG1-SSG3 map to G-I.
- Waveform trace, tile border and tone-panel heading use the exact darkened channel-list palette.
- Six ADPCM-A rhythm level meters use K's channel color; ADPCM-B/J uses J's color.
- Colors refresh when the document/channel list is reparsed.

## Per-channel mini piano roll
- Focusing any FM/SSG waveform shows the live waveform at the top and that channel's piano roll at the bottom.
- The mini roll includes the bar ruler, pitch rows, channel-colored note blocks and the part's L-loop marker.
- Its playhead follows the same audible playback clock and channel-local looping calculation as the main roll.
- Clicking a mini-roll note navigates to its source token in the MML editor.
- Focused scope frames update only the waveform trace, meters and playhead; static note blocks are not rebuilt every frame.

## Verification
- Python syntax checks passed.
- Test suite: 61 passed, 1 skipped.
- Tk/Xvfb smoke tests passed for focused waveform + mini piano roll, live playhead updates,
  mini-note source navigation, channel palette mapping and MML playback-token color tags.
- Native C/DLL is unchanged from v11; no native rebuild is required for these GUI changes.

## v13 — Always-visible rolling piano rolls in channel cards
- Preserves the existing oscilloscope controls, waveform/meter palette, Blocks/Lanes selector,
  FPS, gain and Auto scaling.
- Every FM/SSG channel card in the default Blocks overview now displays its live waveform above
  a rolling piano roll; Lanes mode does the same in a full-width stacked layout.
- Notes travel right-to-left beneath a fixed vertical playhead, with a moving bar ruler.
- The same rolling view is used in the enlarged/focused channel window; focus is optional, not
  required to see the per-channel piano roll.
- Notes are pre-indexed per part and only events within the visible time window are drawn.
- Loop-aware adjacent-cycle notes appear at loop boundaries without inventing a past cycle before
  the first loop has actually occurred.
- Note blocks remain clickable and navigate to their original MML source token.
- Rhythm ADPCM-A and ADPCM-B/J remain represented by their genuine level meters, not pitch rolls.

---

# PMD Studio v13 — Always-visible scrolling channel piano rolls

Built on the supplied v12 project. The native 98FMPlayer/libopna engine and existing oscilloscope
controls are unchanged.

## Channel cards
- The default Blocks view shows a composite card for every visible FM1-FM6 / SSG1-SSG3 channel.
- Each card keeps its waveform at the top and shows that channel's piano roll directly below it.
- Lanes view provides the same waveform + roll pairing in a full-width vertical stack.
- The enlarged/focused channel view uses the same scrolling roll; focusing a channel is optional.
- Empty / undefined channels still show their card, empty roll, and stationary playback tracker.

## Rolling piano roll
- Notes move from right to left under a fixed vertical tracker line.
- The bar ruler scrolls with the notes; pitch rows and channel colors are retained.
- The horizontal window is six bars wide with the tracker at 32% of the plot width, leaving more
  look-ahead than history, similar to a live tracker/rolling score display.
- Per-part loop mapping is preserved. Next-cycle notes are previewed near the end of a loop; notes
  from a previous cycle are shown only after the player reports that at least one loop has occurred.
- Visible note events are found through pre-indexed tick lists, rather than scanning all note events
  on every frame. Only the visible time window is drawn.
- Clicking a visible note continues to navigate to its original MML source token.

## Retained behavior
- Oscilloscope FPS (15/30/60), gain, Auto scaling, Blocks/Lanes selector, channel visibility toggles,
  channel colors, detached window, focus view, FM tone panel and rhythm/ADPCM level meters remain.
- No C/native engine source or ABI changed; no DLL rebuild is required.

## Verification
- `pytest -q`: 66 passed, 1 skipped.
- Python `compileall` passed.
- Tk/Xvfb smoke test verified all nine channel cards and roll trackers in Blocks and Lanes views,
  stationary playhead coordinates, note bars moving left when playback time advances, and the
  optional focused channel view.

---

# PMD Studio v14 — CRT-style oscilloscope display

Built on v13. This update changes the waveform presentation only; the native engine,
waveform sampling, channel palette, gain, Auto scaling, FPS selection, meter inputs,
and rolling piano-roll timeline remain intact.

## CRT waveform display
- Recessed dark green-black oscilloscope glass with a ten-by-eight graticule.
- Center axes, calibration ticks and amplitude labels (+1.0, +0.5, 0, -0.5, -1.0).
- Multi-pass phosphor treatment: broad halo, mid glow, channel-colored trace and bright core.
- Actual native samples are drawn; no synthetic sine-wave data is generated.
- The trace retains the assigned channel hue so it matches the channel list and MML editor.

## Channel layout
- Blocks view uses two wider columns (one on narrow windows), making each scope trace much larger.
- Channel cards are taller; the CRT waveform sits above the same rolling piano roll.
- Lanes and focused-channel views use the larger oscilloscope treatment too.
- Existing scope controls and the per-channel note-roll fixed playhead are unchanged.

## Verification
- `pytest -q`: 68 passed, 1 skipped.
- Python `compileall` passed.
- Tk/Xvfb smoke test rendered nine waveform + piano-roll cards in Blocks/Lanes layouts with synthetic sample buffers.

---

# PMD Studio v15 — lightweight v6 scope and piano-roll waveform overlay

- Replaced the v14 high-detail CRT/card redraw path with the compact v6-style scope: one waveform
  trace per FM/SSG channel and real rhythm/ADPCM level meters. Dynamic samples update the existing
  canvas trace items in place; static layout is rebuilt only when the view changes.
- Kept the 15/30/60 FPS selector, Gain, Auto scaling, Blocks/Lanes view, channel focus, and detach/dock
  behavior. The selected FPS is carried across detach and re-dock.
- Added a **Live waveform overlay** toggle to the main Piano roll. The green trace is drawn over the
  note grid, like the supplied reference, without replacing notes or forcing a full roll redraw for
  each scope update.
- Added **Ignore export warnings** in the Tkinter toolbar and Qt Export menu. The preference persists
  between sessions and skips only the non-fatal warning confirmation. Invalid loop structure and actual
  MC compiler failures remain blocking errors.
- Updated the README and regression tests for the v6-style scope and the new overlay behavior.

---

# PMD Studio v16 — per-channel scope rolls, live tone registers and ADPCM-A resources

Built on v15. This update keeps the low-overhead v6 trace renderer, the retained FPS selector, and the
v15 export-warning behavior while returning scope-specific functionality from v14.

## Channel piano-roll overlays
- Moved the green waveform overlay out of the main Piano roll and into the Oscilloscope.
- Every visible FM/SSG waveform channel now has its own rolling piano-roll note grid underneath its
  live trace. Mini-note clicks navigate to the source MML token.
- FM3 combines parts C and X because both feed the same physical FM3 output.
- Added a scope-local **Piano-roll + trace overlay** toggle. The 15/30/60 FPS selector, Gain, Auto,
  Blocks/Lanes layout and detach/dock behavior remain; both FPS and overlay state survive docking.
- Preserved the lightweight in-place trace update path instead of restoring the high-cost CRT redraw.

## Live tone registers
- Restored the v14 focused-channel PMD tone-register panel. Clicking an oscilloscope channel opens
  its focused view; FM1–FM6 show the current raw PMD voice/register text beside the trace and roll.
- ToneViewer and Oscilloscope FM-channel selection stay synchronized. SSG channels do not show an FM
  tone panel because they have no FM @-voice definition.

## ADPCM-A resources and meters
- Restored the exact 8 KB `ym2608_adpcm_rom.bin` from the supplied `bin.rar` into `bin/`, along with
  the original rhythm WAV sources and ROM-generation helper. The ROM SHA-256 matches the v6 copy:
  `a6bf67e97327e212df53b210a78783ef73a28c8429209ab21d45fe0b38186b4f`.
- Kept the v15 engine DLL; the older DLL in the archive was not substituted.
- Clarified the six physical ADPCM-A/RSS meters (BD, SD, TOP, HH, TOM, RIM) and the separate
  ADPCM-B/J meter. Meter labels display the native 48 dB level scale, including `-inf dB` for silence.
- The MML-specific scope summary counts active RSS hits and identifies whether a J part is present.

## MML prefix macro fix
- Fixed prefix macro calls immediately followed by MML text, such as `!bc` (macro `!b` + note `c`).
  The parser resolves the longest defined macro name, expands the macro, tokenizes the remaining suffix,
  and preserves source mapping for editor navigation.
- This also allows direct RSS commands inside these macros to be associated with the following note.

## Verification
- Automated tests cover macro-prefix parsing, RSS trigger mapping, the bundled ROM checksum, per-channel
  piano-roll caches, tone-panel restoration, 48 dB meter formatting, FPS choices and in-place trace updates.
- GUI smoke checks exercise all nine overlays, focused-channel view, live sample traces, meter profile,
  note scrolling and the 60 FPS selection.

---

# PMD Studio v17 — editor gutter, scope mixer controls, loop safety and resize performance

Built on the supplied v16 project. The embedded 98FMPlayer/libopna engine and existing visuals are retained.

## MML editor
- Added a synchronized line-number gutter with active-line indication and dynamic width for larger files.
- Line numbers follow Text widget scrolling and edits.

## Oscilloscope mixer
- Added per-channel MUTE badges to FM1-FM6 and SSG1-SSG3 trace/piano-roll cards.
- Added K/Rhythm (all six ADPCM-A/RSS voices) and J/ADPCM-B mute badges in the meter heading.
- Scope controls share `ChannelPanel` mute/solo state and call the existing native libopna channel mask. No DLL/API rebuild is required.

## Loop folding and layout safety
- Fixed the root of the reported `PC-98 Adventuring with Oneesan.mml` Error 23 after Fold loops: `space_document()` previously built an AST per physical line, which synthesized a `]1` when `[` continued to the next physical line. The original later `]4` then became unmatched.
- Spacing now serializes the block's existing token stream exactly; it never inserts a loop close.
- Column alignment safely falls back to one-space formatting for cross-line loops/portamento constructs.
- Fold operation snapshots tokens, re-analyzes after folding, and rolls back if brackets become invalid or a part's note timeline changes.
- Added a real composition fixture and regression tests for fold → space → reparse and event-timeline preservation.

## Performance
- Debounced Oscilloscope Canvas resizing: repeated Configure events coalesce into one final redraw.
- Debounced the main Piano roll Canvas resize redraw, avoiding a full scan/recreation of up to 40,000 note objects for every intermediate resize event.
- During scope resize, rolling-note updates pause until the final geometry is ready; live waveform traces continue updating.
- Hidden Notebook tabs skip native waveform polling and canvas updates until visible.
- Pending resize jobs are cancelled when their view is destroyed.

## Verification
- `python -m py_compile pmd_simple.py pmdstudio/*.py` passed.
- `pytest -q`: 80 passed, 1 skipped (real MC test requires an external DOS environment).
- Xvfb GUI smoke: line gutter displays on the 209-line composition; scope FM/Rhythm/ADPCM mute controls share channel state; repeated six Configure events produce one scope redraw and one main Piano roll redraw.
- Regression on `PC-98 Adventuring with Oneesan.mml`: 104 folds performed; fold output, Space notes and Align + space reparse without unmatched loop brackets; simulated note timelines preserved.

---

# PMD Studio v18

- Added a **Check errors** action and live red highlighting for unmatched `[` / `]` loop brackets. MC.EXE source-line diagnostics now highlight their corresponding MML lines automatically.
- Added an explicit confirmation to run MC.EXE even when PMD Studio detects invalid loop brackets. The bypass sends the original MML unchanged; MC.EXE remains authoritative and may still reject it.
- Added confirmation before overwriting an existing MML file. Compile/play now perform preflight before asking to save, so a rejected compile does not silently overwrite the source.
- Updated **Space notes** to expand compact FM voice/register definitions into an instrument header plus four aligned operator rows. Supports both 10-value and 11-value operator layouts and keeps a trailing header comment.
- Reworked Trace effects into PMD command names rather than the generic `cmd` label, including the commands used by the supplied Solar Sect excerpt (instrument, volume, quantization, detune, pan, LFO, envelope, and RSS controls).
- Added Trace options to include/exclude notes/rests and octave commands. CLI equivalents: `--no-notes` and `--no-octave`.
- Added CLI `export --allow-invalid-loops` for an explicit preflight bypass.

## Validation

- `pytest -q`: 91 passed, 1 skipped.
- Verified 10-parameter and 11-parameter FM register formatting and reparsing.
- Verified trace labels against the user's Solar Sect setup/rhythm excerpt and PMD guide command descriptions.
- Verified preflight bypass proceeds to MC discovery/launch rather than returning the PMD Studio bracket-preflight error. Actual MC.EXE execution remains platform/emulator dependent.

---

# PMD Studio v19 — Register Monitor and Transport

- Added a HOOT-style 16×16 hexadecimal register table for both YM2608 register banks. The native adapter wraps the 98FMPlayer driver register-write callback, forwards writes to libopna, and retains last-written values plus per-address write sequence numbers.
- Added register descriptions for commonly used SSG, FM, timer/LFO, rhythm and ADPCM-B areas. Recently written cells flash; selected cells show address, value and write sequence.
- Added FM1–FM6 stereo pan indicators to oscilloscope channel headers. SSG lanes are marked N/A; rhythm/ADPCM voice pan is not yet exposed by this bridge.
- Added an LFO command inspector under the focused channel's live tone view. It reports recognized channel MML commands (including `M`, `MW`, `*`, `#`, `H`) and does not mistake `MP` pitch slide for LFO setup.
- Added the main playback slider, elapsed/total time, bar/beat/loop counter and replay-based seek API.
- Added output-device selection, low/high latency selection and master volume under Player Settings. Applying settings safely pauses active playback; settings apply to the next Play.
- Compile/Play now create a sibling `*_edit.mml` build input and leave the original MML unchanged. Manual Save still writes the original after overwrite confirmation.
- Added tests for native register hook wiring, Python register/pan bindings, LFO command filtering, pan display, transport UI, build-copy conventions and settings pause behavior.

## Validation and limitations

- `python -m py_compile pmd_simple.py pmdstudio/*.py tests/*.py`: passed.
- `python -m pytest -q`: 99 passed, 1 skipped.
- The Windows x64 native DLL could not be rebuilt in this Linux environment. The bundled DLL is older and does not expose the new register snapshot, FM pan and seek exports. Rebuild on Windows with `native\build_windows.bat` before using those features.
- Tkinter Canvas does not offer a direct GPU/OpenGL renderer. The existing in-place trace renderer, 15/30/60 FPS selector, resize debounce, hidden-tab polling pause, and pan-query caching remain the software-rendering optimizations. A GPU renderer is deferred to a dedicated Qt/OpenGL backend.
- YM2608 Tone Editor integration is research/roadmap only, not an embedded dependency or live engine in this version. See `docs/UPDATE_v19_register_transport.md`.

## v19c - Register monitor color mapping and docking

- Added channel-colored register highlighting using the existing PMD Studio channel palette.
- Decodes YM2608 register ownership for FM1-FM6, SSG1-SSG3, rhythm and ADPCM-B register groups.
- Adds dedicated semantic highlights for hardware LFO, pitch, algorithm/feedback, pan/AMS/PMS, timers and mode registers.
- Adds live source-context overlays for active LFO commands and macro tokens. Macro highlighting is intentionally shown as a source/channel overlay because MML macros do not have dedicated YM2608 register addresses.
- Added a combined Port 0 + Port 1 side-by-side table mode.
- Added Undock / Dock behavior for the register monitor, preserving bank mode, freeze state and selected register.
- Selected or currently playing source channels receive a stronger version of their existing channel color.

---

# PMD Studio v20

- Added bottom-row Play, Pause/Resume and Stop buttons alongside the main seek slider, elapsed time and bar/beat display.
- Stop now pauses and rewinds the loaded PMD driver to clock zero while keeping the audio stream reusable.
- Added a content-addressed compiled-output cache for Play. Unchanged MML, MC.EXE, compiler options, DOS runner and referenced sidecar assets reuse the previous `.M` / `.M2` output without launching MC.EXE.
- Added a Settings toggle for compiled-output cache reuse; manual Compile remains a fresh compile.
- Added a nested Tone editor workspace with Live voices and Instrument editor pages. The editor supports PMD `@` tone lists and four-operator parameter editing, import/export as PMD text, live voice capture and updating/inserting definitions into the active MML buffer.
- Preserved the register view's persistent color on/off setting.

See `docs/UPDATE_v20.md` for scope, cache invalidation behavior, compatibility notes and validation.

---

# PMD Studio v20c

- Corrected playback-slider positioning to use PMD's loop-relative Timer-B counter rather than the monotonic absolute counter; the slider no longer drifts after a whole-song loop.
- Corrected first-pass indexing (loop index 0) and retained separate loop index + loop-local clock for seek requests.
- For files without an explicit MML `L` marker, indicate the full song as the repeated region (loop begins at tick 0).
- When Loop is disabled, the UI keeps showing the last audible position after native playback ends instead of resetting immediately to tick 0.
- Rebuilds the YM2608/PMD driver state from the beginning during seek, restores the drum ROM after the OPNA reset, and flushes buffered pre-seek audio atomically.
- Reduced native seek replay step from 128 samples to 32 samples for more accurate target-state reconstruction.
- Clears the post-loop stop flag when opening a new file.
- Retained Grid / Vertical / HOOT Big Hex register layouts, Port 0 / Port 1 / combined bank view, refresh options through 90 FPS, cache-folder preferences and oscilloscope row Check all / Uncheck all controls.

Validation: 129 pytest tests passed, 1 skipped; Tk register-monitor virtual-display smoke test passed. Supplied Higan Retour MML parsed as a 20,688-tick whole-song loop with no explicit MML `L` marker. The Windows native DLL was not compiled or audio-tested here; rebuild with `native\build_windows.bat`.

---

# PMD Studio v20e

- Added audio settings for embedded 98FMPlayer playback: output device/host API, latency, render chunk, render-ahead buffer, master volume, engine DLL and rhythm ROM.
- Added optional standalone `98fmplayer.exe` configuration and a Launch 98FMPlayer action; load the compiled file by drag-and-drop.
- Added SOLO and MUTE controls to each oscilloscope FM/SSG channel card, linked to the main channel mixer.
- Kept waveform traces and oscilloscope presentation together in one Waveform + Oscilloscope tab with a combined waveform/piano-roll overlay toggle.
- Replaced the HOOT Big Hex register layout choice with Vertical Grid; combined Port 0 + 1 is rendered as two synchronized vertical address/value columns.
- Migrated old saved register layouts to the new Vertical Grid or Grid option.
- Accepted compile warnings are fingerprinted by exact source text and warning set, so unchanged code does not repeatedly show the same warning dialog.
- Fixed PortAudio device index 0 being interpreted as the system-default device.

Validation: 141 tests passed, 1 skipped; Python compile checks passed; Tkinter application and audio-settings dialog smoke-tested under Xvfb.

---



## v21a-hotfix1

- Fixed startup-time Space-key crash by initializing `EmbeddedPlayer.last_song` to `None` before any song is opened.
- Added editor Find (Ctrl+F), next/previous navigation (F3 / Shift+F3), case-insensitive match highlighting, and wrap-around navigation.
- Verified Python syntax and the existing automated suite: 162 passed, 1 skipped.
