#ifndef PMDSTUDIO_LEVELDATA_COMPAT_H_INCLUDED
#define PMDSTUDIO_LEVELDATA_COMPAT_H_INCLUDED

/*
 * MSVC's C compiler does not currently provide complete C11 <stdatomic.h>
 * support.  98FMPlayer's leveldata API only needs a tiny spin lock, so this
 * Windows-only compatibility implementation uses InterlockedExchange.
 * The public structure fields and function names match upstream leveldata.h.
 */
#include <windows.h>
#include <stdbool.h>

struct leveldata {
  volatile LONG flag;
  unsigned level;
  bool read;
};

static inline unsigned leveldata_read(struct leveldata *data) {
  while (InterlockedExchange(&data->flag, 1) != 0) {
    SwitchToThread();
  }
  unsigned level = data->level;
  data->read = true;
  InterlockedExchange(&data->flag, 0);
  return level;
}

static inline void leveldata_update(struct leveldata *data, unsigned level) {
  while (InterlockedExchange(&data->flag, 1) != 0) {
    SwitchToThread();
  }
  if (data->read || (level > data->level)) data->level = level;
  data->read = false;
  InterlockedExchange(&data->flag, 0);
}

static inline void leveldata_init(struct leveldata *data) {
  data->level = 0;
  data->read = false;
  InterlockedExchange(&data->flag, 0);
}

#endif /* PMDSTUDIO_LEVELDATA_COMPAT_H_INCLUDED */
