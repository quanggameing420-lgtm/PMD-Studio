# PMD Studio architecture and developer guide

This document describes how the current Tkinter application, MML parser/simulator,
piano-roll editor, compiler workflow, and 98FMPlayer-derived audio engine fit together.
It is intended as a starting point for future contributors and an eventual public source release.

## 1. Product scope

PMD Studio is an editor and analysis environment for PMD MML music targeting the
PC-98/YM2608 family. Its source of truth is the MML text document. The piano roll
is an editing surface over supported MML parts; it does not replace the text editor
or introduce a second persistent song-file format.

The current primary desktop frontend is `pmd_simple.py` (Tkinter). `run_gui.py`
starts a separate PySide6 interface; it does not yet have feature parity with the
Tkinter application. New editing features in this release are implemented in the
Tkinter frontend.

## 2. High-level data flow

```text
MML file / editor buffer
        |
        v
pmdstudio.lexer  ->  pmdstudio.document
                          |
                          v
                    macro expansion
                          |
                          v
                     pmdstudio.sim
                          |
               per-part timed event logs
                 /                  \
                v                    v
        Piano Roll renderer     MML source navigation
                |
          user edit gesture
                |
                v
         pmdstudio.pianoedit
                |
       rewritten MML editor buffer
          (one undoable edit)
                |
       Save explicitly / Compile
                |
     sibling *_edit.mml build source
                |
        MC.EXE / MS-DOS Player
                |
          .M / .M2 output
                |
                v
   pmdstudio.embedded_player (Python/ctypes)
                |
        native/pmdstudio_engine.c
                |
      98FMPlayer driver + libopna
                |
        YM2608 audio / registers
```

The simulator and compiler are separate authorities. The simulator is used for
visual timing, source mapping and edit validation. MC.EXE remains the final authority
for producing PMD compiler output.

## 3. Important source modules

| Path | Responsibility |
|---|---|
| `pmd_simple.py` | Main Tkinter app, editor commands, file lifecycle, transport, settings, orchestration. |
| `pmdstudio/lexer.py` | PMD MML tokenization and source positions. |
| `pmdstudio/document.py` | Physical-line parsing, directives, part IDs, macro expansion and simulator orchestration. |
| `pmdstudio/sim.py` | PMD timing simulation; produces per-part event logs with ticks, pitch, duration, source token and context. |
| `pmdstudio/pianoroll.py` | Piano Roll and Sekaiju-inspired Track View rendering, tools, mouse editing, snapping and playhead. |
| `pmdstudio/pianoedit.py` | Validates editable parts and serializes changed note events back into MML. |
| `pmdstudio/oscilloscope.py` | FM/SSG waveform display, per-channel meters/controls and rolling note overlays. |
| `pmdstudio/registermonitor.py` | YM2608 Port 0/1 register snapshots, bank layouts, decoded descriptions and activity highlighting. |
| `pmdstudio/embedded_player.py` | Python/ctypes wrapper, output stream, render-ahead ring buffer, seek/stop/flush and audio-device settings. |
| `pmdstudio/toneeditor.py` | PMD FM tone text editor and operator parameter UI. |
| `pmdstudio/export.py` | Text file encoding and MC.EXE build/launch helpers. |
| `native/pmdstudio_engine.c` | Small native C ABI adapter around pinned 98FMPlayer/libopna code. |
| `native/CMakeLists.txt`, `native/build_windows.bat` | Windows x64 native build definition and helper script. |
| `tests/` | Parser, simulator, UI-contract, register, audio-wrapper and piano-edit regression tests. |

## 4. Piano-roll editing model

### 4.1 What is editable

The first real note-input release targets ordinary pitched PMD parts A-I:

- A-F: FM1-FM6.
- G-I: SSG1-SSG3.

The note model is intentionally simple and explicit:

```python
NoteEvent(start: int, pitch: int, duration: int)
```

`start` and `duration` are PMD clock ticks. `pitch` is the simulator's absolute
note number. A single ordinary PMD part is monophonic, so overlapping events on
one part are rejected instead of silently generating ambiguous MML.

The Piano Roll provides Draw, Select, Paint and Erase tools; drag-to-move;
right-edge resize; right-click/Delete removal; snap and note-length selection;
time zoom; row-height zoom; full 0-127 pitch scrolling; and Follow Playback.
The Sekaiju-inspired Track View presents horizontal part lanes as an arrangement
overview. In this release Track View is a navigation/overview mode; note editing
is performed in Piano Roll mode.

### 4.2 MML round-trip strategy

When a part becomes the edit target, `inspect_editable_part()` checks whether its
source and simulated event log can be safely represented by the current editor.
`rewrite_part_with_notes()` then:

1. Takes the user's current note events.
2. Validates integer ticks, pitch range, positive duration and monophonic overlap.
3. Keeps supported non-note commands at their simulated tick positions.
4. Writes notes with explicit octave/pitch spellings and `%<ticks>` lengths.
5. Inserts rests for gaps and preserves the part's previous total duration when notes are deleted or shortened.
6. Splits a shared part header when only one channel in that header is edited.
7. Replaces only the selected channel's source definition and leaves unrelated parts intact.

The result is applied to the MML editor as one undoable buffer operation. It is
not written to disk automatically. Compile/Play use the existing sibling
`*_edit.mml` build copy; the explicit Save command writes the original file after
overwrite confirmation.

### 4.3 Safe subset and protected constructs

The editor is deliberately conservative. The following behavior is important:

- Finite `[...]n` loops are already expanded by the simulator into a finite event
  timeline. When an edited part contains them, the serializer writes the equivalent
  linear event sequence. This can make the generated MML longer.
- Infinite loops are protected; they cannot be edited through the current piano roll.
- Macro calls remain in the MML source as opaque source controls. Notes generated
  from macro expansions are shown with a distinct orange outline and are not directly
  editable in this release. A note suffix attached to a macro call is handled by
  macro expansion before simulation.
- A macro's expanded commands are not assigned fake editable note events. Editing
  around a macro is only accepted when its simulated time block can remain intact.
- Portamento braces, rhythm-pattern `R<n>` calls in ordinary parts, repeat-note `x`
  tokens, unsupported tie forms and slur-note articulation are protected.
- `&N` length-extension syntax is represented by the simulator's final note duration.
- Shared channel headers are split when editing one member, preserving sibling
  channels' original MML text.
- Rhythm K/R and ADPCM-B/J lanes remain visible but read-only; FM-drum patterns
  that combine FM notes and RSS triggers also need a dedicated layered event editor.
- FM3 extension parts X/Y/Z are not editable as ordinary channels because their
  operator sharing and special-mode semantics need a separate model.

If an operation is rejected, the status line explains that the affected region
must be edited in MML for now. Do not remove these guards without adding a
round-trip test that compares simulator timing and event semantics before/after.

### 4.4 Adding a new MML feature to piano roll

A safe extension should add, in order:

1. A parser/token representation and a simulator event representation.
2. A documented edit model for the new event type.
3. A serializer that preserves all non-edited source semantics.
4. Round-trip tests comparing per-part ticks, pitch, duration, instruments,
   relevant control events and loop behavior.
5. UI gestures and status text only after the serializer is proven safe.

Do not serialize only the notes and discard surrounding PMD commands: instrument,
volume, pan, key signature, transpose, quantization, LFO and rhythm controls are
part of the musical meaning.

## 5. Audio engine and playback lifecycle

The Python application uses `pmdstudio.embedded_player` to load the native DLL and
render stereo blocks. The DLL's C ABI adapter in `native/pmdstudio_engine.c` wraps
upstream 98FMPlayer components. Python does not synthesize YM2608 audio itself.

A producer thread renders ahead into a stereo ring buffer. The sounddevice callback
copies already-rendered frames; it must not call the emulator or perform UI work.
A lock protects the consumer copy, while a transport lock keeps native render and
seek/reset operations coherent. The ring flush resets the read pointer to the latest
write pointer and clears samples so pre-seek/pre-stop audio cannot leak after a
transport change.

The main Stop action pauses and rewinds the loaded driver and flushes buffered audio.
Opening a different MML file calls Stop before replacing the old document, preventing
old buffered sound from continuing under the new editor contents. Seeking reconstructs
the PMD driver state by replaying from the start; it is not an instant emulator
save-state operation.

The playback cache stores the compiled `.M`/`.M2` output and keys it against source
and compiler inputs. It avoids unnecessary MC.EXE runs when the content has not
changed. Manual compile can still force a fresh build.

## 6. Oscilloscope, mixer and register monitor

The oscilloscope obtains FM/SSG waveform buffers and rhythm/ADPCM level data from
the native adapter. The Channels list and scope SOLO/MUTE controls share the same
channel-mask state. A hidden channel is a visual choice; muting/soloing changes the
audio mask.

The YM2608 register monitor displays two independent 256-address write snapshots:
Port 0 and Port 1. A snapshot is the adapter's recorded last-written value and
write sequence, not an electrical readback or the host computer CPU state. Combined
Port 0 + 1 defaults to **Stacked Grid**, which renders two ordinary 16×16 address
matrices with Port 0 above Port 1. **Side-by-side Grid** places those same matrices
horizontally, and **Vertical List** displays a 256-row address/value list per bank.
The monitor can color by decoded channel/category and highlight recently written
values. Legacy saved `Grid` layouts are migrated to Stacked Grid; legacy
`Vertical Grid` layouts are migrated to Vertical List.

LFO and macro outlines in the table are source-context overlays. Macros do not have
one-to-one hardware register addresses; the monitor associates active source context
with the channel's register activity rather than claiming a dedicated macro register.

## 7. Piano-roll write-back formatting

`pmdstudio/pianoedit.py` converts supported editable events back into a pair of
PMD part lines. The upper line contains the channel ID and all tick-zero setup
commands (instrument, initial octave, default length, key signature and other
static settings). The lower line repeats the same channel ID and carries the
timed note/rest/event stream. PMD source files in the bundled examples already
use repeated part IDs on sequential lines, and the document parser concatenates
these definitions in source order.

The serializer collapses tick-zero octave commands into one absolute octave
setting and drops later octave commands that do not actually change the current
octave. Notes are emitted without a per-note octave prefix; an octave command is
inserted only when the event pitch crosses into another octave. Natural note
names omit `=` unless the active key signature alters that note letter. This
keeps the resulting MML readable while preserving simulated note pitches and
durations. Timed instrument or controller changes stay in the lower event line
at their original tick; moving them to the setup line would change playback.

## 8. Tone, envelope and LFO tools

The integrated tone editor changes PMD FM tone definitions in the text buffer.
The Envelope dialog exposes per-operator AR, DR, SR and RR controls and applies the
edited parameters through the tone editor. The Vibrato/LFO dialog builds PMD
software-LFO command snippets for insertion at the MML editor cursor. These are
source-editing tools, not a realtime instrument preview system.

Instrument audition/preview using YM2608 Tone Editor-derived components is
intentionally deferred to the next update. A future preview should use a dedicated
preview voice or isolated playback context so auditioning a tone cannot disturb the
song's currently playing register state.

## 9. Build and run

### Python GUI

```bash
python -m pip install -r requirements-player.txt
python pmd_simple.py [song.mml]
```

The app can still be used for editing/analysis without the audio dependencies, but
embedded playback needs NumPy, sounddevice and a compatible native DLL.

### Native Windows x64 engine

See `native/README.md`. In short, install a supported Visual Studio C++ x64 toolchain,
CMake and Git, then run:

```bat
native\build_windows.bat
```

The script fetches the pinned upstream 98FMPlayer revision and builds
`native/build/Release/pmdstudio_engine.dll`. Check `NATIVE_REBUILD_REQUIRED.txt`:
the archive includes a prebuilt DLL, but the v20c source-side seek/drum changes
were not rebuilt in this development environment. Rebuild before trusting native
seek/drum fixes on Windows.

### Tests

```bash
python -m pip install pytest
python -m pytest -q
```

A GUI smoke check can be run with a display server. On Linux CI, `xvfb-run -a`
can host Tkinter tests. Audio playback itself still requires a real output device
and a compatible native DLL, so it is not fully covered by headless tests.

## 10. Open-source release checklist

Before publishing a public repository or binary release:

- Keep `CHANGELOG.md`, `docs/ARCHITECTURE.md`, native build instructions and
  `native/THIRD_PARTY_NOTICES.md` in the repository.
- Audit every bundled executable, compiler document, sample ROM, WAV, generated
  binary and test fixture for redistribution permission. In particular, verify
  the MC.EXE/MS-DOS Player terms and the provenance/licensing of files in
  `pmdstudio/bundle/`, `bin/` and `tests/fixtures/` before public redistribution.
- `tests/fixtures/pc98_adventuring_with_oneesan.mml` is a composition-derived test
  fixture. Do not publish it unless its author/copyright holder has explicitly
  permitted redistribution; replace it with a purpose-written synthetic fixture
  or a properly licensed public-domain test song for an open-source release.
- Keep the 98FMPlayer BSD-2-Clause notice with any redistributed native binary or
  source-derived components. See `native/THIRD_PARTY_NOTICES.md`.
- The YM2608 Tone Editor is not embedded as source in this update. If future work
  reuses its code rather than only its workflow ideas, review its actual license
  and comply with its terms before combining or redistributing code.
- Add a top-level project license for PMD Studio's own code, a `CONTRIBUTING.md`,
  supported Python/Windows versions, dependency pinning, build CI, issue templates,
  and a documented bug-report template.
- Rebuild and test the native engine on a clean Windows x64 machine. Publish a
  source hash/build commit and identify which DLL/API version the Python wrapper
  expects.
- Do not publish the user's private source songs, generated cache files, user
  settings, or personal paths in logs/screenshots.

## 11. Suggested roadmap

Recommended next features, in priority order:

1. Multi-note selection and clipboard operations (copy/paste, duplicate, box select).
2. Quantize, swing, transpose and humanize tools with preview and undo.
3. Velocity/volume and pan lanes, including channel-specific PMD command generation.
4. Layered FM-drum editing where one source event can contain an FM note and one
   or more YM2608 Rhythm Sound Source triggers.
5. Dedicated K/R pattern and J/ADPCM-B editors.
6. Safe loop-region editing and loop-preserving serialization, rather than flattening
   finite loops permanently.
7. FM3 special-mode X/Y/Z event editing with operator-sharing visualization.
8. Live note audition and instrument preview through a separate preview voice/context.
9. MIDI import/export with explicit mapping and a warning that MIDI cannot represent
   every PMD macro, loop, RSS or driver command losslessly.
10. Native/Qt GPU oscilloscope renderer only if profiling shows Tk Canvas is the
    bottleneck; retain the lightweight renderer as a fallback.

The safest guiding principle is to preserve original MML semantics and make every
piano-roll transformation undoable, previewable and reversible.
