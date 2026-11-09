"""
실패 정직성 회귀 테스트 (2026-11-09)
====================================
server.py 를 실제 MCP stdio 서버로 띄워, 실패 경로가 MCP 표준 신호(isError=true)로
돌아오고 성공 경로는 isError=false 로 돌아오는지 확인한다.
화면/키보드를 실제로 움직이는 호출은 하지 않는다(창 없음·빈 입력 등 실패 경로만 사용).

실행: python test_honest_failures.py   (exit 0 = 전부 통과)
"""

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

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


def text_of(result) -> str:
    return "\n".join(getattr(c, "text", "") for c in result.content)


NO_WINDOW = "__kda_no_such_window_20261109__"

FAILURE_CASES = [
    ("알 수 없는 도구", "zz_not_a_tool", {}, "알 수 없는 도구"),
    ("UIA 창 없음 클릭", "ui_click_by_name", {"title_contains": NO_WINDOW, "name": "확인"}, "창을 찾을 수 없습니다"),
    ("UIA 창 없음 입력", "ui_set_text", {"title_contains": NO_WINDOW, "name": "x", "text": "y"}, "창을 찾을 수 없습니다"),
    ("UIA name 누락", "ui_click_by_name", {"title_contains": NO_WINDOW}, "name"),
    ("파일 경로 없음", "fm_list_directory", {"path": "C:/__kda_missing_dir_20261109__"}, "찾을 수 없습니다"),
    ("web 대상 누락", "web_click", {}, ""),
    ("창 활성화 대상 없음", "cc_focus_window", {"title_contains": NO_WINDOW}, ""),
    ("빈 키 입력", "cc_keyboard_type", {"text": ""}, "비어 있습니다"),
]

SUCCESS_CASES = [
    ("화면 크기 조회", "cc_screen_size", {}),
    ("할 일 목록 조회", "db_todo_list", {}),
]


def unit_checks():
    from modules import computer_control as cc

    units = cc._utf16_units("가A😀")
    check("UTF-16 분해: 이모지는 서로게이트 2개", len(units) == 4, repr(units))
    down, up = cc._key_events("가")
    check("한글은 KEYEVENTF_UNICODE 로 전송",
          down.u.ki.wScan == ord("가") and down.u.ki.dwFlags & cc._KEYEVENTF_UNICODE and up.u.ki.dwFlags & cc._KEYEVENTF_KEYUP)
    down, _ = cc._key_events("\n")
    check("줄바꿈은 VK_RETURN", down.u.ki.wVk == cc._VK_RETURN and not down.u.ki.dwFlags & cc._KEYEVENTF_UNICODE)
    check("CR 은 건너뜀", cc._key_events("\r") == [])


async def run():
    unit_checks()
    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")], cwd=str(ROOT))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            for label, tool, args, needle in FAILURE_CASES:
                r = await asyncio.wait_for(session.call_tool(tool, args), timeout=60)
                body = text_of(r)
                check(f"실패→isError: {label}", r.isError is True and (needle in body), f"isError={r.isError} body={body[:200]!r}")
            for label, tool, args in SUCCESS_CASES:
                r = await asyncio.wait_for(session.call_tool(tool, args), timeout=60)
                check(f"성공→isError=false: {label}", r.isError is False, f"isError={r.isError} body={text_of(r)[:200]!r}")
    print(f"\n결과: {_pass} 통과 / {_fail} 실패")
    return _fail


if __name__ == "__main__":
    sys.exit(1 if asyncio.run(run()) else 0)
