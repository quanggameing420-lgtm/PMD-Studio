/*
 * PMD Studio native player ABI adapter for upstream 98FMPlayer.
 * Upstream sources are fetched by CMake and compiled into this DLL.
 * The audio callback calls pmdstudio_render(); the oscilloscope reads the
 * nine libopna oscillo waveforms plus level meters for rhythm and ADPCM sources.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <stddef.h>

#include "common/fmplayer_common.h"
#include "common/fmplayer_drumrom.h"
#include "common/fmplayer_file.h"
#include "fmdriver/fmdriver.h"
#include "fmdriver/ppz8.h"
#include "libopna/opna.h"
#include "libopna/opnatimer.h"
#include "oscillo/oscillo.h"
#include "tonedata/tonedata.h"

#define PMDSTUDIO_WAVEFORM_CHANNELS 9
#define PMDSTUDIO_SCOPE_SAMPLES 1024
#define PMDSTUDIO_SCOPE_VIEW_SAMPLES 1024

typedef struct pmdstudio_engine {
  struct opna opna;
  struct opna_timer timer;
  struct ppz8 ppz8;
  struct fmdriver_work work;
  struct fmplayer_file *file;
  uint8_t adpcm_ram[OPNA_ADPCM_RAM_SIZE];
  struct oscillodata osc[LIBOPNA_OSCILLO_TRACK_COUNT];
  /* Last byte written to each YM2608 register bank plus a write sequence counter. */
  uint8_t registers[2][256];
  uint32_t register_seq[2][256];
  uint32_t register_write_seq;
  wchar_t *path;               /* remembered so seeks can reload a pristine driver */
  /* 98FMPlayer 'config dialog' options, re-applied after every chip reset */
  int cfg_fm_hires_env;
  int cfg_fm_hires_sin;
  int cfg_ssg_ymf288;
  uint32_t cfg_ssg_mix;        /* 0x10000 = PC-9801-86 equivalent */
  int cfg_ppz8_interp;         /* enum ppz8_interp: 0 none, 1 linear, 2 sinc */
  int loop_enabled;
  int stop_after_mix;
  CRITICAL_SECTION guard;
  int paused;
  char error[256];
} pmdstudio_engine;

/* Intercept the same driver callback used by 98FMPlayer. Forward every write to
   the real libopna timer first, then retain a snapshot for the GUI inspector. */
static void pmdstudio_opna_writereg(struct fmdriver_work *work, unsigned addr, unsigned data) {
  if (!work) return;
  struct opna_timer *timer = (struct opna_timer *)work->opna;
  pmdstudio_engine *e = (pmdstudio_engine *)((char *)work - offsetof(pmdstudio_engine, work));
  opna_timer_writereg(timer, addr, data);
  unsigned port = (addr >> 8) & 1u;
  unsigned reg = addr & 0xffu;
  e->registers[port][reg] = (uint8_t)(data & 0xffu);
  e->register_seq[port][reg] = ++e->register_write_seq;
}

/* Upstream 98FMPlayer normally points the OPNA timer callback directly at
   struct fmdriver_work. Wrap it so Loop-off can stop cleanly at the real
   whole-song boundary without changing the PMD driver itself. */
static void pmdstudio_opna_int_cb(void *userptr) {
  pmdstudio_engine *e = (pmdstudio_engine *)userptr;
  if (!e) return;
  uint32_t before = e->work.timerb_cnt_loop;
  if (e->work.driver_opna_interrupt) {
    e->work.driver_opna_interrupt(&e->work);
  }
  uint32_t after = e->work.timerb_cnt_loop;
  if (!e->loop_enabled && before > 0 && after < before) {
    /* The PMD handler has crossed its loop boundary. Preserve an end-position
       for the UI, stop the driver, then clear the chip at the end of this mix. */
    if (e->work.loop_timerb_cnt) e->work.timerb_cnt_loop = e->work.loop_timerb_cnt;
    e->work.playing = false;
    e->stop_after_mix = 1;
  }
}

static void pmdstudio_install_register_hook(pmdstudio_engine *e) {
  if (!e) return;
  e->work.opna_writereg = pmdstudio_opna_writereg;
  opna_timer_set_int_callback(&e->timer, pmdstudio_opna_int_cb, e);
}

static void set_error(pmdstudio_engine *e, const char *message) {
  if (!e) return;
  strncpy(e->error, message ? message : "unknown engine error", sizeof(e->error) - 1);
  e->error[sizeof(e->error) - 1] = 0;
}

static int pmdstudio_reload_pristine(struct pmdstudio_engine *e);

static void pmdstudio_apply_engine_config(pmdstudio_engine *e) {
  opna_fm_set_hires_env(&e->opna.fm, e->cfg_fm_hires_env != 0);
  opna_fm_set_hires_sin(&e->opna.fm, e->cfg_fm_hires_sin != 0);
  opna_ssg_set_mix(&e->opna.ssg, e->cfg_ssg_mix);
  opna_ssg_set_ymf288(&e->opna.ssg, &e->opna.resampler, e->cfg_ssg_ymf288 != 0);
  ppz8_set_interpolation(&e->ppz8, (enum ppz8_interp)e->cfg_ppz8_interp);
}

__declspec(dllexport) void *__cdecl pmdstudio_create(void) {
  pmdstudio_engine *e = (pmdstudio_engine *)calloc(1, sizeof(*e));
  if (!e) return NULL;
  InitializeCriticalSection(&e->guard);
  e->cfg_ssg_mix = 0x10000u;
  e->cfg_ppz8_interp = PPZ8_INTERP_SINC;
  fmplayer_init_work_opna(&e->work, &e->ppz8, &e->opna, &e->timer, e->adpcm_ram);
  pmdstudio_install_register_hook(e);
  pmdstudio_apply_engine_config(e);
  e->paused = 1;
  e->loop_enabled = 1;
  e->work.paused = true;
  set_error(e, "");
  return e;
}

__declspec(dllexport) void __cdecl pmdstudio_destroy(void *handle) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e) return;
  EnterCriticalSection(&e->guard);
  if (e->file) {
    fmplayer_file_free(e->file);
    e->file = NULL;
  }
  free(e->path);
  LeaveCriticalSection(&e->guard);
  DeleteCriticalSection(&e->guard);
  free(e);
}

__declspec(dllexport) int __cdecl pmdstudio_open(void *handle, const wchar_t *path) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e || !path || !path[0]) return -1;
  EnterCriticalSection(&e->guard);
  if (e->file) {
    fmplayer_file_free(e->file);
    e->file = NULL;
  }
  enum fmplayer_file_error error = FMPLAYER_FILE_ERR_OK;
  e->file = fmplayer_file_alloc(path, &error);
  if (!e->file) {
    set_error(e, fmplayer_file_strerror(error));
    LeaveCriticalSection(&e->guard);
    return -2;
  }
  free(e->path);
  e->path = _wcsdup(path);
  e->stop_after_mix = 0;
  pmdstudio_reload_pristine(e);
  memset(e->osc, 0, sizeof(e->osc));
  e->paused = 0;
  e->work.paused = false;
  set_error(e, "");
  LeaveCriticalSection(&e->guard);
  return 0;
}

__declspec(dllexport) int __cdecl pmdstudio_render(void *handle, int16_t *stereo, unsigned frames) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e || !stereo) return -1;
  EnterCriticalSection(&e->guard);
  if (!e->file || e->paused || !e->work.playing) {
    memset(stereo, 0, sizeof(int16_t) * frames * 2);
    LeaveCriticalSection(&e->guard);
    return (int)frames;
  }
  memset(stereo, 0, sizeof(int16_t) * frames * 2); /* libopna mixes (adds) into the buffer */
  opna_timer_mix_oscillo(&e->timer, stereo, frames, e->osc);
  if (e->stop_after_mix) {
    opna_reset(&e->opna);
    memset(e->osc, 0, sizeof(e->osc));
    e->stop_after_mix = 0;
    memset(stereo, 0, sizeof(int16_t) * frames * 2);
  }
  LeaveCriticalSection(&e->guard);
  return (int)frames;
}

__declspec(dllexport) int __cdecl pmdstudio_get_scope(void *handle, unsigned channel,
                                                       int16_t *dest, unsigned count) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e || !dest || channel >= PMDSTUDIO_WAVEFORM_CHANNELS || count == 0) return -1;
  if (count > PMDSTUDIO_SCOPE_SAMPLES) count = PMDSTUDIO_SCOPE_SAMPLES;
  EnterCriticalSection(&e->guard);
  const struct oscillodata *src = &e->osc[channel];
  /* Mirrors 98FMPlayer's original oscilloscope sampling window. count=256 -> every 4th
     sample (the classic view); count=1024 -> every sample (detail view). */
  unsigned skip = PMDSTUDIO_SCOPE_VIEW_SAMPLES / count;
  if (skip < 1) skip = 1;
  int start = OSCILLO_SAMPLE_COUNT - PMDSTUDIO_SCOPE_VIEW_SAMPLES;
  start -= (int)(src->offset >> OSCILLO_OFFSET_SHIFT);
  if (start < 0) start = 0;
  for (unsigned i = 0; i < count; ++i) {
    unsigned at = (unsigned)start + i * skip;
    if (at >= OSCILLO_SAMPLE_COUNT) at = OSCILLO_SAMPLE_COUNT - 1;
    dest[i] = src->buf[at];
  }
  LeaveCriticalSection(&e->guard);
  return (int)count;
}

/* Apply a libopna channel mute mask. Bit assignments are the upstream
   LIBOPNA_CHAN_* values: FM1-6, SSG1-3, six ADPCM-A rhythm voices, ADPCM-B. */
__declspec(dllexport) void __cdecl pmdstudio_set_channel_mask(void *handle, unsigned mask) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e) return;
  EnterCriticalSection(&e->guard);
  opna_set_mask(&e->opna, mask & 0xffffu);
  LeaveCriticalSection(&e->guard);
}

__declspec(dllexport) unsigned __cdecl pmdstudio_get_channel_mask(void *handle) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e) return 0;
  EnterCriticalSection(&e->guard);
  unsigned mask = opna_get_mask(&e->opna);
  LeaveCriticalSection(&e->guard);
  return mask;
}

__declspec(dllexport) void __cdecl pmdstudio_set_paused(void *handle, int paused) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e) return;
  EnterCriticalSection(&e->guard);
  e->paused = !!paused;
  e->work.paused = !!paused;
  LeaveCriticalSection(&e->guard);
}

__declspec(dllexport) int __cdecl pmdstudio_is_playing(void *handle) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e) return 0;
  EnterCriticalSection(&e->guard);
  int playing = (e->file != NULL) && !!e->work.playing && !e->paused;
  LeaveCriticalSection(&e->guard);
  return playing;
}

__declspec(dllexport) unsigned __cdecl pmdstudio_get_level(void *handle, unsigned channel) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e || channel >= 7) return 0;
  EnterCriticalSection(&e->guard);
  unsigned level;
  if (channel < 6) {
    level = leveldata_read(&e->opna.drum.drums[channel].leveldata);
  } else {
    level = leveldata_read(&e->opna.adpcm.leveldata);
  }
  LeaveCriticalSection(&e->guard);
  return level;
}

__declspec(dllexport) int __cdecl pmdstudio_drum_rom_loaded(void) {
  return fmplayer_drum_loaded() ? 1 : 0;
}

/* Apply the already-loaded YM2608 ADPCM-A rhythm ROM to this engine instance.
   This is also used when the user selects the ROM after the DLL was initialized. */
__declspec(dllexport) int __cdecl pmdstudio_apply_drum_rom(void *handle) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e) return 0;
  EnterCriticalSection(&e->guard);
  int ok = fmplayer_drum_rom_load(&e->opna.drum) ? 1 : 0;
  LeaveCriticalSection(&e->guard);
  return ok;
}

/* out[0] = a PMD J-part PPC sample was requested; out[1] = requested sample missing/invalid.
   This is separate from the YM2608 rhythm ROM used by the six ADPCM-A drum voices. */
__declspec(dllexport) int __cdecl pmdstudio_get_pcm_status(void *handle, int *out) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e || !out) return -1;
  EnterCriticalSection(&e->guard);
  out[0] = 0;
  out[1] = 0;
  if (e->file && e->file->type == FMPLAYER_FILE_TYPE_PMD) {
    out[0] = e->file->driver.pmd.ppcfile[0] != 0;
    out[1] = out[0] && e->file->pmd_ppc_err;
  }
  LeaveCriticalSection(&e->guard);
  return 0;
}

__declspec(dllexport) const char *__cdecl pmdstudio_last_error(void *handle) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  return e ? e->error : "invalid native engine handle";
}

/* Song position in driver clocks (one clock = one timer-B interrupt = 1/96 of a whole
   note at the default Zenlen). clk counts since start, clk_loop restarts on each loop. */
__declspec(dllexport) int __cdecl pmdstudio_get_position(void *handle, uint32_t *clk,
                                                         uint32_t *clk_loop, uint32_t *loop_cnt) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e) return -1;
  EnterCriticalSection(&e->guard);
  if (clk) *clk = e->work.timerb_cnt;
  if (clk_loop) *clk_loop = e->work.timerb_cnt_loop;
  if (loop_cnt) *loop_cnt = e->work.loop_cnt;
  int playing = e->file != NULL && e->work.playing;
  LeaveCriticalSection(&e->guard);
  return playing;
}

__declspec(dllexport) uint32_t __cdecl pmdstudio_get_loop_length(void *handle) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e) return 0;
  EnterCriticalSection(&e->guard);
  uint32_t length = e->work.loop_timerb_cnt;
  LeaveCriticalSection(&e->guard);
  return length;
}

__declspec(dllexport) void __cdecl pmdstudio_set_loop_enabled(void *handle, int enabled) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e) return;
  EnterCriticalSection(&e->guard);
  e->loop_enabled = enabled ? 1 : 0;
  LeaveCriticalSection(&e->guard);
}

/* Driver track status: out[0..5] = playing, key, tonenum, volume, gate, ticks_left.
   track: 0-2 FM1-3, 6-8 FM4-6, 9-11 SSG1-3 (fmdriver track numbering). */
__declspec(dllexport) int __cdecl pmdstudio_get_track(void *handle, unsigned track, int *out) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e || !out || track >= FMDRIVER_TRACK_NUM) return -1;
  EnterCriticalSection(&e->guard);
  const struct fmdriver_track_status *t = &e->work.track_status[track];
  out[0] = t->playing; out[1] = t->key; out[2] = t->tonenum;
  out[3] = t->volume; out[4] = t->gate; out[5] = t->ticks_left;
  LeaveCriticalSection(&e->guard);
  return 0;
}

extern bool pmdstudio_drum_rom_load_path(const wchar_t *path);
/* Load ym2608_adpcm_rom.bin from an explicit path (call before pmdstudio_open). */
__declspec(dllexport) int __cdecl pmdstudio_set_drum_rom_path(const wchar_t *path) {
  return (path && pmdstudio_drum_rom_load_path(path)) ? 1 : 0;
}

/* Current FM voice of FM channel 0-5 as MML text, rebuilt from the live OPNA registers
   (the same routine 98FMPlayer's Tone Viewer uses). format: 0 PMD, 1 FMP, 2 VOPM. */
__declspec(dllexport) int __cdecl pmdstudio_get_tone_text(void *handle, int format, int normalize,
                                                          unsigned channel, char *buf, unsigned size) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e || !buf || size < FMPLAYER_TONEDATA_STR_SIZE || channel >= 6 || format < 0 || format > 2) return -1;
  struct fmplayer_tonedata td;
  EnterCriticalSection(&e->guard);
  tonedata_from_opna(&td, &e->opna);
  LeaveCriticalSection(&e->guard);
  if (normalize) tonedata_ch_normalize_tl(&td.ch[channel]);
  tonedata_ch_string((enum fmplayer_tonedata_format)format, buf, &td.ch[channel], 0);
  buf[size - 1] = 0;
  return (int)strlen(buf);
}

/* Copy one 256-address register bank and its last-write sequence numbers.
   The GUI uses sequence changes to highlight recently written registers. */
__declspec(dllexport) int __cdecl pmdstudio_get_register_snapshot(void *handle, unsigned port,
                                                                    uint8_t *values, uint32_t *sequence,
                                                                    unsigned count) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e || port > 1 || !values || count == 0) return -1;
  if (count > 256) count = 256;
  EnterCriticalSection(&e->guard);
  memcpy(values, e->registers[port], count);
  if (sequence) memcpy(sequence, e->register_seq[port], count * sizeof(uint32_t));
  LeaveCriticalSection(&e->guard);
  return (int)count;
}

/* Pan flags for FM channel 0..5: bit 0 = left, bit 1 = right. */
__declspec(dllexport) int __cdecl pmdstudio_get_pan_state(void *handle, unsigned channel) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e || channel >= 6) return -1;
  EnterCriticalSection(&e->guard);
  int pan = (e->opna.fm.lselect[channel] ? 1 : 0) | (e->opna.fm.rselect[channel] ? 2 : 0);
  LeaveCriticalSection(&e->guard);
  return pan;
}

/* Loop-relative deterministic seeking. timerb_cnt is monotonic, but PMD resets
   timerb_cnt_loop at each whole-song loop. Seeking is therefore keyed by the
   loop counter plus the clock within that loop, never by subtracting two clocks. */
__declspec(dllexport) int __cdecl pmdstudio_seek_position(void *handle, uint32_t target_loop,
                                                          uint32_t target_loop_clock,
                                                          uint32_t *reached_absolute,
                                                          uint32_t *reached_loop_clock,
                                                          uint32_t *reached_loop) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e || !e->file) return -1;
  EnterCriticalSection(&e->guard);
  int was_paused = e->paused;
  int was_loop_enabled = e->loop_enabled;
  /* Rebuild complete chip + driver state from the beginning. Temporarily allow
     loop traversal even when the user has Loop disabled, then restore the mode. */
  e->loop_enabled = 1;
  e->stop_after_mix = 0;
  pmdstudio_reload_pristine(e);
  /* PMD's first pass is loop_cnt == 0; keep that value instead of
     coercing it to 1 (which skips the first pass during a seek). */
  e->paused = 0;
  e->work.paused = false;
  /* Small chunks limit seek overshoot while still advancing every chip and
     driver command through the normal emulator path. */
  int16_t scratch[32 * 2];
  unsigned long guard = 0;
  while (e->work.playing && guard++ < 8000000UL) {
    uint32_t current_loop = e->work.loop_cnt;
    uint32_t current_clock = e->work.timerb_cnt_loop;
    if (current_loop > target_loop ||
        (current_loop == target_loop && current_clock >= target_loop_clock)) break;
    memset(scratch, 0, sizeof(scratch));
    opna_timer_mix(&e->timer, scratch, 32);
  }
  uint32_t actual_abs = e->work.timerb_cnt;
  uint32_t actual_loop_clock = e->work.timerb_cnt_loop;
  uint32_t actual_loop = e->work.loop_cnt;
  e->loop_enabled = was_loop_enabled;
  e->paused = was_paused;
  e->work.paused = was_paused ? true : false;
  if (reached_absolute) *reached_absolute = actual_abs;
  if (reached_loop_clock) *reached_loop_clock = actual_loop_clock;
  if (reached_loop) *reached_loop = actual_loop;
  int ok = (actual_loop == target_loop && actual_loop_clock >= target_loop_clock) ||
           (actual_loop > target_loop);
  LeaveCriticalSection(&e->guard);
  return ok ? 0 : 1;
}

/* Compatibility API: monotonic absolute timer-B clock. */
/* fmplayer_file keeps the live driver state INSIDE the file object, so re-running
   fmplayer_file_load() on a file that has already been played starts from the stale
   per-part state (octave, tone, volume, loop pointers, rhythm kit...). Seeking therefore
   reads the song again to get a pristine driver, exactly like the first open. */
static int pmdstudio_reload_pristine(pmdstudio_engine *e) {
  unsigned mask = opna_get_mask(&e->opna);
  struct fmplayer_file *fresh = NULL;
  if (e->path) {
    enum fmplayer_file_error error = FMPLAYER_FILE_ERR_OK;
    fresh = fmplayer_file_alloc(e->path, &error);
  }
  memset(e->adpcm_ram, 0, sizeof(e->adpcm_ram));
  fmplayer_init_work_opna(&e->work, &e->ppz8, &e->opna, &e->timer, e->adpcm_ram);
  /* Re-attach the globally loaded YM2608 rhythm ROM to the rebuilt OPNA. */
  fmplayer_drum_rom_load(&e->opna.drum);
  pmdstudio_install_register_hook(e);
  pmdstudio_apply_engine_config(e);
  opna_set_mask(&e->opna, mask);
  memset(e->osc, 0, sizeof(e->osc));
  memset(e->registers, 0, sizeof(e->registers));
  memset(e->register_seq, 0, sizeof(e->register_seq));
  e->register_write_seq = 0;
  if (fresh) {
    fmplayer_file_load(&e->work, fresh, 1);
    fmplayer_file_free(e->file);
    e->file = fresh;
  } else {
    fmplayer_file_load(&e->work, e->file, 1);   /* fallback: old behaviour */
  }
  return fresh ? 0 : 1;
}

__declspec(dllexport) int __cdecl pmdstudio_seek_clock(void *handle, uint32_t target, uint32_t *reached) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e || !e->file) return -1;
  EnterCriticalSection(&e->guard);
  int was_paused = e->paused;
  pmdstudio_reload_pristine(e);
  e->paused = 0;
  e->work.paused = false;
  int16_t scratch[512];
  unsigned long guard = 0;
  while (e->work.playing && e->work.timerb_cnt < target && guard++ < 2000000UL) {
    memset(scratch, 0, sizeof(scratch));
    opna_timer_mix(&e->timer, scratch, 256);
  }
  uint32_t actual = e->work.timerb_cnt;
  e->paused = was_paused;
  e->work.paused = was_paused ? true : false;
  if (reached) *reached = actual;
  LeaveCriticalSection(&e->guard);
  return (e->work.playing || actual >= target) ? 0 : 1;
}

/* Engine options exposed by 98FMPlayer's own configuration dialog. They are remembered and
   re-applied after each reset, so seeking/reopening keeps them. */
__declspec(dllexport) int __cdecl pmdstudio_set_engine_config(void *handle, int fm_hires_env, int fm_hires_sin,
                                                               int ssg_ymf288, uint32_t ssg_mix, int ppz8_interp) {
  pmdstudio_engine *e = (pmdstudio_engine *)handle;
  if (!e) return -1;
  if (ppz8_interp < 0 || ppz8_interp > 2) ppz8_interp = PPZ8_INTERP_SINC;
  if (ssg_mix > 0x40000u) ssg_mix = 0x40000u;
  EnterCriticalSection(&e->guard);
  e->cfg_fm_hires_env = fm_hires_env ? 1 : 0;
  e->cfg_fm_hires_sin = fm_hires_sin ? 1 : 0;
  e->cfg_ssg_ymf288 = ssg_ymf288 ? 1 : 0;
  e->cfg_ssg_mix = ssg_mix;
  e->cfg_ppz8_interp = ppz8_interp;
  pmdstudio_apply_engine_config(e);
  LeaveCriticalSection(&e->guard);
  return 0;
}
