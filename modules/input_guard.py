"""마우스·키보드 점유 도구 공용 가드 (2026-11-09).

- 입력 잠금: Windows 이름 있는 뮤텍스(Local\\KDA-desktop-input)로 프로세스 간 직렬화.
  Claude 와 Codex 가 각각 k-personal 서버를 띄워도 동시에 마우스·키보드를 잡지 못한다.
  짧게 기다린 뒤 못 잡으면 실패(isError)로 돌려준다.
- 대상 창 확인: target_window 를 주면 입력 직전 맨 앞 창 제목에 포함되는지 확인하고,
  다르면 입력하지 않고 실패로 돌려준다.
- 결과 표기: 입력 후 맨 앞 창 제목을 함께 돌려줘 엔진이 실제 위치를 알 수 있게 한다.
"""

import ctypes
import sys
from contextlib import contextmanager
from ctypes import wintypes

from .tool_errors import ToolFailure

MUTEX_NAME = "Local\\KDA-desktop-input"
DEFAULT_WAIT_MS = 3000
_WAIT_OBJECT_0 = 0x0
_WAIT_ABANDONED = 0x80
_WAIT_TIMEOUT = 0x102

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_u32 = ctypes.WinDLL("user32", use_last_error=True)
_k32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
_k32.CreateMutexW.restype = wintypes.HANDLE
_k32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
_k32.WaitForSingleObject.restype = wintypes.DWORD
_k32.ReleaseMutex.argtypes = (wintypes.HANDLE,)
_k32.CloseHandle.argtypes = (wintypes.HANDLE,)
_u32.GetForegroundWindow.restype = wintypes.HWND
_u32.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
_u32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)


@contextmanager
def input_lock(wait_ms: int = DEFAULT_WAIT_MS):
    handle = _k32.CreateMutexW(None, False, MUTEX_NAME)
    if not handle:
        raise ToolFailure(f"입력 잠금 생성 실패 (WinError {ctypes.get_last_error()})")
    try:
        rc = _k32.WaitForSingleObject(handle, int(wait_ms))
        if rc == _WAIT_TIMEOUT:
            raise ToolFailure(
                f"다른 작업이 마우스·키보드를 사용 중입니다({wait_ms / 1000:.0f}초 대기 후 포기). 잠시 후 다시 시도하세요."
            )
        if rc == _WAIT_ABANDONED:
            print("[input_guard] 이전 보유 프로세스가 비정상 종료해 입력 잠금을 넘겨받음", file=sys.stderr)
        elif rc != _WAIT_OBJECT_0:
            raise ToolFailure(f"입력 잠금 대기 실패 rc={rc} (WinError {ctypes.get_last_error()})")
        try:
            yield
        finally:
            _k32.ReleaseMutex(handle)
    finally:
        _k32.CloseHandle(handle)


def foreground_title() -> str:
    hwnd = _u32.GetForegroundWindow()
    if not hwnd:
        return ""
    n = _u32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    _u32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def check_target(target_window) -> str:
    """target_window 가 있으면 맨 앞 창 제목에 포함되는지 확인. 맨 앞 창 제목을 돌려준다."""
    fg = foreground_title()
    if target_window:
        if str(target_window).lower() not in fg.lower():
            raise ToolFailure(
                f"맨 앞 창이 대상과 다릅니다: 대상 '{target_window}', 현재 '{fg}'. 입력하지 않았습니다. "
                f"cc_focus_window 로 대상 창을 먼저 활성화하세요."
            )
    return fg


TARGET_WINDOW_SCHEMA = {
    "type": "string",
    "description": "입력 대상 창 제목 일부. 주면 입력 직전 맨 앞 창이 이 창인지 확인하고 아니면 입력하지 않습니다(권장).",
}
