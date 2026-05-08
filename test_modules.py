"""
빠른 테스트 스크립트
====================
MCP 서버를 실행하지 않고, 각 모듈이 제대로 import 되는지 확인합니다.

실행: python test_modules.py
"""

import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

print("=" * 50)
print("K-Personal-MCP 모듈 import 테스트")
print("=" * 50)

# 1. MCP 자체 확인
try:
    from mcp.server import Server
    print("[OK] mcp 패키지 설치됨")
except ImportError as e:
    print(f"[실패] mcp 패키지 없음: {e}")
    print("  → pip install mcp 실행 필요")
    sys.exit(1)

# 2. 각 모듈 확인
modules_to_test = [
    "computer_control",
    "file_manager",
    "personal_db",
    "app_launcher",
]

for mod_name in modules_to_test:
    try:
        mod = __import__(f"modules.{mod_name}", fromlist=[mod_name])
        tools = mod.get_tools()
        print(f"[OK] {mod_name}: {len(tools)}개 도구 로드됨")
    except Exception as e:
        print(f"[실패] {mod_name}: {type(e).__name__}: {e}")
        traceback.print_exc()

# 3. DB 초기화 확인
try:
    from modules import personal_db
    personal_db.init_db()
    print("[OK] SQLite DB 초기화 성공")
except Exception as e:
    print(f"[실패] DB 초기화: {e}")

print("=" * 50)
print("테스트 완료! 문제 없으면 Claude Desktop에 연결하세요.")
print("=" * 50)
