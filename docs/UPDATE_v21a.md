# PMD Studio v21a — MML line formatting and stacked register matrices

## Piano-roll MML output

When the piano roll applies an edit, supported parts are now written using two
consecutive PMD part lines:

```mml
A @000 o4 l4 V12
A     r%6 c%90 d%96 e%96
```

The upper line contains the channel ID and zero-tick setup commands, including
instrument selection, initial octave, default length, volume, key signature and
other static settings. The lower line repeats the channel ID and contains the
timed notes, rests and other events. Repeated channel IDs on consecutive lines
are already used by the bundled PMD MML examples; the app parser concatenates
part definitions in file order.

Settings that take effect later in the composition remain on the lower line at
their original tick. They are deliberately not promoted into the setup line,
because doing so would change the music.

The formatter also:

- collapses tick-zero octave commands to one absolute octave value;
- drops later octave commands when they do not actually change the octave;
- emits octave commands only when a generated note crosses an octave boundary;
- writes natural notes as `c d e f` unless the active key signature requires an
  explicit natural sign to cancel an accidental;
- retains exact `%tick` durations for generated notes and rests.

## Register monitor layout

The default register monitor view is now **Port 0 + 1 / Stacked Grid**. It draws
two separate 16×16 hexadecimal address matrices, with Port 0 above Port 1.
Selecting a cell in either matrix selects the corresponding `(port, address)`.

Other layouts remain available:

- **Side-by-side Grid** — two 16×16 matrices horizontally;
- **Vertical List** — one address/value row per register, 256 rows per port.

Old saved `Grid` and `HOOT Big Hex` layout names migrate to Stacked Grid. Old
`Vertical Grid` / `Vertical` names migrate to Vertical List.

## Validation

- `PYTHONPATH=. pytest -q`: 162 passed, 1 skipped.
- `python -m py_compile pmd_simple.py pmdstudio/*.py tests/*.py`: passed.
- Tkinter/Xvfb smoke test created both 16×16 banks (512 cells total), clicked Port
  0 address `0x00` and Port 1 address `0x00`, and verified correct port selection.
- MML round-trip tests compare simulated note events and total duration before and
after formatting.
- Additional checks against the uploaded Higan Retour and PC-98 Adventuring with
  Oneesan files preserved pitch, duration and total ticks for every part accepted
  by the current editor. Parts containing unsupported tie/legato constructs remain
  protected and are not rewritten.

The Windows MC.EXE compiler was not executed in this Linux validation environment.
The two-line part layout follows the repeated-channel-line style already present in
the bundled MML examples, but users should still perform a compile/play check on
Windows before relying on edited output in a release build.
