# PMD Studio v20e — Audio settings, scope mixer and register layout

## Audio settings

The Settings dialog now groups configuration for the embedded 98FMPlayer-derived engine:

- PortAudio output device, with the host API shown in the device label.
- Low/high PortAudio latency preference.
- Render chunk size (256–8192 frames) and render-ahead buffer (0.10–1.00 s).
- Master output volume.
- Optional explicit `pmdstudio_engine.dll` path; blank selects the newest compatible DLL found in the application folders.
- Optional standalone `98fmplayer.exe` path, used by **Launch 98FMPlayer**. The standalone player is launched separately; drag the compiled `.M`/`.M2` file into its window to load it.
- YM2608 rhythm ROM path.

The embedded OPNA renderer still uses its engine-defined 55,467 Hz rate; the settings alter output device and buffering rather than changing the emulated chip clock/sample rate. The standalone `98fmplayer.exe` keeps its own configuration and is not remote-controlled by the embedded player's output settings. Its upstream Windows usage documentation describes loading songs by drag-and-drop, so PMD Studio launches the executable without assuming it accepts a filename command-line argument.

A device index of zero is retained as device zero rather than being mistaken for the system-default device.

## Oscilloscope and waveform

- Waveform traces and the oscilloscope are kept together in the **Waveform + Oscilloscope** tab. The combined-view toggle controls the waveform/piano-roll overlay.
- Each FM/SSG channel has independent **SOLO** and **MUTE** controls in its oscilloscope card. These use the same mixer state and channel mask as the left channel list.
- Waveform and level-meter rows retain independent **Check all / Uncheck all** visibility controls. Visibility toggles do not mute audio.
- Existing per-channel trace colors, panning indicators, note grid and channel focus behavior are retained.

## Register monitor

- The layout selector now offers **Grid** and **Vertical Grid**; the HOOT Big Hex layout option is removed.
- Choose **Port 0 + 1** with **Vertical Grid** to show two tall address/value/register-name columns side by side, one per YM2608 port.
- Existing Port 0-only and Port 1-only modes remain available.
- Older saved layout values are migrated: `Vertical` becomes `Vertical Grid`; `HOOT Big Hex` falls back to `Grid`.
- Color highlighting, freeze, register selection, write-flash feedback, 30/60/90 FPS refresh and undock/redock behavior remain supported.

## Compile warnings

When a user accepts a compile preflight or non-fatal document warning, PMD Studio stores a fingerprint of the warning type, exact MML editor text and warning list. The same warning dialog is suppressed for an unchanged source and unchanged warning set, including after restarting the application. Editing the source or changing the warning set produces a new fingerprint and the dialog can appear again. The preference is stored in `~/.pmdstudio.json` as accepted warning hashes.

## Validation

- `python -m py_compile pmd_simple.py pmdstudio/*.py` passed.
- Pytest: **141 passed, 1 skipped**.
- Tkinter startup smoke test under Xvfb passed; the settings dialog constructed successfully and the integrated waveform/oscilloscope and register-monitor widgets were created.
- The PortAudio device-index-zero selection edge case is covered by a regression test.
- Vertical Grid + combined Port 0 + 1 mapping and legacy layout migration are covered by tests.

This update changes Python/Tkinter UI and controller code only; no native C ABI change or DLL rebuild is required for these features. Real audio-device behavior still depends on the local PortAudio backend, NumPy, sounddevice and a compatible PMD Studio engine DLL.

The separate PySide6 frontend (`run_gui.py`) is not the primary integrated player/scope UI and is not updated with these Tkinter-specific controls in this release.
