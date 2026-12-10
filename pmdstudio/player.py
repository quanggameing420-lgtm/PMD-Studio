"""Small controller for the upstream 98FMPlayer application.

98FMPlayer's Windows frontend accepts a compiled PMD file as argv[1]. It also
uses a single-instance window and accepts subsequent files through WM_COPYDATA.
This module keeps that renderer behind a small interface so a future native
libopna/fmdriver backend can replace it without changing the Qt UI.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from typing import Optional


WINDOW_CLASS = "myon_fmplayer_ym2608_win32"


def find_player(explicit: Optional[str] = None, app_dir: Optional[str] = None) -> Optional[str]:
    """Return an existing 98fmplayer executable path, or None."""
    candidates = []
    if explicit:
        candidates.append(explicit)
    for name in ("98fmplayer.exe", "98fmplayer"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    if app_dir:
        candidates.extend((
            os.path.join(app_dir, "98fmplayer.exe"),
            os.path.join(app_dir, "bundle", "98fmplayer", "98fmplayer.exe"),
        ))
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return os.path.abspath(candidate)
    return None


class PlayerBridge:
    """Launch and control 98FMPlayer without blocking the Qt event loop."""

    def __init__(self) -> None:
        self.process: Optional[subprocess.Popen] = None
        self.last_song: Optional[str] = None
        self.executable: Optional[str] = None

    def _window(self):
        if sys.platform != "win32":
            return None
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        user32.FindWindowW.restype = wintypes.HWND
        return user32.FindWindowW(WINDOW_CLASS, None)

    def start(self, executable: str, song_path: str) -> str:
        executable = os.path.abspath(executable)
        song_path = os.path.abspath(song_path)
        if not os.path.isfile(executable):
            raise FileNotFoundError(f"98FMPlayer executable not found: {executable}")
        if not os.path.isfile(song_path):
            raise FileNotFoundError(f"Compiled PMD file not found: {song_path}")
        # Passing the file on the command line is supported by the upstream
        # Win32 build. If a player instance is already open, it forwards the
        # file to that instance and exits.
        self.process = subprocess.Popen(
            [executable, song_path],
            cwd=os.path.dirname(executable) or None,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.executable = executable
        self.last_song = song_path
        return f"Opened {os.path.basename(song_path)} in 98FMPlayer"

    def pause_resume(self) -> bool:
        """Toggle playback with upstream Win32's documented F7 shortcut."""
        hwnd = self._window()
        if not hwnd:
            return False
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.SendMessageW.restype = wintypes.LRESULT
        vk_f7, wm_keydown, wm_keyup = 0x76, 0x0100, 0x0101
        user32.SendMessageW(hwnd, wm_keydown, vk_f7, 0)
        user32.SendMessageW(hwnd, wm_keyup, vk_f7, 0)
        return True

    def stop(self) -> bool:
        """Close the upstream player window, or terminate our still-starting process."""
        hwnd = self._window()
        if hwnd:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user32.PostMessageW.restype = wintypes.BOOL
            return bool(user32.PostMessageW(hwnd, 0x0010, 0, 0))  # WM_CLOSE
        if self.process and self.process.poll() is None:
            self.process.terminate()
            return True
        return False

    def is_running(self) -> bool:
        if self._window():
            return True
        return bool(self.process and self.process.poll() is None)
