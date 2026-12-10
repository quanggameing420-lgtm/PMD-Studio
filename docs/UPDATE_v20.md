# PMD Studio v20 — Transport, compiled cache and tone editor

## Transport controls

- Added large bottom-row **Play**, **Pause/Resume** and **Stop** controls beside the
  main seek slider, elapsed/total time and bar/beat/loop display.
- Stop now pauses and seeks the loaded driver back to clock zero. It keeps the
  output stream open so the next Play does not need to recreate the audio stream.
- Seeking uses the existing native Timer-B replay API; it replays the loaded
  compiled song silently from the start to the requested clock, then flushes
  queued audio. The slider displays the current loop-relative position and maps
  it back to the absolute driver clock when seeking, so seeking during a repeat
  stays in the current loop iteration. Long songs can take longer to seek
  because the engine does not use saved emulator snapshots.
- The top-row shortcuts remain available: F5 Play, F7 Pause/Resume and F9 Compile.

## Precompiled output cache

- Pressing **Play** now uses a content-addressed cache by default. When the
  current editor buffer, MC.EXE binary, MC options, selected DOS runner and
  referenced short-name companion assets match a successful previous build,
  PMD Studio opens the cached `.M` / `.M2` and skips MC.EXE.
- Cache files are stored under `.pmdstudio-cache/<source-stem>/<fingerprint>/`
  beside the project. A manifest validates the fingerprint and output files.
  Failed or incomplete builds are never cached.
- Changes to MML text, compiler binary, options, DOS runner binary or referenced
  `.FF` / include assets produce a different fingerprint and trigger a rebuild.
- The option **Reuse precompiled output when source is unchanged** is available
  in Settings. When disabled, Play runs the normal compiler path. F9/manual
  Compile also remains an explicit fresh compile path.
- Deleting `.pmdstudio-cache` is safe; the next Play simply compiles again.
- The normal safety rule is unchanged: Play/Compile writes `NAME_edit.mml`
  beside the real source. The original file is overwritten only by explicit
  Save (Ctrl+S), with overwrite confirmation.

This is analogous to `.pyc` as a build cache, but the cached artifact is the
actual MC-generated PMD `.M` / `.M2` file, not Python bytecode.

## Tone editor workspace

- Replaced the single-purpose tone viewer tab with a nested **Tone editor**
  workspace containing **Live voices** and **Instrument editor** pages.
- The instrument editor follows the upstream YM2608 Tone Editor's parameter
  organization: tone bank/list, tone number, algorithm, feedback, four operator
  rows, parameter limits, and text import/export flow.
- Supported PMD text fields: AR, DR, SR, RR, SL, TL, KS, ML, DT and AM/AMS
  enable, plus algorithm and feedback. It can read definitions from the current
  MML buffer, open an MML/text file, capture a live FM voice from the existing
  native register-derived viewer, copy/export a tone definition, and update or
  insert the selected tone into the current MML buffer.
- Existing zero-padded definitions such as `@ 023` are replaced in place, with
  surrounding MML preserved. The updated MML buffer is still compiled through
  the normal Play/cache path.
- This is a fresh Tkinter implementation inspired by the upstream parameter
  workflow; it does not copy or embed the upstream application's GPL source or
  audio engine. Binary `.FF` bank import/export, other third-party tone formats,
  interactive keyboard audition and direct live register writes are not part
  of this update. These can be considered for a later native instrument API.

## Register view

- The existing **Colorized YM2608 register table** setting remains available in
  Settings. It can also be toggled directly in the Register view. The preference
  is persisted and applies to docked and undocked views.

## Validation

- `python -m compileall -q pmd_simple.py pmdstudio tests`: passed.
- `pytest -q`: 113 passed, 1 skipped.
- Tkinter GUI smoke test under Xvfb: main window, all five notebook tabs,
  bottom transport, and Settings dialog created and closed successfully.
- The included Windows x64 DLL is present and its export table contains the
  existing `pmdstudio_seek_clock`, `pmdstudio_get_register_snapshot` and
  `pmdstudio_get_pan_state` functions. The native ABI did not need to change for
  this update. Actual audio playback/seek behavior still needs an on-device
  Windows test with the user's audio device and PMD files.
