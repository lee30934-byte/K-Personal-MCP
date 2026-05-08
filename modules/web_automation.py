"""
웹 자동화 모듈 (Web Automation) — Phase 13
==========================================
Playwright 기반 헤드리스 웹 브라우저 제어.

도구 접두사: web_  (web automation)

특징:
  - 브라우저는 K님 화면에 안 뜸 (headless=True 기본)
  - DOM accessibility tree 를 텍스트로 덤프 → 픽셀 추정 불필요
  - 클릭/입력은 selector / role+name 으로 → 정확
  - 단일 page 인스턴스 유지 (turn 사이 상태 보존, sidecar 종료 시 정리)

제공 도구:
  web_open                  - URL 열기 (브라우저 자동 기동)
  web_snapshot              - 현재 페이지 accessibility tree 텍스트로 반환
  web_click                 - selector / role+name 으로 요소 클릭
  web_fill                  - 입력란에 텍스트
  web_get_text              - selector 의 텍스트 콘텐츠
  web_screenshot            - 옵션 — full_page 또는 element. (디버그용, 평소엔 snapshot 권장)
  web_evaluate              - 페이지에서 JS 실행 후 결과 반환 (안전성 K 토글)
  web_url                   - 현재 URL
  web_close                 - 페이지/브라우저 닫기

플랫폼: Windows + 모든 OS. playwright 패키지 + 브라우저 바이너리 필요.
  설치: pip install playwright && python -m playwright install chromium
"""

import asyncio
import base64
import json
from mcp.types import Tool, TextContent, ImageContent

# 지연 import — playwright 없는 환경에서도 K-Personal MCP 자체는 살아남게.
_pw = None
_pw_import_error = None
_browser = None
_context = None
_page = None
_lock = asyncio.Lock()  # 동시 호출 직렬화


async def _ensure_pw():
    """playwright 지연 로드 + 브라우저 기동."""
    global _pw, _pw_import_error, _browser, _context, _page
    if _pw_import_error is not None:
        return None
    if _pw is None:
        try:
            from playwright.async_api import async_playwright
            _pw = await async_playwright().start()
        except Exception as e:
            _pw_import_error = (
                f"playwright 패키지가 필요합니다. "
                f"`pip install playwright` + `python -m playwright install chromium` 후 사이드카 reload. "
                f"(원본 에러: {type(e).__name__}: {e})"
            )
            return None
    if _browser is None or not _browser.is_connected():
        try:
            _browser = await _pw.chromium.launch(headless=True)
            _context = await _browser.new_context()
            _page = await _context.new_page()
        except Exception as e:
            _pw_import_error = (
                f"Chromium 브라우저 기동 실패. "
                f"`python -m playwright install chromium` 으로 브라우저를 설치하세요. "
                f"(원본 에러: {type(e).__name__}: {e})"
            )
            return None
    return _page


async def _ensure_page_alive():
    """page 가 살아있는지 확인. 닫혔으면 새로 만듦."""
    global _page, _context
    page = await _ensure_pw()
    if page is None:
        return None
    if page.is_closed():
        _page = await _context.new_page()
        page = _page
    return page


def get_tools() -> list[Tool]:
    return [
        Tool(
            name="web_open",
            description=(
                "URL 을 헤드리스 브라우저로 엽니다 (K님 화면에 안 뜸). "
                "기존 페이지가 있으면 같은 page 에서 navigate. "
                "결과로 페이지의 accessibility snapshot 첫 부분을 자동 반환."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "url": {"type": "string"},
                    "wait_until": {
                        "type": "string",
                        "enum": ["load", "domcontentloaded", "networkidle"],
                        "default": "domcontentloaded",
                    },
                    "timeout_ms": {"type": "integer", "default": 15000},
                },
                "required": ["url"],
            },
        ),
        Tool(
            name="web_snapshot",
            description=(
                "현재 페이지의 accessibility tree 를 텍스트로 덤프합니다. "
                "스크린샷 대신 사용 — 컨텍스트 효율적이고 클릭/입력에 그대로 활용 가능."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "max_chars": {"type": "integer", "default": 8000},
                },
            },
        ),
        Tool(
            name="web_click",
            description=(
                "selector 또는 role+name 으로 요소 클릭. "
                "예: selector=\"button:has-text('로그인')\" 또는 role=\"button\", name=\"로그인\"."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "selector": {"type": "string"},
                    "role": {"type": "string"},
                    "name": {"type": "string"},
                    "timeout_ms": {"type": "integer", "default": 5000},
                },
            },
        ),
        Tool(
            name="web_fill",
            description="입력란에 텍스트를 채웁니다 (기존 값 덮어씀).",
            inputSchema={
                "type": "object",
                "properties": {
                    "selector": {"type": "string"},
                    "role": {"type": "string"},
                    "name": {"type": "string"},
                    "text": {"type": "string"},
                    "timeout_ms": {"type": "integer", "default": 5000},
                },
                "required": ["text"],
            },
        ),
        Tool(
            name="web_get_text",
            description="selector 의 textContent 를 반환합니다.",
            inputSchema={
                "type": "object",
                "properties": {
                    "selector": {"type": "string"},
                },
                "required": ["selector"],
            },
        ),
        Tool(
            name="web_screenshot",
            description=(
                "디버그용 페이지 스크린샷 (PNG). "
                "평소엔 web_snapshot 이 더 정확/효율적이라 권장하지 않음. "
                "픽셀이 정말 필요할 때만 사용."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "full_page": {"type": "boolean", "default": False},
                    "selector": {"type": "string"},
                },
            },
        ),
        Tool(
            name="web_evaluate",
            description=(
                "페이지 컨텍스트에서 JS 표현식 실행 후 결과 반환. "
                "예: 'document.title' 또는 '() => document.querySelectorAll(\"a\").length'."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "expression": {"type": "string"},
                },
                "required": ["expression"],
            },
        ),
        Tool(
            name="web_url",
            description="현재 페이지 URL 을 반환합니다.",
            inputSchema={"type": "object", "properties": {}},
        ),
        Tool(
            name="web_close",
            description=(
                "페이지/브라우저를 닫고 리소스 해제. "
                "다음 web_open 호출 시 다시 자동 기동됨."
            ),
            inputSchema={"type": "object", "properties": {}},
        ),
    ]


async def handle_tool(name: str, args: dict) -> list:
    """도구 호출 디스패치. 동시 호출은 직렬화."""
    async with _lock:
        try:
            if name == "web_open":
                return await _open(args)
            if name == "web_snapshot":
                return await _snapshot(args)
            if name == "web_click":
                return await _click(args)
            if name == "web_fill":
                return await _fill(args)
            if name == "web_get_text":
                return await _get_text(args)
            if name == "web_screenshot":
                return await _screenshot(args)
            if name == "web_evaluate":
                return await _evaluate(args)
            if name == "web_url":
                return await _url(args)
            if name == "web_close":
                return await _close(args)
            return [TextContent(type="text", text=f"알 수 없는 도구: {name}")]
        except Exception as e:
            return [TextContent(
                type="text",
                text=f"web 자동화 오류: {type(e).__name__}: {e}",
            )]


# ─── 내부 헬퍼 ───

async def _open(args) -> list:
    page = await _ensure_pw()
    if page is None:
        return [TextContent(type="text", text=f"오류: {_pw_import_error}")]

    url = args["url"]
    wait_until = args.get("wait_until", "domcontentloaded")
    timeout_ms = int(args.get("timeout_ms", 15000))
    await page.goto(url, wait_until=wait_until, timeout=timeout_ms)
    title = await page.title()
    snap = await _snapshot_text(page, max_chars=2000)
    return [TextContent(
        type="text",
        text=f"✓ open → {url}\nTitle: {title}\n\n{snap}",
    )]


async def _snapshot_text(page, max_chars: int) -> str:
    """accessibility tree 를 들여쓰기 텍스트로 덤프."""
    try:
        tree = await page.accessibility.snapshot(interesting_only=True)
    except Exception as e:
        return f"(snapshot 실패: {e})"
    if tree is None:
        return "(빈 페이지)"

    lines = []
    truncated = [False]

    def walk(node, depth):
        if sum(len(l) + 1 for l in lines) >= max_chars:
            truncated[0] = True
            return
        role = node.get("role", "?")
        name = node.get("name", "")
        value = node.get("value", "")
        bits = [role]
        if name:
            n = name if len(name) <= 80 else name[:80] + "…"
            bits.append(f'"{n}"')
        if value:
            v = value if len(str(value)) <= 80 else str(value)[:80] + "…"
            bits.append(f'value="{v}"')
        if node.get("disabled"):
            bits.append("(disabled)")
        if node.get("focused"):
            bits.append("(focused)")
        lines.append("  " * depth + " ".join(bits))
        for child in node.get("children", []) or []:
            walk(child, depth + 1)

    walk(tree, 0)
    text = "\n".join(lines)
    suffix = "\n... (TRUNCATED)" if truncated[0] else ""
    return f"# Accessibility Snapshot\n{text}{suffix}"


async def _snapshot(args) -> list:
    page = await _ensure_page_alive()
    if page is None:
        return [TextContent(type="text", text=f"오류: {_pw_import_error}")]
    max_chars = int(args.get("max_chars", 8000))
    text = await _snapshot_text(page, max_chars)
    return [TextContent(type="text", text=text)]


async def _resolve_locator(page, args):
    """selector 또는 role+name 으로 locator 생성."""
    if args.get("selector"):
        return page.locator(args["selector"]).first
    if args.get("role"):
        kw = {}
        if args.get("name"):
            kw["name"] = args["name"]
        return page.get_by_role(args["role"], **kw).first
    if args.get("name"):
        # role 없을 때 텍스트 매칭으로 폴백
        return page.get_by_text(args["name"]).first
    return None


async def _click(args) -> list:
    page = await _ensure_page_alive()
    if page is None:
        return [TextContent(type="text", text=f"오류: {_pw_import_error}")]
    loc = await _resolve_locator(page, args)
    if loc is None:
        return [TextContent(type="text", text="selector / role / name 중 하나 필수.")]
    timeout = int(args.get("timeout_ms", 5000))
    try:
        await loc.click(timeout=timeout)
    except Exception as e:
        return [TextContent(type="text", text=f"클릭 실패: {type(e).__name__}: {e}")]
    snap = await _snapshot_text(page, max_chars=2000)
    return [TextContent(type="text", text=f"✓ click 성공\n\n{snap}")]


async def _fill(args) -> list:
    page = await _ensure_page_alive()
    if page is None:
        return [TextContent(type="text", text=f"오류: {_pw_import_error}")]
    loc = await _resolve_locator(page, args)
    if loc is None:
        return [TextContent(type="text", text="selector / role / name 중 하나 필수.")]
    text = args.get("text", "")
    timeout = int(args.get("timeout_ms", 5000))
    try:
        await loc.fill(text, timeout=timeout)
    except Exception as e:
        return [TextContent(type="text", text=f"fill 실패: {type(e).__name__}: {e}")]
    return [TextContent(type="text", text=f"✓ fill length={len(text)}")]


async def _get_text(args) -> list:
    page = await _ensure_page_alive()
    if page is None:
        return [TextContent(type="text", text=f"오류: {_pw_import_error}")]
    sel = args["selector"]
    try:
        el = page.locator(sel).first
        text = await el.text_content(timeout=5000)
    except Exception as e:
        return [TextContent(type="text", text=f"text 조회 실패: {e}")]
    return [TextContent(type="text", text=text or "")]


async def _screenshot(args) -> list:
    page = await _ensure_page_alive()
    if page is None:
        return [TextContent(type="text", text=f"오류: {_pw_import_error}")]
    full_page = bool(args.get("full_page", False))
    sel = args.get("selector")
    try:
        if sel:
            buf = await page.locator(sel).first.screenshot()
        else:
            buf = await page.screenshot(full_page=full_page)
    except Exception as e:
        return [TextContent(type="text", text=f"screenshot 실패: {e}")]
    b64 = base64.b64encode(buf).decode("ascii")
    return [
        TextContent(type="text", text=f"page screenshot ({len(buf)} bytes)"),
        ImageContent(type="image", data=b64, mimeType="image/png"),
    ]


async def _evaluate(args) -> list:
    page = await _ensure_page_alive()
    if page is None:
        return [TextContent(type="text", text=f"오류: {_pw_import_error}")]
    expr = args["expression"]
    try:
        result = await page.evaluate(expr)
    except Exception as e:
        return [TextContent(type="text", text=f"evaluate 실패: {type(e).__name__}: {e}")]
    try:
        text = json.dumps(result, ensure_ascii=False, default=str)
    except Exception:
        text = str(result)
    if len(text) > 4000:
        text = text[:4000] + "… (TRUNCATED)"
    return [TextContent(type="text", text=text)]


async def _url(args) -> list:
    page = await _ensure_page_alive()
    if page is None:
        return [TextContent(type="text", text=f"오류: {_pw_import_error}")]
    return [TextContent(type="text", text=page.url)]


async def _close(args) -> list:
    global _browser, _context, _page
    try:
        if _page and not _page.is_closed():
            await _page.close()
        if _context:
            await _context.close()
        if _browser:
            await _browser.close()
    except Exception:
        pass
    finally:
        _page = None
        _context = None
        _browser = None
    return [TextContent(type="text", text="✓ 브라우저 종료.")]
