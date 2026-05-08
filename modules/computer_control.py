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
                },
            },
        ),
        Tool(
            name="cc_mouse_position",
            description="현재 마우스 커서의 좌표를 반환합니다.",
            inputSchema={"type": "object", "properties": {}},
        ),
        Tool(
            name="cc_keyboard_type",
            description="지정한 텍스트를 키보드로 입력합니다. 한글도 가능합니다 (단, 클립보드 붙여넣기 방식이 더 안정적).",
            inputSchema={
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "입력할 텍스트"},
                    "interval": {"type": "number", "description": "글자 사이 간격(초)", "default": 0.02},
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
            pyautogui.moveTo(args["x"], args["y"], duration=args.get("duration", 0.3))
            return [TextContent(type="text", text=f"마우스를 ({args['x']}, {args['y']})로 이동했습니다.")]
        elif name == "cc_mouse_click":
            x = args.get("x")
            y = args.get("y")
            button = args.get("button", "left")
            clicks = args.get("clicks", 1)
            if x is not None and y is not None:
                pyautogui.click(x, y, clicks=clicks, button=button)
            else:
                pyautogui.click(clicks=clicks, button=button)
            return [TextContent(type="text", text=f"{button} 버튼을 {clicks}번 클릭했습니다.")]
        elif name == "cc_mouse_position":
            x, y = pyautogui.position()
            return [TextContent(type="text", text=f"현재 마우스 위치: ({x}, {y})")]
        elif name == "cc_keyboard_type":
            pyautogui.typewrite(args["text"], interval=args.get("interval", 0.02))
            return [TextContent(type="text", text=f"{len(args['text'])}글자를 입력했습니다.")]
        elif name == "cc_keyboard_hotkey":
            pyautogui.hotkey(*args["keys"])
            return [TextContent(type="text", text=f"단축키 {'+'.join(args['keys'])} 실행 완료.")]
        elif name == "cc_screen_size":
            w, h = pyautogui.size()
            return [TextContent(type="text", text=f"화면 크기: {w} x {h}")]
        elif name == "cc_list_windows":
            return _list_windows()
        elif name == "cc_focus_window":
            return _focus_window(args["title_contains"])
        else:
            return [TextContent(type="text", text=f"알 수 없는 도구: {name}")]
    except Exception as e:
        return [TextContent(type="text", text=f"오류 발생: {type(e).__name__}: {e}")]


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
        return [TextContent(type="text", text="pygetwindow 패키지가 필요합니다. pip install pygetwindow 후 재시작하세요.")]


def _focus_window(title_contains: str) -> list:
    """제목에 문자열이 포함된 창을 활성화합니다."""
    try:
        import pygetwindow as gw
        matches = [w for w in gw.getAllWindows() if title_contains.lower() in w.title.lower() and w.title.strip()]
        if not matches:
            return [TextContent(type="text", text=f"'{title_contains}'을(를) 포함한 창을 찾을 수 없습니다.")]
        win = matches[0]
        try:
            if win.isMinimized:
                win.restore()
            win.activate()
            return [TextContent(type="text", text=f"'{win.title}' 창을 활성화했습니다.")]
        except Exception as e:
            return [TextContent(type="text", text=f"창 활성화 중 오류: {e}")]
    except ImportError:
        return [TextContent(type="text", text="pygetwindow 패키지가 필요합니다.")]
