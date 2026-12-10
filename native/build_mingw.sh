#!/bin/sh
# Alternative to build_windows.bat: cross-compile pmdstudio_engine.dll with MinGW-w64
# (apt install gcc-mingw-w64-x86-64). Needs the pinned 98FMPlayer source in $UPSTREAM.
#   git clone https://github.com/myon98/98fmplayer upstream && git -C upstream checkout 7105157f7c76a8286baf8f5fc30fa30c4355ee4f
set -e
N="$(cd "$(dirname "$0")" && pwd)"; U="${UPSTREAM:-$N/upstream}"
x86_64-w64-mingw32-gcc -shared -O2 -std=gnu11 -Wall -Wextra -Wno-unused-parameter \
 -DUNICODE -D_UNICODE -DWINVER=0x0601 -D_WIN32_WINNT=0x0601 -DFMPLAYER_FILE_WIN_UTF16 \
 -DLIBOPNA_ENABLE_OSCILLO -DLIBOPNA_ENABLE_LEVELDATA -I "$N/compat" -I "$U" -I "$U/tonedata" \
 "$N/pmdstudio_engine.c" "$N/pmdstudio_drumrom_win.c" \
 "$U"/common/fmplayer_file.c "$U"/common/fmplayer_file_win.c "$U"/common/fmplayer_work_opna.c \
 "$U"/tonedata/tonedata.c "$U"/fmdriver/fmdriver_common.c "$U"/fmdriver/fmdriver_pmd.c \
 "$U"/fmdriver/fmdriver_fmp.c "$U"/fmdriver/ppz8.c \
 "$U"/libopna/opna.c "$U"/libopna/opnatimer.c "$U"/libopna/opnafm.c "$U"/libopna/opnassg.c \
 "$U"/libopna/opnassg-sinc-c.c "$U"/libopna/opnadrum.c "$U"/libopna/opnaadpcm.c \
 -static -static-libgcc -lshlwapi -lwinmm -lshell32 -o "$N/../bin/pmdstudio_engine.dll"
