# PMD Studio v21 — first piano-roll note-input milestone

## Piano roll

- Added real note editing for supported FM/SSG parts A-I.
- Draw: click/drag empty grid space to insert a note using the selected snap and
  note length. Select: click and drag a note to move it or drag its right edge to
  resize its gate. Paint: drag horizontally to enter repeated notes. Erase: click
  a note; right-click or Delete removes a selected note.
- Added a full scrollable pitch range (0-127), time zoom, row-height zoom, snap
  values from 1/4 through 1/64 (plus Off), note lengths from whole to 1/64,
  Follow Playback and the existing playback cursor.
- Added Sekaiju-inspired horizontal Track View lanes as a read-only arrangement
  overview. Switch to Piano Roll view to edit notes.
- Piano-roll changes serialize to PMD MML and are applied to the MML editor as one
  undoable operation. They are not saved to disk automatically; Save remains explicit.

## PMD-aware editing safety

- Finite bracket loops are expanded into their exact simulated event timeline when
  rewriting a supported part. This preserves note positions/timing but can make the
  edited source longer and replaces compact finite loops with a linear sequence.
- Macro calls remain in the source as opaque controls; macro-generated notes are
  outlined separately and remain protected from direct note editing.
- Shared part headers are split when editing one member, preserving the other parts.
- Infinite loops, portamento, rhythm-pattern calls in ordinary parts, repeat-note
  tokens, unsupported ties/slurs and overlapping polyphonic events are rejected.
- K/R rhythm, J/ADPCM-B and FM3 extension X/Y/Z are visible or represented elsewhere
  in the application, but not yet editable through this pitched note-entry path.

## Other changes

- Opening another MML file stops/rewinds the current song and flushes the audio ring
  before replacing the document buffer.
- Earlier v21 combined Port 0 + Port 1 Vertical Grid stacked two vertical lists;
  v21a introduces a separate Stacked Grid mode with two 16×16 matrices.
- Added/retained PMD software-LFO configuration and per-operator attack/decay/
  sustain/release controls. These generate/edit MML tone commands; they are not
  real-time automation or instrument audition.
- Instrument preview/audition based on YM2608 Tone Editor components is deferred
  to the next update as requested.
- Historical release notes are consolidated in the root `CHANGELOG.md`.
- Added `docs/ARCHITECTURE.md` and `docs/OPEN_SOURCE_RELEASE_CHECKLIST.md` for
  future contributors and public-release preparation.

## Validation

- `PYTHONPATH=. pytest -q`: 158 passed, 1 skipped for the original v21 release.
- `python -m py_compile pmd_simple.py pmdstudio/*.py tests/*.py`: passed.
- Xvfb GUI smoke: draw a note on the Tk piano roll and verify the resulting MML
  pitch/start/duration; select a Port 1 register in the lower half of the stacked
  Vertical Grid; both passed.
- The Windows native DLL and real MC.EXE compilation were not rebuilt/executed in
  this environment. Piano-roll serialization is Python-side; for the previous
  v20c native seek/drum correction, follow `NATIVE_REBUILD_REQUIRED.txt`.

## v21a follow-up: MML formatting and register layout

- Piano-roll write-back now places tick-zero channel setup (instrument, octave,
  default length, key signature, volume and static settings) on an upper line.
- Timed notes/rests/events appear on a lower line with the same channel ID.
  Controller or instrument changes occurring later in the song stay at their
  original tick on the lower line.
- Redundant initial octave commands are collapsed, and later octave commands
  that do not change the octave are removed. New note events emit octave commands
  only when they cross an octave boundary.
- Natural notes are written as `c d e f` when the active key signature does not
  require an explicit natural accidental.
- Register monitor defaults to Port 0 + 1 / Stacked Grid, two 16×16 matrices
  with Port 0 above Port 1. Side-by-side Grid and Vertical List remain optional.
- Old saved `Grid` / HOOT Big Hex preferences migrate to Stacked Grid; old
  `Vertical Grid` preferences migrate to Vertical List.
- Validation: 162 passed, 1 skipped; Xvfb smoke verified two banks (512 cells)
  and correct Port 0 / Port 1 selection. The bundled sample MML parts continue
  to round-trip with identical simulated pitches and durations.
