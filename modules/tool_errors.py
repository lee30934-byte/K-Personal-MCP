"""도구 실패를 MCP 표준 실패 신호(isError=true)로 돌려주기 위한 공용 예외.

handle_tool 이 실패를 평범한 텍스트로 return 하면 엔진(Claude/Codex)은 성공으로 받아들인다.
실패 경로는 ToolFailure 를 raise 하고, MCP SDK 의 call_tool 래퍼가 이를
CallToolResult(isError=True, content=[메시지]) 로 변환한다.
"""


class ToolFailure(Exception):
    """사람이 읽을 메시지를 그대로 담는 도구 실패."""


def tool_failure(err: BaseException, message: str) -> ToolFailure:
    """except 블록용: 이미 ToolFailure 면 원래 메시지를 보존하고, 아니면 message 로 감싼다."""
    if isinstance(err, ToolFailure):
        return err
    failure = ToolFailure(message)
    failure.__cause__ = err
    return failure
