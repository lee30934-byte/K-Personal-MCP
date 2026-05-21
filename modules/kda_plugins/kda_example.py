"""
KDA 예제 plugin
================
이 파일은 K-Desktop-Agent 의 Settings → "MCP 도구" → "새 도구 만들기" 가 박는
커스텀 plugin 의 reference 구현입니다. K 가 새 도구 만들 때 이 파일을 그대로 복사하거나
KDA Settings 의 "예제로 시작" 버튼이 이 코드를 textarea 에 넣어 줍니다.

규칙:
  1. 파일명 = plugin 식별자, kda_ prefix 필수 (예: kda_my_tool.py)
  2. 도구 이름도 kda_ prefix (server.py 가 kda_ prefix 만 이 모듈로 라우팅)
  3. get_tools() / handle_tool(name, arguments) 두 함수 필수
  4. handle_tool 이 KeyError 던지면 다음 plugin 시도 (여러 plugin 공존 가능)
"""

from mcp.types import Tool, TextContent


def get_tools() -> list[Tool]:
    """이 plugin 이 노출하는 MCP 도구 목록."""
    return [
        Tool(
            name="kda_echo",
            description="입력한 메시지를 그대로 돌려줍니다. 커스텀 plugin 동작 확인용.",
            inputSchema={
                "type": "object",
                "properties": {
                    "message": {
                        "type": "string",
                        "description": "되돌려 받을 메시지",
                    },
                },
                "required": ["message"],
            },
        ),
    ]


async def handle_tool(name: str, arguments: dict) -> list:
    """도구 호출 핸들러. 이 plugin 의 도구가 아니면 KeyError 던지기."""
    if name == "kda_echo":
        msg = arguments.get("message", "(빈 메시지)")
        return [TextContent(type="text", text=f"echo: {msg}")]
    raise KeyError(name)
