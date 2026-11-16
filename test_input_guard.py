"""
입력 가드 회귀 테스트 (2026-11-09)
=================================
마우스·키보드를 실제로 움직이지 않는 경로만 사용한다:
  - 다른 프로세스가 입력 잠금을 쥐고 있으면 cc_* 입력은 isError (입력 없음)
  - 대상 창이 맨 앞이 아니면 cc_mouse_click / cc_keyboard_type / clip_paste_at 은 isError (입력 없음)
  - 잠금 보유 프로세스가 비정상 종료해도 다음 호출이 잠금을 넘겨받는다

실행: python test_input_guard.py   (exit 0 = 전부 통과)
"""

import asyncio
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from modules import input_guard
from modules.tool_errors import ToolFailure

NO_WINDOW = "__kda_no_such_window_20261109__"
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


def hold_lock(seconds: float, release: bool = True) -> subprocess.Popen:
    code = (
        "import sys, time, ctypes; sys.path.insert(0, r'%s');"
        "from modules import input_guard as g;"
        "h = g._k32.CreateMutexW(None, False, g.MUTEX_NAME); g._k32.WaitForSingleObject(h, 0xFFFFFFFF);"
        "print('held', flush=True); time.sleep(%f);"
        "%s"
    ) % (str(ROOT), seconds, "g._k32.ReleaseMutex(h)" if release else "import os; os._exit(0)")
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "held"
    return p


def unit_checks():
    holder = hold_lock(5.0, release=False)  # 비정상 종료(해제 없이 exit)
    try:
        start = time.time()
        try:
            with input_guard.input_lock(wait_ms=500):
                got = True
        except ToolFailure as e:
            got = False
            msg = str(e)
        check("보유 중이면 짧은 대기 후 실패", got is False and time.time() - start < 2.5, locals().get("msg", ""))
        holder.wait(timeout=15)
        with input_guard.input_lock(wait_ms=2000):
            pass
        check("보유 프로세스 비정상 종료 후 잠금 넘겨받음", True)
    finally:
        if holder.poll() is None:
            holder.kill()


async def run():
    unit_checks()
    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")], cwd=str(ROOT))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            call = lambda t, a: asyncio.wait_for(session.call_tool(t, a), timeout=60)

            pos_before = text_of(await call("cc_mouse_position", {}))

            holder = hold_lock(8.0)
            try:
                r = await call("cc_keyboard_type", {"text": "x", "target_window": NO_WINDOW})
                check("다른 프로세스 잠금 중 입력 → isError", r.isError is True and "사용 중" in text_of(r), text_of(r))
            finally:
                holder.kill(); holder.wait(timeout=10)

            r = await call("cc_mouse_click", {"x": 5, "y": 5, "target_window": NO_WINDOW})
            check("대상 창 불일치 클릭 → isError", r.isError is True and "입력하지 않았습니다" in text_of(r), text_of(r))
            r = await call("cc_keyboard_type", {"text": "x", "target_window": NO_WINDOW})
            check("대상 창 불일치 타이핑 → isError", r.isError is True and "입력하지 않았습니다" in text_of(r), text_of(r))
            r = await call("cc_keyboard_hotkey", {"keys": ["shift"], "target_window": NO_WINDOW})
            check("대상 창 불일치 단축키 → isError", r.isError is True and "입력하지 않았습니다" in text_of(r), text_of(r))
            r = await call("clip_paste_at", {"text": "x", "target_window": NO_WINDOW})
            check("대상 창 불일치 붙여넣기 → isError", r.isError is True and "입력하지 않았습니다" in text_of(r), text_of(r))

            r = await call("cc_mouse_drag", {"from_x": 5, "from_y": 5, "to_x": 30, "to_y": 30, "target_window": NO_WINDOW})
            check("대상 창 불일치 끌기 → isError", r.isError is True and "입력하지 않았습니다" in text_of(r), text_of(r))
            r = await call("cc_mouse_drag", {"from_x": 5, "from_y": 5, "to_x": 99999, "to_y": 99999})
            check("화면 밖 끌기 → isError", r.isError is True and "화면" in text_of(r) and "입력하지 않았습니다" in text_of(r), text_of(r))

            pos_after = text_of(await call("cc_mouse_position", {}))
            check("거부된 클릭·끌기는 마우스를 움직이지 않음", pos_before == pos_after, f"{pos_before} → {pos_after}")

            tools = {t.name: t for t in (await session.list_tools()).tools}
            for name in ("cc_mouse_click", "cc_mouse_drag", "cc_keyboard_type", "cc_keyboard_hotkey", "clip_paste_at"):
                check(f"{name} 스키마에 target_window", "target_window" in tools[name].inputSchema.get("properties", {}))
    print(f"\n결과: {_pass} 통과 / {_fail} 실패")
    return _fail


if __name__ == "__main__":
    sys.exit(1 if asyncio.run(run()) else 0)
