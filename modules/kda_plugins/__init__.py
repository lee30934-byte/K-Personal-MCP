# KDA custom plugins package
#
# 이 디렉토리의 *.py 파일들은 K-Desktop-Agent 의 Settings UI ("새 도구 만들기") 가
# 자동으로 박는 K 의 커스텀 MCP 도구들입니다. server.py 의 plugin loader 가 이 폴더를
# 스캔해서 자동 import + 도구 등록 (kda_ prefix 강제).
#
# K 가 직접 .py 파일을 박아도 작동 — 단, 파일명은 kda_ 로 시작해야 하며 모듈은 다음을 export:
#
#   from mcp.types import Tool, TextContent
#
#   def get_tools() -> list[Tool]:
#       return [Tool(name="kda_my_tool", description="...", inputSchema={...})]
#
#   async def handle_tool(name: str, arguments: dict) -> list:
#       if name == "kda_my_tool":
#           return [TextContent(type="text", text=f"received: {arguments}")]
#       return [TextContent(type="text", text=f"unknown: {name}")]
#
# server.py 의 loader 가 위 두 함수를 발견하면 등록합니다.
