@echo off
setlocal
where cmake >nul 2>nul
if errorlevel 1 (
  echo CMake was not found. Install CMake or the Visual Studio CMake component.
  exit /b 1
)
where git >nul 2>nul
if errorlevel 1 (
  echo Git was not found. Install Git for Windows; CMake fetches 98FMPlayer source from GitHub.
  exit /b 1
)
echo Configuring PMD Studio's native 98FMPlayer engine (x64)...
cmake -S "%~dp0" -B "%~dp0build" -A x64
if errorlevel 1 exit /b 1
echo Building pmdstudio_engine.dll...
cmake --build "%~dp0build" --config Release --target pmdstudio_engine
if errorlevel 1 exit /b 1
echo.
echo Built: %~dp0build\Release\pmdstudio_engine.dll
echo Put ym2608_adpcm_rom.bin beside this DLL for OPNA rhythm playback.
endlocal
