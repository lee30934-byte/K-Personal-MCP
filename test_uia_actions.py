"""
UIA 실제 조작 회귀 테스트 (2026-11-09)
=====================================
최소화된 WinForms 테스트 창을 띄우고 MCP stdio 로 ui_set_text / ui_click_by_name /
ui_invoke / ui_get_text 를 실제로 실행해, 창 상태가 바뀌는지와 isError 신호를 확인한다.
UIA 패턴 호출만 쓰므로 마우스·키보드는 움직이지 않는다.

실행: python test_uia_actions.py   (exit 0 = 전부 통과)
"""

import asyncio
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent
FIXTURE = ROOT / "tests_fixtures" / "uia_fixture_form.ps1"
TITLE = "KDA-UIA-Fixture-20261109"

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

_pass = 0
_fail = 0


def check(name, cond, detail=""):
    global _pass, _fail
    if cond:
        _pass += 1
        print(f"[OK] {name}")
    else:
        _fail += 1
        print(f"[FAIL] {name} {detail}")


def text_of(r) -> str:
    return "\n".join(getattr(c, "text", "") for c in r.content)


async def call(session, tool, args):
    return await asyncio.wait_for(session.call_tool(tool, args), timeout=60)


async def wait_window(session, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        r = await call(session, "ui_list_windows", {"include_invisible": True})
        if TITLE in text_of(r):
            return True
        await asyncio.sleep(0.5)
    return False


async def run():
    proc = subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(FIXTURE),
         "-Title", TITLE, "-Seconds", "90"],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")], cwd=str(ROOT))
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                ok = await wait_window(session)
                check("테스트 창 표시", ok)
                if not ok:
                    return 1
                w = {"title_contains": TITLE}

                r = await call(session, "ui_set_text", {**w, "name": "fixtureInput", "text": "안녕 abc"})
                check("ui_set_text 성공 + verified", r.isError is False and "verified" in text_of(r), text_of(r))

                r = await call(session, "ui_get_text", {**w, "name": "fixtureInput"})
                check("ui_get_text 로 입력값 확인", "안녕 abc" in text_of(r), text_of(r))

                r = await call(session, "ui_click_by_name", {**w, "name": "fixtureButton"})
                check("ui_click_by_name 성공", r.isError is False and "✓ Invoke" in text_of(r), text_of(r))
                await asyncio.sleep(0.5)
                r = await call(session, "ui_find", {**w, "name": "fixtureStatus"})
                check("클릭 결과가 창에 반영", "clicked:안녕 abc" in text_of(r), text_of(r))

                r = await call(session, "ui_invoke", {**w, "name": "fixtureButton"})
                check("ui_invoke 성공", r.isError is False and "✓ Invoke" in text_of(r), text_of(r))

                r = await call(session, "ui_click_by_name", {**w, "name": "__no_such_control__"})
                check("없는 컨트롤 클릭 → isError", r.isError is True and "컨트롤을 찾을 수 없습니다" in text_of(r), text_of(r))

                r = await call(session, "ui_set_text", {**w, "name": "fixtureButton", "text": "x"})
                check("값 입력 불가 컨트롤 → isError", r.isError is True, f"isError={r.isError} {text_of(r)}")
    finally:
        proc.kill()
        proc.wait(timeout=10)
    print(f"\n결과: {_pass} 통과 / {_fail} 실패")
    return _fail


if __name__ == "__main__":
    sys.exit(1 if asyncio.run(run()) else 0)
