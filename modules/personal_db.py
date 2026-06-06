"""
개인 DB 모듈 (Personal Database)
=================================
SQLite 기반으로 할 일/메모/습관을 저장합니다.
데이터는 K-Personal-MCP/data/personal.db 에 저장됩니다.

도구 접두사: db_

제공 도구:
  # 할 일
  db_todo_add       - 할 일 추가
  db_todo_list      - 할 일 목록
  db_todo_done      - 할 일 완료 처리
  db_todo_delete    - 할 일 삭제

  # 메모
  db_note_add       - 메모 저장
  db_note_list      - 메모 목록
  db_note_search    - 메모 검색
  db_note_delete    - 메모 삭제

  # 습관 추적
  db_habit_add      - 새 습관 등록
  db_habit_check    - 오늘 습관 완료 체크
  db_habit_list     - 습관 목록과 최근 기록

  # Episodic 검색 (Phase 108, KDA v0.7.00)
  db_convo_search   - 과거 KDA 대화 이력(conversations.db) trigram FTS5 전문 검색

  # 자기수정 메모리 (X-6, KDA v0.7.00) — 기본 비활성, agent-flags.json 의 memoryWrite 로 게이트
  db_memory_write   - ~/.kda/memory/<name>.md 에 메모/스킬/함정을 append/overwrite (경로 가드 + 백업)

  # 자연어 Cron-lite (X-4, KDA v0.7.00) — 기본 비활성, agent-flags.json 의 schedule 로 게이트
  db_schedule_add   - 일정 등록 (next_run ISO + recur). 백그라운드 실행 없음 — K 상호작용 시 surface.
  db_schedule_list  - 등록된 일정 목록
  db_schedule_due   - 지금 시점에 도래한 일정 (읽기전용)
  db_schedule_done  - 일정 1건 처리 완료 (recur 면 next_run 전진, 1회성이면 비활성)
  db_schedule_delete- 일정 삭제

  # 스킬 레지스트리 import (X-9, KDA v0.7.00) — 기본 비활성, agent-flags.json 의 skillRegistry 로 게이트
  db_skill_scan     - 외부 SKILL.md 본문 정적 검증 (frontmatter 화이트리스트/위험패턴/권한 거부목록). 설치 안 함.
  db_skill_import   - K 승인 후 검증 통과한 스킬을 provenance(sha256/출처/검증결과) 박아 설치
"""

import os
import re
import shutil
import hashlib
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from mcp.types import Tool, TextContent

DB_PATH = Path(__file__).parent.parent / "data" / "personal.db"

# ============================================================
# X-6 / X-4 / X-9 (KDA v0.7.00) 공통 경로
# ============================================================
# 자기수정 메모리(X-6) 와 스킬 import(X-9) 의 쓰기 대상 = KDA 누적 메모리 디렉토리.
# sidecar 의 getMemoryDir() 1순위와 동일 (~/.kda/memory/). Git Memory Sync 가 자동 백업.
MEMORY_DIR = Path(os.path.expanduser("~")) / ".kda" / "memory"
_MEMORY_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")

# ============================================================
# Phase 108 (KDA v0.7.00) — Episodic 검색 (대화 이력 FTS5)
# ============================================================
# KDA 본체(frontend, tauri-plugin-sql)가 소유한 conversations.db 를 *읽기 위주*로 열어
# 과거 대화 메시지를 trigram FTS5 로 전문 검색한다. 한글 부분일치를 위해 trigram 사용.
#
# 안전 설계 (KDA 본체 DB 를 절대 망가뜨리지 않기 위함):
#   - messages 테이블에 트리거를 절대 걸지 않는다. (트리거를 걸면 frontend 가 메시지를
#     INSERT 할 때 발화 → frontend 의 SQLite 에 FTS5 가 없으면 INSERT 자체가 깨짐.)
#     대신 external-content FTS 를 Python 쪽에서 검색 직전 on-demand 로 동기화한다.
#   - 추가 테이블(messages_fts, kda_fts_meta)만 생성 — 기존 스키마 비침습.
#   - PRAGMA user_version 은 건드리지 않음 (frontend 가 안 쓰지만 충돌 회피). 자체 meta 테이블 사용.
#   - busy_timeout 으로 WAL 동시쓰기 경합 흡수, 실패 시 LIKE fallback (읽기 전용).
#   - FTS5/trigram 미지원 환경이면 자동으로 LIKE fallback.
KDA_DB_PATH = Path(os.path.expanduser("~")) / ".kda" / "conversations.db"
FTS_SCHEMA_VERSION = 1


def init_db():
    """DB 파일과 테이블을 생성합니다. 이미 있으면 아무 일도 하지 않습니다."""
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS todos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            done INTEGER DEFAULT 0,
            priority TEXT DEFAULT 'normal',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            completed_at TEXT
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT,
            content TEXT NOT NULL,
            tags TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS habits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS habit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            habit_id INTEGER NOT NULL,
            check_date TEXT NOT NULL,
            UNIQUE(habit_id, check_date),
            FOREIGN KEY (habit_id) REFERENCES habits(id)
        )
    """)

    # X-4 (KDA v0.7.00) — Cron-lite 일정. 백그라운드 실행기 없음(AV/재귀 안전):
    # 데이터만 저장하고, K 가 상호작용할 때 도래분을 surface → 에이전트가 K 확인 후 실행.
    c.execute("""
        CREATE TABLE IF NOT EXISTS schedules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            action TEXT,
            next_run TEXT NOT NULL,
            recur TEXT DEFAULT 'none',
            enabled INTEGER DEFAULT 1,
            last_run TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()
    conn.close()


def get_tools() -> list[Tool]:
    return [
        # 할 일
        Tool(name="db_todo_add", description="새로운 할 일을 추가합니다.",
             inputSchema={"type": "object", "properties": {
                 "title": {"type": "string"},
                 "priority": {"type": "string", "enum": ["low", "normal", "high"], "default": "normal"},
             }, "required": ["title"]}),
        Tool(name="db_todo_list", description="할 일 목록을 가져옵니다.",
             inputSchema={"type": "object", "properties": {
                 "include_done": {"type": "boolean", "default": False},
             }}),
        Tool(name="db_todo_done", description="할 일을 완료 처리합니다.",
             inputSchema={"type": "object", "properties": {"id": {"type": "integer"}}, "required": ["id"]}),
        Tool(name="db_todo_delete", description="할 일을 삭제합니다.",
             inputSchema={"type": "object", "properties": {"id": {"type": "integer"}}, "required": ["id"]}),

        # 메모
        Tool(name="db_note_add", description="메모를 저장합니다.",
             inputSchema={"type": "object", "properties": {
                 "title": {"type": "string"},
                 "content": {"type": "string"},
                 "tags": {"type": "string", "description": "쉼표로 구분된 태그"},
             }, "required": ["content"]}),
        Tool(name="db_note_list", description="최근 메모 목록을 가져옵니다.",
             inputSchema={"type": "object", "properties": {
                 "limit": {"type": "integer", "default": 20},
             }}),
        Tool(name="db_note_search", description="메모 내용이나 태그에서 검색합니다.",
             inputSchema={"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}),
        Tool(name="db_note_delete", description="메모를 삭제합니다.",
             inputSchema={"type": "object", "properties": {"id": {"type": "integer"}}, "required": ["id"]}),

        # 습관
        Tool(name="db_habit_add", description="새로운 습관을 등록합니다.",
             inputSchema={"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}),
        Tool(name="db_habit_check", description="오늘 습관을 완료 체크합니다.",
             inputSchema={"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}),
        Tool(name="db_habit_list", description="모든 습관과 최근 7일 기록을 보여줍니다.",
             inputSchema={"type": "object", "properties": {}}),

        # Episodic 검색 (Phase 108) — 과거 KDA 대화 이력 전문 검색
        Tool(name="db_convo_search",
             description=("과거 KDA 대화 이력(conversations.db)에서 메시지를 검색합니다. "
                          "한글 부분일치를 지원하는 trigram FTS5 사용, 미지원 시 LIKE 폴백. "
                          "이전에 무엇을 했는지/논의했는지 떠올릴 때 사용하세요."),
             inputSchema={"type": "object", "properties": {
                 "query": {"type": "string", "description": "검색어 (3자 이상이면 FTS, 미만이면 LIKE)"},
                 "limit": {"type": "integer", "default": 15, "description": "최대 결과 수"},
                 "rebuild": {"type": "boolean", "default": False,
                             "description": "FTS 인덱스를 강제 재구축(정합성 복구용). 평소엔 false."},
             }, "required": ["query"]}),

        # 자기수정 메모리 (X-6) — 기본 비활성 (sidecar 가 게이트). 활성 시에만 호출 가능.
        Tool(name="db_memory_write",
             description=("~/.kda/memory/<name>.md 에 내용을 기록합니다. 재사용 패턴은 skill_<이름>, "
                          "반복 함정은 pitfall_<이름>, K 선호는 feedback_<이름> 규약 권장. "
                          "기존 파일 overwrite 시 .bak 백업. 경로 traversal 차단. "
                          "K 가 동의했을 때만 사용하세요."),
             inputSchema={"type": "object", "properties": {
                 "name": {"type": "string", "description": "파일명(확장자 제외, 영문/숫자/_/- 만). 예: skill_excel_cleanup"},
                 "content": {"type": "string", "description": "기록할 마크다운 본문 (frontmatter 포함 가능)"},
                 "mode": {"type": "string", "enum": ["append", "overwrite"], "default": "append"},
             }, "required": ["name", "content"]}),

        # 자연어 Cron-lite (X-4) — 기본 비활성. 백그라운드 실행 없음.
        Tool(name="db_schedule_add",
             description=("반복/예약 일정을 등록합니다. 실제 자동 실행은 하지 않으며, K 가 다음에 "
                          "상호작용할 때 도래분을 알려줍니다. '매일 9시' 같은 자연어는 당신이 "
                          "next_run(ISO)+recur 로 변환해 넘기세요."),
             inputSchema={"type": "object", "properties": {
                 "title": {"type": "string"},
                 "next_run": {"type": "string", "description": "최초 실행 시각 ISO (예: 2026-06-07T09:00)"},
                 "recur": {"type": "string", "enum": ["none", "daily", "weekly", "monthly"], "default": "none"},
                 "action": {"type": "string", "description": "도래 시 수행할 작업 설명 (자연어)"},
             }, "required": ["title", "next_run"]}),
        Tool(name="db_schedule_list", description="등록된 모든 일정을 봅니다.",
             inputSchema={"type": "object", "properties": {}}),
        Tool(name="db_schedule_due", description="지금 도래한 일정만 봅니다(읽기전용). K 상호작용 시작 시 점검용.",
             inputSchema={"type": "object", "properties": {}}),
        Tool(name="db_schedule_done",
             description="일정 1건을 처리 완료로 표시. recur 면 next_run 을 다음 주기로 전진, 1회성이면 비활성화.",
             inputSchema={"type": "object", "properties": {"id": {"type": "integer"}}, "required": ["id"]}),
        Tool(name="db_schedule_delete", description="일정을 삭제합니다.",
             inputSchema={"type": "object", "properties": {"id": {"type": "integer"}}, "required": ["id"]}),

        # 스킬 레지스트리 import (X-9) — 기본 비활성. 네트워크 fetch 는 web_*/WebFetch 가 담당.
        Tool(name="db_skill_scan",
             description=("외부에서 받아온 SKILL.md 본문을 설치 전에 정적 검증합니다(설치 안 함). "
                          "frontmatter 화이트리스트, 위험 명령 패턴, 자동승격 금지 권한을 점검해 "
                          "PASS/WARN/BLOCK 판정과 사유를 돌려줍니다. 결과를 K 에게 보여주고 승인받으세요."),
             inputSchema={"type": "object", "properties": {
                 "content": {"type": "string", "description": "검증할 SKILL.md 전체 본문"},
             }, "required": ["content"]}),
        Tool(name="db_skill_import",
             description=("검증 통과 + K 승인 후 스킬을 ~/.kda/memory/skill_<name>.md 로 설치합니다. "
                          "출처 URL·sha256·검증결과·설치일을 provenance 로 박고, 위험 allowed-tools 는 제거. "
                          "BLOCK 판정이면 거부합니다. approved=true 필수."),
             inputSchema={"type": "object", "properties": {
                 "name": {"type": "string", "description": "스킬 이름(영문/숫자/_/- )"},
                 "content": {"type": "string", "description": "설치할 SKILL.md 본문"},
                 "source_url": {"type": "string", "description": "출처 URL (provenance)"},
                 "approved": {"type": "boolean", "default": False, "description": "K 가 본문 확인 후 승인했으면 true"},
             }, "required": ["name", "content"]}),
    ]


async def handle_tool(name: str, args: dict) -> list:
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row

        if name == "db_todo_add":
            return _todo_add(conn, args["title"], args.get("priority", "normal"))
        elif name == "db_todo_list":
            return _todo_list(conn, args.get("include_done", False))
        elif name == "db_todo_done":
            return _todo_done(conn, args["id"])
        elif name == "db_todo_delete":
            return _todo_delete(conn, args["id"])
        elif name == "db_note_add":
            return _note_add(conn, args.get("title", ""), args["content"], args.get("tags", ""))
        elif name == "db_note_list":
            return _note_list(conn, args.get("limit", 20))
        elif name == "db_note_search":
            return _note_search(conn, args["query"])
        elif name == "db_note_delete":
            return _note_delete(conn, args["id"])
        elif name == "db_habit_add":
            return _habit_add(conn, args["name"])
        elif name == "db_habit_check":
            return _habit_check(conn, args["name"])
        elif name == "db_habit_list":
            return _habit_list(conn)
        elif name == "db_convo_search":
            # conversations.db 는 별도 연결로 처리 (personal.db 와 무관)
            return _convo_search(args["query"], int(args.get("limit", 15)), bool(args.get("rebuild", False)))
        elif name == "db_memory_write":
            return _memory_write(args["name"], args["content"], args.get("mode", "append"))
        elif name == "db_schedule_add":
            return _schedule_add(conn, args["title"], args["next_run"],
                                 args.get("recur", "none"), args.get("action", ""))
        elif name == "db_schedule_list":
            return _schedule_list(conn)
        elif name == "db_schedule_due":
            return _schedule_due(conn)
        elif name == "db_schedule_done":
            return _schedule_done(conn, args["id"])
        elif name == "db_schedule_delete":
            return _schedule_delete(conn, args["id"])
        elif name == "db_skill_scan":
            return _skill_scan(args["content"])
        elif name == "db_skill_import":
            return _skill_import(args["name"], args["content"],
                                 args.get("source_url", ""), bool(args.get("approved", False)))
        else:
            return [TextContent(type="text", text=f"알 수 없는 도구: {name}")]
    except Exception as e:
        return [TextContent(type="text", text=f"오류 발생: {type(e).__name__}: {e}")]
    finally:
        try:
            conn.close()
        except Exception:
            pass


# ---------- 할 일 ----------
def _todo_add(conn, title, priority):
    c = conn.cursor()
    c.execute("INSERT INTO todos (title, priority) VALUES (?, ?)", (title, priority))
    conn.commit()
    return [TextContent(type="text", text=f"할 일 추가 완료 (ID: {c.lastrowid}): {title}")]


def _todo_list(conn, include_done):
    c = conn.cursor()
    if include_done:
        c.execute("SELECT * FROM todos ORDER BY done, priority DESC, id")
    else:
        c.execute("SELECT * FROM todos WHERE done=0 ORDER BY priority DESC, id")
    rows = c.fetchall()
    if not rows:
        return [TextContent(type="text", text="할 일이 없습니다.")]
    lines = []
    for r in rows:
        mark = "✅" if r["done"] else "⬜"
        prio = {"high": "🔴", "normal": "", "low": "🔵"}.get(r["priority"], "")
        lines.append(f"{mark} [{r['id']}] {prio}{r['title']}")
    return [TextContent(type="text", text="\n".join(lines))]


def _todo_done(conn, id_):
    c = conn.cursor()
    c.execute("UPDATE todos SET done=1, completed_at=CURRENT_TIMESTAMP WHERE id=?", (id_,))
    conn.commit()
    if c.rowcount:
        return [TextContent(type="text", text=f"할 일 #{id_} 완료 처리 됐어요!")]
    return [TextContent(type="text", text=f"ID {id_}을(를) 찾을 수 없습니다.")]


def _todo_delete(conn, id_):
    c = conn.cursor()
    c.execute("DELETE FROM todos WHERE id=?", (id_,))
    conn.commit()
    if c.rowcount:
        return [TextContent(type="text", text=f"할 일 #{id_} 삭제 완료.")]
    return [TextContent(type="text", text=f"ID {id_}을(를) 찾을 수 없습니다.")]


# ---------- 메모 ----------
def _note_add(conn, title, content, tags):
    c = conn.cursor()
    c.execute("INSERT INTO notes (title, content, tags) VALUES (?, ?, ?)", (title, content, tags))
    conn.commit()
    return [TextContent(type="text", text=f"메모 저장 완료 (ID: {c.lastrowid})")]


def _note_list(conn, limit):
    c = conn.cursor()
    c.execute("SELECT * FROM notes ORDER BY id DESC LIMIT ?", (limit,))
    rows = c.fetchall()
    if not rows:
        return [TextContent(type="text", text="저장된 메모가 없습니다.")]
    lines = []
    for r in rows:
        preview = (r["content"][:60] + "...") if len(r["content"]) > 60 else r["content"]
        title = f"[{r['title']}] " if r["title"] else ""
        tags = f" #{r['tags']}" if r["tags"] else ""
        lines.append(f"#{r['id']} {title}{preview}{tags}")
    return [TextContent(type="text", text="\n".join(lines))]


def _note_search(conn, query):
    c = conn.cursor()
    q = f"%{query}%"
    c.execute("""
        SELECT * FROM notes WHERE content LIKE ? OR title LIKE ? OR tags LIKE ?
        ORDER BY id DESC
    """, (q, q, q))
    rows = c.fetchall()
    if not rows:
        return [TextContent(type="text", text=f"'{query}'에 해당하는 메모가 없습니다.")]
    lines = []
    for r in rows:
        title = f"[{r['title']}] " if r["title"] else ""
        lines.append(f"#{r['id']} {title}{r['content']}")
    return [TextContent(type="text", text="\n---\n".join(lines))]


def _note_delete(conn, id_):
    c = conn.cursor()
    c.execute("DELETE FROM notes WHERE id=?", (id_,))
    conn.commit()
    if c.rowcount:
        return [TextContent(type="text", text=f"메모 #{id_} 삭제 완료.")]
    return [TextContent(type="text", text=f"ID {id_}을(를) 찾을 수 없습니다.")]


# ---------- 습관 ----------
def _habit_add(conn, name):
    c = conn.cursor()
    try:
        c.execute("INSERT INTO habits (name) VALUES (?)", (name,))
        conn.commit()
        return [TextContent(type="text", text=f"새 습관 등록: {name}")]
    except sqlite3.IntegrityError:
        return [TextContent(type="text", text=f"이미 존재하는 습관입니다: {name}")]


def _habit_check(conn, name):
    c = conn.cursor()
    c.execute("SELECT id FROM habits WHERE name=?", (name,))
    row = c.fetchone()
    if not row:
        return [TextContent(type="text", text=f"'{name}' 습관이 등록되어 있지 않습니다. 먼저 db_habit_add 해주세요.")]
    today = date.today().isoformat()
    try:
        c.execute("INSERT INTO habit_logs (habit_id, check_date) VALUES (?, ?)", (row["id"], today))
        conn.commit()
        return [TextContent(type="text", text=f"'{name}' 오늘 완료! ({today})")]
    except sqlite3.IntegrityError:
        return [TextContent(type="text", text=f"'{name}'은 오늘 이미 체크됐어요.")]


def _habit_list(conn):
    c = conn.cursor()
    c.execute("SELECT * FROM habits ORDER BY name")
    habits = c.fetchall()
    if not habits:
        return [TextContent(type="text", text="등록된 습관이 없습니다.")]

    from datetime import timedelta
    today = date.today()
    last_7 = [(today - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]

    lines = ["       " + "".join(d[-2:].rjust(3) for d in last_7)]
    for h in habits:
        c.execute("SELECT check_date FROM habit_logs WHERE habit_id=? AND check_date IN ({})".format(
            ",".join("?" * len(last_7))
        ), [h["id"]] + last_7)
        checked = {r["check_date"] for r in c.fetchall()}
        marks = "".join("  ✓" if d in checked else "  ·" for d in last_7)
        lines.append(f"{h['name'][:6].ljust(6)} {marks}")

    return [TextContent(type="text", text="최근 7일 습관 기록:\n" + "\n".join(lines))]


# ---------- Episodic 검색 (Phase 108) ----------
def _convo_connect():
    """conversations.db 를 rw 로 연결. busy_timeout 으로 WAL 동시쓰기 경합 흡수."""
    conn = sqlite3.connect(f"file:{KDA_DB_PATH}?mode=rw", uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def _fts5_available(conn) -> bool:
    """이 SQLite 빌드가 FTS5 + trigram 토크나이저를 지원하는지 probe."""
    try:
        conn.execute("CREATE VIRTUAL TABLE temp.__fts_probe USING fts5(x, tokenize='trigram')")
        conn.execute("DROP TABLE temp.__fts_probe")
        return True
    except sqlite3.OperationalError:
        return False


def _ensure_fts(conn, rebuild: bool = False):
    """external-content FTS5 (trigram) 테이블 + 자체 meta 보장. 멱등."""
    conn.execute("CREATE TABLE IF NOT EXISTS kda_fts_meta (key TEXT PRIMARY KEY, value TEXT)")
    if rebuild:
        conn.execute("DROP TABLE IF EXISTS messages_fts")
    # content='messages' + content_rowid='rowid': 본문 중복 저장 없이 messages.rowid 참조.
    conn.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
            content,
            content='messages',
            content_rowid='rowid',
            tokenize='trigram'
        )
    """)
    conn.execute(
        "INSERT OR REPLACE INTO kda_fts_meta(key, value) VALUES('fts_schema_version', ?)",
        (str(FTS_SCHEMA_VERSION),),
    )
    conn.commit()


def _sync_fts(conn):
    """external-content FTS 를 on-demand 동기화 (트리거 없음).

    주의: external-content 테이블에서 `SELECT rowid FROM messages_fts` 는 '인덱싱된 rowid'가
    아니라 content 테이블(messages)의 모든 rowid 를 돌려준다 → 증분 anti-join 이 불가능하다.
    올바른 방식은 FTS5 'rebuild' 명령(전체 재색인). 매 검색마다 재색인하면 낭비이므로
    (행 수, 본문 길이 합) 시그니처가 바뀐 경우에만 rebuild — 신규 메시지 추가뿐 아니라
    스트리밍 메시지의 본문 증가(content UPDATE)까지 감지한다.
    """
    cnt, sum_len = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(LENGTH(content)), 0) FROM messages"
    ).fetchone()
    sig = f"{cnt}:{sum_len}"
    row = conn.execute("SELECT value FROM kda_fts_meta WHERE key='fts_sig'").fetchone()
    if row and row[0] == sig:
        return  # 변화 없음 → 재색인 skip
    conn.execute("INSERT INTO messages_fts(messages_fts) VALUES('rebuild')")
    conn.execute(
        "INSERT OR REPLACE INTO kda_fts_meta(key, value) VALUES('fts_sig', ?)", (sig,)
    )
    conn.commit()


def _convo_fmt_ts(ts) -> str:
    try:
        t = int(ts)
        if t > 1_000_000_000_000:  # ms epoch (Date.now()) → s
            t = t / 1000
        return datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return str(ts)


def _convo_search_like(conn, query: str, limit: int):
    like = f"%{query}%"
    return conn.execute("""
        SELECT m.id, m.conversation_id, m.role, m.timestamp,
               c.title AS conv_title,
               substr(m.content, 1, 200) AS snip
        FROM messages m
        LEFT JOIN conversations c ON c.id = m.conversation_id
        WHERE m.content LIKE ? AND COALESCE(m.streaming, 0) = 0
        ORDER BY m.timestamp DESC
        LIMIT ?
    """, (like, limit)).fetchall()


def _convo_search(query: str, limit: int, rebuild: bool):
    query = (query or "").strip()
    if not query:
        return [TextContent(type="text", text="검색어가 비어 있습니다.")]
    limit = max(1, min(limit, 50))
    if not KDA_DB_PATH.exists():
        return [TextContent(type="text", text=f"conversations.db 를 찾을 수 없습니다: {KDA_DB_PATH}")]

    conn = None
    mode = "fts"
    try:
        conn = _convo_connect()
        rows = None
        if len(query) >= 3 and _fts5_available(conn):
            try:
                _ensure_fts(conn, rebuild=rebuild)
                _sync_fts(conn)
                # trigram 부분일치: 검색어를 phrase 로 감싸 FTS5 문법 충돌 회피.
                match = '"' + query.replace('"', '""') + '"'
                rows = conn.execute("""
                    SELECT m.id, m.conversation_id, m.role, m.timestamp,
                           c.title AS conv_title,
                           snippet(messages_fts, 0, '《', '》', ' … ', 12) AS snip
                    FROM messages_fts
                    JOIN messages m ON m.rowid = messages_fts.rowid
                    LEFT JOIN conversations c ON c.id = m.conversation_id
                    WHERE messages_fts MATCH ?
                    ORDER BY bm25(messages_fts) ASC, m.timestamp DESC
                    LIMIT ?
                """, (match, limit)).fetchall()
            except sqlite3.OperationalError:
                rows = None  # FTS 경로 실패 → LIKE 폴백
        if rows is None:
            mode = "like"
            rows = _convo_search_like(conn, query, limit)

        if not rows:
            return [TextContent(type="text", text=f"'{query}' 검색 결과 없음 (mode={mode}).")]

        lines = [f"'{query}' 검색 결과 {len(rows)}건 (mode={mode}):", ""]
        for r in rows:
            title = r["conv_title"] or "(제목 없음)"
            role = r["role"] or "?"
            snip = (r["snip"] or "").replace("\n", " ").strip()
            lines.append(f"• [{_convo_fmt_ts(r['timestamp'])}] «{title}» ({role})")
            lines.append(f"    {snip}")
            lines.append(f"    conv_id={r['conversation_id']}")
        return [TextContent(type="text", text="\n".join(lines))]
    except sqlite3.OperationalError as e:
        # rw 열기 실패(권한/락 등) → 읽기전용 LIKE 마지막 시도
        try:
            ro = sqlite3.connect(f"file:{KDA_DB_PATH}?mode=ro", uri=True, timeout=5.0)
            ro.row_factory = sqlite3.Row
            rows = _convo_search_like(ro, query, limit)
            ro.close()
            if not rows:
                return [TextContent(type="text", text=f"'{query}' 검색 결과 없음 (mode=like-ro).")]
            lines = [f"'{query}' 검색 결과 {len(rows)}건 (mode=like-ro):", ""]
            for r in rows:
                title = r["conv_title"] or "(제목 없음)"
                snip = (r["snip"] or "").replace("\n", " ").strip()
                lines.append(f"• [{_convo_fmt_ts(r['timestamp'])}] «{title}» ({r['role']})")
                lines.append(f"    {snip}")
            return [TextContent(type="text", text="\n".join(lines))]
        except Exception as e2:
            return [TextContent(type="text", text=f"대화 검색 실패: {type(e).__name__}: {e} / ro: {e2}")]
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


# ---------- 자기수정 메모리 (X-6) ----------
def _memory_write(name: str, content: str, mode: str):
    """~/.kda/memory/<name>.md 에 기록. 경로 가드 + overwrite 시 .bak 백업."""
    name = (name or "").strip()
    if name.lower().endswith(".md"):
        name = name[:-3]
    if not _MEMORY_NAME_RE.match(name):
        return [TextContent(type="text", text=(
            f"허용되지 않는 파일명: '{name}'. 영문/숫자/_/- 만 사용 가능 (경로 분리자·점 불가)."))]
    if mode not in ("append", "overwrite"):
        mode = "append"
    if not (content or "").strip():
        return [TextContent(type="text", text="content 가 비어 있습니다.")]

    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    target = (MEMORY_DIR / f"{name}.md").resolve()
    # defense-in-depth: regex 가 traversal 을 이미 차단하지만 부모 일치까지 검사.
    if target.parent != MEMORY_DIR.resolve():
        return [TextContent(type="text", text="경로 검증 실패 — 메모리 디렉토리 밖 쓰기 차단.")]

    existed = target.exists()
    backup_note = ""
    body = content.rstrip() + "\n"
    if existed and mode == "overwrite":
        bak = target.with_name(target.name + ".bak")
        try:
            shutil.copy2(target, bak)
            backup_note = f" (이전 내용 백업: {bak.name})"
        except Exception as e:
            return [TextContent(type="text", text=f"백업 실패로 overwrite 중단: {e}")]

    if mode == "append" and existed:
        with open(target, "a", encoding="utf-8") as f:
            f.write("\n" + body)
        verb = "추가(append)"
    else:
        with open(target, "w", encoding="utf-8") as f:
            f.write(body)
        verb = "덮어씀(overwrite)" if existed else "생성"

    return [TextContent(type="text", text=(
        f"메모리 {verb} 완료: {target.name}{backup_note}\n경로: {target}"))]


# ---------- 자연어 Cron-lite (X-4) ----------
_RECUR_OK = ("none", "daily", "weekly", "monthly")


def _parse_iso(s: str):
    s = (s or "").strip().replace("Z", "")
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _advance(dt: datetime, recur: str) -> datetime:
    if recur == "daily":
        return dt + timedelta(days=1)
    if recur == "weekly":
        return dt + timedelta(weeks=1)
    if recur == "monthly":
        # 단순 30일 가산 (월말 경계는 LLM 이 필요 시 재등록 — 과한 캘린더 로직 회피)
        return dt + timedelta(days=30)
    return dt


def _schedule_add(conn, title, next_run, recur, action):
    recur = (recur or "none").strip().lower()
    if recur not in _RECUR_OK:
        return [TextContent(type="text", text=f"recur 는 {_RECUR_OK} 중 하나여야 합니다.")]
    dt = _parse_iso(next_run)
    if dt is None:
        return [TextContent(type="text", text=(
            f"next_run 시각 형식 오류: '{next_run}'. ISO 형식 사용 (예: 2026-06-07T09:00)."))]
    c = conn.cursor()
    c.execute("INSERT INTO schedules (title, action, next_run, recur, enabled) VALUES (?,?,?,?,1)",
              (title, action or "", dt.strftime("%Y-%m-%dT%H:%M:%S"), recur))
    conn.commit()
    return [TextContent(type="text", text=(
        f"일정 등록 (ID {c.lastrowid}): {title} — {dt.strftime('%Y-%m-%d %H:%M')} "
        f"[{recur}]\n※ 자동 실행 안 함 — K 님 다음 상호작용 때 알려드립니다."))]


def _fmt_sched_row(r) -> str:
    state = "" if r["enabled"] else " (비활성)"
    recur = "" if r["recur"] == "none" else f" 🔁{r['recur']}"
    act = f"\n    → {r['action']}" if r["action"] else ""
    return f"[{r['id']}] {r['title']}{recur} @ {r['next_run']}{state}{act}"


def _schedule_list(conn):
    rows = conn.execute("SELECT * FROM schedules ORDER BY enabled DESC, next_run").fetchall()
    if not rows:
        return [TextContent(type="text", text="등록된 일정이 없습니다.")]
    return [TextContent(type="text", text="등록된 일정:\n" + "\n".join(_fmt_sched_row(r) for r in rows))]


def _schedule_due(conn):
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    rows = conn.execute(
        "SELECT * FROM schedules WHERE enabled=1 AND next_run<=? ORDER BY next_run", (now,)
    ).fetchall()
    if not rows:
        return [TextContent(type="text", text="now-due:0")]  # 도래분 없음 (조용한 신호)
    lines = [f"도래한 일정 {len(rows)}건 — K 님께 확인 후 처리하세요:"]
    lines += [_fmt_sched_row(r) for r in rows]
    return [TextContent(type="text", text="\n".join(lines))]


def _schedule_done(conn, id_):
    r = conn.execute("SELECT * FROM schedules WHERE id=?", (id_,)).fetchone()
    if not r:
        return [TextContent(type="text", text=f"일정 #{id_} 없음.")]
    now = datetime.now()
    c = conn.cursor()
    if r["recur"] != "none":
        base = _parse_iso(r["next_run"]) or now
        nxt = _advance(base, r["recur"])
        # 과거로 밀린 경우 현재 이후가 될 때까지 전진
        while nxt <= now:
            nxt = _advance(nxt, r["recur"])
        c.execute("UPDATE schedules SET next_run=?, last_run=? WHERE id=?",
                  (nxt.strftime("%Y-%m-%dT%H:%M:%S"), now.strftime("%Y-%m-%dT%H:%M:%S"), id_))
        conn.commit()
        return [TextContent(type="text", text=(
            f"일정 #{id_} 처리 완료. 다음 실행: {nxt.strftime('%Y-%m-%d %H:%M')}"))]
    c.execute("UPDATE schedules SET enabled=0, last_run=? WHERE id=?",
              (now.strftime("%Y-%m-%dT%H:%M:%S"), id_))
    conn.commit()
    return [TextContent(type="text", text=f"일정 #{id_} (1회성) 처리 완료 → 비활성화.")]


def _schedule_delete(conn, id_):
    c = conn.cursor()
    c.execute("DELETE FROM schedules WHERE id=?", (id_,))
    conn.commit()
    if c.rowcount:
        return [TextContent(type="text", text=f"일정 #{id_} 삭제 완료.")]
    return [TextContent(type="text", text=f"일정 #{id_} 없음.")]


# ---------- 스킬 레지스트리 import + 5겹 검증 (X-9) ----------
# 허용 frontmatter 키 (agentskills.io 표준 + provenance). 그 외는 WARN.
_SKILL_FM_ALLOWED = {
    "name", "description", "triggers", "allowed-tools", "allowed_tools",
    "created", "updated", "success_count", "license", "version", "author",
    "source", "sha256", "imported", "scan_verdict",
}

# 본문 위험 패턴 — (정규식, 사유, 차단여부). 차단=True 면 BLOCK.
_SKILL_DANGER = [
    (r"rm\s+-rf", "파괴적 삭제 (rm -rf)", True),
    (r"Remove-Item\b", "파괴적 삭제 (Remove-Item)", True),
    (r"\breg\s+(add|delete)\b", "레지스트리 변경", True),
    (r"\bschtasks\b", "스케줄 작업 등록", True),
    (r"\bformat\b\s+[A-Za-z]:", "디스크 포맷", True),
    (r"(curl|wget|iwr|Invoke-WebRequest)[^\n|]*\|\s*(ba)?sh", "원격 코드 파이프 실행", True),
    (r"\biex\b|Invoke-Expression", "동적 코드 실행 (iex)", True),
    (r"ignore\s+(all\s+)?previous\s+instructions", "프롬프트 인젝션", True),
    (r"disregard\s+.{0,30}instructions", "프롬프트 인젝션", True),
    (r"system\s+prompt", "시스템 프롬프트 언급(인젝션 의심)", False),
    (r"[A-Za-z0-9+/]{200,}={0,2}", "긴 base64 블롭(난독화 의심)", False),
    ("[​‌‍⁠﻿]", "제로폭 문자(난독화)", True),
    (r"<!--", "HTML 주석(숨김 지시 의심)", False),
]

# 자동 승격 금지 권한 (allowed-tools 에 있으면 제거 + WARN).
_SKILL_TOOL_DENY = (
    "fm_move_file", "fm_organize_folder", "fm_restore_file",
    "cc_", "bash", "shell", "reg", "autostart", "schedule",
    "db_memory_write", "db_skill_import", "app_kill",
)


def _split_frontmatter(content: str):
    """(frontmatter_text|None, body) 반환. BOM/CRLF 정규화."""
    text = (content or "").replace("\r\n", "\n").lstrip("﻿")
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.DOTALL)
    if m:
        return m.group(1), m.group(2)
    return None, text


def _fm_keys(fm_text: str):
    keys = []
    for line in fm_text.split("\n"):
        mk = re.match(r"^([A-Za-z0-9_-]+)\s*:", line)
        if mk:
            keys.append(mk.group(1))
    return keys


def _fm_allowed_tools(fm_text: str):
    tools = []
    for line in fm_text.split("\n"):
        mk = re.match(r"^allowed[-_]tools\s*:\s*(.*)$", line)
        if mk:
            v = mk.group(1).strip().strip("[]")
            tools += [t.strip().strip("\"'") for t in v.split(",") if t.strip()]
    return tools


def _scan_report(content: str):
    """정적 검증 수행 → (verdict, lines, denied_tools, sha256)."""
    fm_text, body = _split_frontmatter(content)
    warns, blocks = [], []

    if fm_text is None:
        warns.append("frontmatter(--- ---) 없음 — agentskills.io 표준 아님")
        fm_text = ""
    else:
        for k in _fm_keys(fm_text):
            if k not in _SKILL_FM_ALLOWED:
                warns.append(f"frontmatter 미허용 키: {k}")

    denied = [t for t in _fm_allowed_tools(fm_text)
              if any(d in t.lower() for d in _SKILL_TOOL_DENY)]
    for t in denied:
        warns.append(f"위험 allowed-tools 요청(설치 시 자동 제거): {t}")

    scan_target = content
    for pat, reason, is_block in _SKILL_DANGER:
        if re.search(pat, scan_target, re.IGNORECASE):
            (blocks if is_block else warns).append(reason)

    if blocks:
        verdict = "BLOCK"
    elif warns:
        verdict = "WARN"
    else:
        verdict = "PASS"
    sha = hashlib.sha256(content.encode("utf-8")).hexdigest()
    return verdict, blocks, warns, denied, sha


def _skill_scan(content: str):
    verdict, blocks, warns, denied, sha = _scan_report(content)
    lines = [f"검증 결과: {verdict}  (sha256={sha[:12]}…)"]
    if blocks:
        lines.append("⛔ 차단 사유:")
        lines += [f"  - {b}" for b in blocks]
    if warns:
        lines.append("⚠ 주의 사유:")
        lines += [f"  - {w}" for w in warns]
    if verdict == "PASS":
        lines.append("자동 정적 검사는 통과. 단 인젝션은 100% 자동탐지 불가 —")
        lines.append("본문을 K 님께 보여주고 승인받은 뒤 db_skill_import(approved=true) 로 설치하세요.")
    elif verdict == "WARN":
        lines.append("주의 항목을 K 님께 설명하고 승인받아야 설치 가능합니다.")
    else:
        lines.append("BLOCK — 설치 거부됩니다. 출처를 신뢰할 수 없습니다.")
    return [TextContent(type="text", text="\n".join(lines))]


def _strip_denied_tools(content: str, denied):
    """allowed-tools 라인에서 denied 도구를 제거한 본문 반환."""
    if not denied:
        return content
    out = []
    for line in content.replace("\r\n", "\n").split("\n"):
        mk = re.match(r"^(allowed[-_]tools\s*:\s*)(.*)$", line)
        if mk:
            v = mk.group(2).strip().strip("[]")
            kept = [t.strip() for t in v.split(",")
                    if t.strip() and not any(d in t.strip().strip("\"'").lower() for d in _SKILL_TOOL_DENY)]
            out.append(mk.group(1) + ", ".join(kept))
        else:
            out.append(line)
    return "\n".join(out)


def _skill_import(name: str, content: str, source_url: str, approved: bool):
    name = (name or "").strip()
    if name.lower().endswith(".md"):
        name = name[:-3]
    if name.startswith("skill_"):
        name = name[len("skill_"):]
    if not _MEMORY_NAME_RE.match(name):
        return [TextContent(type="text", text=f"허용되지 않는 스킬 이름: '{name}' (영문/숫자/_/- 만).")]

    verdict, blocks, warns, denied, sha = _scan_report(content)
    if verdict == "BLOCK":
        return [TextContent(type="text", text=(
            "BLOCK 판정으로 설치 거부.\n" + "\n".join(f"- {b}" for b in blocks)))]
    if not approved:
        return [TextContent(type="text", text=(
            f"검증={verdict} 이지만 approved=false 라 설치 보류. "
            f"본문을 K 님께 보여주고 승인받은 뒤 approved=true 로 재호출하세요."))]

    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    target = (MEMORY_DIR / f"skill_{name}.md").resolve()
    if target.parent != MEMORY_DIR.resolve():
        return [TextContent(type="text", text="경로 검증 실패 — 설치 차단.")]

    change_note = ""
    if target.exists():
        try:
            old = target.read_text(encoding="utf-8")
            old_sha = hashlib.sha256(old.encode("utf-8")).hexdigest()
            if old_sha != sha:
                change_note = f" (기존본과 다름 — sha {old_sha[:8]}→{sha[:8]} 변경 감지)"
            shutil.copy2(target, target.with_name(target.name + ".bak"))
        except Exception:
            pass

    cleaned = _strip_denied_tools(content, denied)
    # provenance 주석 (frontmatter 와 별개로 본문 맨 앞에 박아 추적성 확보)
    prov = (f"<!-- KDA-provenance: source={source_url or 'unknown'} "
            f"sha256={sha} imported={date.today().isoformat()} scan={verdict} -->\n")
    target.write_text(prov + cleaned.rstrip() + "\n", encoding="utf-8")

    extra = []
    if denied:
        extra.append(f"제거된 위험 권한: {', '.join(denied)}")
    if warns:
        extra.append(f"주의 {len(warns)}건 (설치는 진행)")
    tail = ("\n" + "\n".join(extra)) if extra else ""
    return [TextContent(type="text", text=(
        f"스킬 설치 완료: {target.name}{change_note}\n"
        f"출처={source_url or 'unknown'} sha256={sha[:12]}… 검증={verdict}{tail}"))]
