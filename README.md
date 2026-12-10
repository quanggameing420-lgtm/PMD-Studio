# PMD Studio

**A Python-based music development environment for PC-98 PMD / MML music production.**

PMD Studio is an experimental desktop application for creating, editing, analyzing, and playing music using the PMD Music Driver format.

It brings together an MML editing workspace, piano-roll tools, FM instrument utilities, playback monitoring, and native audio-engine integration in one application.

The project targets the Yamaha YM2608 (OPNA) sound system used in NEC PC-9801 computers and focuses on making PMD music composition and development easier to inspect and manage.

**Current development version:** v21d  
**Platform:** Windows  
**Language:** Python and C

---

## Features

### MML Workspace

- PMD MML editing workspace.
- MML lexer and document processing.
- Source formatting and layout utilities.
- Code folding and editor navigation.
- MML export utilities.
- Diagnostic and regression-testing support.

### Piano Roll and Music Editing

- Piano-roll editing interface.
- Note input and editing tools.
- Piano-roll workspace integration.
- MML-oriented music editing workflow.

### FM Instrument Tools

- FM tone editor and viewer.
- Instrument parameter inspection.
- Tone-related utilities for PMD music development.

### Playback and Audio Monitoring

- Embedded playback integration.
- Native audio-engine integration.
- Audio oscilloscope.
- Channel monitoring.
- Register monitoring and playback tracking.

### Native Audio Engine

PMD Studio includes native C components for audio-engine integration.

The repository includes:
- Native engine source code.
- Windows and MinGW build scripts.
- CMake configuration.
- Prebuilt Windows engine DLL.
- ADPCM ROM data and its generation utility.

The native implementation incorporates components from 98FMPlayer. See the third-party notices for attribution and licensing information.

---

## Project Structure

```text
PMDStudio/
│
├── bin/
│   ├── pmdstudio_engine.dll
│   ├── ym2608_adpcm_rom.bin
│   └── make_adpcm_rom.py
│
├── docs/
│   ├── ARCHITECTURE.md
│   ├── OPEN_SOURCE_RELEASE_CHECKLIST.md
│   └── UPDATE_*.md
│
├── native/
│   ├── CMakeLists.txt
│   ├── pmdstudio_engine.c
│   ├── pmdstudio_drumrom_win.c
│   ├── build_windows.bat
│   ├── build_mingw.sh
│   └── THIRD_PARTY_NOTICES.md
│
├── pmdstudio/
│   ├── cli.py
│   ├── diagnostics.py
│   ├── document.py
│   ├── embedded_player.py
│   ├── export.py
│   ├── gui.py
│   ├── lexer.py
│   ├── oscilloscope.py
│   ├── pianoedit.py
│   ├── pianoroll.py
│   ├── player.py
│   ├── registermonitor.py
│   ├── toneeditor.py
│   ├── toneviewer.py
│   └── traceview.py
│
├── tests/
│   ├── sample.mml
│   └── test_*.py
│
├── tools/
│   └── make_adpcm_rom.py
│
├── pmd_simple.py
├── requirements-player.txt
├── run_gui.py
├── README.md
├── CHANGELOG.md
└── NATIVE_REBUILD_REQUIRED.txt
```

---

## Installation

### Requirements

- Windows 10 or later.
- Python 3.
- Required Python packages.
- Windows x64 native engine for embedded playback.
- Additional playback dependencies where required.

### 1. Clone the repository

```powershell
git clone https://github.com/quanggameing420-lgtm/PMD-Studio.git
```

### 2. Enter the project directory

```powershell
cd PMD-Studio
```

### 3. Install playback dependencies

```powershell
py -3 -m pip install -r requirements-player.txt
```

### 4. Launch PMD Studio

```powershell
py -3 run_gui.py
```

---

## Native Engine

Native source files are located in `native/`.

Two build scripts are provided:

**Windows / Visual Studio**

```bat
native\build_windows.bat
```

**MinGW**

```bash
bash native/build_mingw.sh
```

Refer to `native/README.md` for build requirements and additional instructions.

**Important:** The checked-in Windows DLL may not contain all native changes documented in the latest development notes. Consult `NATIVE_REBUILD_REQUIRED.txt` before relying on the newer native seek, loop, drum restoration, and playback-state fixes.

---

## PMD Compiler Dependency

The original PMD 4.8 compiler archive is not included in this GitHub repository.

PMD Studio uses the external PMD compiler workflow for compiling PMD MML. The original 16-bit DOS compiler requires DOSBox or DOSBox-X on modern 64-bit Windows systems.

Users must obtain a legitimate copy of the compiler separately and configure its location in PMD Studio.

Please respect the original author's copyright and distribution conditions.

---

## Testing

The repository contains regression tests covering the editor, playback, piano-roll functionality, register transport, encoding, diagnostics, and workspace behavior.

Run the test suite with:

```powershell
py -3 -m pytest tests/
```

---

## Documentation

Additional technical documentation is available in `docs/`.

Some useful documents:

| Document | Description |
|---|---|
| `ARCHITECTURE.md` | Project architecture |
| `UPDATE_v20.md` | Version 20 development notes |
| `UPDATE_v20c.md` | Native and playback updates |
| `UPDATE_v20e.md` | Audio and scope settings |
| `UPDATE_v21.md` | Version 21 changes |
| `UPDATE_v21d_full_mml_workspace.md` | Full MML workspace development |
| `OPEN_SOURCE_RELEASE_CHECKLIST.md` | Repository release preparation |

See `CHANGELOG.md` for the development history.

---

## Third-Party Software and Licensing

PMD Studio incorporates or interacts with third-party software.

### 98FMPlayer

The native engine includes components derived from:

**98FMPlayer**  
Copyright (c) 2016 Takamichi Horikawa.

Source: https://github.com/myon98/98fmplayer

License: BSD 2-Clause License.

See [`native/THIRD_PARTY_NOTICES.md`](native/THIRD_PARTY_NOTICES.md).

### PMD Music Driver and Compiler

The original PMD 4.8 compiler and driver materials are copyrighted by their respective authors.

They are intentionally not redistributed in this repository. Users must obtain them separately and comply with the applicable original distribution terms.

### PMD Studio

This repository does not currently provide a project-wide open-source license. Third-party licenses apply only to their respective components.

Please do not assume that the entire project is available for unrestricted redistribution or commercial use.

---

## Development Status

PMD Studio is an actively developed experimental project.

The main development areas include:

- MML editor and workspace improvements.
- Piano-roll and music editing functionality.
- FM instrument inspection and editing.
- Playback and audio-engine integration.
- Oscilloscope and register-monitor improvements.
- PMD encoding, diagnostics, and regression testing.

Features and compatibility should be considered subject to change as development continues.

---

## Repository

**GitHub:** https://github.com/quanggameing420-lgtm/PMD-Studio

**Current source version:** v21d

---

*PMD Studio — Exploring and developing PC-98 PMD music production tools.*