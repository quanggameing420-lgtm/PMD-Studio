cmake_minimum_required(VERSION 3.20)
project(pmdstudio_native C)

if(NOT WIN32)
  message(FATAL_ERROR "The PMD Studio embedded 98FMPlayer adapter currently targets Windows x64.")
endif()

include(FetchContent)
FetchContent_Declare(
  98fmplayer_upstream
  GIT_REPOSITORY https://github.com/myon98/98fmplayer.git
  GIT_TAG 7105157f7c76a8286baf8f5fc30fa30c4355ee4f
  GIT_SHALLOW FALSE
)
FetchContent_MakeAvailable(98fmplayer_upstream)
set(FMPLAYER ${98fmplayer_upstream_SOURCE_DIR})

add_library(pmdstudio_engine SHARED
  pmdstudio_engine.c
  pmdstudio_drumrom_win.c
  ${FMPLAYER}/common/fmplayer_file.c
  ${FMPLAYER}/common/fmplayer_file_win.c
  ${FMPLAYER}/common/fmplayer_work_opna.c
  ${FMPLAYER}/tonedata/tonedata.c
  ${FMPLAYER}/fmdriver/fmdriver_common.c
  ${FMPLAYER}/fmdriver/fmdriver_pmd.c
  ${FMPLAYER}/fmdriver/fmdriver_fmp.c
  ${FMPLAYER}/fmdriver/ppz8.c
  ${FMPLAYER}/libopna/opna.c
  ${FMPLAYER}/libopna/opnatimer.c
  ${FMPLAYER}/libopna/opnafm.c
  ${FMPLAYER}/libopna/opnassg.c
  ${FMPLAYER}/libopna/opnassg-sinc-c.c
  ${FMPLAYER}/libopna/opnadrum.c
  ${FMPLAYER}/libopna/opnaadpcm.c
)

target_include_directories(pmdstudio_engine BEFORE PRIVATE ${CMAKE_CURRENT_LIST_DIR}/compat)
target_include_directories(pmdstudio_engine PRIVATE ${FMPLAYER} ${FMPLAYER}/tonedata)
target_compile_definitions(pmdstudio_engine PRIVATE
  UNICODE _UNICODE WINVER=0x0601 _WIN32_WINNT=0x0601
  _CRT_SECURE_NO_WARNINGS _CRT_NONSTDC_NO_WARNINGS
  FMPLAYER_FILE_WIN_UTF16
  LIBOPNA_ENABLE_OSCILLO
  LIBOPNA_ENABLE_LEVELDATA
)
set_target_properties(pmdstudio_engine PROPERTIES
  C_STANDARD 11
  C_STANDARD_REQUIRED ON
  OUTPUT_NAME pmdstudio_engine
)
if(MSVC)
  target_compile_options(pmdstudio_engine PRIVATE /W3 /O2)
else()
  target_compile_options(pmdstudio_engine PRIVATE -O2 -Wall -Wextra)
endif()
target_link_libraries(pmdstudio_engine PRIVATE shlwapi winmm shell32)
