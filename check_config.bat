@echo off
chcp 65001 > nul
echo ============================================================
echo   Claude Desktop 설정 확인 도우미
echo ============================================================
echo.

set "CONFIG_DIR=%APPDATA%\Claude"
set "CONFIG_FILE=%CONFIG_DIR%\claude_desktop_config.json"

if not exist "%CONFIG_DIR%" (
    echo [X] Claude Desktop이 설치되지 않았거나 한 번도 실행되지 않았습니다.
    echo   https://claude.ai/download 에서 설치 후 한 번 실행해주세요.
    pause
    exit /b 1
)

echo Claude 설정 폴더: %CONFIG_DIR%
echo.

if exist "%CONFIG_FILE%" (
    echo [✓] 설정 파일이 존재합니다: %CONFIG_FILE%
    echo.
    echo --- 현재 설정 내용 ---
    type "%CONFIG_FILE%"
    echo.
    echo ----------------------
) else (
    echo [!] 설정 파일이 없습니다. 새로 만들어야 합니다.
    echo.
    echo 아래 명령으로 기본 템플릿을 생성할까요?
    choice /C YN /M "생성하시겠습니까"
    if errorlevel 2 goto :END
    if errorlevel 1 goto :CREATE
)

goto :END

:CREATE
REM 현재 폴더 경로 (이 bat 파일이 있는 곳)
set "CURPATH=%~dp0"
REM 끝의 백슬래시 제거
set "CURPATH=%CURPATH:~0,-1%"
REM JSON용 이스케이프
set "JSONPATH=%CURPATH:\=\\%"

(
echo {
echo   "mcpServers": {
echo     "k-personal-mcp": {
echo       "command": "python",
echo       "args": ["%JSONPATH%\\server.py"]
echo     }
echo   }
echo }
) > "%CONFIG_FILE%"

echo.
echo [✓] 설정 파일을 생성했습니다: %CONFIG_FILE%
echo.
type "%CONFIG_FILE%"
echo.
echo 이제 Claude Desktop을 완전히 종료 후 다시 실행하세요!

:END
echo.
pause
