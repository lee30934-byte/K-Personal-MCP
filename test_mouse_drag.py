"""
cc_mouse_drag 단위 테스트 (2026-11-16)
=====================================
입력 라이브러리를 가짜 객체로 바꿔 실제 마우스를 움직이지 않는다.
  - 정상: 이동 → 누름 → 임계값 이동 → 목표 이동 → 놓음 순서
  - 이동 중 예외가 나도 버튼을 놓는다 (버튼이 눌린 채 남지 않음)
  - 화면 밖 좌표·잘못된 버튼·좌표 누락은 아무 입력 없이 실패
  - 시간 값은 범위로 잘림

실행: python test_mouse_drag.py   (exit 0 = 전부 통과)
"""
import asyncio
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
from modules import computer_control as cc
from modules.tool_errors import ToolFailure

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


class FakeGui:
    def __init__(self, fail_on_target=False):
        self.calls = []
        self.fail_on_target = fail_on_target

    def onScreen(self, x, y):
        return 0 <= x < 1920 and 0 <= y < 1080

    def size(self):
        return (1920, 1080)

    def position(self):
        return (100, 200)

    def moveTo(self, x, y, duration=0):
        self.calls.append(("move", x, y, round(duration, 2)))
        if self.fail_on_target and (x, y) == (100, 200):
            raise RuntimeError("boom")

    def mouseDown(self, button="left"):
        self.calls.append(("down", button))

    def mouseUp(self, button="left"):
        self.calls.append(("up", button))


def run(args, gui):
    with mock.patch.object(cc, "pyautogui", gui), mock.patch.object(cc.time, "sleep", lambda s: None), \
            mock.patch.object(cc, "check_target", lambda t: "FG"), mock.patch.object(cc, "foreground_title", lambda: "FG2"):
        return asyncio.run(cc.handle_tool("cc_mouse_drag", args))


def main():
    g = FakeGui()
    out = run({"from_x": 10, "from_y": 20, "to_x": 100, "to_y": 200, "duration": 1.5}, g)
    kinds = [c[0] for c in g.calls]
    check("정상 순서 move→down→move→move→up", kinds == ["move", "down", "move", "move", "up"], g.calls)
    check("시작·임계·목표 좌표", g.calls[0][1:3] == (10, 20) and g.calls[2][1:3] == (14, 24)
          and g.calls[3][1:4] == (100, 200, 1.5), g.calls)
    check("결과 문구 unverified + 맨 앞 창", "unverified" in out[0].text and "'FG' → 'FG2'" in out[0].text, out[0].text)

    g = FakeGui(fail_on_target=True)
    try:
        run({"from_x": 10, "from_y": 20, "to_x": 100, "to_y": 200}, g)
        raised = False
    except ToolFailure:
        raised = True
    check("이동 중 예외 → 오류로 보고", raised)
    check("이동 중 예외여도 버튼을 놓음", g.calls[-1] == ("up", "left") and ("down", "left") in g.calls, g.calls)

    for name, args in [
        ("화면 밖 시작", {"from_x": -5, "from_y": 20, "to_x": 100, "to_y": 200}),
        ("화면 밖 끝", {"from_x": 10, "from_y": 20, "to_x": 5000, "to_y": 200}),
        ("잘못된 버튼", {"from_x": 10, "from_y": 20, "to_x": 100, "to_y": 200, "button": "middle"}),
        ("좌표 누락", {"from_x": 10, "from_y": 20, "to_x": 100}),
    ]:
        g = FakeGui()
        msg = ""
        try:
            run(args, g)
            raised = False
        except ToolFailure as e:
            raised = True
            msg = str(e)
        check(f"{name} → 입력 없이 실패", raised and g.calls == [] and "입력하지 않았습니다" in msg, (g.calls, msg))

    g = FakeGui()
    run({"from_x": 10, "from_y": 20, "to_x": 100, "to_y": 200, "duration": 99, "button": "right"}, g)
    check("duration 상한 10초 + 오른쪽 버튼", g.calls[3][3] == 10.0 and g.calls[1] == ("down", "right")
          and g.calls[-1] == ("up", "right"), g.calls)

    names = [t.name for t in cc.get_tools()]
    check("도구 목록에 cc_mouse_drag", "cc_mouse_drag" in names)
    print(f"\n결과: {_pass} 통과 / {_fail} 실패")
    return _fail


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
