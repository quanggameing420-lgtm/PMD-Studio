# Open-source release checklist

This is a release-preparation checklist, not a declaration that every bundled file
is already cleared for redistribution.

- [ ] Choose and add a license for PMD Studio's own code.
- [ ] Verify the licenses and redistribution rights for MC.EXE, MS-DOS Player,
      compiler manuals, sample ROMs, WAV assets and all files under `bin/` and
      `pmdstudio/bundle/`.
- [ ] Replace composition-derived fixtures in `tests/fixtures/` with synthetic or
      explicitly licensed files unless the copyright holder permits redistribution.
- [ ] Preserve `native/THIRD_PARTY_NOTICES.md` for 98FMPlayer/libopna-related code.
- [ ] Review the YM2608 Tone Editor license before any future source-code reuse.
- [ ] Add `CONTRIBUTING.md`, supported Python versions, dependency constraints and
      reproducible Windows native-build instructions.
- [ ] Add Windows CI for Python tests and native DLL build; add Linux headless tests
      for pure Python/Tk logic where practical.
- [ ] Build and validate the DLL on a clean Windows x64 environment.
- [ ] Verify that no user songs, cache directories, settings files, logs or personal
      file paths are included in release archives.
- [ ] Publish checksums and identify the exact 98FMPlayer source revision.
