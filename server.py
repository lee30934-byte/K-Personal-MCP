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
