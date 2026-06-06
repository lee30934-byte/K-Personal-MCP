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
"""

import os
import sqlite3
from datetime import date, datetime
from pathlib import Path

from mcp.types import Tool, TextContent

DB_PATH = Path(__file__).parent.parent / "data" / "personal.db"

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
