@echo off
chcp 65001 > nul
echo ============================================================
echo   K-Personal-MCP 자동 설치 스크립트
echo ============================================================
echo.

REM Python 존재 확인
python --version >nul 2>&1
if errorlevel 1 (
    echo [X] Python이 설치되어 있지 않습니다!
    echo.
    echo   다음 링크에서 Python을 먼저 설치해주세요:
    echo   https://www.python.org/downloads/
    echo.
    echo   ⚠️ 설치 시 "Add python.exe to PATH" 체크박스를 꼭 선택하세요!
    echo.
    pause
    exit /b 1
)

echo [1/3] Python 버전 확인 중...
python --version
echo.

echo [2/3] 필요 패키지 설치 중... (1~2분 소요)
echo.
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

if errorlevel 1 (
    echo.
    echo [X] 패키지 설치 실패!
    echo   인터넷 연결을 확인하거나 관리자 권한으로 다시 시도해주세요.
    pause
    exit /b 1
)

echo.
echo [3/3] 모듈 테스트 중...
echo.
python test_modules.py

if errorlevel 1 (
    echo.
    echo [X] 모듈 테스트 실패!
    echo   위 메시지를 확인해주세요.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   ✅ 설치 완료!
echo ============================================================
echo.
echo 다음 단계:
echo   1. Claude Desktop 설정 파일 수정
echo      위치: %%APPDATA%%\Claude\claude_desktop_config.json
echo.
echo   2. 아래 내용을 설정 파일에 추가:
echo.

REM 현재 경로를 JSON에 넣을 수 있게 백슬래시 이스케이프
set "CURPATH=%cd:\=\\%"

echo   {
echo     "mcpServers": {
echo       "k-personal-mcp": {
echo         "command": "python",
echo         "args": ["%CURPATH%\\server.py"]
echo       }
echo     }
echo   }
echo.
echo   3. Claude Desktop 완전 종료 후 재실행
echo.
echo   자세한 가이드는 설치_가이드.md 를 참고하세요.
echo.
pause
