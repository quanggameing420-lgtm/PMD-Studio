#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shlwapi.h>
#include <stdint.h>
#include <stdbool.h>
#include <wchar.h>
#include "common/fmplayer_drumrom.h"
#include "libopna/opnadrum.h"

static struct {
  char rom[OPNA_ROM_SIZE];
  bool loaded;
} g_drum;

static bool load_rom_file(const wchar_t *path) {
  HANDLE file = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ, NULL,
                            OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
  if (file == INVALID_HANDLE_VALUE) return false;
  DWORD size = GetFileSize(file, NULL);
  DWORD got = 0;
  bool ok = size == OPNA_ROM_SIZE &&
            ReadFile(file, g_drum.rom, OPNA_ROM_SIZE, &got, NULL) &&
            got == OPNA_ROM_SIZE;
  CloseHandle(file);
  return ok;
}

static void load_rom_once(void) {
  wchar_t path[MAX_PATH];
  HMODULE module = NULL;
  if (GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS |
                         GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                         (LPCWSTR)(uintptr_t)&fmplayer_drum_rom_load, &module)) {
    DWORD n = GetModuleFileNameW(module, path, MAX_PATH);
    if (n && n < MAX_PATH && PathRemoveFileSpecW(path) &&
        PathAppendW(path, L"ym2608_adpcm_rom.bin")) {
      g_drum.loaded = load_rom_file(path);
    }
  }
  /* Also allow the ROM next to the current working directory. */
  if (!g_drum.loaded) {
    g_drum.loaded = load_rom_file(L"ym2608_adpcm_rom.bin");
  }
}

bool fmplayer_drum_rom_load(struct opna_drum *drum) {
  if (!g_drum.loaded) load_rom_once();
  if (g_drum.loaded && drum) opna_drum_set_rom(drum, g_drum.rom);
  return g_drum.loaded;
}

bool fmplayer_drum_loaded(void) {
  if (!g_drum.loaded) load_rom_once();
  return g_drum.loaded;
}

bool pmdstudio_drum_rom_load_path(const wchar_t *path) {
  if (!path || !load_rom_file(path)) return false;
  g_drum.loaded = true;
  return true;
}
