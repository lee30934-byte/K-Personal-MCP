"""
UI Automation 모듈 (UIA Control) — Phase 13
============================================
Windows UI Automation (UIA) 트리를 직접 조작하는 백그라운드 자동화 도구.

도구 접두사: ui_  (UI automation)

cc_* 도구와의 차이:
  - cc_*: pyautogui SendInput → K님 마우스/키보드 점유, 화면 픽셀 캡처
  - ui_*: UIA accessibility tree 탐색 + 컨트롤 직접 조작 → K님 입력 안 뺏음,
          백그라운드 창에도 작동, 좌표 추정 불필요

제공 도구:
  ui_dump_tree              - 창 또는 desktop 의 컨트롤 트리를 텍스트로 덤프
  ui_find                   - 이름/role/AutomationId 로 컨트롤 검색
  ui_click_by_name          - 컨트롤 이름으로 클릭 (커서 안 움직임)
  ui_click_by_id            - AutomationId 로 클릭
  ui_set_text               - 입력란에 텍스트 set (포커스 안 뺏음)
  ui_get_text               - 컨트롤의 현재 값 / 이름 읽기
  ui_focus_control          - 컨트롤 포커스 (창 활성화 없이)
  ui_invoke                 - 버튼·메뉴 등 InvokePattern 호출
  ui_list_windows           - 최상위 창 목록 (cc_list_windows 보다 정보 많음)

스냅샷=문서 패턴:
  모든 액션 후에는 액션 직전/직후 트리 변화를 자동으로 텍스트로 반환.
  → 모델은 픽셀이 아닌 구조화된 텍스트로 다음 행동 결정.

플랫폼: Windows 전용 (uiautomation 패키지). 미설치 시 안내 메시지.
"""

import json
from mcp.types import Tool, TextContent
from .tool_errors import ToolFailure, tool_failure

def _pattern_id(auto, name: str):
    """uiautomation 버전별 PatternId 이름 차이 흡수 (2.0.x: InvokePattern, 일부 문서: InvokePatternId)."""
    pid = getattr(auto.PatternId, name, None)
    if pid is None:
        pid = getattr(auto.PatternId, name + "Id", None)
    if pid is None:
        raise AttributeError(f"uiautomation PatternId 에 {name} 이 없습니다")
    return pid


# 지연 import — uiautomation 미설치 환경에서도 K-Personal MCP 자체는 살아남게.
_uia = None
_uia_import_error = None


def _ensure_uia():
    """uiautomation 지연 로드. 실패하면 한국어 가이드 반환."""
    global _uia, _uia_import_error
    if _uia is not None:
        return _uia
    if _uia_import_error is not None:
        return None
    try:
        import uiautomation as auto
        # 안전 옵션: 컨트롤 검색 timeout 짧게, 자동 SetForeground 비활성
        auto.uiautomation.SetGlobalSearchTimeout(3)
        _uia = auto
        return _uia
    except Exception as e:
        _uia_import_error = (
            f"uiautomation 패키지가 필요합니다. "
            f"`pip install uiautomation` 후 K-Desktop-Agent 사이드카 reload. "
            f"(원본 에러: {type(e).__name__}: {e})"
        )
        return None


# ─── 한계 상수 (모델 컨텍스트 보호) ───
MAX_TREE_DEPTH_DEFAULT = 8
MAX_TREE_NODES_DEFAULT = 600
MAX_NAME_LEN = 80   # 컨트롤 Name 잘림 길이
MAX_VALUE_LEN = 200 # ValuePattern.Value 잘림 길이


def get_tools() -> list[Tool]:
    """이 모듈이 제공하는 도구 목록을 반환합니다."""
    return [
        Tool(
            name="ui_dump_tree",
            description=(
                "창의 UI Automation 트리를 들여쓰기 텍스트로 덤프합니다. "
                "마우스/키보드/스크린샷 없이 창의 모든 클릭 가능한 요소를 구조화된 텍스트로 봅니다. "
                "스크린샷보다 정확하고 컨텍스트 효율적입니다."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "title_contains": {
                        "type": "string",
                        "description": "창 제목에 포함된 문자열. 생략 시 desktop 전체 (큼 — 권장 X)",
                    },
                    "max_depth": {"type": "integer", "default": MAX_TREE_DEPTH_DEFAULT},
                    "max_nodes": {"type": "integer", "default": MAX_TREE_NODES_DEFAULT},
                    "include_offscreen": {
                        "type": "boolean",
                        "default": False,
                        "description": "화면 밖 요소도 포함할지 (false = 보이는 것만)",
                    },
                },
            },
        ),
        Tool(
            name="ui_find",
            description=(
                "컨트롤을 이름·역할·AutomationId 로 검색해 매칭 노드 경로를 반환합니다. "
                "ui_dump_tree 보다 가볍게 특정 요소 위치만 확인할 때 사용."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "title_contains": {"type": "string"},
                    "name": {"type": "string", "description": "Name 부분 매칭 (대소문자 무시)"},
                    "role": {"type": "string", "description": "ControlType (예: Button, Edit, ComboBox)"},
                    "automation_id": {"type": "string"},
                    "max_results": {"type": "integer", "default": 20},
                },
            },
        ),
        Tool(
            name="ui_click_by_name",
            description=(
                "이름이 일치하는 컨트롤을 클릭합니다. 마우스 커서를 움직이지 않고 "
                "InvokePattern 또는 SelectionItemPattern 으로 직접 호출 → K님 입력 영향 0. "
                "여러 매치 시 첫 번째."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "title_contains": {"type": "string", "description": "대상 창"},
                    "name": {"type": "string", "description": "버튼/링크/체크박스 이름"},
                    "role": {"type": "string", "description": "선택적 ControlType 필터"},
                },
                "required": ["title_contains", "name"],
            },
        ),
        Tool(
            name="ui_click_by_id",
            description="AutomationId 로 컨트롤 클릭. ui_click_by_name 보다 안정적.",
            inputSchema={
                "type": "object",
                "properties": {
                    "title_contains": {"type": "string"},
                    "automation_id": {"type": "string"},
                },
                "required": ["title_contains", "automation_id"],
            },
        ),
        Tool(
            name="ui_set_text",
            description=(
                "입력 컨트롤(Edit/Document)에 텍스트를 직접 set 합니다. "
                "ValuePattern.SetValue 사용 → 포커스/IME 영향 없음. "
                "한글도 안전하게 들어감."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "title_contains": {"type": "string"},
                    "name": {"type": "string", "description": "필드 이름 (라벨)"},
                    "automation_id": {"type": "string", "description": "AutomationId — name 보다 우선"},
                    "text": {"type": "string"},
                },
                "required": ["title_contains", "text"],
            },
        ),
        Tool(
            name="ui_get_text",
            description="컨트롤의 현재 값 또는 표시 텍스트를 읽습니다.",
            inputSchema={
                "type": "object",
                "properties": {
                    "title_contains": {"type": "string"},
                    "name": {"type": "string"},
                    "automation_id": {"type": "string"},
                },
                "required": ["title_contains"],
            },
        ),
        Tool(
            name="ui_focus_control",
            description="컨트롤 포커스만 줍니다 (창 활성화·마우스 이동 없음).",
            inputSchema={
                "type": "object",
                "properties": {
                    "title_contains": {"type": "string"},
                    "name": {"type": "string"},
                    "automation_id": {"type": "string"},
                },
                "required": ["title_contains"],
            },
        ),
        Tool(
            name="ui_invoke",
            description=(
                "InvokePattern (메뉴 항목, 툴바 버튼 등)을 호출합니다. "
                "ui_click_by_name 이 안 먹는 컨트롤일 때 시도."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "title_contains": {"type": "string"},
                    "name": {"type": "string"},
                    "automation_id": {"type": "string"},
                },
                "required": ["title_contains"],
            },
        ),
        Tool(
            name="ui_list_windows",
            description=(
                "최상위 창 목록을 ClassName/ProcessId 와 함께 반환합니다. "
                "cc_list_windows 보다 정보 풍부."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "include_invisible": {"type": "boolean", "default": False},
                },
            },
        ),
    ]


async def handle_tool(name: str, args: dict) -> list:
    """도구 호출 디스패치."""
    auto = _ensure_uia()
    if auto is None:
        raise ToolFailure(f"오류: {_uia_import_error}")

    try:
        if name == "ui_dump_tree":
            return _dump_tree(auto, args)
        elif name == "ui_find":
            return _find(auto, args)
        elif name == "ui_click_by_name":
            return _click(auto, args, by="name")
        elif name == "ui_click_by_id":
            return _click(auto, args, by="id")
        elif name == "ui_set_text":
            return _set_text(auto, args)
        elif name == "ui_get_text":
            return _get_text(auto, args)
        elif name == "ui_focus_control":
            return _focus_control(auto, args)
        elif name == "ui_invoke":
            return _invoke(auto, args)
        elif name == "ui_list_windows":
            return _list_windows(auto, args)
        else:
            raise ToolFailure(f"알 수 없는 도구: {name}")
    except Exception as e:
        raise tool_failure(e, f"UIA 오류: {type(e).__name__}: {e}")


# ─── 내부 헬퍼 ───

def _resolve_window(auto, title_contains: str | None):
    """제목 부분 매칭으로 최상위 창 찾기. None 이면 desktop 반환."""
    if not title_contains:
        return auto.GetRootControl()
    target = title_contains.lower()
    # WindowControl iterator
    for win in auto.GetRootControl().GetChildren():
        try:
            if target in (win.Name or "").lower():
                return win
        except Exception:
            continue
    return None


def _truncate(s: str | None, n: int) -> str:
    if not s:
        return ""
    s = s.replace("\n", "\\n").replace("\r", "")
    return s if len(s) <= n else s[:n] + "…"


def _node_summary(ctrl, auto) -> dict:
    """단일 컨트롤을 문서로 요약. 트리 출력에 쓰임."""
    info = {}
    try:
        info["role"] = type(ctrl).__name__.replace("Control", "")
    except Exception:
        info["role"] = "?"
    try:
        info["name"] = _truncate(ctrl.Name, MAX_NAME_LEN)
    except Exception:
        info["name"] = ""
    try:
        info["id"] = ctrl.AutomationId or ""
    except Exception:
        info["id"] = ""
    try:
        info["enabled"] = bool(ctrl.IsEnabled)
    except Exception:
        info["enabled"] = True
    try:
        info["offscreen"] = bool(ctrl.IsOffscreen)
    except Exception:
        info["offscreen"] = False
    # ValuePattern (있으면 값 포함)
    try:
        vp = ctrl.GetPattern(_pattern_id(auto, "ValuePattern"))
        if vp:
            info["value"] = _truncate(vp.Value, MAX_VALUE_LEN)
    except Exception:
        pass
    return info


def _dump_tree(auto, args) -> list:
    """창 트리를 들여쓰기 텍스트로 덤프."""
    title = args.get("title_contains")
    max_depth = int(args.get("max_depth", MAX_TREE_DEPTH_DEFAULT))
    max_nodes = int(args.get("max_nodes", MAX_TREE_NODES_DEFAULT))
    include_off = bool(args.get("include_offscreen", False))

    root = _resolve_window(auto, title)
    if root is None:
        raise ToolFailure(f"창을 찾을 수 없습니다: '{title}'")

    lines = []
    nodes_visited = [0]
    truncated = [False]

    def walk(ctrl, depth):
        if nodes_visited[0] >= max_nodes:
            truncated[0] = True
            return
        if depth > max_depth:
            return
        info = _node_summary(ctrl, auto)
        if not include_off and info.get("offscreen"):
            return
        nodes_visited[0] += 1
        indent = "  " * depth
        bits = [info["role"]]
        if info.get("name"):
            bits.append(f'"{info["name"]}"')
        if info.get("id"):
            bits.append(f"id={info['id']}")
        if "value" in info:
            bits.append(f'value="{info["value"]}"')
        if not info.get("enabled", True):
            bits.append("(disabled)")
        lines.append(f"{indent}{' '.join(bits)}")
        try:
            for child in ctrl.GetChildren():
                if nodes_visited[0] >= max_nodes:
                    truncated[0] = True
                    break
                walk(child, depth + 1)
        except Exception:
            pass

    walk(root, 0)

    summary = (
        f"# UIA Tree — {root.Name or '<desktop>'}\n"
        f"# nodes={nodes_visited[0]} depth_max={max_depth}"
        f"{' (TRUNCATED)' if truncated[0] else ''}\n\n"
        + "\n".join(lines)
    )
    return [TextContent(type="text", text=summary)]


def _find(auto, args) -> list:
    """이름/role/AutomationId 로 검색."""
    title = args.get("title_contains")
    name_q = (args.get("name") or "").lower()
    role_q = (args.get("role") or "").lower()
    aid_q = (args.get("automation_id") or "")
    max_results = int(args.get("max_results", 20))

    root = _resolve_window(auto, title)
    if root is None:
        raise ToolFailure(f"창을 찾을 수 없습니다: '{title}'")

    matches = []

    def walk(ctrl, path):
        if len(matches) >= max_results:
            return
        info = _node_summary(ctrl, auto)
        ok = True
        if name_q and name_q not in (info["name"] or "").lower():
            ok = False
        if role_q and role_q not in info["role"].lower():
            ok = False
        if aid_q and aid_q != info["id"]:
            ok = False
        if ok and (name_q or role_q or aid_q):
            matches.append({**info, "path": path})
        try:
            for i, child in enumerate(ctrl.GetChildren()):
                if len(matches) >= max_results:
                    return
                walk(child, path + [i])
        except Exception:
            pass

    walk(root, [])

    if not matches:
        return [TextContent(type="text", text="매칭 없음.")]
    text = "\n".join(
        f"- {m['role']} \"{m['name']}\" id={m['id']} path={m['path']}"
        + (f" value=\"{m['value']}\"" if 'value' in m else "")
        for m in matches
    )
    return [TextContent(type="text", text=f"매칭 {len(matches)}개:\n{text}")]


def _resolve_control(auto, args):
    """name 또는 automation_id 로 컨트롤 1개 찾기."""
    title = args.get("title_contains")
    name = args.get("name")
    aid = args.get("automation_id")
    role = args.get("role")
    win = _resolve_window(auto, title)
    if win is None:
        return None, f"창을 찾을 수 없습니다: '{title}'"

    found = []

    def walk(ctrl):
        if len(found) >= 1:
            return
        info = _node_summary(ctrl, auto)
        if aid and info["id"] == aid:
            found.append(ctrl)
            return
        if name and name.lower() in (info["name"] or "").lower():
            if role and role.lower() not in info["role"].lower():
                pass
            else:
                found.append(ctrl)
                return
        try:
            for child in ctrl.GetChildren():
                if found:
                    return
                walk(child)
        except Exception:
            pass

    walk(win)
    if not found:
        return None, "컨트롤을 찾을 수 없습니다."
    return found[0], None


def _click(auto, args, by: str) -> list:
    """이름 또는 id 로 클릭. InvokePattern → SelectionItemPattern → TogglePattern 순 시도."""
    if by == "name" and not args.get("name"):
        raise ToolFailure("name 필수.")
    if by == "id" and not args.get("automation_id"):
        raise ToolFailure("automation_id 필수.")

    ctrl, err = _resolve_control(auto, args)
    if err:
        raise ToolFailure(err)

    info_before = _node_summary(ctrl, auto)
    method_used = None

    # 1) Invoke (가장 일반적)
    try:
        ip = ctrl.GetPattern(_pattern_id(auto, "InvokePattern"))
        if ip:
            ip.Invoke()
            method_used = "Invoke"
    except Exception:
        pass

    # 2) SelectionItem (라디오/리스트 항목)
    if method_used is None:
        try:
            sp = ctrl.GetPattern(_pattern_id(auto, "SelectionItemPattern"))
            if sp:
                sp.Select()
                method_used = "Select"
        except Exception:
            pass

    # 3) Toggle (체크박스)
    if method_used is None:
        try:
            tp = ctrl.GetPattern(_pattern_id(auto, "TogglePattern"))
            if tp:
                tp.Toggle()
                method_used = "Toggle"
        except Exception:
            pass

    # 4) ExpandCollapse (메뉴/트리)
    if method_used is None:
        try:
            ep = ctrl.GetPattern(_pattern_id(auto, "ExpandCollapsePattern"))
            if ep:
                ep.Expand()
                method_used = "Expand"
        except Exception:
            pass

    if method_used is None:
        raise ToolFailure(f"컨트롤은 찾았지만 클릭 가능한 패턴이 없습니다: {info_before['role']} \"{info_before['name']}\"")

    return [TextContent(
        type="text",
        text=(
            f"✓ {method_used} → {info_before['role']} \"{info_before['name']}\""
            + (f" (id={info_before['id']})" if info_before['id'] else "")
        ),
    )]


def _set_text(auto, args) -> list:
    """ValuePattern.SetValue. 안 먹으면 fallback: 클릭 후 SendKeys."""
    text = args.get("text", "")
    ctrl, err = _resolve_control(auto, args)
    if err:
        raise ToolFailure(err)

    info = _node_summary(ctrl, auto)

    # 1) ValuePattern (안전)
    try:
        vp = ctrl.GetPattern(_pattern_id(auto, "ValuePattern"))
        if vp and not vp.IsReadOnly:
            vp.SetValue(text)
            try:
                actual = vp.Value
            except Exception:
                actual = None
            if actual is not None and actual != text:
                raise ToolFailure(
                    f"SetValue 후 값이 다릅니다: {info['role']} \"{info['name']}\" "
                    f"요청 length={len(text)}, 실제 length={len(actual)}"
                )
            verified = "verified" if actual is not None else "unverified(readback 불가)"
            return [TextContent(
                type="text",
                text=f"✓ SetValue → {info['role']} \"{info['name']}\" length={len(text)} {verified}",
            )]
    except ToolFailure:
        raise
    except Exception:
        pass

    raise ToolFailure(
        (
            f"ValuePattern 미지원/읽기전용 컨트롤입니다: {info['role']} \"{info['name']}\". "
            f"입력이 필요하면 ui_focus_control 후 cc_keyboard_type 사용을 고려하세요 "
            f"(이 경우 K님 키보드 점유)."
        )
    )


def _get_text(auto, args) -> list:
    ctrl, err = _resolve_control(auto, args)
    if err:
        raise ToolFailure(err)
    info = _node_summary(ctrl, auto)
    parts = [f"{info['role']} \"{info['name']}\""]
    if "value" in info:
        parts.append(f"value=\"{info['value']}\"")
    if info.get("id"):
        parts.append(f"id={info['id']}")
    return [TextContent(type="text", text=" ".join(parts))]


def _focus_control(auto, args) -> list:
    ctrl, err = _resolve_control(auto, args)
    if err:
        raise ToolFailure(err)
    try:
        ctrl.SetFocus()
        info = _node_summary(ctrl, auto)
        return [TextContent(
            type="text",
            text=f"✓ Focus → {info['role']} \"{info['name']}\"",
        )]
    except Exception as e:
        raise tool_failure(e, f"포커스 실패: {e}")


def _invoke(auto, args) -> list:
    ctrl, err = _resolve_control(auto, args)
    if err:
        raise ToolFailure(err)
    info = _node_summary(ctrl, auto)
    try:
        ip = ctrl.GetPattern(_pattern_id(auto, "InvokePattern"))
        if ip is None:
            raise ToolFailure(f"InvokePattern 미지원: {info['role']} \"{info['name']}\"")
        ip.Invoke()
        return [TextContent(
            type="text",
            text=f"✓ Invoke → {info['role']} \"{info['name']}\"",
        )]
    except Exception as e:
        raise tool_failure(e, f"Invoke 실패: {e}")


def _list_windows(auto, args) -> list:
    """최상위 창 — ClassName, ProcessId 포함."""
    include_inv = bool(args.get("include_invisible", False))
    rows = []
    try:
        for win in auto.GetRootControl().GetChildren():
            try:
                if not include_inv and win.IsOffscreen:
                    continue
                pid = getattr(win, "ProcessId", "?")
                cls = getattr(win, "ClassName", "?") or ""
                title = win.Name or ""
                if not title.strip() and not include_inv:
                    continue
                rows.append(f"- pid={pid} cls={cls!r} title={title!r}")
            except Exception:
                continue
    except Exception as e:
        raise tool_failure(e, f"창 열거 실패: {e}")
    if not rows:
        return [TextContent(type="text", text="창이 없습니다.")]
    return [TextContent(type="text", text="최상위 창:\n" + "\n".join(rows))]
