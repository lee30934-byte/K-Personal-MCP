"""
K-Personal-MCP Server
=====================
K님의 개인 자동화 MCP 서버 메인 엔트리 파일입니다.
이 파일은 4개의 모듈을 하나로 통합해 Claude Desktop에서 사용할 수 있게 해줍니다.

구성 모듈:
  1. computer_control  - 스크린샷, 마우스, 키보드, 창 관리 (cc_*)
  2. file_manager      - 파일 검색, 이동, 폴더 모니터링 (fm_*)
  3. personal_db       - 할 일/메모/습관 저장 (SQLite, db_*)
  4. app_launcher      - 앱 실행/종료, 클립보드, 스니펫 (app_*, clip_*)
  5. uia_control       - UI Automation 트리 직접 조작 — Phase 13 (ui_*)
  6. web_automation    - Playwright 헤드리스 브라우저 — Phase 13 (web_*)

실행 방법:
  python server.py
  (보통은 Claude Desktop이 자동으로 실행시켜줍니다)
"""

import asyncio
import sys
from pathlib import Path

# K-Desktop-Agent fix (2026-05-21): 한국어 Windows + Python subprocess 의 stdout default
# encoding 이 CP949 (cp949) 라 도구 description 의 한글이 깨져 JSON-RPC 응답이 broken.
# KDA sidecar 의 JSON.parse 가 실패 → MCP 도구 0개. 영구 fix 는 server.py 자체에서
# stdout/stderr 을 UTF-8 로 reconfigure.
# Python 3.7+ 에서 작동, 구버전은 silent skip (TextIOWrapper.reconfigure 없음).
for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

# 현재 파일 위치를 Python 경로에 추가 (modules 폴더를 찾기 위함)
BASE_DIR = Path(__file__).parent
sys.path.insert(0, str(BASE_DIR))

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent, ImageContent

# 6개 모듈 import (Phase 13: uia_control, web_automation 추가)
from modules import computer_control
from modules import file_manager
from modules import personal_db
from modules import app_launcher
from modules import uia_control
from modules import web_automation

# Phase 67c (K-Desktop-Agent v0.6.2) — KDA 커스텀 도구 plugin loader.
# K-Desktop-Agent 의 Settings → "새 도구 만들기" 가 modules/kda_plugins/ 에 *.py 박음.
# 서버 시작 시 그 폴더의 모든 plugin 을 dynamic import 해서 get_tools/handle_tool 수집.
# import 실패한 plugin 은 sys.stderr 로 경고 후 skip (전체 서버를 죽이지 않음).
import importlib
import pkgutil
import traceback as _kda_traceback

_kda_plugins: list = []  # 로드된 plugin module 들 — list_tools / call_tool 에서 순회


def _load_kda_plugins() -> None:
    """modules/kda_plugins/ 의 모든 *.py 를 import 해서 get_tools/handle_tool 둘 다 가진 것만 등록."""
    try:
        from modules import kda_plugins  # 디렉토리 자체가 없으면 ImportError → 정상 skip
    except ImportError:
        return
    plugins_path = kda_plugins.__path__  # type: ignore[attr-defined]
    for finder, modname, ispkg in pkgutil.iter_modules(plugins_path):
        if ispkg or modname.startswith("_"):
            continue
        full_name = f"modules.kda_plugins.{modname}"
        try:
            mod = importlib.import_module(full_name)
            if hasattr(mod, "get_tools") and hasattr(mod, "handle_tool"):
                _kda_plugins.append(mod)
                print(f"[kda_plugins] loaded: {modname}", file=sys.stderr)
            else:
                print(
                    f"[kda_plugins] skipped {modname}: get_tools/handle_tool 누락",
                    file=sys.stderr,
                )
        except Exception as e:
            # plugin 한 개 깨져도 서버 전체는 살아있게.
            print(
                f"[kda_plugins] FAILED to load {modname}: {e}\n{_kda_traceback.format_exc()}",
                file=sys.stderr,
            )


_load_kda_plugins()


# ============================================================
# MCP 서버 인스턴스 생성
# ============================================================
server = Server("k-personal-mcp")


# ============================================================
# 모든 도구 목록 등록
# ============================================================
@server.list_tools()
async def list_tools() -> list[Tool]:
    """Claude가 사용할 수 있는 모든 도구 목록을 반환합니다."""
    tools = []
    tools.extend(computer_control.get_tools())
    tools.extend(file_manager.get_tools())
    tools.extend(personal_db.get_tools())
    tools.extend(app_launcher.get_tools())
    tools.extend(uia_control.get_tools())
    tools.extend(web_automation.get_tools())
    # KDA 커스텀 plugins — 각 plugin 의 get_tools() 결과를 모음.
    # plugin 의 get_tools 가 throw 해도 다른 plugin 은 살아남게 try/except.
    for mod in _kda_plugins:
        try:
            extras = mod.get_tools()
            if isinstance(extras, list):
                tools.extend(extras)
            else:
                print(
                    f"[kda_plugins] {mod.__name__}.get_tools() 가 list 아님 — skip",
                    file=sys.stderr,
                )
        except Exception as e:
            print(
                f"[kda_plugins] {mod.__name__}.get_tools() 실패: {e}",
                file=sys.stderr,
            )
    return tools


# ============================================================
# 도구 호출 라우팅
# ============================================================
@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list:
    """Claude가 도구를 호출하면 여기로 들어옵니다. 이름을 보고 적절한 모듈로 전달합니다."""

    # 컴퓨터 제어
    if name.startswith("cc_"):
        return await computer_control.handle_tool(name, arguments)

    # 파일 관리
    if name.startswith("fm_"):
        return await file_manager.handle_tool(name, arguments)

    # 개인 DB
    if name.startswith("db_"):
        return await personal_db.handle_tool(name, arguments)

    # 앱 런처 & 클립보드
    if name.startswith("app_") or name.startswith("clip_"):
        return await app_launcher.handle_tool(name, arguments)

    # UI Automation (Phase 13) — 백그라운드 컨트롤 조작 (마우스/키보드 안 점유)
    if name.startswith("ui_"):
        return await uia_control.handle_tool(name, arguments)

    # Web 자동화 (Phase 13) — Playwright 헤드리스 브라우저
    if name.startswith("web_"):
        return await web_automation.handle_tool(name, arguments)

    # KDA 커스텀 plugins (Phase 67c) — kda_ prefix.
    # 여러 plugin 이 같은 prefix 박을 수 있으니 순회하면서 첫 매치 반환.
    if name.startswith("kda_"):
        for mod in _kda_plugins:
            try:
                # plugin 이 자기 도구가 아니면 None 또는 빈 결과 반환하는 것이 관례.
                # 명확한 컨벤션: handle_tool 이 KeyError 나 None 반환 → 다음 plugin 시도.
                result = await mod.handle_tool(name, arguments)
                if result is None:
                    continue
                return result
            except KeyError:
                continue
            except Exception as e:
                return [TextContent(
                    type="text",
                    text=f"plugin {mod.__name__} 도구 '{name}' 실행 실패: {e}",
                )]
        return [TextContent(type="text", text=f"등록된 plugin 중 '{name}' 핸들러 없음")]

    return [TextContent(type="text", text=f"알 수 없는 도구입니다: {name}")]


# ============================================================
# 메인 실행 함수
# ============================================================
async def main():
    """MCP 서버 메인 루프. stdio를 통해 Claude Desktop과 통신합니다."""
    # 서버 시작 전 DB 초기화
    personal_db.init_db()

    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


if __name__ == "__main__":
    asyncio.run(main())
