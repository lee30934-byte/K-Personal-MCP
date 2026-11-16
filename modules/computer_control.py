"""
컴퓨터 제어 모듈 (Computer Control)
====================================
스크린샷, 마우스, 키보드, 창 관리 기능을 제공합니다.

도구 접두사: cc_  (computer control)

제공 도구:
  cc_screenshot         - 전체 화면 캡처
  cc_screenshot_region  - 특정 영역 캡처
  cc_mouse_move         - 마우스 이동
  cc_mouse_click        - 마우스 클릭
  cc_mouse_drag         - 버튼을 누른 채 끌어 놓기 (항상 버튼을 놓음)
  cc_mouse_position     - 현재 마우스 위치 확인
  cc_keyboard_type      - 텍스트 입력
  cc_keyboard_hotkey    - 단축키 입력 (예: ctrl+c)
  cc_screen_size        - 화면 해상도 확인
  cc_list_windows       - 열린 창 목록
  cc_focus_window       - 특정 창 활성화
"""

import base64
import io
from mcp.types import Tool, TextContent, ImageContent
from .tool_errors import ToolFailure, tool_failure
from .input_guard import input_lock, check_target, foreground_title, TARGET_WINDOW_SCHEMA

def _pattern_id(auto, name: str):
    """uiautomation 버전별 PatternId 이름 차이 흡수 (2.0.x: InvokePattern, 일부 문서: InvokePatternId)."""
    pid = getattr(auto.PatternId, name, None)
    if pid is None:
        pid = getattr(auto.PatternId, name + "Id", None)
    if pid is None:
        raise AttributeError(f"uiautomation PatternId 에 {name} 이 없습니다")
    return pid


# 안전을 위해 failsafe 활성화 (마우스를 화면 왼쪽 위 모서리로 옮기면 자동 중단)
import pyautogui
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.1  # 각 동작 사이 0.1초 대기


def get_tools() -> list[Tool]:
    """이 모듈이 제공하는 도구 목록을 반환합니다."""
    return [
        Tool(
            name="cc_screenshot",
            description="전체 화면을 캡처해서 이미지로 반환합니다. Claude가 직접 내용을 볼 수 있습니다.",
            inputSchema={
                "type": "object",
                "properties": {},
            },
        ),
        Tool(
            name="cc_screenshot_region",
            description="화면의 특정 영역만 캡처합니다. 좌측 상단 x,y와 너비, 높이를 지정합니다.",
            inputSchema={
                "type": "object",
                "properties": {
                    "x": {"type": "integer", "description": "좌측 상단 X 좌표"},
                    "y": {"type": "integer", "description": "좌측 상단 Y 좌표"},
                    "width": {"type": "integer", "description": "캡처 너비"},
                    "height": {"type": "integer", "description": "캡처 높이"},
                },
                "required": ["x", "y", "width", "height"],
            },
        ),
        Tool(
            name="cc_mouse_move",
            description="마우스를 지정한 좌표로 부드럽게 이동시킵니다.",
            inputSchema={
                "type": "object",
                "properties": {
                    "x": {"type": "integer", "description": "이동할 X 좌표"},
                    "y": {"type": "integer", "description": "이동할 Y 좌표"},
                    "duration": {"type": "number", "description": "이동 시간(초), 기본 0.3", "default": 0.3},
                },
                "required": ["x", "y"],
            },
        ),
        Tool(
            name="cc_mouse_click",
            description="지정한 좌표에서 마우스 클릭을 수행합니다. 좌표 생략 시 현재 위치에서 클릭합니다.",
            inputSchema={
                "type": "object",
                "properties": {
                    "x": {"type": "integer", "description": "클릭할 X 좌표 (선택)"},
                    "y": {"type": "integer", "description": "클릭할 Y 좌표 (선택)"},
                    "button": {"type": "string", "enum": ["left", "right", "middle"], "default": "left"},
                    "clicks": {"type": "integer", "description": "클릭 횟수", "default": 1},
                    "target_window": TARGET_WINDOW_SCHEMA,
                },
            },
        ),
        Tool(
            name="cc_mouse_drag",
            description=(
                "마우스 버튼을 누른 채 시작 좌표에서 끝 좌표로 끌어 놓습니다(파일 끌어 놓기, 슬라이더, 창 이동 등). "
                "좌표가 화면 밖이거나 대상 창이 맨 앞이 아니면 입력하지 않고 오류를 돌려줍니다. "
                "중간에 실패해도 버튼은 항상 놓습니다. 끌어 놓은 효과는 화면/UIA 로 확인해야 합니다(unverified)."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "from_x": {"type": "integer", "description": "시작 X 좌표"},
                    "from_y": {"type": "integer", "description": "시작 Y 좌표"},
                    "to_x": {"type": "integer", "description": "끝 X 좌표"},
                    "to_y": {"type": "integer", "description": "끝 Y 좌표"},
                    "button": {"type": "string", "enum": ["left", "right"], "default": "left"},
                    "duration": {"type": "number", "description": "이동 시간(초), 0.2~10, 기본 0.8", "default": 0.8},
                    "hold_before": {"type": "number", "description": "누른 뒤 움직이기 전 대기(초), 0~3, 기본 0.3", "default": 0.3},
                    "hold_after": {"type": "number", "description": "도착 후 놓기 전 대기(초), 0~3, 기본 0.5", "default": 0.5},
                    "target_window": TARGET_WINDOW_SCHEMA,
                },
                "required": ["from_x", "from_y", "to_x", "to_y"],
            },
        ),
        Tool(
            name="cc_mouse_position",
            description="현재 마우스 커서의 좌표를 반환합니다.",
            inputSchema={"type": "object", "properties": {}},
        ),
        Tool(
            name="cc_keyboard_type",
            description="지정한 텍스트를 현재 포커스에 키보드로 입력합니다(유니코드 직접 전송, 한글 가능). 입력 후 포커스 컨트롤 값으로 확인해 verified/unverified 를 돌려주고, 확인 실패 시 오류(isError)를 반환합니다.",
            inputSchema={
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "입력할 텍스트"},
                    "interval": {"type": "number", "description": "글자 사이 간격(초)", "default": 0.02},
                    "target_window": TARGET_WINDOW_SCHEMA,
                },
                "required": ["text"],
            },
        ),
        Tool(
            name="cc_keyboard_hotkey",
            description="단축키를 입력합니다. 예: ['ctrl','c'] 또는 ['win','d']",
            inputSchema={
                "type": "object",
                "properties": {
                    "keys": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "동시에 누를 키 목록. 예: ['ctrl','shift','esc']",
                    },
                    "target_window": TARGET_WINDOW_SCHEMA,
                },
                "required": ["keys"],
            },
        ),
        Tool(
            name="cc_screen_size",
            description="현재 화면의 해상도(너비, 높이)를 반환합니다.",
            inputSchema={"type": "object", "properties": {}},
        ),
        Tool(
            name="cc_list_windows",
            description="현재 열려있는 모든 창의 제목 목록을 반환합니다. (Windows 전용)",
            inputSchema={"type": "object", "properties": {}},
        ),
        Tool(
            name="cc_focus_window",
            description="제목에 특정 문자열이 포함된 창을 활성화(포커스)합니다. (Windows 전용)",
            inputSchema={
                "type": "object",
                "properties": {
                    "title_contains": {"type": "string", "description": "창 제목에 포함된 문자열"},
                },
                "required": ["title_contains"],
            },
        ),
    ]


async def handle_tool(name: str, args: dict) -> list:
    """도구 호출을 처리합니다."""
    try:
        if name == "cc_screenshot":
            return _screenshot()
        elif name == "cc_screenshot_region":
            return _screenshot(region=(args["x"], args["y"], args["width"], args["height"]))
        elif name == "cc_mouse_move":
            with input_lock():
                pyautogui.moveTo(args["x"], args["y"], duration=args.get("duration", 0.3))
            return [TextContent(type="text", text=f"마우스를 ({args['x']}, {args['y']})로 이동했습니다.")]
        elif name == "cc_mouse_click":
            x = args.get("x")
            y = args.get("y")
            button = args.get("button", "left")
            clicks = args.get("clicks", 1)
            with input_lock():
                before = check_target(args.get("target_window"))
                if x is not None and y is not None:
                    pyautogui.click(x, y, clicks=clicks, button=button)
                else:
                    pyautogui.click(clicks=clicks, button=button)
                time.sleep(0.2)
                after = foreground_title()
            return [TextContent(type="text", text=(
                f"{button} 버튼 {clicks}번 클릭 — unverified(클릭 효과는 화면/UIA 로 확인 필요). "
                f"맨 앞 창: '{before}' → '{after}'"))]
        elif name == "cc_mouse_drag":
            return _drag(args)
        elif name == "cc_mouse_position":
            x, y = pyautogui.position()
            return [TextContent(type="text", text=f"현재 마우스 위치: ({x}, {y})")]
        elif name == "cc_keyboard_type":
            with input_lock():
                fg = check_target(args.get("target_window"))
                result = _type_text(args["text"], float(args.get("interval", 0.02)))
            return result + [TextContent(type="text", text=f"맨 앞 창: '{fg}'")]
        elif name == "cc_keyboard_hotkey":
            with input_lock():
                before = check_target(args.get("target_window"))
                pyautogui.hotkey(*args["keys"])
                time.sleep(0.2)
                after = foreground_title()
            return [TextContent(type="text", text=(
                f"단축키 {'+'.join(args['keys'])} 전송 — unverified. 맨 앞 창: '{before}' → '{after}'"))]
        elif name == "cc_screen_size":
            w, h = pyautogui.size()
            return [TextContent(type="text", text=f"화면 크기: {w} x {h}")]
        elif name == "cc_list_windows":
            return _list_windows()
        elif name == "cc_focus_window":
            with input_lock():
                return _focus_window(args["title_contains"])
        else:
            raise ToolFailure(f"알 수 없는 도구: {name}")
    except Exception as e:
        raise tool_failure(e, f"오류 발생: {type(e).__name__}: {e}")


def _clamp(value, default: float, low: float, high: float) -> float:
    try:
        v = float(default if value is None else value)
    except (TypeError, ValueError):
        raise ToolFailure(f"숫자가 아닌 시간 값: {value!r}")
    return min(max(v, low), high)


def _drag(args: dict) -> list:
    """버튼을 누른 채 끌어 놓기. 검증 실패면 아무 입력도 하지 않는다. 누른 뒤에는 항상 놓는다."""
    try:
        x0, y0, x1, y1 = (int(args[k]) for k in ("from_x", "from_y", "to_x", "to_y"))
    except (KeyError, TypeError, ValueError):
        raise ToolFailure("from_x, from_y, to_x, to_y 정수 좌표가 모두 필요합니다. 입력하지 않았습니다.")
    button = args.get("button", "left")
    if button not in ("left", "right"):
        raise ToolFailure(f"지원하지 않는 버튼: {button!r}. 입력하지 않았습니다.")
    for px, py in ((x0, y0), (x1, y1)):
        if not pyautogui.onScreen(px, py):
            w, h = pyautogui.size()
            raise ToolFailure(f"좌표 ({px}, {py}) 가 화면({w}x{h}) 밖입니다. 입력하지 않았습니다.")
    duration = _clamp(args.get("duration"), 0.8, 0.2, 10.0)
    hold_before = _clamp(args.get("hold_before"), 0.3, 0.0, 3.0)
    hold_after = _clamp(args.get("hold_after"), 0.5, 0.0, 3.0)
    with input_lock():
        before = check_target(args.get("target_window"))
        pyautogui.moveTo(x0, y0, duration=0.2)
        pyautogui.mouseDown(button=button)
        try:
            time.sleep(hold_before)
            # 끌기 판정 임계값을 넘기도록 작은 첫 이동 후 목표까지 연속 이동.
            pyautogui.moveTo(x0 + (4 if x1 >= x0 else -4), y0 + (4 if y1 >= y0 else -4), duration=0.1)
            pyautogui.moveTo(x1, y1, duration=duration)
            time.sleep(hold_after)
        finally:
            pyautogui.mouseUp(button=button)
        time.sleep(0.3)
        after = foreground_title()
        end = pyautogui.position()
    return [TextContent(type="text", text=(
        f"{button} 버튼 끌어 놓기 ({x0}, {y0}) → ({x1}, {y1}), 이동 {duration:.1f}초 — unverified"
        f"(끌어 놓은 효과는 화면/UIA 로 확인 필요). 끝 위치: ({end[0]}, {end[1]}). 맨 앞 창: '{before}' → '{after}'"))]


def _screenshot(region=None) -> list:
    """스크린샷을 찍고 base64 이미지로 반환합니다."""
    img = pyautogui.screenshot(region=region)

    # 이미지 크기가 너무 크면 줄임 (Claude 컨텍스트 절약)
    max_dim = 1568
    if img.width > max_dim or img.height > max_dim:
        ratio = min(max_dim / img.width, max_dim / img.height)
        new_size = (int(img.width * ratio), int(img.height * ratio))
        img = img.resize(new_size)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    return [
        TextContent(type="text", text=f"스크린샷 캡처 완료 ({img.width}x{img.height})"),
        ImageContent(type="image", data=b64, mimeType="image/png"),
    ]


def _list_windows() -> list:
    """Windows에서 열린 창 목록을 반환합니다."""
    try:
        import pygetwindow as gw
        windows = [w.title for w in gw.getAllWindows() if w.title.strip()]
        if not windows:
            return [TextContent(type="text", text="열린 창이 없습니다.")]
        return [TextContent(type="text", text="열린 창 목록:\n" + "\n".join(f"- {t}" for t in windows))]
    except ImportError:
        raise ToolFailure("pygetwindow 패키지가 필요합니다. pip install pygetwindow 후 재시작하세요.")


def _focus_window(title_contains: str) -> list:
    """제목에 문자열이 포함된 창을 활성화합니다."""
    try:
        import pygetwindow as gw
        matches = [w for w in gw.getAllWindows() if title_contains.lower() in w.title.lower() and w.title.strip()]
        if not matches:
            raise ToolFailure(f"'{title_contains}'을(를) 포함한 창을 찾을 수 없습니다.")
        win = matches[0]
        try:
            if win.isMinimized:
                win.restore()
            win.activate()
            return [TextContent(type="text", text=f"'{win.title}' 창을 활성화했습니다.")]
        except Exception as e:
            raise tool_failure(e, f"창 활성화 중 오류: {e}")
    except ImportError:
        raise ToolFailure("pygetwindow 패키지가 필요합니다.")


# ─── 유니코드 키 입력 (한글 포함) ───────────────────────────────
# pyautogui.typewrite 는 키보드 배열에 없는 문자(한글 등)를 조용히 건너뛰면서도
# 성공 메시지를 돌려줬다. SendInput + KEYEVENTF_UNICODE 로 문자 자체를 보내
# IME/배열과 무관하게 입력하고, 주입 개수와 포커스 컨트롤 값으로 결과를 확인한다.
import ctypes
import time
from ctypes import wintypes

_INPUT_KEYBOARD = 1
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004
_VK_RETURN = 0x0D
_VK_TAB = 0x09
_ULONG_PTR = ctypes.c_size_t


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", _ULONG_PTR)]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", _ULONG_PTR)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


def _key_events(ch: str) -> list:
    """문자 1개 → (down, up) INPUT 2개. 줄바꿈/탭은 가상키로 보낸다."""
    if ch in ("\r",):
        return []
    if ch == "\n":
        vk, scan, flags = _VK_RETURN, 0, 0
    elif ch == "\t":
        vk, scan, flags = _VK_TAB, 0, 0
    else:
        vk, scan, flags = 0, ord(ch), _KEYEVENTF_UNICODE
    down = _INPUT(type=_INPUT_KEYBOARD, u=_INPUTUNION(ki=_KEYBDINPUT(vk, scan, flags, 0, 0)))
    up = _INPUT(type=_INPUT_KEYBOARD, u=_INPUTUNION(ki=_KEYBDINPUT(vk, scan, flags | _KEYEVENTF_KEYUP, 0, 0)))
    return [down, up]


def _utf16_units(text: str) -> list:
    """BMP 밖 문자(이모지 등)는 서로게이트 쌍 2개로 나눠 보낸다."""
    units = []
    for ch in text:
        cp = ord(ch)
        if cp > 0xFFFF:
            cp -= 0x10000
            units.append(chr(0xD800 + (cp >> 10)))
            units.append(chr(0xDC00 + (cp & 0x3FF)))
        else:
            units.append(ch)
    return units


def _send_unicode(text: str, interval: float) -> tuple:
    send = ctypes.windll.user32.SendInput
    send.argtypes = (wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int)
    send.restype = wintypes.UINT
    expected = injected = 0
    for unit in _utf16_units(text):
        events = _key_events(unit)
        if not events:
            continue
        arr = (_INPUT * len(events))(*events)
        expected += len(events)
        injected += send(len(events), arr, ctypes.sizeof(_INPUT))
        if interval > 0:
            time.sleep(interval)
    return expected, injected


def _focused_value():
    """포커스 컨트롤의 ValuePattern 값. 읽을 수 없으면 None."""
    try:
        import uiautomation as auto
        ctrl = auto.GetFocusedControl()
        if ctrl is None:
            return None
        vp = ctrl.GetPattern(_pattern_id(auto, "ValuePattern"))
        if not vp:
            return None
        return vp.Value
    except Exception:
        return None


def _type_text(text: str, interval: float) -> list:
    if not isinstance(text, str) or text == "":
        raise ToolFailure("text 가 비어 있습니다.")
    expected, injected = _send_unicode(text, max(0.0, interval))
    if injected != expected:
        raise ToolFailure(
            f"키 입력 주입 실패: {injected}/{expected} 이벤트만 전달됨 "
            f"(관리자 권한 창이거나 입력이 차단된 상태일 수 있음)."
        )
    time.sleep(0.15)
    value = _focused_value()
    check = text.replace("\r", "").replace("\n", "")
    if value is None:
        status = "unverified(포커스 컨트롤 값 읽기 불가)"
    elif check and check not in value.replace("\r", "").replace("\n", ""):
        raise ToolFailure(
            f"입력 확인 실패: {len(text)}글자를 보냈지만 포커스 컨트롤 값에서 찾지 못했습니다 "
            f"(현재 값 length={len(value)}). 포커스가 다른 곳에 있을 수 있습니다."
        )
    else:
        status = "verified(포커스 컨트롤 값에서 확인)"
    return [TextContent(type="text", text=f"{len(text)}글자 입력 — {status}")]
