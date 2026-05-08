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
"""

import sqlite3
from datetime import date, datetime
from pathlib import Path

from mcp.types import Tool, TextContent

DB_PATH = Path(__file__).parent.parent / "data" / "personal.db"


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
