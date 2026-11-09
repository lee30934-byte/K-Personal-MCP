"""
앱 런처 & 클립보드 모듈 (App Launcher & Clipboard)
====================================================
자주 쓰는 앱 실행/종료, 클립보드 조작, 개인 스니펫 관리.

도구 접두사: app_ 또는 clip_

제공 도구:
  # 앱 실행/종료
  app_launch          - 앱 실행 (이름 또는 경로)
  app_kill            - 앱 종료 (프로세스명)
  app_list_running    - 실행 중인 주요 프로세스 목록
  app_open_url        - URL을 기본 브라우저로 열기
  app_register        - 자주 쓰는 앱 별명 등록 (예: "slack" → Slack.exe 경로)
  app_list_registered - 등록된 앱 별명 목록
  app_launch_preset   - 여러 앱을 한 번에 실행 (작업 프리셋)

  # 클립보드
  clip_get            - 클립보드 내용 읽기
  clip_set            - 클립보드에 텍스트 쓰기
  clip_paste_at       - 클립보드 내용을 특정 창에 붙여넣기

  # 스니펫 (자주 쓰는 텍스트 저장)
  clip_snippet_add    - 스니펫 저장
  clip_snippet_get    - 스니펫 꺼내기
  clip_snippet_list   - 스니펫 목록
"""

import json
import os
import subprocess
import webbrowser
from pathlib import Path

from mcp.types import Tool, TextContent
from .tool_errors import ToolFailure, tool_failure
from .input_guard import input_lock, check_target, foreground_title, TARGET_WINDOW_SCHEMA

CONFIG_PATH = Path(__file__).parent.parent / "data" / "app_config.json"


def _load_config():
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {"apps": {}, "presets": {}, "snippets": {}}
    return {"apps": {}, "presets": {}, "snippets": {}}


def _save_config(cfg):
    CONFIG_PATH.parent.mkdir(exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


def get_tools() -> list[Tool]:
    return [
        Tool(name="app_launch", description="앱을 실행합니다. 등록된 별명 또는 실행파일 경로를 넣습니다.",
             inputSchema={"type": "object", "properties": {
                 "target": {"type": "string", "description": "앱 별명(예: slack) 또는 경로(예: C:\\\\Program Files\\\\...\\\\app.exe)"},
             }, "required": ["target"]}),
        Tool(name="app_kill", description="이름이 일치하는 프로세스를 종료합니다. 예: notepad.exe",
             inputSchema={"type": "object", "properties": {
                 "process_name": {"type": "string"},
             }, "required": ["process_name"]}),
        Tool(name="app_list_running", description="실행 중인 주요 프로세스 목록을 보여줍니다.",
             inputSchema={"type": "object", "properties": {
                 "limit": {"type": "integer", "default": 30},
             }}),
        Tool(name="app_open_url", description="URL을 기본 브라우저로 엽니다.",
             inputSchema={"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}),
        Tool(name="app_register", description="앱 별명을 등록합니다. 한 번 등록하면 이후 별명으로 실행 가능.",
             inputSchema={"type": "object", "properties": {
                 "alias": {"type": "string", "description": "별명 (예: slack, chrome)"},
                 "path": {"type": "string", "description": "실행 파일 전체 경로"},
             }, "required": ["alias", "path"]}),
        Tool(name="app_list_registered", description="등록된 앱 별명 목록을 보여줍니다.",
             inputSchema={"type": "object", "properties": {}}),
        Tool(name="app_launch_preset", description=(
                "여러 앱을 한 번에 실행하는 프리셋을 실행합니다. "
                "프리셋을 처음 만들 때는 apps 목록을 주면 저장됩니다."
             ),
             inputSchema={"type": "object", "properties": {
                 "name": {"type": "string", "description": "프리셋 이름 (예: morning, focus)"},
                 "apps": {"type": "array", "items": {"type": "string"},
                          "description": "프리셋 생성/수정 시 앱 별명/경로 목록"},
             }, "required": ["name"]}),

        # 클립보드
        Tool(name="clip_get", description="현재 클립보드에 있는 텍스트를 읽어옵니다.",
             inputSchema={"type": "object", "properties": {}}),
        Tool(name="clip_set", description="클립보드에 텍스트를 설정합니다.",
             inputSchema={"type": "object", "properties": {
                 "text": {"type": "string"},
             }, "required": ["text"]}),
        Tool(name="clip_paste_at", description=(
                "텍스트를 클립보드에 설정하고 Ctrl+V로 붙여넣기합니다. "
                "한글 입력 시 키보드 타이핑보다 안정적입니다."
             ),
             inputSchema={"type": "object", "properties": {
                 "text": {"type": "string"},
                 "target_window": TARGET_WINDOW_SCHEMA,
             }, "required": ["text"]}),

        # 스니펫
        Tool(name="clip_snippet_add", description="자주 쓰는 텍스트를 스니펫으로 저장합니다.",
             inputSchema={"type": "object", "properties": {
                 "key": {"type": "string"},
                 "text": {"type": "string"},
             }, "required": ["key", "text"]}),
        Tool(name="clip_snippet_get", description="저장된 스니펫을 클립보드에 복사합니다.",
             inputSchema={"type": "object", "properties": {
                 "key": {"type": "string"},
             }, "required": ["key"]}),
        Tool(name="clip_snippet_list", description="저장된 모든 스니펫 키 목록을 보여줍니다.",
             inputSchema={"type": "object", "properties": {}}),
    ]


async def handle_tool(name: str, args: dict) -> list:
    try:
        if name == "app_launch":
            return _launch(args["target"])
        elif name == "app_kill":
            return _kill(args["process_name"])
        elif name == "app_list_running":
            return _list_running(args.get("limit", 30))
        elif name == "app_open_url":
            webbrowser.open(args["url"])
            return [TextContent(type="text", text=f"URL 열림: {args['url']}")]
        elif name == "app_register":
            cfg = _load_config()
            cfg["apps"][args["alias"]] = args["path"]
            _save_config(cfg)
            return [TextContent(type="text", text=f"'{args['alias']}' 별명을 등록했습니다: {args['path']}")]
        elif name == "app_list_registered":
            cfg = _load_config()
            if not cfg["apps"]:
                return [TextContent(type="text", text="등록된 앱이 없습니다. app_register로 추가하세요.")]
            lines = [f"  {a} → {p}" for a, p in cfg["apps"].items()]
            return [TextContent(type="text", text="등록된 앱:\n" + "\n".join(lines))]
        elif name == "app_launch_preset":
            return _launch_preset(args["name"], args.get("apps"))
        elif name == "clip_get":
            return _clip_get()
        elif name == "clip_set":
            return _clip_set(args["text"])
        elif name == "clip_paste_at":
            return _clip_paste(args["text"], args.get("target_window"))
        elif name == "clip_snippet_add":
            cfg = _load_config()
            cfg["snippets"][args["key"]] = args["text"]
            _save_config(cfg)
            return [TextContent(type="text", text=f"스니펫 '{args['key']}' 저장 완료.")]
        elif name == "clip_snippet_get":
            cfg = _load_config()
            snippet = cfg["snippets"].get(args["key"])
            if not snippet:
                raise ToolFailure(f"스니펫 '{args['key']}'를 찾을 수 없습니다.")
            import pyperclip
            pyperclip.copy(snippet)
            return [TextContent(type="text", text=f"스니펫 '{args['key']}'를 클립보드에 복사했습니다.")]
        elif name == "clip_snippet_list":
            cfg = _load_config()
            if not cfg["snippets"]:
                return [TextContent(type="text", text="저장된 스니펫이 없습니다.")]
            lines = [f"  {k}: {v[:40]}..." if len(v) > 40 else f"  {k}: {v}" for k, v in cfg["snippets"].items()]
            return [TextContent(type="text", text="저장된 스니펫:\n" + "\n".join(lines))]
        else:
            raise ToolFailure(f"알 수 없는 도구: {name}")
    except Exception as e:
        raise tool_failure(e, f"오류 발생: {type(e).__name__}: {e}")


def _launch(target: str) -> list:
    cfg = _load_config()
    path = cfg["apps"].get(target, target)

    try:
        if os.path.exists(path):
            os.startfile(path)
        else:
            # 별명이 아니고 파일도 없으면 shell에서 시도 (예: "notepad")
            subprocess.Popen(target, shell=True)
        return [TextContent(type="text", text=f"실행: {target}")]
    except Exception as e:
        raise tool_failure(e, f"실행 실패: {e}")


def _kill(process_name: str) -> list:
    try:
        if not process_name.lower().endswith(".exe"):
            process_name += ".exe"
        result = subprocess.run(
            ["taskkill", "/F", "/IM", process_name],
            capture_output=True, text=True
        )
        if result.returncode == 0:
            return [TextContent(type="text", text=f"{process_name} 종료 완료.")]
        raise ToolFailure(f"종료 실패: {result.stderr or result.stdout}")
    except Exception as e:
        raise tool_failure(e, f"오류: {e}")


def _list_running(limit: int) -> list:
    try:
        import psutil
        procs = []
        for p in psutil.process_iter(['pid', 'name', 'memory_info']):
            try:
                mem_mb = p.info['memory_info'].rss / (1024 * 1024)
                procs.append((mem_mb, p.info['name'], p.info['pid']))
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        procs.sort(reverse=True)
        procs = procs[:limit]
        lines = [f"  {n} (PID {pid}) - {mem:.0f} MB" for mem, n, pid in procs]
        return [TextContent(type="text", text=f"실행 중 프로세스 (메모리 순, 상위 {limit}):\n" + "\n".join(lines))]
    except ImportError:
        raise ToolFailure("psutil 패키지가 필요합니다. pip install psutil")


def _launch_preset(name: str, apps: list | None) -> list:
    cfg = _load_config()

    # apps 파라미터가 있으면 저장/업데이트
    if apps:
        cfg["presets"][name] = apps
        _save_config(cfg)

    preset = cfg["presets"].get(name)
    if not preset:
        raise ToolFailure(f"프리셋 '{name}'이 없습니다. apps 파라미터와 함께 다시 호출해 등록하세요.")

    results = []
    for app in preset:
        path = cfg["apps"].get(app, app)
        try:
            if os.path.exists(path):
                os.startfile(path)
            else:
                subprocess.Popen(app, shell=True)
            results.append(f"  ✓ {app}")
        except Exception as e:
            results.append(f"  ✗ {app} ({e})")

    return [TextContent(type="text", text=f"프리셋 '{name}' 실행:\n" + "\n".join(results))]


def _clip_get() -> list:
    try:
        import pyperclip
        text = pyperclip.paste()
        if not text:
            return [TextContent(type="text", text="(클립보드가 비어있거나 텍스트가 아닙니다)")]
        preview = text[:500] + ("..." if len(text) > 500 else "")
        return [TextContent(type="text", text=f"클립보드 내용 ({len(text)}자):\n{preview}")]
    except ImportError:
        raise ToolFailure("pyperclip 패키지가 필요합니다.")


def _clip_set(text: str) -> list:
    try:
        import pyperclip
        pyperclip.copy(text)
        return [TextContent(type="text", text=f"클립보드에 {len(text)}자 설정 완료.")]
    except ImportError:
        raise ToolFailure("pyperclip 패키지가 필요합니다.")


def _clip_paste(text: str, target_window=None) -> list:
    try:
        import pyperclip
        import pyautogui
        import time
        with input_lock():
            fg = check_target(target_window)
            pyperclip.copy(text)
            time.sleep(0.1)
            pyautogui.hotkey('ctrl', 'v')
        return [TextContent(type="text", text=(
            f"{len(text)}자 붙여넣기 전송 — unverified. 맨 앞 창: '{fg}'"))]
    except ImportError:
        raise ToolFailure("pyperclip과 pyautogui가 필요합니다.")
